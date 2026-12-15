from __future__ import annotations

from datetime import timedelta
import hashlib
import json
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db.session import transaction_scope
from app.models.ai_tutor import TopicConversation
from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    ProgrammingLanguage,
    Subtopic,
    Topic,
    TopicConcept,
)
from app.models.student import new_uuid, utc_now
from app.schemas.challenge import (
    ChallengeAttemptResponse,
    ChallengeSessionCreateRequest,
    ChallengeSessionDetailResponse,
    ChallengeSubmitRequest,
    ChallengeSubmitResponse,
    DifficultyLevel,
    LogicReviewResponse,
    PracticalChallengeListResponse,
    PracticalChallengeSummaryResponse,
    VisibleTestCaseResponse,
    VisibleTestResultResponse,
)
from app.schemas.learning_event import LearningEventCreate
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import build_trusted_provenance
from app.services.curriculum_mastery_service import resolve_adaptive_difficulty
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    ExecutionAdapter,
    ExecutionRequest,
    ExecutionResult,
    ExecutionValidationError,
    validate_execution_request,
)
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMConnectionError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry
from app.services.topic_detection import detect_topic_and_concepts

SESSION_DURATION_MINUTES = 120
CHALLENGE_DIFFICULTY_GUIDANCE: dict[str, str] = {
    "beginner": (
        "Beginner tier: focus on core syntax, straightforward single-loop or branching logic, and basic edge cases."
    ),
    "intermediate": (
        "Intermediate tier: combine constructs, multi-step state tracking, and subtle edge-case hidden tests."
    ),
    "advanced": (
        "Advanced tier: require algorithmic efficiency, tricky corner-case hidden tests, and language pitfalls."
    ),
}


class ChallengeNotFoundError(LookupError):
    pass


class ChallengeValidationError(ValueError):
    pass


class ChallengeConflictError(RuntimeError):
    pass


class ChallengeUnavailableError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class GeneratedChallengeTestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stdin: str = Field(default="", max_length=2000)
    expected_stdout: str = Field(min_length=1, max_length=2000)
    description: str = Field(min_length=2, max_length=300)

    @field_validator("expected_stdout", "description")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank.")
        return value


class GeneratedChallengeCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=160)
    instructions: str = Field(min_length=10, max_length=4000)
    constraints: str = Field(default="", max_length=1500)
    starter_code: str = Field(min_length=5, max_length=8000)
    visible_tests: list[GeneratedChallengeTestCase] = Field(min_length=2, max_length=2)
    hidden_tests: list[GeneratedChallengeTestCase] = Field(min_length=2, max_length=2)

    @field_validator("title", "instructions", "starter_code")
    @classmethod
    def _non_blank_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class SyntaxLogicReviewCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logic_score_percent: float = Field(ge=0.0, le=100.0)
    error_severity: Literal["minor_syntax", "major_syntax", "logic_flaw"]
    syntax_deduction_percent: float = Field(ge=15.0, le=40.0)
    feedback: str = Field(min_length=5, max_length=1500)

    @field_validator("feedback")
    @classmethod
    def _non_blank_feedback(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("feedback must not be blank.")
        return cleaned


def _compute_syntax_partial_ratio(cand: SyntaxLogicReviewCandidate) -> float:
    if cand.logic_score_percent < 50.0:
        return 0.0
    raw = max(0.0, (cand.logic_score_percent - cand.syntax_deduction_percent) / 100.0)
    if cand.error_severity == "minor_syntax":
        return min(0.65, raw)
    return min(0.35, raw)


def _is_syntax_or_compile_failure(language_slug: str, results: list[ExecutionResult]) -> tuple[bool, str]:
    for res in results:
        if res.status == "compile_error":
            err = (res.stderr or res.error_message or "").strip()
            return True, err[:2000]
        if (
            language_slug == "python"
            and res.status == "runtime_error"
            and any(marker in (res.stderr or "") for marker in ("SyntaxError:", "IndentationError:", "TabError:"))
        ):
            return True, (res.stderr or "").strip()[:2000]
    return False, ""


def _run_syntax_logic_review(
    *,
    language_slug: str,
    challenge_title: str,
    instructions: str,
    student_code: str,
    compiler_error: str,
    llm_provider: LLMProvider | None,
) -> tuple[LogicReviewResponse, float] | None:
    provider = llm_provider or OllamaProvider()
    tmpl = prompt_registry.get("challenge_syntax_logic_review", version=1)
    lang_label = {"python": "Python 3.12", "cpp": "C++20", "java": "Java 25"}.get(language_slug, language_slug)
    prompt = tmpl.render(
        language=lang_label,
        challenge_title=challenge_title,
        instructions=instructions[:1500],
        student_code=student_code[:4000],
        compiler_error=compiler_error[:1500],
    )
    started = time.perf_counter()
    lease: AdmissionLease | None = None
    try:
        lease = AdmissionLease(ai_admission)
        resp = provider.generate(
            LLMRequest(
                prompt=prompt,
                temperature=0.1,
                response_format="json",
            )
        )
    except AIAdmissionBusyError:
        log_ai_event(
            event="challenge_syntax_logic_review",
            status_code="busy",
            template_id="challenge_syntax_logic_review",
            template_version=1,
        )
        return None
    except (LLMConnectionError, LLMModelUnavailableError, LLMTimeoutError, LLMProviderError):
        log_ai_event(
            event="challenge_syntax_logic_review",
            status_code="unavailable",
            template_id="challenge_syntax_logic_review",
            template_version=1,
        )
        return None
    finally:
        if lease is not None:
            lease.release()

    duration_ms = int((time.perf_counter() - started) * 1000)
    try:
        raw_obj = _extract_json_object(resp.text)
        cand = SyntaxLogicReviewCandidate.model_validate(raw_obj)
    except (ValueError, ValidationError):
        log_ai_event(
            event="challenge_syntax_logic_review",
            status_code="malformed_response",
            provider=resp.provider,
            model=resp.model,
            duration_ms=duration_ms,
            template_id="challenge_syntax_logic_review",
            template_version=1,
        )
        return None

    partial_ratio = _compute_syntax_partial_ratio(cand)
    review = LogicReviewResponse(
        partial_credit_percent=round(partial_ratio * 100.0, 1),
        syntax_deduction_percent=round(cand.syntax_deduction_percent, 1),
        logic_score_percent=round(cand.logic_score_percent, 1),
        error_severity=cand.error_severity,
        feedback=cand.feedback,
    )
    log_ai_event(
        event="challenge_syntax_logic_review",
        status_code="ok",
        provider=resp.provider,
        model=resp.model,
        duration_ms=duration_ms,
        template_id="challenge_syntax_logic_review",
        template_version=1,
    )
    return review, partial_ratio


def _validate_starter_code_for_language(starter_code: str, language_slug: str) -> None:
    if language_slug == "java" and "public class Main" not in starter_code:
        raise ValueError("Java starter_code must declare 'public class Main' for Main.java execution.")


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object.")
    return parsed


def _generate_ai_challenge(
    *,
    topic_text: str,
    language_slug: str,
    difficulty_level: str,
    llm_provider: LLMProvider | None,
    focus_context: str | None = None,
) -> tuple[GeneratedChallengeCandidate, dict[str, Any]]:
    provider = llm_provider or OllamaProvider()
    tmpl = prompt_registry.get("assessment_challenge_generate", version=2)
    lang_label = {"python": "Python 3.12", "cpp": "C++20", "java": "Java 25"}[language_slug]
    language_rules = {
        "python": "Use standard Python 3.12 input() and print().",
        "cpp": "Use standard C++20 (#include <iostream>, int main()) reading from std::cin and writing to std::cout.",
        "java": "MUST declare 'public class Main' with 'public static void main(String[] args)' reading from System.in and printing to System.out.",
    }[language_slug]
    diff_guidance = CHALLENGE_DIFFICULTY_GUIDANCE.get(
        difficulty_level, CHALLENGE_DIFFICULTY_GUIDANCE["beginner"]
    )
    base_prompt = tmpl.render(
        topic_title=topic_text,
        language=lang_label,
        difficulty=difficulty_level,
        difficulty_guidance=diff_guidance,
        language_rules=language_rules,
    )
    if focus_context and focus_context.strip():
        base_prompt = f"{base_prompt}\n\nTARGETED WEAKNESS FOCUS:\n{focus_context.strip()}"

    candidate: GeneratedChallengeCandidate | None = None
    last_resp = None
    for attempt in range(2):
        prompt = base_prompt
        if attempt == 1:
            prompt = (
                f"{base_prompt}\n\n"
                f"IMPORTANT: Previous output was invalid. Return ONLY valid JSON with exact keys "
                f"title, instructions, constraints, starter_code, visible_tests (2), hidden_tests (2)."
            )
        started = time.perf_counter()
        lease: AdmissionLease | None = None
        try:
            lease = AdmissionLease(ai_admission)
            resp = provider.generate(
                LLMRequest(
                    prompt=prompt,
                    temperature=0.2,
                    response_format="json",
                )
            )
        except AIAdmissionBusyError as exc:
            log_ai_event(
                event="assessment_challenge_generate",
                status_code="busy",
                template_id="assessment_challenge_generate",
                template_version=1,
            )
            raise ChallengeUnavailableError(
                "AI_BUSY",
                "Local AI runtime is currently busy. Please try again in a moment.",
            ) from exc
        except (LLMConnectionError, LLMModelUnavailableError, LLMTimeoutError) as exc:
            log_ai_event(
                event="assessment_challenge_generate",
                status_code="unavailable",
                template_id="assessment_challenge_generate",
                template_version=1,
            )
            raise ChallengeUnavailableError(
                "AI_UNAVAILABLE",
                "Local AI runtime is unavailable to generate a coding challenge right now.",
            ) from exc
        finally:
            if lease is not None:
                lease.release()

        duration_ms = int((time.perf_counter() - started) * 1000)
        last_resp = resp
        try:
            raw_obj = _extract_json_object(resp.text)
            cand = GeneratedChallengeCandidate.model_validate(raw_obj)
            _validate_starter_code_for_language(cand.starter_code, language_slug)
            candidate = cand
            log_ai_event(
                event="assessment_challenge_generate",
                status_code="ok",
                provider=resp.provider,
                model=resp.model,
                duration_ms=duration_ms,
                template_id="assessment_challenge_generate",
                template_version=1,
            )
            break
        except (ValueError, ValidationError):
            log_ai_event(
                event="assessment_challenge_generate",
                status_code="malformed_response",
                provider=resp.provider,
                model=resp.model,
                duration_ms=duration_ms,
                template_id="assessment_challenge_generate",
                template_version=1,
            )
            continue

    if candidate is None or last_resp is None:
        raise ChallengeUnavailableError(
            "AI_INVALID_CHALLENGE",
            "Generated coding challenge failed validation. Please retry.",
        )

    prov = build_trusted_provenance(
        task_family="question_generation",
        template=tmpl,
        llm_response=last_resp,
    ).model_dump(mode="json")
    return candidate, prov


def _find_matching_curated_challenge(
    db: Session,
    *,
    topic_text: str,
    language_slug: str,
) -> tuple[ContentItem, ContentVersion, dict[str, Any], Topic | None, Concept | None, str] | None:
    keywords = {w.casefold() for w in topic_text.replace("-", " ").split() if len(w) >= 3}
    if not keywords:
        return None
    rows = _load_canonical_challenges(db, language_slug=language_slug)
    for row in rows:
        item, ver, payload, topic, concept, item_lang = row
        haystack = " ".join(
            [
                ver.title or "",
                topic.title if topic else "",
                concept.title if concept else "",
            ]
        ).casefold()
        if any(kw in haystack for kw in keywords):
            return row
    return None


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _normalize_stdout(raw: str) -> str:
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _compute_challenge_hash(item_id: str, req: ChallengeSubmitRequest) -> str:
    canonical = json.dumps(
        {"item_id": item_id, "code": req.code},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_test_cases(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_cases = payload.get("test_cases", [])
    if not isinstance(raw_cases, list):
        return [], []
    visible: list[dict[str, Any]] = []
    hidden: list[dict[str, Any]] = []
    for idx, tc in enumerate(raw_cases):
        if not isinstance(tc, dict):
            continue
        norm = {
            "id": str(tc.get("id", f"tc-{idx + 1}")),
            "stdin": str(tc.get("stdin", "")),
            "expected_stdout": str(tc.get("expected_stdout", "")),
            "description": str(tc.get("description", f"Test case {idx + 1}")),
            "is_hidden": bool(tc.get("is_hidden", False)),
        }
        if norm["is_hidden"]:
            hidden.append(norm)
        else:
            visible.append(norm)
    return visible, hidden


def _load_canonical_challenges(
    db: Session,
    *,
    topic_slug: str | None = None,
    language_slug: str | None = None,
    challenge_slug: str | None = None,
) -> list[tuple[ContentItem, ContentVersion, dict[str, Any], Topic | None, Concept | None, str]]:
    stmt = (
        select(ContentItem)
        .where(
            ContentItem.content_type == "question_item",
            ContentItem.is_active.is_(True),
            ContentItem.current_published_version_id.is_not(None),
        )
        .order_by(ContentItem.sort_order.asc(), ContentItem.slug.asc())
    )
    if challenge_slug:
        stmt = stmt.where(ContentItem.slug == challenge_slug)

    topic_by_id = {t.id: t for t in db.execute(select(Topic)).scalars()}
    concept_by_id = {c.id: c for c in db.execute(select(Concept)).scalars()}
    lang_by_id = {l.id: l.slug for l in db.execute(select(ProgrammingLanguage)).scalars()}

    results: list[tuple[ContentItem, ContentVersion, dict[str, Any], Topic | None, Concept | None, str]] = []
    for item in db.execute(stmt).scalars():
        if item.current_published_version_id is None:
            continue
        ver = db.execute(
            select(ContentVersion).where(ContentVersion.id == item.current_published_version_id)
        ).scalar_one_or_none()
        if ver is None:
            continue
        payload = _parse_json_dict(ver.body_json)
        if payload.get("question_kind") != "practical":
            continue
        item_lang = lang_by_id.get(item.language_id) if item.language_id else None
        if item_lang not in ("python", "cpp", "java"):
            continue
        topic = topic_by_id.get(item.topic_id) if item.topic_id else None
        concept = concept_by_id.get(item.concept_id) if item.concept_id else None

        if topic_slug and (topic is None or topic.slug != topic_slug):
            continue
        if language_slug and item_lang != language_slug:
            continue
        results.append((item, ver, payload, topic, concept, item_lang))
    return results


def _strip_comments_and_strings(code: str, language_slug: str) -> str:
    if language_slug == "python":
        cleaned = re.sub(r"#.*", "", code)
        cleaned = re.sub(r'""".*?"""|\'\'\'.*?\'\'\'', '""', cleaned, flags=re.DOTALL)
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', cleaned)
        return cleaned
    cleaned = re.sub(r"//.*", "", code)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', cleaned)
    return cleaned


def _detect_demonstrated_subtopic_id(
    db: Session,
    *,
    topic_id: str,
    language_slug: str,
    code: str,
) -> str | None:
    """Return a subtopic ID within topic_id ONLY when student code unambiguously demonstrates one construct."""
    subs = list(
        db.execute(
            select(Subtopic).where(Subtopic.topic_id == topic_id, Subtopic.is_active.is_(True))
        ).scalars()
    )
    if not subs:
        return None
    sub_by_slug = {s.slug: s.id for s in subs}
    stripped = _strip_comments_and_strings(code, language_slug)

    matched_ids: set[str] = set()
    # Loops constructs
    if any(slug in sub_by_slug for slug in ("cpp-for-loops", "cpp-while-loops", "cpp-do-while-loops", "cpp-range-based-for", "py-for-loops-range", "py-while-loops-sentinel", "java-for-loops", "java-while-loops", "java-do-while-loops", "java-enhanced-for-each")):
        has_do_while = bool(re.search(r"\bdo\s*\{[\s\S]*?\}\s*while\s*\(", stripped))
        has_range_for = (
            bool(re.search(r"\bfor\s*\([^;()]+:[^()]+\)", stripped))
            if language_slug in ("cpp", "java")
            else False
        )
        has_for = (
            bool(re.search(r"\bfor\s*\([^;]*;[^;]*;[^)]*\)", stripped))
            if language_slug in ("cpp", "java")
            else bool(re.search(r"^\s*for\s+\w+\s+in\b", stripped, re.MULTILINE))
        )
        without_do_while = re.sub(r"\bdo\s*\{[\s\S]*?\}\s*while\s*\([^)]*\)", "", stripped)
        has_while = (
            bool(re.search(r"\bwhile\s*\(", without_do_while))
            if language_slug in ("cpp", "java")
            else bool(re.search(r"^\s*while\s+", stripped, re.MULTILINE))
        )
        if has_do_while:
            for s in ("cpp-do-while-loops", "java-do-while-loops"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])
        if has_range_for:
            for s in ("cpp-range-based-for", "java-enhanced-for-each"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])
        if has_for:
            for s in ("cpp-for-loops", "py-for-loops-range", "java-for-loops"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])
        if has_while:
            for s in ("cpp-while-loops", "py-while-loops-sentinel", "java-while-loops"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])

    # Control flow constructs
    if any(slug in sub_by_slug for slug in ("cpp-if-elseif-else-ternary", "cpp-switch-case-fallthrough", "py-if-elif-else-truthiness", "py-match-case", "java-if-elseif-else-ternary", "java-traditional-enhanced-switch")):
        has_switch = bool(re.search(r"\bswitch\s*\(", stripped))
        has_match = bool(re.search(r"^\s*match\s+", stripped, re.MULTILINE)) if language_slug == "python" else False
        has_if = bool(re.search(r"\bif\b", stripped))
        if has_switch:
            for s in ("cpp-switch-case-fallthrough", "java-traditional-enhanced-switch"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])
        if has_match and "py-match-case" in sub_by_slug:
            matched_ids.add(sub_by_slug["py-match-case"])
        if has_if:
            for s in ("cpp-if-elseif-else-ternary", "py-if-elif-else-truthiness", "java-if-elseif-else-ternary"):
                if s in sub_by_slug:
                    matched_ids.add(sub_by_slug[s])

    if len(matched_ids) == 1:
        return next(iter(matched_ids))
    return None


