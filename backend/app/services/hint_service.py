from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, ProgrammingLanguage, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    LearningProfile,
    RecurringMistakeRecord,
)
from app.models.student import new_uuid
from app.schemas.hint import HintRequest, HintResponse
from app.schemas.learning_event import LearningEventCreate
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import LLMProviderError, LLMRequest, OllamaProvider
from app.services.prompt_templates import prompt_registry


class InvalidHintProgressionError(ValueError):
    pass


class SolutionRevealConfirmationError(ValueError):
    pass


_FALLBACK_HINTS: dict[tuple[str, int], str] = {
    ("conceptual", 1): "Think about the core concept this problem is testing and what invariants must hold.",
    ("conceptual", 2): "Break the concept down into inputs, state transitions, and expected outputs.",
    ("conceptual", 3): "Review the key rule or edge case for this concept and trace a small example by hand.",
    ("conceptual", 4): "Walk through the full concept step-by-step: define the base case, apply the rule, and verify boundary inputs.",
    ("algorithm", 1): "What is the simplest subproblem you can solve first before generalizing?",
    ("algorithm", 2): "Choose a data structure that supports the main operation efficiently, then outline the loop or recursion.",
    ("algorithm", 3): "Check your loop bounds, termination condition, and how intermediate results are updated.",
    ("algorithm", 4): "Step-by-step approach: initialize state, iterate over inputs updating state, handle edge cases, and return the result.",
    ("syntax", 1): "Check the language syntax for declaring variables, blocks, or function signatures.",
    ("syntax", 2): "Verify the exact library/API method name and parameter order for your target language.",
    ("syntax", 3): "Inspect types, semicolons/indentation, and return types around the highlighted line.",
    ("syntax", 4): "Ensure proper syntax: match types/signatures, close all blocks/delimiters, and return the expected type.",
    ("debugging", 1): "Read the error message or failing test carefully—what line and expectation failed?",
    ("debugging", 2): "Trace the variable values right before the failure point to see where actual diverges from expected.",
    ("debugging", 3): "Check for off-by-one indices, uninitialized values, or null/empty-input edge cases.",
    ("debugging", 4): "Isolate the failing case, fix the state/boundary condition at the divergence point, and re-run the test.",
}


def _has_sufficient_context(req: HintRequest) -> bool:
    return any(
        bool(v and v.strip())
        for v in (
            req.topic_slug,
            req.concept_slug,
            req.problem_prompt,
            req.code_snippet,
            req.error_output,
        )
    )


def _authoritative_max_level(
    db: Session,
    student_id: str,
    *,
    context_key: str | None,
    topic_id: str | None,
    concept_id: str | None,
    language_slug: str | None,
) -> int:
    stmt = select(LearningEvent).where(
        LearningEvent.student_id == student_id,
        LearningEvent.event_type == "tutor.hint.requested",
    )
    if topic_id is not None:
        stmt = stmt.where(LearningEvent.topic_id == topic_id)
    if concept_id is not None:
        stmt = stmt.where(LearningEvent.concept_id == concept_id)
    events = db.execute(stmt).scalars().all()

    max_level = 0
    for ev in events:
        try:
            details = json.loads(ev.details_json) if ev.details_json else {}
        except Exception:
            details = {}
        if not isinstance(details, dict):
            continue
        if context_key is not None and details.get("context_key") != context_key:
            continue
        if language_slug is not None and details.get("language_slug") not in (None, language_slug):
            continue
        lvl = details.get("hint_level")
        if isinstance(lvl, int) and lvl > max_level:
            max_level = lvl
    return max_level


def _build_profile_context(
    db: Session,
    student_id: str,
    *,
    concept_id: str | None,
    language_slug: str | None,
) -> str:
    profile = db.execute(
        select(LearningProfile).where(LearningProfile.student_id == student_id)
    ).scalar_one_or_none()
    parts: list[str] = []
    if profile:
        parts.append(
            f"theory={profile.theoretical_score:.2f}, practical={profile.practical_score:.2f}, confidence={profile.confidence_level}"
        )
    if concept_id:
        mastery = db.execute(
            select(ConceptMasteryRecord).where(
                ConceptMasteryRecord.student_id == student_id,
                ConceptMasteryRecord.concept_id == concept_id,
                ConceptMasteryRecord.language_slug == language_slug,
            )
        ).scalar_one_or_none()
        if mastery:
            parts.append(f"concept_mastery={mastery.mastery_state}({mastery.mastery_score:.2f})")
    mistakes = db.execute(
        select(RecurringMistakeRecord).where(
            RecurringMistakeRecord.student_id == student_id,
            RecurringMistakeRecord.resolved_at.is_(None),
        )
    ).scalars().all()
    scoped_mistakes = [
        m.mistake_key
        for m in mistakes
        if m.language_slug is None or m.language_slug == language_slug
    ][:3]
    if scoped_mistakes:
        parts.append(f"active_mistakes={','.join(scoped_mistakes)}")
    return "; ".join(parts) if parts else "no_prior_profile_evidence"


