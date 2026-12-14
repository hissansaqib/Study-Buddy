from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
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
from app.models.learning_profile import RecurringMistakeRecord, SubtopicMasteryRecord
from app.models.student import new_uuid, utc_now
from app.schemas.assessment import (
    AssessmentAttemptResponse,
    AssessmentFeedbackMistakeItem,
    AssessmentFeedbackNextStep,
    AssessmentFeedbackResponse,
    AssessmentItemPublicResponse,
    AssessmentScope,
    AssessmentSessionCreateRequest,
    AssessmentSessionDetailResponse,
    AssessmentSessionListResponse,
    AssessmentSessionSummaryResponse,
    AssessmentSubmissionResponse,
    AssessmentSubmitRequest,
    DifficultyLevel,
    RecommendedDifficultyResponse,
)
from app.schemas.learning_event import LearningEventCreate
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import build_trusted_provenance
from app.services.curriculum_mastery_service import (
    LANGUAGE_NAMES,
    STAGE_ORDER,
    resolve_adaptive_difficulty,
)
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMConnectionError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry
from app.services.topic_detection import detect_topic_and_concepts

SESSION_DURATION_MINUTES = 60
ASSESSMENT_CENTER_MODES = ("mcq", "output_prediction")
DIFFICULTY_GUIDANCE: dict[str, str] = {
    "beginner": (
        "Beginner tier: focus on core syntax, foundational definitions, and straightforward single-step tracing."
    ),
    "intermediate": (
        "Intermediate tier: combine multiple constructs, subtle edge cases, and multi-step output prediction."
    ),
    "advanced": (
        "Advanced tier: test tricky corner cases, complex control/memory/complexity tracing, optimization, and language pitfalls."
    ),
}


class AssessmentNotFoundError(LookupError):
    pass


class AssessmentValidationError(ValueError):
    pass


class AssessmentConflictError(RuntimeError):
    pass


class AssessmentUnavailableError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class GeneratedMCQCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stem: str = Field(min_length=5, max_length=1000)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_option_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=5, max_length=2000)
    misconception_note: str | None = Field(default=None, max_length=500)

    @field_validator("stem", "explanation")
    @classmethod
    def _non_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("options")
    @classmethod
    def _four_distinct_options(cls, value: list[str]) -> list[str]:
        cleaned = [opt.strip() for opt in value]
        if len(cleaned) != 4 or any(not opt for opt in cleaned):
            raise ValueError("Exactly 4 non-empty options are required.")
        if len(set(opt.casefold() for opt in cleaned)) != 4:
            raise ValueError("All 4 options must be distinct.")
        return cleaned


_NON_DETERMINISTIC_SNIPPET_MARKERS = (
    "input(",
    "cin >>",
    "cin>>",
    "getline(",
    "Scanner(",
    "System.in",
    "random.",
    "rand(",
    "time.time",
    "Math.random",
)


class GeneratedMixedMCQItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subtopic_slug: str | None = Field(default=None, max_length=120)
    question_subtype: str = Field(pattern="^(conceptual|output_prediction)$")
    stem: str = Field(min_length=5, max_length=1000)
    code_snippet: str | None = Field(default=None, max_length=2000)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=5, max_length=2000)
    misconception_note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="before")
    @classmethod
    def _normalize_correct_index(cls, data: Any) -> Any:
        if isinstance(data, dict) and "correct_index" not in data and "correct_option_index" in data:
            copied = dict(data)
            copied["correct_index"] = copied.pop("correct_option_index")
            return copied
        return data

    @field_validator("stem", "explanation")
    @classmethod
    def _non_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("options")
    @classmethod
    def _four_distinct_options(cls, value: list[str]) -> list[str]:
        cleaned = [opt.strip() for opt in value]
        if len(cleaned) != 4 or any(not opt for opt in cleaned):
            raise ValueError("Exactly 4 non-empty options are required.")
        if len(set(opt.casefold() for opt in cleaned)) != 4:
            raise ValueError("All 4 options must be distinct.")
        return cleaned

    @model_validator(mode="after")
    def _validate_subtype_fields(self) -> "GeneratedMixedMCQItem":
        if self.question_subtype == "output_prediction":
            snippet = (self.code_snippet or "").strip()
            if not snippet:
                raise ValueError("output_prediction items must include a non-empty code_snippet.")
            for marker in _NON_DETERMINISTIC_SNIPPET_MARKERS:
                if marker in snippet:
                    raise ValueError(f"code_snippet must be deterministic (found '{marker}').")
            self.code_snippet = snippet
        else:
            self.code_snippet = None
        return self


class GeneratedMixedMCQBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[GeneratedMixedMCQItem] = Field(min_length=1, max_length=10)