def _attempt_to_response(attempt: AssessmentAttempt) -> ChallengeAttemptResponse:
    submitted = _parse_json_dict(attempt.submitted_answer_json)
    raw_vis = submitted.get("visible_results", [])
    visible_results = [
        VisibleTestResultResponse.model_validate(r)
        for r in raw_vis
        if isinstance(r, dict)
    ]
    logic_review: LogicReviewResponse | None = None
    raw_review = submitted.get("logic_review")
    if isinstance(raw_review, dict):
        try:
            logic_review = LogicReviewResponse.model_validate(raw_review)
        except ValidationError:
            logic_review = None
    return ChallengeAttemptResponse(
        id=attempt.id,
        status=attempt.outcome_status,  # type: ignore[arg-type]
        is_correct=attempt.is_correct,
        visible_results=visible_results,
        visible_passed=int(submitted.get("visible_passed", 0)),
        visible_total=int(submitted.get("visible_total", 0)),
        hidden_passed=int(submitted.get("hidden_passed", 0)),
        hidden_total=int(submitted.get("hidden_total", 0)),
        feedback_text=attempt.feedback_text,
        partial_credit_percent=int(submitted.get("partial_credit_percent", 0)),
        logic_review=logic_review,
        learning_event_id=attempt.learning_event_id,
        submitted_at=attempt.submitted_at,
    )


