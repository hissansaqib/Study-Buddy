from __future__ import annotations

from datetime import timedelta
import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.session import transaction_scope
from app.models.ai_tutor import TopicConversation
from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    ProgrammingLanguage,
    Topic,
)
from app.models.student import new_uuid, utc_now
from app.schemas.challenge import (
    ChallengeAttemptResponse,
    ChallengeSessionCreateRequest,
    ChallengeSessionDetailResponse,
    ChallengeSubmitRequest,
    ChallengeSubmitResponse,
    PracticalChallengeListResponse,
    PracticalChallengeSummaryResponse,
    VisibleTestCaseResponse,
    VisibleTestResultResponse,
)
from app.schemas.learning_event import LearningEventCreate
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    ExecutionAdapter,
    ExecutionRequest,
    ExecutionValidationError,
    validate_execution_request,
)
from app.services.learning_event_service import record_learning_event

SESSION_DURATION_MINUTES = 120


class ChallengeNotFoundError(LookupError):
    pass


class ChallengeValidationError(ValueError):
    pass


class ChallengeConflictError(RuntimeError):
    pass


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


def _attempt_to_response(attempt: AssessmentAttempt) -> ChallengeAttemptResponse:
    submitted = _parse_json_dict(attempt.submitted_answer_json)
    raw_vis = submitted.get("visible_results", [])
    visible_results = [
        VisibleTestResultResponse.model_validate(r)
        for r in raw_vis
        if isinstance(r, dict)
    ]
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


def create_challenge_session(
    db: Session,
    *,
    student_id: str,
    req: ChallengeSessionCreateRequest,
    adapter: ExecutionAdapter | None = None,
) -> ChallengeSessionDetailResponse:
    if not req.challenge_slug and not req.topic_slug:
        raise ChallengeValidationError("Provide a challenge_slug or topic_slug.")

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

    rows = _load_canonical_challenges(
        db,
        challenge_slug=req.challenge_slug,
        topic_slug=req.topic_slug if not req.challenge_slug else None,
        language_slug=req.language_slug if not req.challenge_slug else None,
    )
    if not rows:
        raise ChallengeNotFoundError("No practical coding challenge found for the requested topic or slug.")

    c_item, c_ver, payload, topic, concept, item_lang = rows[0]
    vis, hid = _extract_test_cases(payload)
    now = utc_now()

    session_row = AssessmentSession(
        id=new_uuid(),
        student_id=student_id,
        assessment_mode="practical",
        status="in_progress",
        topic_id=topic.id if topic else None,
        concept_id=concept.id if concept else None,
        conversation_id=conversation.id if conversation else None,
        language_slug=item_lang,
        custom_topic_title=None,
        difficulty_level=str(payload.get("difficulty_level", "beginner")),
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
                "difficulty_level": str(payload.get("difficulty_level", "beginner")),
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
    sandbox = active_adapter.check_status()

    prov = _parse_json_dict(item_row.provenance_json)
    expected = _parse_json_dict(item_row.expected_answer_json)
    vis, hid = _extract_test_cases(expected)

    topic_slug: str | None = None
    if session_row.topic_id:
        t = db.execute(select(Topic).where(Topic.id == session_row.topic_id)).scalar_one_or_none()
        if t:
            topic_slug = t.slug
    concept_slug: str | None = None
    if session_row.concept_id:
        c = db.execute(select(Concept).where(Concept.id == session_row.concept_id)).scalar_one_or_none()
        if c:
            concept_slug = c.slug

    return ChallengeSessionDetailResponse(
        session_id=session_row.id,
        status=session_row.status,  # type: ignore[arg-type]
        challenge_slug=str(prov.get("challenge_slug", "")),
        title=str(prov.get("title", "Practical Coding Challenge")),
        instructions=item_row.prompt_text,
        constraints=item_row.explanation_text,
        starter_code=item_row.code_snippet or "",
        language_slug=item_row.language_slug,  # type: ignore[arg-type]
        topic_slug=topic_slug,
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
                concept_id=item_row.concept_id,
                language_slug=lang_slug,
                content_item_id=item_row.content_item_id,
                content_version_id=item_row.content_version_id,
                session_id=session_row.id,
                outcome_status="unavailable",
                details={
                    "evaluation_method": "deterministic",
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
    feedback_text = (
        f"All {len(vis)} visible and {len(hid)} hidden tests passed!"
        if all_passed
        else (
            f"Passed {visible_passed}/{len(vis)} visible tests and "
            f"{hidden_passed}/{len(hid)} hidden tests. Review the test feedback and try again."
        )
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
                "visible_results": [r.model_dump(mode="json") for r in visible_results],
                "visible_passed": visible_passed,
                "visible_total": len(vis),
                "hidden_passed": hidden_passed,
                "hidden_total": len(hid),
            }
        ),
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
        "challenge_attempt_id": attempt.id,
        "visible_passed": visible_passed,
        "visible_total": len(vis),
        "hidden_passed": hidden_passed,
        "hidden_total": len(hid),
    }
    if error_category:
        details["error_category"] = error_category

    _, ev_resp = record_learning_event(
        db,
        LearningEventCreate(
            event_type="coding.execution.attempted",
            idempotency_key=f"challenge:{attempt.id}",
            source_module="assessments",
            evidence_origin="execution_result",
            topic_id=item_row.topic_id,
            concept_id=item_row.concept_id,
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
                topic_id=item_row.topic_id,
                concept_id=item_row.concept_id,
                language_slug=lang_slug,
                content_item_id=item_row.content_item_id,
                content_version_id=item_row.content_version_id,
                session_id=session_row.id,
                outcome_status="passed",
                details={"evaluation_method": "deterministic", "challenge_attempt_id": attempt.id},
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