def _normalize_output(raw: str) -> str:
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _compute_submission_hash(item_id: str, req: AssessmentSubmitRequest) -> str:
    canonical = json.dumps(
        {
            "item_id": item_id,
            "selected_option_index": req.selected_option_index,
            "predicted_output": req.predicted_output,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _parse_json_list(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    try:
        loaded = json.loads(raw)
        return [str(x) for x in loaded] if isinstance(loaded, list) else None
    except Exception:
        return None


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


def _build_session_summary(
    db: Session,
    session_row: AssessmentSession,
) -> AssessmentSessionSummaryResponse:
    topic_slug: str | None = None
    topic_title: str | None = None
    if session_row.topic_id:
        topic = db.execute(select(Topic).where(Topic.id == session_row.topic_id)).scalar_one_or_none()
        if topic:
            topic_slug = topic.slug
            topic_title = topic.title

    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    if session_row.subtopic_id:
        sub = db.execute(select(Subtopic).where(Subtopic.id == session_row.subtopic_id)).scalar_one_or_none()
        if sub:
            subtopic_slug = sub.slug
            subtopic_title = sub.title

    concept_slug: str | None = None
    if session_row.concept_id:
        concept = db.execute(select(Concept).where(Concept.id == session_row.concept_id)).scalar_one_or_none()
        if concept:
            concept_slug = concept.slug

    return AssessmentSessionSummaryResponse(
        id=session_row.id,
        assessment_mode=session_row.assessment_mode,  # type: ignore[arg-type]
        assessment_scope=session_row.assessment_scope,  # type: ignore[arg-type]
        status=session_row.status,  # type: ignore[arg-type]
        topic_id=session_row.topic_id,
        topic_slug=topic_slug,
        topic_title=topic_title,
        subtopic_id=session_row.subtopic_id,
        subtopic_slug=subtopic_slug,
        subtopic_title=subtopic_title,
        concept_id=session_row.concept_id,
        concept_slug=concept_slug,
        conversation_id=session_row.conversation_id,
        language_slug=session_row.language_slug,  # type: ignore[arg-type]
        custom_topic_title=session_row.custom_topic_title,
        difficulty_level=session_row.difficulty_level,  # type: ignore[arg-type]
        total_items=session_row.total_items,
        answered_items=session_row.answered_items,
        correct_items=session_row.correct_items,
        score_pct=session_row.score_pct,
        started_at=session_row.started_at,
        expires_at=session_row.expires_at,
        completed_at=session_row.completed_at,
        updated_at=session_row.updated_at,
    )


def _to_item_public(
    item: AssessmentItem,
    *,
    subtopic_map: dict[str, Subtopic] | None = None,
    session_difficulty: str | None = None,
) -> AssessmentItemPublicResponse:
    attempt = item.attempt
    answered = attempt is not None
    attempt_resp: AssessmentAttemptResponse | None = None
    if attempt is not None:
        attempt_resp = AssessmentAttemptResponse(
            id=attempt.id,
            item_id=attempt.item_id,
            submitted_answer=_parse_json_dict(attempt.submitted_answer_json),
            is_correct=attempt.is_correct,
            outcome_status=attempt.outcome_status,  # type: ignore[arg-type]
            feedback_text=attempt.feedback_text,
            learning_event_id=attempt.learning_event_id,
            submitted_at=attempt.submitted_at,
        )
    prov = _parse_json_dict(item.provenance_json)
    sub = subtopic_map.get(item.subtopic_id) if (subtopic_map and item.subtopic_id) else None
    diff_raw = prov.get("difficulty_level") or session_difficulty
    item_diff: DifficultyLevel | None = (
        diff_raw if diff_raw in ("beginner", "intermediate", "advanced") else None  # type: ignore[assignment]
    )
    return AssessmentItemPublicResponse(
        id=item.id,
        item_index=item.item_index,
        item_type=item.item_type,  # type: ignore[arg-type]
        question_subtype="output_prediction" if item.item_type == "output_prediction" else "conceptual",
        source_type=item.source_type,  # type: ignore[arg-type]
        topic_id=item.topic_id,
        subtopic_id=item.subtopic_id,
        subtopic_slug=sub.slug if sub else prov.get("subtopic_slug"),
        subtopic_title=sub.title if sub else prov.get("subtopic_title"),
        concept_id=item.concept_id,
        language_slug=item.language_slug,  # type: ignore[arg-type]
        difficulty_level=item_diff,
        prompt_text=item.prompt_text,
        code_snippet=item.code_snippet,
        options=_parse_json_list(item.options_json),
        provenance=prov,
        answered=answered,
        expected_answer=_parse_json_dict(item.expected_answer_json) if answered else None,
        explanation_text=item.explanation_text if answered else None,
        misconception_note=item.misconception_note if answered else None,
        attempt=attempt_resp,
    )


def _build_feedback(
    db: Session,
    session_row: AssessmentSession,
    topic_slug: str | None,
) -> AssessmentFeedbackResponse | None:
    if session_row.status != "completed":
        return None

    mistakes_stmt = (
        select(RecurringMistakeRecord)
        .where(
            RecurringMistakeRecord.student_id == session_row.student_id,
            RecurringMistakeRecord.resolved_at.is_(None),
        )
        .order_by(RecurringMistakeRecord.occurrence_count.desc())
        .limit(3)
    )
    if session_row.language_slug is not None:
        mistakes_stmt = mistakes_stmt.where(
            (RecurringMistakeRecord.language_slug == session_row.language_slug)
            | (RecurringMistakeRecord.language_slug.is_(None))
        )
    mistakes = list(db.execute(mistakes_stmt).scalars())
    mistake_items = [
        AssessmentFeedbackMistakeItem(
            error_category=m.mistake_key,
            language_slug=m.language_slug,
            occurrence_count=m.occurrence_count,
            summary_text=m.description,
        )
        for m in mistakes
    ]

    score_text = f"{session_row.correct_items}/{session_row.total_items}"
    if session_row.answered_items == 0:
        summary_text = "Session completed with no answered items. No mastery changes were recorded."
    elif session_row.correct_items == session_row.answered_items:
        summary_text = (
            f"Strong work — you answered {score_text} correctly "
            f"({'theoretical concepts' if session_row.assessment_mode == 'mcq' else 'code tracing'})."
        )
    else:
        summary_text = (
            f"Completed {score_text} correct. Review the explanations below and revisit the targeted concepts."
        )

    revision_route = f"/revision"
    tutor_route = "/tutor"
    next_steps = [
        AssessmentFeedbackNextStep(
            action_label="Review in Revision Sheet",
            route_path=revision_route,
            description=(
                f"Reinforce {topic_slug} concepts in Quick & Personalized Revision."
                if topic_slug
                else "Review prioritized concepts in Personalized Revision."
            ),
        ),
        AssessmentFeedbackNextStep(
            action_label="Explain Mistakes in Tutor",
            route_path=tutor_route,
            description="Ask the local AI Tutor to break down any missed question.",
        ),
        AssessmentFeedbackNextStep(
            action_label="View Learning Profile",
            route_path="/profile",
            description="Inspect updated conceptual vs. tracing skill dimensions.",
        ),
    ]
    return AssessmentFeedbackResponse(
        summary_text=summary_text,
        recurring_mistakes=mistake_items,
        next_steps=next_steps,
    )


def _fetch_canonical_questions(
    db: Session,
    *,
    mode: str,
    topic_id: str | None,
    concept_id: str | None,
    language_slug: str | None,
    limit: int,
) -> list[tuple[ContentItem, ContentVersion, dict[str, Any], str | None]]:
    stmt = (
        select(ContentItem)
        .where(
            ContentItem.content_type == "question_item",
            ContentItem.is_active.is_(True),
            ContentItem.current_published_version_id.is_not(None),
        )
        .order_by(ContentItem.sort_order.asc(), ContentItem.slug.asc())
    )
    if topic_id is not None:
        stmt = stmt.where(ContentItem.topic_id == topic_id)
    elif concept_id is not None:
        stmt = stmt.where(ContentItem.concept_id == concept_id)
    else:
        return []

    if language_slug is not None:
        lang = db.execute(
            select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug)
        ).scalar_one_or_none()
        if lang is not None:
            stmt = stmt.where((ContentItem.language_id == lang.id) | (ContentItem.language_id.is_(None)))

    items = list(db.execute(stmt).scalars())
    lang_by_id = {
        lang.id: lang.slug
        for lang in db.execute(select(ProgrammingLanguage)).scalars()
    }
    results: list[tuple[ContentItem, ContentVersion, dict[str, Any], str | None]] = []
    for item in items:
        if item.current_published_version_id is None:
            continue
        ver = db.execute(
            select(ContentVersion).where(ContentVersion.id == item.current_published_version_id)
        ).scalar_one_or_none()
        if ver is None:
            continue
        payload = _parse_json_dict(ver.body_json)
        q_kind = payload.get("question_kind")
        if mode == "mcq":
            if q_kind != "mcq":
                continue
            try:
                GeneratedMCQCandidate(
                    stem=str(payload.get("prompt", "")),
                    options=list(payload.get("options", [])),
                    correct_option_index=int(payload.get("correct_option_index", -1)),
                    explanation=str(payload.get("explanation", "")),
                    misconception_note=payload.get("misconception_note"),
                )
            except (ValidationError, ValueError, TypeError):
                continue
        elif mode == "output_prediction":
            if q_kind != "output_prediction":
                continue
            if not str(payload.get("code_snippet", "")).strip() or "expected_output" not in payload:
                continue
        item_lang = lang_by_id.get(item.language_id) if item.language_id else None
        results.append((item, ver, payload, item_lang))
        if len(results) >= limit:
            break
    return results


def _generate_ai_mcq(
    *,
    topic_title: str,
    language_slug: str | None,
    difficulty_level: str,
    llm_provider: LLMProvider | None,
) -> tuple[GeneratedMCQCandidate, dict[str, Any]]:
    provider = llm_provider or OllamaProvider()
    tmpl = prompt_registry.get("assessment_mcq_generate", version=1)
    lang_label = {"python": "Python 3.12", "cpp": "C++20", "java": "Java 25"}.get(
        language_slug or "", "language-neutral programming"
    )
    prompt = tmpl.render(
        topic_title=topic_title,
        language=lang_label,
        difficulty=difficulty_level,
    )
    started = time.perf_counter()
    try:
        with ai_admission.admit():
            resp = provider.generate(
                LLMRequest(
                    prompt=prompt,
                    temperature=0.2,
                    response_format="json",
                )
            )
    except AIAdmissionBusyError as exc:
        log_ai_event(
            event="assessment_mcq_generate",
            status_code="busy",
            template_id="assessment_mcq_generate",
            template_version=1,
        )
        raise AssessmentUnavailableError(
            "AI_BUSY",
            "Local AI runtime is currently busy. Try again or pick a canonical topic.",
        ) from exc
    except (LLMConnectionError, LLMModelUnavailableError, LLMTimeoutError) as exc:
        log_ai_event(
            event="assessment_mcq_generate",
            status_code="unavailable",
            template_id="assessment_mcq_generate",
            template_version=1,
        )
        raise AssessmentUnavailableError(
            "AI_UNAVAILABLE",
            "Local AI runtime is unavailable to generate open-topic MCQs right now.",
        ) from exc

    duration_ms = int((time.perf_counter() - started) * 1000)
    try:
        raw_obj = _extract_json_object(resp.text)
        candidate = GeneratedMCQCandidate.model_validate(raw_obj)
    except (ValueError, ValidationError) as exc:
        log_ai_event(
            event="assessment_mcq_generate",
            status_code="malformed_response",
            provider=resp.provider,
            model=resp.model,
            duration_ms=duration_ms,
            template_id="assessment_mcq_generate",
            template_version=1,
        )
        raise AssessmentUnavailableError(
            "AI_INVALID_QUESTION",
            "Generated MCQ failed validation and was discarded without saving.",
        ) from exc

    log_ai_event(
        event="assessment_mcq_generate",
        status_code="ok",
        provider=resp.provider,
        model=resp.model,
        duration_ms=duration_ms,
        template_id="assessment_mcq_generate",
        template_version=1,
    )
    prov = build_trusted_provenance(
        task_family="question_generation",
        template=tmpl,
        llm_response=resp,
    )
    return candidate, prov.model_dump(mode="json")


def _get_mixed_batch_plan(question_count: int) -> list[tuple[int, int]]:
    if question_count == 5:
        return [(3, 2)]
    if question_count == 10:
        return [(3, 2), (4, 1)]
    if question_count == 15:
        return [(3, 2), (4, 1), (3, 2)]
    raise AssessmentValidationError("Question count must be 5, 10, or 15.")


def _resolve_effective_difficulty(
    db: Session,
    *,
    student_id: str,
    mode: str,
    language_slug: str | None,
    topic_id: str | None,
    subtopic_id: str | None,
    req: AssessmentSessionCreateRequest,
) -> DifficultyLevel:
    if req.difficulty_level is not None and "difficulty_mode" not in req.model_fields_set:
        return req.difficulty_level
    if req.difficulty_mode in ("beginner", "intermediate", "advanced"):
        return req.difficulty_mode  # type: ignore[return-value]
    if language_slug in ("python", "cpp", "java"):
        return resolve_adaptive_difficulty(
            db,
            student_id,
            mode,
            language_slug,
            topic_id=topic_id,
            subtopic_id=subtopic_id,
        )
    return "beginner"


def get_recommended_difficulty_info(
    db: Session,
    *,
    student_id: str,
    language_slug: str,
    mode: str = "mcq",
    topic_slug: str | None = None,
    subtopic_slug: str | None = None,
    scope: AssessmentScope | None = None,
) -> RecommendedDifficultyResponse:
    if language_slug not in ("python", "cpp", "java"):
        raise AssessmentValidationError("language_slug must be python, cpp, or java.")
    if mode not in ("mcq", "output_prediction", "practical"):
        raise AssessmentValidationError("mode must be mcq, output_prediction, or practical.")

    effective_scope: AssessmentScope = scope or (
        "subtopic" if subtopic_slug else ("topic" if topic_slug else "language_grand")
    )
    resolved_topic_slug = topic_slug
    resolved_subtopic_slug = subtopic_slug
    topic_id: str | None = None
    subtopic_id: str | None = None
    effective_lang = language_slug

    if effective_scope != "language_grand":
        if subtopic_slug:
            sub = db.execute(
                select(Subtopic).where(Subtopic.slug == subtopic_slug, Subtopic.is_active.is_(True))
            ).scalar_one_or_none()
            if sub is None:
                raise AssessmentNotFoundError("Subtopic not found.")
            subtopic_id = sub.id
            topic_id = sub.topic_id
            topic = db.execute(select(Topic).where(Topic.id == sub.topic_id)).scalar_one_or_none()
            if topic is not None:
                resolved_topic_slug = topic.slug
                if topic.language_id:
                    lang = db.execute(
                        select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                    ).scalar_one_or_none()
                    if lang and lang.slug in ("python", "cpp", "java"):
                        effective_lang = lang.slug
            target_label = f"subtopic '{sub.title}'"
        elif topic_slug:
            topic = db.execute(
                select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
            ).scalar_one_or_none()
            if topic is None:
                raise AssessmentNotFoundError("Topic not found.")
            topic_id = topic.id
            if topic.language_id:
                lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                if lang and lang.slug in ("python", "cpp", "java"):
                    effective_lang = lang.slug
            target_label = f"topic '{topic.title}'"
        else:
            target_label = LANGUAGE_NAMES.get(effective_lang, effective_lang)
    else:
        resolved_topic_slug = None
        resolved_subtopic_slug = None
        target_label = f"{LANGUAGE_NAMES.get(effective_lang, effective_lang)} Grand Quiz"

    tier = resolve_adaptive_difficulty(
        db,
        student_id,
        mode,
        effective_lang,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
    )
    reason = f"Adaptive {tier} tier recommended for {target_label}."
    return RecommendedDifficultyResponse(
        language_slug=effective_lang,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        scope=effective_scope,
        topic_slug=resolved_topic_slug,
        subtopic_slug=resolved_subtopic_slug,
        recommended_difficulty=tier,
        reason=reason,
    )


def _select_grand_quiz_subtopics(
    db: Session,
    *,
    student_id: str,
    language_slug: str,
    count: int,
) -> list[tuple[Topic, Subtopic, str | None]]:
    lang = db.execute(
        select(ProgrammingLanguage).where(
            ProgrammingLanguage.slug == language_slug,
            ProgrammingLanguage.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if lang is None:
        raise AssessmentNotFoundError(f"Language '{language_slug}' not found.")

    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.language_id == lang.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars()
    )
    if not topics:
        raise AssessmentNotFoundError(f"No curriculum topics found for '{language_slug}'.")

    topic_by_id = {t.id: t for t in topics}
    subtopics = list(
        db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id.in_(list(topic_by_id.keys())), Subtopic.is_active.is_(True))
            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
        ).scalars()
    )
    if not subtopics:
        raise AssessmentNotFoundError(f"No curriculum subtopics found for '{language_slug}'.")

    mastery_by_sub_id = {
        r.subtopic_id: float(r.total_percent)
        for r in db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.language_slug == language_slug,
            )
        ).scalars()
    }
    topic_concepts: dict[str, list[str]] = {}
    for tc in db.execute(
        select(TopicConcept).where(TopicConcept.topic_id.in_(list(topic_by_id.keys())))
    ).scalars():
        topic_concepts.setdefault(tc.topic_id, []).append(tc.concept_id)

    def _resolved_concept_id(sub: Subtopic) -> str | None:
        if sub.concept_id:
            return sub.concept_id
        cids = topic_concepts.get(sub.topic_id, [])
        return cids[0] if len(cids) == 1 else None

    # Build stage -> topic-interleaved queue prioritizing unmastered subtopics
    stage_queues: dict[str, list[tuple[Topic, Subtopic, str | None]]] = {s: [] for s in STAGE_ORDER}
    for stage in STAGE_ORDER:
        stage_topics = [t for t in topics if t.stage == stage]
        per_topic_subs: list[list[tuple[Topic, Subtopic, str | None]]] = []
        for t in stage_topics:
            t_subs = [s for s in subtopics if s.topic_id == t.id]
            t_subs.sort(
                key=lambda s: (
                    1 if mastery_by_sub_id.get(s.id, 0.0) >= 80.0 else 0,
                    mastery_by_sub_id.get(s.id, 0.0),
                    s.sort_order,
                    s.slug,
                )
            )
            if t_subs:
                per_topic_subs.append([(t, s, _resolved_concept_id(s)) for s in t_subs])
        # Sort topics within the stage so topics with lowest mastery go first
        per_topic_subs.sort(
            key=lambda bucket: (
                1 if mastery_by_sub_id.get(bucket[0][1].id, 0.0) >= 80.0 else 0,
                mastery_by_sub_id.get(bucket[0][1].id, 0.0),
                bucket[0][0].sort_order,
            )
        )
        # Round-robin across topics in this stage for breadth
        idx = 0
        while True:
            added = False
            for bucket in per_topic_subs:
                if idx < len(bucket):
                    stage_queues[stage].append(bucket[idx])
                    added = True
            if not added:
                break
            idx += 1

    selected: list[tuple[Topic, Subtopic, str | None]] = []
    seen_sub_ids: set[str] = set()
    stage_offsets: dict[str, int] = {s: 0 for s in STAGE_ORDER}

    while len(selected) < count:
        progress = False
        for stage in STAGE_ORDER:
            if len(selected) >= count:
                break
            q = stage_queues.get(stage, [])
            off = stage_offsets[stage]
            if off < len(q):
                entry = q[off]
                stage_offsets[stage] = off + 1
                if entry[1].id not in seen_sub_ids:
                    seen_sub_ids.add(entry[1].id)
                    selected.append(entry)
                progress = True
        if not progress:
            break

    # If a language somehow had fewer subtopics than count, pad deterministically
    if len(selected) < count:
        flat_all = [item for stage in STAGE_ORDER for item in stage_queues.get(stage, [])]
        idx = 0
        while len(selected) < count and flat_all:
            selected.append(flat_all[idx % len(flat_all)])
            idx += 1

    return selected[:count]