def list_practical_challenges(
    db: Session,
    *,
    student_id: str,
    topic_slug: str | None = None,
    language_slug: str | None = None,
    adapter: ExecutionAdapter | None = None,
) -> PracticalChallengeListResponse:
    active_adapter = adapter or ContainerExecutionAdapter()
    if isinstance(active_adapter, ContainerExecutionAdapter):
        sandbox = active_adapter.check_status(attempt_recovery=True)
    else:
        sandbox = active_adapter.check_status()

    rows = _load_canonical_challenges(db, topic_slug=topic_slug, language_slug=language_slug)
    # Latest session status per content_item_id for this student
    latest_by_content: dict[str, str] = {}
    sess_rows = list(
        db.execute(
            select(AssessmentSession, AssessmentItem.content_item_id)
            .join(AssessmentItem, AssessmentItem.session_id == AssessmentSession.id)
            .where(
                AssessmentSession.student_id == student_id,
                AssessmentSession.assessment_mode == "practical",
                AssessmentItem.content_item_id.is_not(None),
            )
            .order_by(AssessmentSession.updated_at.desc())
        ).all()
    )
    for sess, content_id in sess_rows:
        if content_id and content_id not in latest_by_content:
            latest_by_content[content_id] = sess.status

    summaries: list[PracticalChallengeSummaryResponse] = []
    for item, ver, payload, topic, concept, item_lang in rows:
        vis, hid = _extract_test_cases(payload)
        summaries.append(
            PracticalChallengeSummaryResponse(
                slug=item.slug,
                title=ver.title,
                topic_slug=topic.slug if topic else None,
                topic_title=topic.title if topic else None,
                concept_slug=concept.slug if concept else None,
                language_slug=item_lang,  # type: ignore[arg-type]
                difficulty_level=str(payload.get("difficulty_level", "beginner")),
                visible_test_count=len(vis),
                hidden_test_count=len(hid),
                latest_status=latest_by_content.get(item.id),
            )
        )

    return PracticalChallengeListResponse(
        sandbox_available=sandbox.available,
        sandbox_reason=sandbox.reason,
        sandbox_limits=dict(sandbox.limits),
        items=summaries,
    )


def _resolve_challenge_difficulty(
    db: Session,
    *,
    student_id: str,
    language_slug: str,
    topic_id: str | None,
    subtopic_id: str | None,
    req: ChallengeSessionCreateRequest,
) -> DifficultyLevel:
    if req.difficulty_level is not None and "difficulty_mode" not in req.model_fields_set:
        return req.difficulty_level
    if req.difficulty_mode in ("beginner", "intermediate", "advanced"):
        return req.difficulty_mode  # type: ignore[return-value]
    return resolve_adaptive_difficulty(
        db,
        student_id,
        "practical",
        language_slug,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
    )