def request_hint(db: Session, student_id: str, req: HintRequest) -> HintResponse:
    if not _has_sufficient_context(req):
        return HintResponse(
            hint_text="Please provide a topic, problem description, code snippet, or error output so I can give a helpful hint.",
            level=req.requested_level,
            category=req.category,
            source="deterministic_fallback",
            personalized=False,
            solution_revealed=False,
            warning=None,
            event_id=None,
        )

    topic_id: str | None = None
    if req.topic_slug:
        topic = db.execute(
            select(Topic).where(Topic.slug == req.topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic:
            topic_id = topic.id

    concept_id: str | None = None
    if req.concept_slug:
        concept = db.execute(
            select(Concept).where(Concept.slug == req.concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept:
            concept_id = concept.id

    language_id: str | None = None
    if req.language_slug:
        lang = db.execute(
            select(ProgrammingLanguage).where(ProgrammingLanguage.slug == req.language_slug)
        ).scalar_one_or_none()
        if lang:
            language_id = lang.id

    max_revealed = _authoritative_max_level(
        db,
        student_id,
        context_key=req.context_key,
        topic_id=topic_id,
        concept_id=concept_id,
        language_slug=req.language_slug,
    )
    if req.requested_level > max_revealed + 1:
        raise InvalidHintProgressionError(
            f"Cannot jump to hint level {req.requested_level}; next allowed level is {max_revealed + 1}."
        )

    if req.requested_level == 4 and not req.confirm_solution_reveal:
        raise SolutionRevealConfirmationError(
            "Level 4 reveals the guided solution and requires confirm_solution_reveal=true."
        )

    profile_ctx = (
        _build_profile_context(db, student_id, concept_id=concept_id, language_slug=req.language_slug)
        if req.personalized
        else "generic_non_personalized"
    )

    hint_text: str
    source: str = "deterministic_fallback"
    try:
        prompt = prompt_registry.get("hint_generate", 1).render(
            category=req.category,
            language_slug=req.language_slug or "general",
            requested_level=req.requested_level,
            profile_context=profile_ctx,
            problem_prompt=req.problem_prompt or "(none)",
            code_snippet=req.code_snippet or "(none)",
            error_output=req.error_output or "(none)",
        )
        with ai_admission.admit():
            llm_res = OllamaProvider(timeout_seconds=20.0).generate(LLMRequest(prompt=prompt))
        candidate = llm_res.text.strip() if isinstance(llm_res.text, str) else ""
        if candidate and len(candidate) <= 2000:
            hint_text = candidate
            source = "ai"
        else:
            hint_text = _FALLBACK_HINTS[(req.category, req.requested_level)]
    except (AIAdmissionBusyError, LLMProviderError, TimeoutError):
        hint_text = _FALLBACK_HINTS[(req.category, req.requested_level)]

    solution_revealed = req.requested_level == 4
    warning = (
        "Solution revealed: this reduces your independent_performance score."
        if solution_revealed
        else None
    )

    details: dict[str, Any] = {
        "hint_level": req.requested_level,
        "hint_category": req.category,
        "personalized": req.personalized,
        "solution_revealed": solution_revealed,
        "hint_source": source,
    }
    if req.context_key:
        details["context_key"] = req.context_key
    if req.language_slug:
        details["language_slug"] = req.language_slug

    event_payload = LearningEventCreate(
        event_type="tutor.hint.requested",
        source_module="hints",
        topic_id=topic_id,
        concept_id=concept_id,
        language_id=language_id,
        outcome_status="completed",
        idempotency_key=req.idempotency_key or new_uuid(),
        details=details,
    )
    event_id, _ = record_learning_event(db, event_payload)

    return HintResponse(
        hint_text=hint_text,
        level=req.requested_level,
        category=req.category,
        source=source,  # type: ignore[arg-type]
        personalized=req.personalized,
        solution_revealed=solution_revealed,
        warning=warning,
        event_id=event_id,
    )