def _generate_mixed_mcq_quiz(
    *,
    topic_title: str,
    language_slug: str,
    difficulty_level: str,
    question_count: int,
    llm_provider: LLMProvider | None,
) -> list[tuple[GeneratedMixedMCQItem, dict[str, Any]]]:
    provider = llm_provider or OllamaProvider()
    tmpl = prompt_registry.get("assessment_mcq_mixed_batch", version=2)
    lang_label = {"python": "Python 3.12", "cpp": "C++20", "java": "Java 25"}[language_slug]
    diff_guidance = DIFFICULTY_GUIDANCE.get(difficulty_level, DIFFICULTY_GUIDANCE["beginner"])
    batches = _get_mixed_batch_plan(question_count)
    collected: list[tuple[GeneratedMixedMCQItem, dict[str, Any]]] = []

    for conceptual_count, output_count in batches:
        total_batch = conceptual_count + output_count
        avoid_stems = ""
        if collected:
            prior = "; ".join(item.stem[:80] for item, _ in collected)
            avoid_stems = f"Avoid repeating these stems: {prior}"

        base_prompt = tmpl.render(
            topic_title=topic_title,
            language=lang_label,
            difficulty=difficulty_level,
            difficulty_guidance=diff_guidance,
            total_count=total_batch,
            conceptual_count=conceptual_count,
            output_prediction_count=output_count,
            avoid_stems=avoid_stems,
        )

        batch_items: list[GeneratedMixedMCQItem] | None = None
        last_resp = None
        for attempt in range(2):
            prompt = base_prompt
            if attempt == 1:
                prompt = (
                    f"{base_prompt}\n\n"
                    f"IMPORTANT: Your previous output was invalid. Return ONLY valid JSON with "
                    f"\"questions\" containing exactly {conceptual_count} conceptual and "
                    f"{output_count} output_prediction items."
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
                    event="assessment_mcq_mixed_batch",
                    status_code="busy",
                    template_id="assessment_mcq_mixed_batch",
                    template_version=tmpl.version,
                )
                raise AssessmentUnavailableError(
                    "AI_BUSY",
                    "Local AI runtime is currently busy. Please try again in a moment.",
                ) from exc
            except (LLMConnectionError, LLMModelUnavailableError, LLMTimeoutError) as exc:
                log_ai_event(
                    event="assessment_mcq_mixed_batch",
                    status_code="unavailable",
                    template_id="assessment_mcq_mixed_batch",
                    template_version=tmpl.version,
                )
                raise AssessmentUnavailableError(
                    "AI_UNAVAILABLE",
                    "Local AI runtime is unavailable to generate the quiz right now.",
                ) from exc
            finally:
                if lease is not None:
                    lease.release()

            duration_ms = int((time.perf_counter() - started) * 1000)
            last_resp = resp
            try:
                raw_obj = _extract_json_object(resp.text)
                parsed_batch = GeneratedMixedMCQBatch.model_validate(raw_obj)
                c_items = [q for q in parsed_batch.questions if q.question_subtype == "conceptual"]
                o_items = [q for q in parsed_batch.questions if q.question_subtype == "output_prediction"]
                if len(c_items) != conceptual_count or len(o_items) != output_count:
                    raise ValueError(
                        f"Expected {conceptual_count} conceptual + {output_count} output_prediction, "
                        f"got {len(c_items)} + {len(o_items)}."
                    )
                batch_items = parsed_batch.questions
                log_ai_event(
                    event="assessment_mcq_mixed_batch",
                    status_code="ok",
                    provider=resp.provider,
                    model=resp.model,
                    duration_ms=duration_ms,
                    template_id="assessment_mcq_mixed_batch",
                    template_version=tmpl.version,
                )
                break
            except (ValueError, ValidationError):
                log_ai_event(
                    event="assessment_mcq_mixed_batch",
                    status_code="malformed_response",
                    provider=resp.provider,
                    model=resp.model,
                    duration_ms=duration_ms,
                    template_id="assessment_mcq_mixed_batch",
                    template_version=tmpl.version,
                )
                continue

        if batch_items is None or last_resp is None:
            raise AssessmentUnavailableError(
                "AI_INVALID_QUESTION",
                "Generated quiz questions failed validation. Please retry.",
            )

        prov = build_trusted_provenance(
            task_family="question_generation",
            template=tmpl,
            llm_response=last_resp,
        ).model_dump(mode="json")
        prov["difficulty_level"] = difficulty_level
        for q in batch_items:
            collected.append((q, prov))

    return collected