def create_challenge_session(
    db: Session,
    *,
    student_id: str,
    req: ChallengeSessionCreateRequest,
    adapter: ExecutionAdapter | None = None,
    llm_provider: LLMProvider | None = None,
    focus_context: str | None = None,
) -> ChallengeSessionDetailResponse:
    if req.challenge_slug:
        conversation: TopicConversation | None = None
        if req.conversation_id:
            conversation = db.execute(
                select(TopicConversation).where(
                    TopicConversation.id == req.conversation_id,
                    TopicConversation.student_id == student_id,
                )
            ).scalar_one_or_none()
            if conversation is None:
                raise ChallengeNotFoundError("Conversation not found.")

        rows = _load_canonical_challenges(db, challenge_slug=req.challenge_slug)
        if not rows:
            raise ChallengeNotFoundError("No practical coding challenge found for the requested topic or slug.")

        c_item, c_ver, payload, topic, concept, item_lang = rows[0]
        vis, hid = _extract_test_cases(payload)
        now = utc_now()
        diff = str(payload.get("difficulty_level", "beginner"))

        session_row = AssessmentSession(
            id=new_uuid(),
            student_id=student_id,
            assessment_mode="practical",
            assessment_scope="subtopic" if c_item.subtopic_id else "topic",
            status="in_progress",
            topic_id=topic.id if topic else None,
            subtopic_id=c_item.subtopic_id,
            concept_id=concept.id if concept else None,
            conversation_id=conversation.id if conversation else None,
            language_slug=item_lang,
            custom_topic_title=None,
            difficulty_level=diff,
            total_items=1,
            answered_items=0,
            correct_items=0,
            score_pct=None,
            started_at=now,
            expires_at=now + timedelta(minutes=SESSION_DURATION_MINUTES),
            completed_at=None,
            updated_at=now,
        )
        item_row = AssessmentItem(
            id=new_uuid(),
            session_id=session_row.id,
            item_index=0,
            item_type="practical",
            source_type="canonical",
            content_item_id=c_item.id,
            content_version_id=c_ver.id,
            topic_id=topic.id if topic else None,
            subtopic_id=c_item.subtopic_id,
            concept_id=concept.id if concept else None,
            language_slug=item_lang,
            prompt_text=str(payload.get("instructions", c_ver.title)),
            code_snippet=str(payload.get("starter_code", "")),
            options_json=None,
            expected_answer_json=json.dumps({"test_cases": vis + hid}),
            explanation_text=str(payload.get("constraints", "")),
            misconception_note=None,
            provenance_json=json.dumps(
                {
                    "source": "canonical",
                    "challenge_slug": c_item.slug,
                    "title": c_ver.title,
                    "difficulty_level": diff,
                }
            ),
        )
        with transaction_scope(db):
            db.add(session_row)
            db.add(item_row)
            db.flush()
        return get_challenge_session_detail(db, student_id=student_id, session_id=session_row.id, adapter=adapter)

    topic_text = req.topic_text.strip() if req.topic_text is not None else None
    if req.topic_text is not None and not topic_text:
        raise ChallengeValidationError("Topic text must not be blank.")
    if not topic_text and not req.topic_slug and not req.subtopic_slug:
        raise ChallengeValidationError("Provide a topic_text, subtopic_slug, topic_slug, or challenge_slug.")

    conversation = None
    if req.conversation_id:
        conversation = db.execute(
            select(TopicConversation).where(
                TopicConversation.id == req.conversation_id,
                TopicConversation.student_id == student_id,
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ChallengeNotFoundError("Conversation not found.")

    topic: Topic | None = None
    subtopic: Subtopic | None = None
    concept: Concept | None = None
    language_slug = req.language_slug

    if req.subtopic_slug:
        subtopic = db.execute(
            select(Subtopic).where(Subtopic.slug == req.subtopic_slug, Subtopic.is_active.is_(True))
        ).scalar_one_or_none()
        if subtopic is None:
            raise ChallengeNotFoundError("Subtopic not found.")
        topic = db.execute(
            select(Topic).where(Topic.id == subtopic.topic_id, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is None:
            raise ChallengeNotFoundError("Parent topic for subtopic not found.")
        if topic.language_id:
            lang = db.execute(
                select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
            ).scalar_one_or_none()
            if lang and lang.slug in ("python", "cpp", "java"):
                language_slug = lang.slug  # type: ignore[assignment]
    elif req.topic_slug:
        topic = db.execute(
            select(Topic).where(Topic.slug == req.topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is None:
            raise ChallengeNotFoundError("Topic not found.")
        if topic.language_id:
            lang = db.execute(
                select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
            ).scalar_one_or_none()
            if lang and lang.slug in ("python", "cpp", "java"):
                language_slug = lang.slug  # type: ignore[assignment]
    elif topic_text:
        if language_slug not in ("python", "cpp", "java"):
            raise ChallengeValidationError("Select a language (python, cpp, or java).")
        det = detect_topic_and_concepts(
            db,
            query=topic_text,
            language_slug=language_slug,
            use_ai=False,
        )
        if det.matched_topic_id:
            topic = db.execute(
                select(Topic).where(Topic.id == det.matched_topic_id, Topic.is_active.is_(True))
            ).scalar_one_or_none()
        if det.matched_subtopic_id and topic is not None:
            subtopic = db.execute(
                select(Subtopic).where(Subtopic.id == det.matched_subtopic_id, Subtopic.is_active.is_(True))
            ).scalar_one_or_none()

    if language_slug not in ("python", "cpp", "java"):
        raise ChallengeValidationError("Select a language (python, cpp, or java).")

    if subtopic is not None and subtopic.concept_id:
        concept = db.execute(select(Concept).where(Concept.id == subtopic.concept_id)).scalar_one_or_none()
    if topic is not None and concept is None:
        topic_concept_ids = list(
            db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == topic.id)).scalars()
        )
        if len(topic_concept_ids) == 1:
            concept = db.execute(select(Concept).where(Concept.id == topic_concept_ids[0])).scalar_one_or_none()

    resolved_topic_id = topic.id if topic else None
    resolved_subtopic_id = subtopic.id if subtopic else None
    resolved_concept_id = concept.id if concept else None
    effective_scope = "subtopic" if resolved_subtopic_id else "topic"
    resolved_difficulty = _resolve_challenge_difficulty(
        db,
        student_id=student_id,
        language_slug=language_slug,
        topic_id=resolved_topic_id,
        subtopic_id=resolved_subtopic_id,
        req=req,
    )

    target_label = (
        topic_text
        or (f"{topic.title} — {subtopic.title}" if (topic and subtopic) else (topic.title if topic else "Programming"))
    )
    now = utc_now()
    try:
        cand, prov = _generate_ai_challenge(
            topic_text=target_label,
            language_slug=language_slug,
            difficulty_level=resolved_difficulty,
            llm_provider=llm_provider,
            focus_context=focus_context,
        )
        vis = [
            {
                "id": f"vis-{idx + 1}",
                "stdin": tc.stdin,
                "expected_stdout": tc.expected_stdout,
                "description": tc.description,
                "is_hidden": False,
            }
            for idx, tc in enumerate(cand.visible_tests)
        ]
        hid = [
            {
                "id": f"hid-{idx + 1}",
                "stdin": tc.stdin,
                "expected_stdout": tc.expected_stdout,
                "description": tc.description,
                "is_hidden": True,
            }
            for idx, tc in enumerate(cand.hidden_tests)
        ]
        session_row = AssessmentSession(
            id=new_uuid(),
            student_id=student_id,
            assessment_mode="practical",
            assessment_scope=effective_scope,
            status="in_progress",
            topic_id=resolved_topic_id,
            subtopic_id=resolved_subtopic_id,
            concept_id=resolved_concept_id,
            conversation_id=conversation.id if conversation else None,
            language_slug=language_slug,
            custom_topic_title=topic_text,
            difficulty_level=resolved_difficulty,
            total_items=1,
            answered_items=0,
            correct_items=0,
            score_pct=None,
            started_at=now,
            expires_at=now + timedelta(minutes=SESSION_DURATION_MINUTES),
            completed_at=None,
            updated_at=now,
        )
        item_row = AssessmentItem(
            id=new_uuid(),
            session_id=session_row.id,
            item_index=0,
            item_type="practical",
            source_type="ai_generated",
            content_item_id=None,
            content_version_id=None,
            topic_id=resolved_topic_id,
            subtopic_id=resolved_subtopic_id,
            concept_id=resolved_concept_id,
            language_slug=language_slug,
            prompt_text=cand.instructions,
            code_snippet=cand.starter_code,
            options_json=None,
            expected_answer_json=json.dumps({"test_cases": vis + hid}),
            explanation_text=cand.constraints,
            misconception_note=None,
            provenance_json=json.dumps(
                {
                    **prov,
                    "challenge_slug": f"dynamic-{language_slug}",
                    "title": cand.title,
                    "difficulty_level": resolved_difficulty,
                }
            ),
        )
        with transaction_scope(db):
            db.add(session_row)
            db.add(item_row)
            db.flush()
        return get_challenge_session_detail(db, student_id=student_id, session_id=session_row.id, adapter=adapter)
    except ChallengeUnavailableError:
        curated_row = None
        if topic is not None:
            canon_rows = _load_canonical_challenges(
                db,
                topic_slug=topic.slug,
                language_slug=language_slug,
            )
            if canon_rows:
                curated_row = canon_rows[0]
        if curated_row is None and topic_text:
            curated_row = _find_matching_curated_challenge(
                db, topic_text=topic_text, language_slug=language_slug
            )
        if curated_row is None:
            raise
        c_item, c_ver, payload, c_topic, c_concept, item_lang = curated_row
        vis, hid = _extract_test_cases(payload)
        fb_topic_id = c_item.topic_id or resolved_topic_id
        fb_sub_id = c_item.subtopic_id or (
            resolved_subtopic_id if fb_topic_id == resolved_topic_id else None
        )
        fb_diff = str(payload.get("difficulty_level", resolved_difficulty))
        session_row = AssessmentSession(
            id=new_uuid(),
            student_id=student_id,
            assessment_mode="practical",
            assessment_scope="subtopic" if fb_sub_id else "topic",
            status="in_progress",
            topic_id=fb_topic_id,
            subtopic_id=fb_sub_id,
            concept_id=(c_concept.id if c_concept else resolved_concept_id),
            conversation_id=conversation.id if conversation else None,
            language_slug=item_lang,
            custom_topic_title=topic_text,
            difficulty_level=fb_diff,
            total_items=1,
            answered_items=0,
            correct_items=0,
            score_pct=None,
            started_at=now,
            expires_at=now + timedelta(minutes=SESSION_DURATION_MINUTES),
            completed_at=None,
            updated_at=now,
        )
        item_row = AssessmentItem(
            id=new_uuid(),
            session_id=session_row.id,
            item_index=0,
            item_type="practical",
            source_type="canonical",
            content_item_id=c_item.id,
            content_version_id=c_ver.id,
            topic_id=fb_topic_id,
            subtopic_id=fb_sub_id,
            concept_id=(c_concept.id if c_concept else resolved_concept_id),
            language_slug=item_lang,
            prompt_text=str(payload.get("instructions", c_ver.title)),
            code_snippet=str(payload.get("starter_code", "")),
            options_json=None,
            expected_answer_json=json.dumps({"test_cases": vis + hid}),
            explanation_text=str(payload.get("constraints", "")),
            misconception_note=None,
            provenance_json=json.dumps(
                {
                    "source": "canonical",
                    "challenge_slug": c_item.slug,
                    "title": c_ver.title,
                    "difficulty_level": fb_diff,
                }
            ),
        )
        with transaction_scope(db):
            db.add(session_row)
            db.add(item_row)
            db.flush()
        return get_challenge_session_detail(db, student_id=student_id, session_id=session_row.id, adapter=adapter)


def _load_owned_challenge_session(
    db: Session,
    *,
    student_id: str,
    session_id: str,
) -> tuple[AssessmentSession, AssessmentItem]:
    session_row = db.execute(
        select(AssessmentSession)
        .options(selectinload(AssessmentSession.items).selectinload(AssessmentItem.attempts))
        .where(
            AssessmentSession.id == session_id,
            AssessmentSession.student_id == student_id,
            AssessmentSession.assessment_mode == "practical",
        )
    ).scalar_one_or_none()
    if session_row is None or not session_row.items:
        raise ChallengeNotFoundError("Practical challenge session not found.")
    return session_row, session_row.items[0]


def get_challenge_session_detail(
    db: Session,
    *,
    student_id: str,
    session_id: str,
    adapter: ExecutionAdapter | None = None,
) -> ChallengeSessionDetailResponse:
    session_row, item_row = _load_owned_challenge_session(db, student_id=student_id, session_id=session_id)
    active_adapter = adapter or ContainerExecutionAdapter()
    if isinstance(active_adapter, ContainerExecutionAdapter):
        sandbox = active_adapter.check_status(attempt_recovery=True)
    else:
        sandbox = active_adapter.check_status()

    prov = _parse_json_dict(item_row.provenance_json)
    expected = _parse_json_dict(item_row.expected_answer_json)
    vis, hid = _extract_test_cases(expected)

    topic_slug: str | None = None
    topic_title: str | None = None
    if session_row.topic_id:
        t = db.execute(select(Topic).where(Topic.id == session_row.topic_id)).scalar_one_or_none()
        if t:
            topic_slug = t.slug
            topic_title = t.title
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    if session_row.subtopic_id:
        s = db.execute(select(Subtopic).where(Subtopic.id == session_row.subtopic_id)).scalar_one_or_none()
        if s:
            subtopic_slug = s.slug
            subtopic_title = s.title
    concept_slug: str | None = None
    if session_row.concept_id:
        c = db.execute(select(Concept).where(Concept.id == session_row.concept_id)).scalar_one_or_none()
        if c:
            concept_slug = c.slug

    return ChallengeSessionDetailResponse(
        session_id=session_row.id,
        status=session_row.status,  # type: ignore[arg-type]
        source_type=item_row.source_type,  # type: ignore[arg-type]
        challenge_slug=str(prov.get("challenge_slug", "")),
        title=str(prov.get("title", "Practical Coding Challenge")),
        custom_topic_title=session_row.custom_topic_title,
        instructions=item_row.prompt_text,
        constraints=item_row.explanation_text,
        starter_code=item_row.code_snippet or "",
        language_slug=item_row.language_slug,  # type: ignore[arg-type]
        topic_slug=topic_slug,
        topic_title=topic_title,
        subtopic_slug=subtopic_slug,
        subtopic_title=subtopic_title,
        concept_slug=concept_slug,
        difficulty_level=str(prov.get("difficulty_level", session_row.difficulty_level)),
        visible_tests=[
            VisibleTestCaseResponse(
                id=tc["id"],
                stdin=tc["stdin"],
                expected_stdout=tc["expected_stdout"],
                description=tc["description"],
            )
            for tc in vis
        ],
        hidden_test_count=len(hid),
        sandbox_available=sandbox.available,
        sandbox_reason=sandbox.reason,
        sandbox_message=getattr(sandbox, "message", None) or sandbox.reason,
        sandbox_limits=dict(sandbox.limits),
        attempts=[_attempt_to_response(a) for a in item_row.attempts],
    )


def submit_challenge_solution(
    db: Session,
    *,
    student_id: str,
    session_id: str,
    req: ChallengeSubmitRequest,
    adapter: ExecutionAdapter | None = None,
    llm_provider: LLMProvider | None = None,
) -> ChallengeSubmitResponse:
    session_row, item_row = _load_owned_challenge_session(db, student_id=student_id, session_id=session_id)
    lang_slug = item_row.language_slug or "python"

    try:
        validate_execution_request(
            ExecutionRequest(language_slug=lang_slug, code=req.code, stdin="")
        )
    except ExecutionValidationError as exc:
        raise ChallengeValidationError(str(exc)) from exc

    payload_hash = _compute_challenge_hash(item_row.id, req)
    existing = db.execute(
        select(AssessmentAttempt).where(
            AssessmentAttempt.student_id == student_id,
            AssessmentAttempt.idempotency_key == req.idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.payload_hash != payload_hash:
            raise ChallengeConflictError("Idempotency key reused with different code.")
        return ChallengeSubmitResponse(
            replayed=True,
            session_status=session_row.status,  # type: ignore[arg-type]
            sandbox_unavailable=(existing.outcome_status == "draft_unexecuted"),
            attempt=_attempt_to_response(existing),
        )

    if session_row.status in {"abandoned", "expired"}:
        raise ChallengeConflictError(f"Challenge session is '{session_row.status}'.")

    active_adapter = adapter or ContainerExecutionAdapter()
    if isinstance(active_adapter, ContainerExecutionAdapter):
        sandbox = active_adapter.check_status(attempt_recovery=True)
    else:
        sandbox = active_adapter.check_status()
    expected = _parse_json_dict(item_row.expected_answer_json)
    vis, hid = _extract_test_cases(expected)
    now = utc_now()

    lang_supported = (not sandbox.supported_languages) or (lang_slug in sandbox.supported_languages)
    if not sandbox.available or not lang_supported:
        unavailable_reason = (
            sandbox.reason
            if not sandbox.available
            else f"Required sandbox runtime image for '{lang_slug}' is not available."
        )
        attempt = AssessmentAttempt(
            id=new_uuid(),
            session_id=session_row.id,
            item_id=item_row.id,
            student_id=student_id,
            idempotency_key=req.idempotency_key,
            payload_hash=payload_hash,
            submitted_answer_json=json.dumps(
                {
                    "code_bytes": len(req.code.encode("utf-8")),
                    "visible_results": [],
                    "visible_passed": 0,
                    "visible_total": len(vis),
                    "hidden_passed": 0,
                    "hidden_total": len(hid),
                }
            ),
            is_correct=False,
            outcome_status="draft_unexecuted",
            feedback_text=(
                f"Execution Sandbox Unavailable — {unavailable_reason} "
                "Your draft was not executed and no passing mastery was recorded."
            ),
            learning_event_id=None,
            submitted_at=now,
        )
        with transaction_scope(db):
            db.add(attempt)
            session_row.updated_at = now
            db.flush()

        _, ev_resp = record_learning_event(
            db,
            LearningEventCreate(
                event_type="coding.execution.attempted",
                idempotency_key=f"challenge:{attempt.id}",
                source_module="assessments",
                evidence_origin="execution_result",
                topic_id=item_row.topic_id,
                subtopic_id=item_row.subtopic_id,
                concept_id=item_row.concept_id,
                language_slug=lang_slug,
                content_item_id=item_row.content_item_id,
                content_version_id=item_row.content_version_id,
                session_id=session_row.id,
                outcome_status="unavailable",
                details={
                    "evaluation_method": "deterministic",
                    "difficulty_level": session_row.difficulty_level,
                    "challenge_attempt_id": attempt.id,
                    "execution_status": "sandbox_unavailable",
                },
            ),
        )
        with transaction_scope(db):
            persisted = db.execute(select(AssessmentAttempt).where(AssessmentAttempt.id == attempt.id)).scalar_one()
            persisted.learning_event_id = ev_resp.id

        return ChallengeSubmitResponse(
            replayed=False,
            session_status=session_row.status,  # type: ignore[arg-type]
            sandbox_unavailable=True,
            attempt=_attempt_to_response(persisted),
        )

    # Execute visible and hidden test cases out-of-process through ExecutionAdapter
    visible_results: list[VisibleTestResultResponse] = []
    visible_passed = 0
    hidden_passed = 0
    error_category: str | None = None
    had_prior_failure = any(a.outcome_status == "failed" for a in item_row.attempts)
    saw_unavailable = False

    all_cases = vis + hid
    if hasattr(active_adapter, "execute_batch"):
        batch_results = active_adapter.execute_batch(
            lang_slug,
            req.code,
            [tc["stdin"] for tc in all_cases],
        )
    else:
        batch_results = [
            active_adapter.execute(
                ExecutionRequest(language_slug=lang_slug, code=req.code, stdin=tc["stdin"])
            )
            for tc in all_cases
        ]

    for tc, res in zip(all_cases, batch_results):
        if res.status == "sandbox_unavailable":
            saw_unavailable = True
            break
        tc_passed = (
            res.status == "passed"
            and _normalize_stdout(res.stdout) == _normalize_stdout(tc["expected_stdout"])
        )
        if not tc_passed and error_category is None:
            if res.status == "compile_error":
                error_category = "syntax"
            elif res.status in {"runtime_error", "timeout"}:
                error_category = "runtime"
            else:
                error_category = "logic"

        if tc["is_hidden"]:
            if tc_passed:
                hidden_passed += 1
        else:
            if tc_passed:
                visible_passed += 1
            visible_results.append(
                VisibleTestResultResponse(
                    test_id=tc["id"],
                    passed=tc_passed,
                    stdin=tc["stdin"],
                    expected_stdout=tc["expected_stdout"],
                    actual_stdout=res.stdout,
                    stderr=res.stderr,
                    status=res.status if tc_passed or res.status != "passed" else "wrong_answer",
                    duration_ms=res.duration_ms,
                )
            )

    if saw_unavailable:
        raise ChallengeConflictError("Execution sandbox became unavailable during run.")

    all_passed = (visible_passed == len(vis)) and (hidden_passed == len(hid))
    outcome_status = "passed" if all_passed else "failed"

    is_syntax_err, compiler_stderr = _is_syntax_or_compile_failure(lang_slug, batch_results)
    if not all_passed and is_syntax_err:
        error_category = "syntax"

    total_tests = len(vis) + len(hid)
    passed_tests = visible_passed + hidden_passed
    logic_review: LogicReviewResponse | None = None
    partial_ratio = 0.0
    partial_credit_percent = 0
    if not all_passed and is_syntax_err:
        prov_meta = _parse_json_dict(item_row.provenance_json)
        review_result = _run_syntax_logic_review(
            language_slug=lang_slug,
            challenge_title=str(prov_meta.get("title", "Practical Coding Challenge")),
            instructions=item_row.prompt_text,
            student_code=req.code,
            compiler_error=compiler_stderr,
            llm_provider=llm_provider,
        )
        if review_result is not None:
            logic_review, partial_ratio = review_result
            partial_credit_percent = int(round(partial_ratio * 100))
    elif not all_passed and total_tests > 0 and 0 < passed_tests < total_tests:
        partial_ratio = round(min(0.85, passed_tests / total_tests), 4)
        partial_credit_percent = int(round(partial_ratio * 100))

    if all_passed:
        feedback_text = f"All {len(vis)} visible and {len(hid)} hidden tests passed!"
    elif logic_review is not None:
        feedback_text = (
            f"Compile / syntax error — Partial logic credit ({logic_review.partial_credit_percent:.0f}%, "
            f"syntax penalty applied). Fix the syntax error and re-run for full credit."
        )
    elif partial_credit_percent > 0:
        feedback_text = (
            f"Passed {visible_passed}/{len(vis)} visible tests and "
            f"{hidden_passed}/{len(hid)} hidden tests — {partial_credit_percent}% verified partial coding credit recorded. "
            "Review the remaining edge cases and re-run for full credit."
        )
    else:
        feedback_text = (
            f"Passed {visible_passed}/{len(vis)} visible tests and "
            f"{hidden_passed}/{len(hid)} hidden tests. Review the test feedback and try again."
        )

    submitted_payload: dict[str, Any] = {
        "code_bytes": len(req.code.encode("utf-8")),
        "visible_results": [r.model_dump(mode="json") for r in visible_results],
        "visible_passed": visible_passed,
        "visible_total": len(vis),
        "hidden_passed": hidden_passed,
        "hidden_total": len(hid),
        "partial_credit_percent": partial_credit_percent,
    }
    if logic_review is not None:
        submitted_payload["logic_review"] = logic_review.model_dump(mode="json")

    attempt = AssessmentAttempt(
        id=new_uuid(),
        session_id=session_row.id,
        item_id=item_row.id,
        student_id=student_id,
        idempotency_key=req.idempotency_key,
        payload_hash=payload_hash,
        submitted_answer_json=json.dumps(submitted_payload),
        is_correct=all_passed,
        outcome_status=outcome_status,
        feedback_text=feedback_text,
        learning_event_id=None,
        submitted_at=now,
    )

    with transaction_scope(db):
        db.add(attempt)
        session_row.answered_items = 1
        session_row.updated_at = now
        if all_passed:
            session_row.correct_items = 1
            session_row.score_pct = 100.0
            session_row.status = "completed"
            session_row.completed_at = now
        elif session_row.correct_items == 0:
            session_row.score_pct = 0.0
        db.flush()

    details: dict[str, Any] = {
        "evaluation_method": "deterministic",
        "difficulty_level": session_row.difficulty_level,
        "challenge_attempt_id": attempt.id,
        "visible_passed": visible_passed,
        "visible_total": len(vis),
        "hidden_passed": hidden_passed,
        "hidden_total": len(hid),
        "passed_tests": passed_tests,
        "total_tests": total_tests,
        "score_ratio": 1.0 if all_passed else (round(partial_ratio, 4) if partial_ratio > 0 else 0.0),
    }
    if error_category:
        details["error_category"] = error_category

    evidence_origin = "execution_result"
    if logic_review is not None:
        evidence_origin = "syntax_partial_logic"
        details["partial_ratio"] = round(partial_ratio, 4)
        details["partial_credit_percent"] = logic_review.partial_credit_percent
        details["error_severity"] = logic_review.error_severity
        details["syntax_deduction_percent"] = logic_review.syntax_deduction_percent
    elif not all_passed and partial_ratio > 0:
        evidence_origin = "podman_partial_tests"
        details["partial_ratio"] = round(partial_ratio, 4)
        details["partial_credit_percent"] = partial_credit_percent

    ev_topic_id = item_row.topic_id or session_row.topic_id
    ev_subtopic_id = item_row.subtopic_id or session_row.subtopic_id
    ev_concept_id = item_row.concept_id or session_row.concept_id
    if ev_topic_id is not None and ev_subtopic_id is None and (all_passed or partial_ratio > 0):
        demonstrated_sub_id = _detect_demonstrated_subtopic_id(
            db,
            topic_id=ev_topic_id,
            language_slug=lang_slug,
            code=req.code,
        )
        if demonstrated_sub_id is not None:
            details["demonstrated_subtopic_id"] = demonstrated_sub_id

    _, ev_resp = record_learning_event(
        db,
        LearningEventCreate(
            event_type="coding.execution.attempted",
            idempotency_key=f"challenge:{attempt.id}",
            source_module="assessments",
            evidence_origin=evidence_origin,  # type: ignore[arg-type]
            topic_id=ev_topic_id,
            subtopic_id=ev_subtopic_id,
            concept_id=ev_concept_id,
            language_slug=lang_slug,
            content_item_id=item_row.content_item_id,
            content_version_id=item_row.content_version_id,
            session_id=session_row.id,
            outcome_status=outcome_status,
            details=details,
        ),
    )

    if all_passed and had_prior_failure:
        record_learning_event(
            db,
            LearningEventCreate(
                event_type="coding.debugging.attempted",
                idempotency_key=f"challenge-debug:{attempt.id}",
                source_module="assessments",
                evidence_origin="execution_result",
                topic_id=ev_topic_id,
                subtopic_id=ev_subtopic_id,
                concept_id=ev_concept_id,
                language_slug=lang_slug,
                content_item_id=item_row.content_item_id,
                content_version_id=item_row.content_version_id,
                session_id=session_row.id,
                outcome_status="passed",
                details={
                    "evaluation_method": "deterministic",
                    "difficulty_level": session_row.difficulty_level,
                    "challenge_attempt_id": attempt.id,
                    "score_ratio": 1.0,
                },
            ),
        )

    with transaction_scope(db):
        persisted = db.execute(select(AssessmentAttempt).where(AssessmentAttempt.id == attempt.id)).scalar_one()
        persisted.learning_event_id = ev_resp.id

    return ChallengeSubmitResponse(
        replayed=False,
        session_status=session_row.status,  # type: ignore[arg-type]
        sandbox_unavailable=False,
        attempt=_attempt_to_response(persisted),
    )