def _generate_grand_quiz(
    *,
    language_slug: str,
    difficulty_level: str,
    planned_slots: list[tuple[Topic, Subtopic, str | None]],
    llm_provider: LLMProvider | None,
) -> list[tuple[GeneratedMixedMCQItem, dict[str, Any], Topic, Subtopic, str | None]]:
    provider = llm_provider or OllamaProvider()
    tmpl = prompt_registry.get("assessment_grand_quiz_batch", version=1)
    lang_label = {"python": "Python 3.12", "cpp": "C++20", "java": "Java 25"}[language_slug]
    diff_guidance = DIFFICULTY_GUIDANCE.get(difficulty_level, DIFFICULTY_GUIDANCE["beginner"])
    batches = _get_mixed_batch_plan(len(planned_slots))
    collected: list[tuple[GeneratedMixedMCQItem, dict[str, Any], Topic, Subtopic, str | None]] = []

    slot_offset = 0
    for conceptual_count, output_count in batches:
        total_batch = conceptual_count + output_count
        batch_slots = planned_slots[slot_offset : slot_offset + total_batch]
        slot_offset += total_batch

        plan_lines: list[str] = []
        for idx, (topic, sub, _) in enumerate(batch_slots):
            desired_subtype = "conceptual" if idx < conceptual_count else "output_prediction"
            plan_lines.append(
                f"{idx + 1}. subtopic_slug=\"{sub.slug}\" | topic=\"{topic.title}\" | "
                f"subtopic=\"{sub.title}\" | stage=\"{topic.stage}\" | question_subtype=\"{desired_subtype}\""
            )

        avoid_stems = ""
        if collected:
            prior = "; ".join(item.stem[:80] for item, *_ in collected)
            avoid_stems = f"Avoid repeating these stems: {prior}"

        base_prompt = tmpl.render(
            language=lang_label,
            difficulty=difficulty_level,
            difficulty_guidance=diff_guidance,
            total_count=total_batch,
            conceptual_count=conceptual_count,
            output_prediction_count=output_count,
            subtopic_plan="\n".join(plan_lines),
            avoid_stems=avoid_stems,
        )

        batch_items: list[GeneratedMixedMCQItem] | None = None
        last_resp = None
        for attempt in range(2):
            prompt = base_prompt
            if attempt == 1:
                prompt = (
                    f"{base_prompt}\n\n"
                    f"IMPORTANT: Your previous output was invalid. Return ONLY valid JSON with "
                    f"\"questions\" containing exactly {conceptual_count} conceptual and "
                    f"{output_count} output_prediction items."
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
                    event="assessment_grand_quiz_batch",
                    status_code="busy",
                    template_id="assessment_grand_quiz_batch",
                    template_version=1,
                )
                raise AssessmentUnavailableError(
                    "AI_BUSY",
                    "Local AI runtime is currently busy. Please try again in a moment.",
                ) from exc
            except (LLMConnectionError, LLMModelUnavailableError, LLMTimeoutError) as exc:
                log_ai_event(
                    event="assessment_grand_quiz_batch",
                    status_code="unavailable",
                    template_id="assessment_grand_quiz_batch",
                    template_version=1,
                )
                raise AssessmentUnavailableError(
                    "AI_UNAVAILABLE",
                    "Local AI runtime is unavailable to generate the Grand Language Quiz right now.",
                ) from exc
            finally:
                if lease is not None:
                    lease.release()

            duration_ms = int((time.perf_counter() - started) * 1000)
            last_resp = resp
            try:
                raw_obj = _extract_json_object(resp.text)
                parsed_batch = GeneratedMixedMCQBatch.model_validate(raw_obj)
                c_items = [q for q in parsed_batch.questions if q.question_subtype == "conceptual"]
                o_items = [q for q in parsed_batch.questions if q.question_subtype == "output_prediction"]
                if len(c_items) != conceptual_count or len(o_items) != output_count:
                    raise ValueError(
                        f"Expected {conceptual_count} conceptual + {output_count} output_prediction, "
                        f"got {len(c_items)} + {len(o_items)}."
                    )
                batch_items = parsed_batch.questions
                log_ai_event(
                    event="assessment_grand_quiz_batch",
                    status_code="ok",
                    provider=resp.provider,
                    model=resp.model,
                    duration_ms=duration_ms,
                    template_id="assessment_grand_quiz_batch",
                    template_version=1,
                )
                break
            except (ValueError, ValidationError):
                log_ai_event(
                    event="assessment_grand_quiz_batch",
                    status_code="malformed_response",
                    provider=resp.provider,
                    model=resp.model,
                    duration_ms=duration_ms,
                    template_id="assessment_grand_quiz_batch",
                    template_version=1,
                )
                continue

        if batch_items is None or last_resp is None:
            raise AssessmentUnavailableError(
                "AI_INVALID_QUESTION",
                "Generated Grand Language Quiz questions failed validation. Please retry.",
            )

        base_prov = build_trusted_provenance(
            task_family="question_generation",
            template=tmpl,
            llm_response=last_resp,
        ).model_dump(mode="json")
        base_prov["difficulty_level"] = difficulty_level

        # Attribute each generated item deterministically to its planned (Topic, Subtopic, concept_id)
        remaining_indices = list(range(len(batch_slots)))
        assigned_slots: list[tuple[Topic, Subtopic, str | None] | None] = [None] * len(batch_items)
        for q_idx, q in enumerate(batch_items):
            if q.subtopic_slug:
                match_pos = next(
                    (pos for pos in remaining_indices if batch_slots[pos][1].slug == q.subtopic_slug),
                    None,
                )
                if match_pos is not None:
                    assigned_slots[q_idx] = batch_slots[match_pos]
                    remaining_indices.remove(match_pos)
        for q_idx, slot in enumerate(assigned_slots):
            if slot is None:
                fallback_pos = remaining_indices.pop(0)
                assigned_slots[q_idx] = batch_slots[fallback_pos]

        for q, slot in zip(batch_items, assigned_slots):
            assert slot is not None
            topic, sub, concept_id = slot
            item_prov = {
                **base_prov,
                "subtopic_slug": sub.slug,
                "subtopic_title": sub.title,
                "topic_slug": topic.slug,
                "stage": topic.stage,
            }
            collected.append((q, item_prov, topic, sub, concept_id))

    return collected


def _fetch_curated_fallback_for_topic_text(
    db: Session,
    *,
    topic_text: str,
    language_slug: str,
    limit: int,
) -> list[tuple[ContentItem, ContentVersion, dict[str, Any], str | None]]:
    keywords = {w.casefold() for w in topic_text.replace("-", " ").split() if len(w) >= 3}
    if not keywords:
        return []
    topics = list(db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars())
    for topic in topics:
        title_words = {w.casefold() for w in topic.title.replace("-", " ").split() if len(w) >= 3}
        if keywords & title_words:
            rows = _fetch_canonical_questions(
                db,
                mode="mcq",
                topic_id=topic.id,
                concept_id=None,
                language_slug=language_slug,
                limit=limit,
            )
            if rows:
                return rows
    return []


def create_assessment_session(
    db: Session,
    *,
    student_id: str,
    req: AssessmentSessionCreateRequest,
    llm_provider: LLMProvider | None = None,
) -> AssessmentSessionDetailResponse:
    topic: Topic | None = None
    subtopic: Subtopic | None = None
    concept: Concept | None = None
    conversation: TopicConversation | None = None
    language_slug = req.language_slug
    topic_text = req.topic_text.strip() if req.topic_text is not None else None
    custom_topic_title = req.custom_topic_title.strip() if req.custom_topic_title else None

    effective_scope: AssessmentScope = req.assessment_scope or (
        "subtopic" if req.subtopic_slug else "topic"
    )

    built_items: list[AssessmentItem] = []

    if effective_scope == "language_grand":
        if req.mode != "mcq":
            raise AssessmentValidationError("Grand Language Quiz only supports mode='mcq'.")
        if language_slug not in ("python", "cpp", "java"):
            raise AssessmentValidationError("Select a language (python, cpp, or java) for Grand Language Quiz.")
        if req.question_count not in (10, 15):
            raise AssessmentValidationError("Grand Language Quiz question_count must be 10 or 15.")

        resolved_difficulty = _resolve_effective_difficulty(
            db,
            student_id=student_id,
            mode="mcq",
            language_slug=language_slug,
            topic_id=None,
            subtopic_id=None,
            req=req,
        )
        planned_slots = _select_grand_quiz_subtopics(
            db,
            student_id=student_id,
            language_slug=language_slug,
            count=req.question_count,
        )
        grand_items = _generate_grand_quiz(
            language_slug=language_slug,
            difficulty_level=resolved_difficulty,
            planned_slots=planned_slots,
            llm_provider=llm_provider,
        )
        for idx, (cand, prov, item_topic, item_sub, item_concept_id) in enumerate(grand_items):
            item_type = "output_prediction" if cand.question_subtype == "output_prediction" else "mcq"
            built_items.append(
                AssessmentItem(
                    item_index=idx,
                    item_type=item_type,
                    source_type="ai_generated",
                    content_item_id=None,
                    content_version_id=None,
                    topic_id=item_topic.id,
                    subtopic_id=item_sub.id,
                    concept_id=item_concept_id,
                    language_slug=language_slug,
                    prompt_text=cand.stem,
                    code_snippet=cand.code_snippet,
                    options_json=json.dumps(cand.options),
                    expected_answer_json=json.dumps({"correct_option_index": cand.correct_index}),
                    explanation_text=cand.explanation,
                    misconception_note=cand.misconception_note,
                    provenance_json=json.dumps(prov),
                )
            )
        resolved_topic_id = None
        resolved_subtopic_id = None
        resolved_concept_id = None
        custom_topic_title = f"Grand Language Quiz — {LANGUAGE_NAMES[language_slug]}"
    else:
        if req.topic_text is not None:
            if not topic_text:
                raise AssessmentValidationError("Topic text must not be blank.")
            if req.mode != "mcq":
                raise AssessmentValidationError("Dynamic topic_text assessments only support mode='mcq'.")
            if language_slug not in ("python", "cpp", "java"):
                raise AssessmentValidationError("Select a language (python, cpp, or java).")
            if req.question_count not in (5, 10):
                raise AssessmentValidationError("Question count must be 5 or 10.")
            custom_topic_title = topic_text

        if req.conversation_id:
            conversation = db.execute(
                select(TopicConversation).where(
                    TopicConversation.id == req.conversation_id,
                    TopicConversation.student_id == student_id,
                )
            ).scalar_one_or_none()
            if conversation is None:
                raise AssessmentNotFoundError("Conversation not found.")
            if conversation.topic_id and not req.topic_slug and not req.subtopic_slug:
                topic = db.execute(select(Topic).where(Topic.id == conversation.topic_id)).scalar_one_or_none()
            if conversation.subtopic_id and not req.subtopic_slug and effective_scope == "subtopic":
                subtopic = db.execute(
                    select(Subtopic).where(Subtopic.id == conversation.subtopic_id, Subtopic.is_active.is_(True))
                ).scalar_one_or_none()
            if language_slug is None and conversation.language_slug in {"python", "cpp", "java"}:
                language_slug = conversation.language_slug  # type: ignore[assignment]
            if custom_topic_title is None and conversation.topic_id is None:
                custom_topic_title = conversation.custom_topic_title or conversation.title

        if req.subtopic_slug:
            subtopic = db.execute(
                select(Subtopic).where(Subtopic.slug == req.subtopic_slug, Subtopic.is_active.is_(True))
            ).scalar_one_or_none()
            if subtopic is None:
                raise AssessmentNotFoundError("Subtopic not found.")
            topic = db.execute(
                select(Topic).where(Topic.id == subtopic.topic_id, Topic.is_active.is_(True))
            ).scalar_one_or_none()
            if topic is None:
                raise AssessmentNotFoundError("Parent topic for subtopic not found.")
            if topic.language_id:
                lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                if lang and lang.slug in {"python", "cpp", "java"}:
                    language_slug = lang.slug  # type: ignore[assignment]

        if req.topic_slug and topic is None:
            topic = db.execute(
                select(Topic).where(Topic.slug == req.topic_slug, Topic.is_active.is_(True))
            ).scalar_one_or_none()
            if topic is None:
                raise AssessmentNotFoundError("Topic not found.")
            if topic.language_id:
                lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                if lang and lang.slug in {"python", "cpp", "java"}:
                    language_slug = lang.slug  # type: ignore[assignment]

        if topic_text and topic is None:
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
            if effective_scope == "subtopic" and subtopic is None and det.matched_subtopic_id:
                subtopic = db.execute(
                    select(Subtopic).where(
                        Subtopic.id == det.matched_subtopic_id, Subtopic.is_active.is_(True)
                    )
                ).scalar_one_or_none()

        if effective_scope == "subtopic" and subtopic is None and topic is not None:
            subtopic = db.execute(
                select(Subtopic)
                .where(Subtopic.topic_id == topic.id, Subtopic.is_active.is_(True))
                .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
                .limit(1)
            ).scalar_one_or_none()

        if req.concept_slug:
            concept = db.execute(
                select(Concept).where(Concept.slug == req.concept_slug, Concept.is_active.is_(True))
            ).scalar_one_or_none()
            if concept is None:
                raise AssessmentNotFoundError("Concept not found.")

        if subtopic is not None and concept is None and subtopic.concept_id:
            concept = db.execute(select(Concept).where(Concept.id == subtopic.concept_id)).scalar_one_or_none()

        if topic is not None and concept is None:
            # Derive primary canonical concept from topic_concepts if unique
            topic_concept_ids = list(
                db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == topic.id)).scalars()
            )
            if len(topic_concept_ids) == 1:
                concept = db.execute(select(Concept).where(Concept.id == topic_concept_ids[0])).scalar_one_or_none()

        if topic is None and concept is None and not custom_topic_title:
            raise AssessmentValidationError(
                "Provide a subtopic_slug, topic_slug, concept_slug, conversation_id, or custom_topic_title."
            )

        resolved_topic_id = topic.id if topic else None
        resolved_subtopic_id = subtopic.id if (subtopic and effective_scope == "subtopic") else None
        resolved_concept_id = concept.id if concept else None
        if effective_scope == "subtopic" and resolved_subtopic_id is None:
            effective_scope = "topic"

        resolved_difficulty = _resolve_effective_difficulty(
            db,
            student_id=student_id,
            mode=req.mode,
            language_slug=language_slug,
            topic_id=resolved_topic_id,
            subtopic_id=resolved_subtopic_id,
            req=req,
        )

        if req.topic_text is not None and topic_text is not None and language_slug is not None:
            try:
                mixed_items = _generate_mixed_mcq_quiz(
                    topic_title=topic_text,
                    language_slug=language_slug,
                    difficulty_level=resolved_difficulty,
                    question_count=req.question_count,
                    llm_provider=llm_provider,
                )
                for idx, (cand, prov) in enumerate(mixed_items):
                    item_type = "output_prediction" if cand.question_subtype == "output_prediction" else "mcq"
                    item_prov = {**prov, "difficulty_level": resolved_difficulty}
                    if subtopic and resolved_subtopic_id:
                        item_prov["subtopic_slug"] = subtopic.slug
                        item_prov["subtopic_title"] = subtopic.title
                    built_items.append(
                        AssessmentItem(
                            item_index=idx,
                            item_type=item_type,
                            source_type="ai_generated",
                            content_item_id=None,
                            content_version_id=None,
                            topic_id=resolved_topic_id,
                            subtopic_id=resolved_subtopic_id,
                            concept_id=resolved_concept_id,
                            language_slug=language_slug,
                            prompt_text=cand.stem,
                            code_snippet=cand.code_snippet,
                            options_json=json.dumps(cand.options),
                            expected_answer_json=json.dumps({"correct_option_index": cand.correct_index}),
                            explanation_text=cand.explanation,
                            misconception_note=cand.misconception_note,
                            provenance_json=json.dumps(item_prov),
                        )
                    )
            except AssessmentUnavailableError:
                curated = _fetch_curated_fallback_for_topic_text(
                    db,
                    topic_text=topic_text,
                    language_slug=language_slug,
                    limit=req.question_count,
                )
                if not curated:
                    raise
                for idx, (c_item, c_ver, payload, item_lang) in enumerate(curated):
                    item_topic_id = c_item.topic_id or resolved_topic_id
                    item_sub_id = c_item.subtopic_id or (
                        resolved_subtopic_id if item_topic_id == resolved_topic_id else None
                    )
                    built_items.append(
                        AssessmentItem(
                            item_index=idx,
                            item_type="mcq",
                            source_type="canonical",
                            content_item_id=c_item.id,
                            content_version_id=c_ver.id,
                            topic_id=item_topic_id,
                            subtopic_id=item_sub_id,
                            concept_id=c_item.concept_id or resolved_concept_id,
                            language_slug=item_lang or language_slug,
                            prompt_text=str(payload["prompt"]),
                            code_snippet=str(payload["code_snippet"]) if payload.get("code_snippet") else None,
                            options_json=json.dumps(list(payload["options"])),
                            expected_answer_json=json.dumps(
                                {"correct_option_index": int(payload["correct_option_index"])}
                            ),
                            explanation_text=str(payload["explanation"]),
                            misconception_note=str(payload["misconception_note"])
                            if payload.get("misconception_note")
                            else None,
                            provenance_json=json.dumps(
                                {"source": "canonical", "content_slug": c_item.slug, "difficulty_level": "beginner"}
                            ),
                        )
                    )
        elif req.mode == "output_prediction":
            # Strictly curated canonical content ONLY for MVP WS-04.
            canonical_rows = _fetch_canonical_questions(
                db,
                mode="output_prediction",
                topic_id=resolved_topic_id,
                concept_id=resolved_concept_id,
                language_slug=language_slug,
                limit=req.question_count,
            )
            if not canonical_rows:
                raise AssessmentUnavailableError(
                    "NO_CURATED_OUTPUT_PREDICTION",
                    "Curated output-prediction items are available for canonical topics only. "
                    "Try an MCQ check or select a seeded Python/C++ topic.",
                )
            for idx, (c_item, c_ver, payload, item_lang) in enumerate(canonical_rows):
                item_topic_id = c_item.topic_id or resolved_topic_id
                item_sub_id = c_item.subtopic_id or (
                    resolved_subtopic_id if item_topic_id == resolved_topic_id else None
                )
                built_items.append(
                    AssessmentItem(
                        item_index=idx,
                        item_type="output_prediction",
                        source_type="canonical",
                        content_item_id=c_item.id,
                        content_version_id=c_ver.id,
                        topic_id=item_topic_id,
                        subtopic_id=item_sub_id,
                        concept_id=c_item.concept_id or resolved_concept_id,
                        language_slug=item_lang or language_slug,
                        prompt_text=str(payload.get("prompt", c_ver.title)),
                        code_snippet=str(payload["code_snippet"]),
                        options_json=None,
                        expected_answer_json=json.dumps({"expected_output": str(payload["expected_output"])}),
                        explanation_text=str(payload.get("explanation", "Compare your trace against the expected output.")),
                        misconception_note=str(payload["misconception_note"])
                        if payload.get("misconception_note")
                        else None,
                        provenance_json=json.dumps(
                            {"source": "canonical", "content_slug": c_item.slug, "difficulty_level": "beginner"}
                        ),
                    )
                )
        else:
            canonical_rows = _fetch_canonical_questions(
                db,
                mode="mcq",
                topic_id=resolved_topic_id,
                concept_id=resolved_concept_id,
                language_slug=language_slug,
                limit=req.question_count,
            )
            use_mixed_for_curriculum = bool(
                (req.subtopic_slug or req.topic_slug)
                and req.question_count in (5, 10)
                and req.allow_ai_fallback
                and language_slug in ("python", "cpp", "java")
                and (
                    len(canonical_rows) < req.question_count
                    or resolved_difficulty != "beginner"
                    or req.subtopic_slug is not None
                )
            )
            if use_mixed_for_curriculum and language_slug is not None:
                target_label = (
                    f"{topic.title} — {subtopic.title}"
                    if (topic and subtopic and resolved_subtopic_id)
                    else (topic.title if topic else (custom_topic_title or "Programming"))
                )
                try:
                    mixed_items = _generate_mixed_mcq_quiz(
                        topic_title=target_label,
                        language_slug=language_slug,
                        difficulty_level=resolved_difficulty,
                        question_count=req.question_count,
                        llm_provider=llm_provider,
                    )
                    for idx, (cand, prov) in enumerate(mixed_items):
                        item_type = "output_prediction" if cand.question_subtype == "output_prediction" else "mcq"
                        item_prov = {**prov, "difficulty_level": resolved_difficulty}
                        if subtopic and resolved_subtopic_id:
                            item_prov["subtopic_slug"] = subtopic.slug
                            item_prov["subtopic_title"] = subtopic.title
                        built_items.append(
                            AssessmentItem(
                                item_index=idx,
                                item_type=item_type,
                                source_type="ai_generated",
                                content_item_id=None,
                                content_version_id=None,
                                topic_id=resolved_topic_id,
                                subtopic_id=resolved_subtopic_id,
                                concept_id=resolved_concept_id,
                                language_slug=language_slug,
                                prompt_text=cand.stem,
                                code_snippet=cand.code_snippet,
                                options_json=json.dumps(cand.options),
                                expected_answer_json=json.dumps({"correct_option_index": cand.correct_index}),
                                explanation_text=cand.explanation,
                                misconception_note=cand.misconception_note,
                                provenance_json=json.dumps(item_prov),
                            )
                        )
                except AssessmentUnavailableError:
                    if not canonical_rows:
                        raise

            if not built_items:
                for idx, (c_item, c_ver, payload, item_lang) in enumerate(canonical_rows):
                    item_topic_id = c_item.topic_id or resolved_topic_id
                    item_sub_id = c_item.subtopic_id or (
                        resolved_subtopic_id if item_topic_id == resolved_topic_id else None
                    )
                    built_items.append(
                        AssessmentItem(
                            item_index=idx,
                            item_type="mcq",
                            source_type="canonical",
                            content_item_id=c_item.id,
                            content_version_id=c_ver.id,
                            topic_id=item_topic_id,
                            subtopic_id=item_sub_id,
                            concept_id=c_item.concept_id or resolved_concept_id,
                            language_slug=item_lang or language_slug,
                            prompt_text=str(payload["prompt"]),
                            code_snippet=str(payload["code_snippet"]) if payload.get("code_snippet") else None,
                            options_json=json.dumps(list(payload["options"])),
                            expected_answer_json=json.dumps(
                                {"correct_option_index": int(payload["correct_option_index"])}
                            ),
                            explanation_text=str(payload["explanation"]),
                            misconception_note=str(payload["misconception_note"])
                            if payload.get("misconception_note")
                            else None,
                            provenance_json=json.dumps(
                                {"source": "canonical", "content_slug": c_item.slug, "difficulty_level": "beginner"}
                            ),
                        )
                    )

            if not built_items:
                if not req.allow_ai_fallback:
                    raise AssessmentUnavailableError(
                        "NO_CANONICAL_MCQ",
                        "No curated MCQ items exist for this topic and AI fallback is disabled.",
                    )
                target_title = topic.title if topic else (concept.title if concept else (custom_topic_title or "Programming"))
                candidate, prov = _generate_ai_mcq(
                    topic_title=target_title,
                    language_slug=language_slug,
                    difficulty_level=resolved_difficulty,
                    llm_provider=llm_provider,
                )
                prov["difficulty_level"] = resolved_difficulty
                built_items.append(
                    AssessmentItem(
                        item_index=0,
                        item_type="mcq",
                        source_type="ai_generated",
                        content_item_id=None,
                        content_version_id=None,
                        topic_id=resolved_topic_id,
                        subtopic_id=resolved_subtopic_id,
                        concept_id=resolved_concept_id,
                        language_slug=language_slug,
                        prompt_text=candidate.stem,
                        code_snippet=None,
                        options_json=json.dumps(candidate.options),
                        expected_answer_json=json.dumps(
                            {"correct_option_index": candidate.correct_option_index}
                        ),
                        explanation_text=candidate.explanation,
                        misconception_note=candidate.misconception_note,
                        provenance_json=json.dumps(prov),
                    )
                )

    now = utc_now()
    session_row = AssessmentSession(
        id=new_uuid(),
        student_id=student_id,
        assessment_mode=req.mode,
        assessment_scope=effective_scope,
        status="in_progress",
        topic_id=resolved_topic_id,
        subtopic_id=resolved_subtopic_id,
        concept_id=resolved_concept_id,
        conversation_id=conversation.id if conversation else None,
        language_slug=language_slug,
        custom_topic_title=custom_topic_title,
        difficulty_level=resolved_difficulty,
        total_items=len(built_items),
        answered_items=0,
        correct_items=0,
        score_pct=None,
        started_at=now,
        expires_at=now + timedelta(minutes=SESSION_DURATION_MINUTES),
        completed_at=None,
        updated_at=now,
    )
    for item in built_items:
        item.session_id = session_row.id

    with transaction_scope(db):
        db.add(session_row)
        for item in built_items:
            db.add(item)
        db.flush()

    return get_assessment_session_detail(db, student_id=student_id, session_id=session_row.id)


def _load_owned_session(db: Session, *, student_id: str, session_id: str) -> AssessmentSession:
    session_row = db.execute(
        select(AssessmentSession)
        .options(selectinload(AssessmentSession.items).selectinload(AssessmentItem.attempts))
        .where(
            AssessmentSession.id == session_id,
            AssessmentSession.student_id == student_id,
            AssessmentSession.assessment_mode.in_(ASSESSMENT_CENTER_MODES),
        )
    ).scalar_one_or_none()
    if session_row is None:
        raise AssessmentNotFoundError("Assessment session not found.")
    return session_row


def get_assessment_session_detail(
    db: Session,
    *,
    student_id: str,
    session_id: str,
) -> AssessmentSessionDetailResponse:
    session_row = _load_owned_session(db, student_id=student_id, session_id=session_id)
    summary = _build_session_summary(db, session_row)
    sub_ids = {item.subtopic_id for item in session_row.items if item.subtopic_id}
    subtopic_map: dict[str, Subtopic] = {}
    if sub_ids:
        subtopic_map = {
            s.id: s
            for s in db.execute(select(Subtopic).where(Subtopic.id.in_(list(sub_ids)))).scalars()
        }
    items = [
        _to_item_public(item, subtopic_map=subtopic_map, session_difficulty=session_row.difficulty_level)
        for item in session_row.items
    ]
    feedback = _build_feedback(db, session_row, summary.topic_slug)
    return AssessmentSessionDetailResponse(session=summary, items=items, feedback=feedback)


def list_assessment_sessions(
    db: Session,
    *,
    student_id: str,
    limit: int = 20,
) -> AssessmentSessionListResponse:
    rows = list(
        db.execute(
            select(AssessmentSession)
            .where(
                AssessmentSession.student_id == student_id,
                AssessmentSession.assessment_mode.in_(ASSESSMENT_CENTER_MODES),
            )
            .order_by(AssessmentSession.updated_at.desc(), AssessmentSession.id.desc())
            .limit(limit)
        ).scalars()
    )
    return AssessmentSessionListResponse(items=[_build_session_summary(db, r) for r in rows])


def submit_assessment_answer(
    db: Session,
    *,
    student_id: str,
    session_id: str,
    item_id: str,
    req: AssessmentSubmitRequest,
) -> AssessmentSubmissionResponse:
    session_row = _load_owned_session(db, student_id=student_id, session_id=session_id)
    item = next((i for i in session_row.items if i.id == item_id), None)
    if item is None:
        raise AssessmentNotFoundError("Assessment item not found.")

    payload_hash = _compute_submission_hash(item.id, req)

    # 1. Check idempotency key first (safe replay or 409 payload conflict)
    existing_by_key = db.execute(
        select(AssessmentAttempt).where(
            AssessmentAttempt.student_id == student_id,
            AssessmentAttempt.idempotency_key == req.idempotency_key,
        )
    ).scalar_one_or_none()
    if existing_by_key is not None:
        if existing_by_key.payload_hash != payload_hash:
            raise AssessmentConflictError("Idempotency key reused with a different submission payload.")
        detail = get_assessment_session_detail(db, student_id=student_id, session_id=session_row.id)
        item_pub = next(i for i in detail.items if i.id == item.id)
        return AssessmentSubmissionResponse(
            replayed=True,
            session=detail.session,
            item=item_pub,
            feedback=detail.feedback,
        )

    # 2. Validate session lifecycle & expiry
    now = utc_now()
    if session_row.status == "in_progress" and session_row.expires_at is not None:
        exp = session_row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if now > exp:
            with transaction_scope(db):
                session_row.status = "expired"
                session_row.updated_at = now
            raise AssessmentConflictError("Assessment session has expired.")

    if session_row.status != "in_progress":
        raise AssessmentConflictError(f"Assessment session is already '{session_row.status}'.")

    # 3. Prevent duplicate attempt for the same item
    if item.attempt is not None:
        raise AssessmentConflictError("This assessment item has already been answered.")

    # 4. Strict mode-specific input validation & authoritative grading
    expected = _parse_json_dict(item.expected_answer_json)
    is_option_based = item.options_json is not None and "correct_option_index" in expected
    if is_option_based:
        if req.selected_option_index is None or req.predicted_output is not None:
            raise AssessmentValidationError(
                "MCQ submission requires selected_option_index (0-3) and must not include predicted_output."
            )
        correct_idx = int(expected["correct_option_index"])
        is_correct = req.selected_option_index == correct_idx
        submitted_answer: dict[str, Any] = {"selected_option_index": req.selected_option_index}
    else:
        if req.predicted_output is None or req.selected_option_index is not None:
            raise AssessmentValidationError(
                "Output-prediction submission requires predicted_output and must not include selected_option_index."
            )
        if not req.predicted_output.strip():
            raise AssessmentValidationError("Predicted output must not be blank.")
        expected_out = str(expected["expected_output"])
        is_correct = _normalize_output(req.predicted_output) == _normalize_output(expected_out)
        submitted_answer = {"predicted_output": req.predicted_output}

    outcome_status = "correct" if is_correct else "incorrect"
    feedback_text = (
        f"Correct! {item.explanation_text}"
        if is_correct
        else f"Not quite. {item.explanation_text}"
    )

    attempt = AssessmentAttempt(
        id=new_uuid(),
        session_id=session_row.id,
        item_id=item.id,
        student_id=student_id,
        idempotency_key=req.idempotency_key,
        payload_hash=payload_hash,
        submitted_answer_json=json.dumps(submitted_answer),
        is_correct=is_correct,
        outcome_status=outcome_status,
        feedback_text=feedback_text,
        learning_event_id=None,
        submitted_at=now,
    )

    with transaction_scope(db):
        db.add(attempt)
        session_row.answered_items += 1
        if is_correct:
            session_row.correct_items += 1
        session_row.score_pct = round((session_row.correct_items / max(1, session_row.answered_items)) * 100.0, 2)
        session_row.updated_at = now
        if session_row.answered_items >= session_row.total_items:
            session_row.status = "completed"
            session_row.completed_at = now
        db.flush()

    # 5. Record LearningEvent ONLY after authoritative grading
    event_type = "assessment.mcq.attempted" if item.item_type == "mcq" else "assessment.output_prediction.attempted"
    item_prov = _parse_json_dict(item.provenance_json)
    item_diff = item_prov.get("difficulty_level") or session_row.difficulty_level
    if item_diff not in ("beginner", "intermediate", "advanced"):
        item_diff = session_row.difficulty_level
    _, ev_resp = record_learning_event(
        db,
        LearningEventCreate(
            event_type=event_type,
            idempotency_key=f"assessment:{attempt.id}",
            source_module="assessments",
            evidence_origin="direct_attempt",
            topic_id=item.topic_id,
            subtopic_id=item.subtopic_id,
            concept_id=item.concept_id,
            language_slug=item.language_slug,
            content_item_id=item.content_item_id,
            content_version_id=item.content_version_id,
            session_id=session_row.id,
            outcome_status=outcome_status,
            details={
                "evaluation_method": "deterministic",
                "assessment_mode": item.item_type,
                "assessment_scope": session_row.assessment_scope,
                "difficulty_level": item_diff,
                "question_subtype": "output_prediction" if item.item_type == "output_prediction" else "conceptual",
                "item_id": item.id,
                "is_correct": is_correct,
                "source_type": item.source_type,
            },
        ),
    )

    with transaction_scope(db):
        persisted_attempt = db.execute(
            select(AssessmentAttempt).where(AssessmentAttempt.id == attempt.id)
        ).scalar_one()
        persisted_attempt.learning_event_id = ev_resp.id

    detail = get_assessment_session_detail(db, student_id=student_id, session_id=session_row.id)
    item_pub = next(i for i in detail.items if i.id == item.id)
    return AssessmentSubmissionResponse(
        replayed=False,
        session=detail.session,
        item=item_pub,
        feedback=detail.feedback,
    )


def complete_assessment_session(
    db: Session,
    *,
    student_id: str,
    session_id: str,
) -> AssessmentSessionDetailResponse:
    session_row = _load_owned_session(db, student_id=student_id, session_id=session_id)
    if session_row.status in {"abandoned", "expired"}:
        raise AssessmentConflictError(f"Cannot complete a session with status '{session_row.status}'.")
    if session_row.status == "in_progress":
        now = utc_now()
        with transaction_scope(db):
            session_row.status = "completed"
            session_row.completed_at = now
            session_row.updated_at = now
            if session_row.answered_items > 0:
                session_row.score_pct = round(
                    (session_row.correct_items / session_row.answered_items) * 100.0, 2
                )
    return get_assessment_session_detail(db, student_id=student_id, session_id=session_row.id)
