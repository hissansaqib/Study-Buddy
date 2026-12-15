from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
from app.models.curriculum import ProgrammingLanguage, Subtopic, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.schemas.weakness import (
    DifficultyLevel,
    LanguageSlug,
    WeaknessAvailableFilters,
    WeaknessDiagnosisResponse,
    WeaknessEmptyReason,
    WeaknessFilterSubtopicItem,
    WeaknessFilterTopicItem,
    WeaknessGapType,
    WeaknessPracticeMode,
    WeaknessScope,
    WeakSubtopicItem,
)
from app.services.curriculum_mastery_service import (
    CODING_EVENT_TYPES,
    LANGUAGE_NAMES,
    MCQ_EVENT_TYPES,
    resolve_adaptive_difficulty,
)

MASTERED_THRESHOLD = 75.0
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)


class WeaknessNotFoundError(LookupError):
    pass


class WeaknessValidationError(ValueError):
    pass


@dataclass
class _CodingFailureRecord:
    submitted_at: datetime
    passed_tests: int
    total_tests: int
    is_compile_error: bool
    is_runtime_or_timeout: bool
    runtime_label: str
    failing_detail: str
    partial_credit_percent: int


@dataclass
class _McqMissRecord:
    submitted_at: datetime
    subtype_label: str
    stem_preview: str


@dataclass
class _SubtopicEvidence:
    subtopic: Subtopic
    topic: Topic
    mastery_rec: SubtopicMasteryRecord | None = None
    touched: bool = False
    coding_attempts: int = 0
    mcq_attempts: int = 0
    failed_coding: list[_CodingFailureRecord] = field(default_factory=list)
    last_coding_passed_at: datetime | None = None
    last_coding_failed_at: datetime | None = None
    missed_mcqs: list[_McqMissRecord] = field(default_factory=list)
    last_mcq_correct_at: datetime | None = None
    last_mcq_missed_at: datetime | None = None


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _sanitize_text(text: str, max_len: int = 90) -> str:
    cleaned = _UUID_RE.sub("", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def _classify_mcq_subtype(item: AssessmentItem) -> str:
    if item.item_type == "output_prediction":
        return "output_prediction"
    haystack = f"{item.prompt_text} {item.misconception_note or ''}".casefold()
    if any(kw in haystack for kw in ("debug", "bug", "error", "fix", "fail", "wrong", "exception", "crash")):
        return "debugging"
    return "conceptual"


def _extract_coding_failure_from_attempt(attempt: AssessmentAttempt) -> _CodingFailureRecord:
    submitted = _parse_json_dict(attempt.submitted_answer_json)
    vis_passed = int(submitted.get("visible_passed", 0) or 0)
    vis_total = int(submitted.get("visible_total", 0) or 0)
    hid_passed = int(submitted.get("hidden_passed", 0) or 0)
    hid_total = int(submitted.get("hidden_total", 0) or 0)
    passed_tests = vis_passed + hid_passed
    total_tests = vis_total + hid_total
    partial_credit = int(submitted.get("partial_credit_percent", 0) or 0)

    raw_vis = submitted.get("visible_results", [])
    is_compile_error = False
    is_runtime_or_timeout = False
    runtime_label = "RUNTIME_ERROR"
    failing_detail = ""

    if isinstance(raw_vis, list):
        for r in raw_vis:
            if not isinstance(r, dict):
                continue
            status = str(r.get("status", "")).strip().lower()
            if status == "compile_error":
                is_compile_error = True
                break
            if status in ("runtime_error", "timeout"):
                is_runtime_or_timeout = True
                runtime_label = "TIMEOUT" if status == "timeout" else "RUNTIME_ERROR"
                break
            if not r.get("passed", True):
                desc = str(r.get("description") or "").strip()
                if desc:
                    failing_detail = _sanitize_text(desc, 60)

    if not is_compile_error and not is_runtime_or_timeout:
        fb = (attempt.feedback_text or "").casefold()
        if "compile / syntax error" in fb or "compile_error" in fb:
            is_compile_error = True

    if not failing_detail and total_tests > 0 and passed_tests < total_tests:
        if hid_passed < hid_total and vis_passed == vis_total:
            failing_detail = "hidden edge case"
        else:
            failing_detail = "edge case"

    return _CodingFailureRecord(
        submitted_at=attempt.submitted_at,
        passed_tests=passed_tests,
        total_tests=total_tests,
        is_compile_error=is_compile_error,
        is_runtime_or_timeout=is_runtime_or_timeout,
        runtime_label=runtime_label,
        failing_detail=failing_detail,
        partial_credit_percent=partial_credit,
    )


def _format_coding_evidence_note(rec: _CodingFailureRecord) -> str:
    if rec.is_compile_error:
        if rec.partial_credit_percent > 0:
            return f"COMPILE_ERROR ({rec.partial_credit_percent}% partial logic credit)"
        return "COMPILE_ERROR"
    if rec.is_runtime_or_timeout:
        if rec.total_tests > 0:
            return f"Passed {rec.passed_tests}/{rec.total_tests} tests — {rec.runtime_label}"
        return rec.runtime_label
    if rec.total_tests > 0:
        detail = rec.failing_detail or "edge case"
        return f"Passed {rec.passed_tests}/{rec.total_tests} tests — WRONG_ANSWER on {detail}"
    return "Failed coding challenge attempt"


def _compute_severity_score(
    *,
    overall_mastery: float,
    gap_types: list[WeaknessGapType],
    has_unresolved_coding_failure: bool,
    failed_coding_count: int,
    has_unresolved_mcq_miss: bool,
    missed_mcq_count: int,
) -> float:
    score = (100.0 - overall_mastery) * 0.45
    if has_unresolved_coding_failure:
        score += 36.0 + min(8.0, failed_coding_count * 2.0)
    elif failed_coding_count > 0:
        score += 18.0
    elif "coding_gap" in gap_types:
        score += 10.0

    if has_unresolved_mcq_miss:
        score += 22.0 + min(8.0, missed_mcq_count * 2.0)
    elif missed_mcq_count > 0:
        score += 12.0

    if "practice_gap" in gap_types:
        score += 8.0
    if "theory_gap" in gap_types:
        score += 6.0

    return round(max(0.0, min(100.0, score)), 1)


def diagnose_weaknesses(
    db: Session,
    *,
    student_id: str,
    language_slug: LanguageSlug,
    scope: WeaknessScope = "language",
    topic_slug: str | None = None,
    subtopic_slug: str | None = None,
) -> WeaknessDiagnosisResponse:
    lang = db.execute(
        select(ProgrammingLanguage).where(
            ProgrammingLanguage.slug == language_slug,
            ProgrammingLanguage.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if lang is None:
        raise WeaknessNotFoundError(f"Language '{language_slug}' not found.")

    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.language_id == lang.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars()
    )
    topic_by_id = {t.id: t for t in topics}
    topic_by_slug = {t.slug: t for t in topics}

    subtopics = list(
        db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id.in_(list(topic_by_id.keys())), Subtopic.is_active.is_(True))
            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
        ).scalars()
    ) if topic_by_id else []
    sub_by_id = {s.id: s for s in subtopics}
    sub_by_slug = {s.slug: s for s in subtopics}
    subs_by_topic_id: dict[str, list[Subtopic]] = {}
    for s in subtopics:
        subs_by_topic_id.setdefault(s.topic_id, []).append(s)

    target_topic: Topic | None = None
    target_subtopic: Subtopic | None = None

    if scope == "topic":
        if not topic_slug:
            raise WeaknessValidationError("topic_slug is required when scope='topic'.")
        target_topic = topic_by_slug.get(topic_slug)
        if target_topic is None:
            raise WeaknessNotFoundError(f"Topic '{topic_slug}' not found for '{language_slug}'.")
    elif scope == "subtopic":
        if not subtopic_slug:
            raise WeaknessValidationError("subtopic_slug is required when scope='subtopic'.")
        target_subtopic = sub_by_slug.get(subtopic_slug)
        if target_subtopic is None:
            raise WeaknessNotFoundError(f"Subtopic '{subtopic_slug}' not found for '{language_slug}'.")
        target_topic = topic_by_id.get(target_subtopic.topic_id)
        if topic_slug and (target_topic is None or target_topic.slug != topic_slug):
            raise WeaknessValidationError(
                f"Subtopic '{subtopic_slug}' does not belong to topic '{topic_slug}'."
            )

    ev_by_sub: dict[str, _SubtopicEvidence] = {
        s.id: _SubtopicEvidence(subtopic=s, topic=topic_by_id[s.topic_id])
        for s in subtopics
        if s.topic_id in topic_by_id
    }

    # 1. Load SubtopicMasteryRecord rows
    mastery_rows = list(
        db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.language_slug == language_slug,
            )
        ).scalars()
    )
    for rec in mastery_rows:
        ev = ev_by_sub.get(rec.subtopic_id)
        if ev is None:
            continue
        ev.mastery_rec = rec
        if (
            rec.theory_score > 0
            or rec.mcq_score > 0
            or rec.coding_score > 0
            or rec.chat_turns_count > 0
            or rec.mcq_attempts_count > 0
            or rec.coding_attempts_count > 0
        ):
            ev.touched = True

    # 2. Load LearningEvents for this student & language
    learning_events = list(
        db.execute(
            select(LearningEvent)
            .where(LearningEvent.student_id == student_id)
            .order_by(LearningEvent.occurred_at.asc(), LearningEvent.recorded_at.asc())
        ).scalars()
    )
    event_by_id = {e.id: e for e in learning_events}
    seen_attempt_event_ids: set[str] = set()

    for le in learning_events:
        if le.event_type == "revision.activity.completed":
            continue
        outcome = (le.outcome_status or "").strip().lower()
        if outcome in {"draft_unexecuted", "unavailable"}:
            continue
        details = _parse_json_dict(le.details_json)
        demo_sub_id = details.get("demonstrated_subtopic_id")
        cand_sub_id = demo_sub_id if isinstance(demo_sub_id, str) and demo_sub_id in ev_by_sub else le.subtopic_id
        if cand_sub_id and cand_sub_id in ev_by_sub:
            ev = ev_by_sub[cand_sub_id]
            ev.touched = True

    # 3. Load AssessmentSessions, Items, and Attempts
    sessions = list(
        db.execute(
            select(AssessmentSession)
            .options(selectinload(AssessmentSession.items).selectinload(AssessmentItem.attempts))
            .where(AssessmentSession.student_id == student_id)
        ).scalars()
    )

    def _resolve_subtopic_ids_for_item(
        sess: AssessmentSession,
        item: AssessmentItem,
        attempt: AssessmentAttempt,
        *,
        is_coding: bool,
    ) -> list[str]:
        if item.subtopic_id and item.subtopic_id in ev_by_sub:
            return [item.subtopic_id]
        if sess.subtopic_id and sess.subtopic_id in ev_by_sub:
            return [sess.subtopic_id]
        if attempt.learning_event_id and attempt.learning_event_id in event_by_id:
            le = event_by_id[attempt.learning_event_id]
            details = _parse_json_dict(le.details_json)
            demo_sub = details.get("demonstrated_subtopic_id")
            if isinstance(demo_sub, str) and demo_sub in ev_by_sub:
                return [demo_sub]
            if le.subtopic_id and le.subtopic_id in ev_by_sub:
                return [le.subtopic_id]
        tid = item.topic_id or sess.topic_id
        if tid and tid in subs_by_topic_id:
            topic_subs = subs_by_topic_id[tid]
            touched_subs = [s.id for s in topic_subs if ev_by_sub[s.id].touched]
            if touched_subs:
                return touched_subs
            if is_coding:
                coding_subs = [s.id for s in topic_subs if s.coding_weight > 0]
                return [coding_subs[0]] if coding_subs else [topic_subs[0].id]
            return [topic_subs[0].id]
        return []

    for sess in sessions:
        if sess.language_slug and sess.language_slug != language_slug:
            continue
        for item in sess.items:
            if item.language_slug and item.language_slug != language_slug:
                continue
            is_coding = item.item_type == "practical"
            is_mcq = item.item_type in ("mcq", "output_prediction")
            if not is_coding and not is_mcq:
                continue
            for attempt in item.attempts:
                if is_coding and attempt.outcome_status == "draft_unexecuted":
                    continue
                if attempt.learning_event_id:
                    seen_attempt_event_ids.add(attempt.learning_event_id)
                target_ids = _resolve_subtopic_ids_for_item(sess, item, attempt, is_coding=is_coding)
                for sid in target_ids:
                    ev = ev_by_sub.get(sid)
                    if ev is None:
                        continue
                    ev.touched = True
                    if is_coding:
                        ev.coding_attempts += 1
                        if attempt.outcome_status == "passed" or attempt.is_correct:
                            if ev.last_coding_passed_at is None or attempt.submitted_at > ev.last_coding_passed_at:
                                ev.last_coding_passed_at = attempt.submitted_at
                        elif attempt.outcome_status == "failed":
                            if ev.last_coding_failed_at is None or attempt.submitted_at > ev.last_coding_failed_at:
                                ev.last_coding_failed_at = attempt.submitted_at
                            ev.failed_coding.append(_extract_coding_failure_from_attempt(attempt))
                    else:
                        ev.mcq_attempts += 1
                        if attempt.is_correct or attempt.outcome_status == "correct":
                            if ev.last_mcq_correct_at is None or attempt.submitted_at > ev.last_mcq_correct_at:
                                ev.last_mcq_correct_at = attempt.submitted_at
                        else:
                            if ev.last_mcq_missed_at is None or attempt.submitted_at > ev.last_mcq_missed_at:
                                ev.last_mcq_missed_at = attempt.submitted_at
                            ev.missed_mcqs.append(
                                _McqMissRecord(
                                    submitted_at=attempt.submitted_at,
                                    subtype_label=_classify_mcq_subtype(item),
                                    stem_preview=_sanitize_text(item.prompt_text, 90),
                                )
                            )

    # 4. Fallback for LearningEvents not backed by an AssessmentAttempt (e.g., direct event logs)
    for le in learning_events:
        if le.id in seen_attempt_event_ids:
            continue
        if le.language_slug and le.language_slug != language_slug:
            continue
        outcome = (le.outcome_status or "").strip().lower()
        if outcome in {"draft_unexecuted", "unavailable"}:
            continue
        details = _parse_json_dict(le.details_json)
        demo_sub = details.get("demonstrated_subtopic_id")
        sid = demo_sub if isinstance(demo_sub, str) and demo_sub in ev_by_sub else le.subtopic_id
        if not sid or sid not in ev_by_sub:
            continue
        ev = ev_by_sub[sid]
        if le.event_type in CODING_EVENT_TYPES:
            ev.coding_attempts += 1
            if outcome == "passed" or details.get("is_correct") is True:
                if ev.last_coding_passed_at is None or le.occurred_at > ev.last_coding_passed_at:
                    ev.last_coding_passed_at = le.occurred_at
            elif outcome == "failed":
                if ev.last_coding_failed_at is None or le.occurred_at > ev.last_coding_failed_at:
                    ev.last_coding_failed_at = le.occurred_at
                passed_t = int(details.get("passed_tests", 0) or 0)
                total_t = int(details.get("total_tests", 0) or 0)
                err_cat = str(details.get("error_category") or "").lower()
                partial_pct = int(details.get("partial_credit_percent", 0) or 0)
                ev.failed_coding.append(
                    _CodingFailureRecord(
                        submitted_at=le.occurred_at,
                        passed_tests=passed_t,
                        total_tests=total_t,
                        is_compile_error=(err_cat == "syntax"),
                        is_runtime_or_timeout=(err_cat == "runtime"),
                        runtime_label="RUNTIME_ERROR",
                        failing_detail="edge case" if total_t > 0 else "",
                        partial_credit_percent=partial_pct,
                    )
                )
        elif le.event_type in MCQ_EVENT_TYPES:
            ev.mcq_attempts += 1
            if outcome == "correct" or details.get("is_correct") is True:
                if ev.last_mcq_correct_at is None or le.occurred_at > ev.last_mcq_correct_at:
                    ev.last_mcq_correct_at = le.occurred_at
            elif outcome == "incorrect":
                if ev.last_mcq_missed_at is None or le.occurred_at > ev.last_mcq_missed_at:
                    ev.last_mcq_missed_at = le.occurred_at
                subtype = str(details.get("question_subtype") or "conceptual")
                ev.missed_mcqs.append(
                    _McqMissRecord(
                        submitted_at=le.occurred_at,
                        subtype_label=subtype,
                        stem_preview=_sanitize_text(ev.subtopic.title, 90),
                    )
                )

    # 5. Evaluate every touched subtopic across the language
    weak_by_sub_id: dict[str, WeakSubtopicItem] = {}
    touched_sub_ids: set[str] = set()

    for s in subtopics:
        ev = ev_by_sub.get(s.id)
        if ev is None or not ev.touched:
            continue
        touched_sub_ids.add(s.id)

        rec = ev.mastery_rec
        theory_score = float(rec.theory_score) if rec else 0.0
        mcq_score = float(rec.mcq_score) if rec else 0.0
        coding_score = float(rec.coding_score) if rec else 0.0
        overall_mastery = float(rec.total_percent) if rec else 0.0
        coding_applicable = int(s.coding_weight) > 0

        total_mcq_attempts = max(ev.mcq_attempts, int(rec.mcq_attempts_count) if rec else 0)
        total_coding_attempts = max(ev.coding_attempts, int(rec.coding_attempts_count) if rec else 0)

        has_unresolved_coding_failure = bool(
            ev.last_coding_failed_at is not None
            and (ev.last_coding_passed_at is None or ev.last_coding_failed_at >= ev.last_coding_passed_at)
        )
        has_unresolved_mcq_miss = bool(
            ev.last_mcq_missed_at is not None
            and (ev.last_mcq_correct_at is None or ev.last_mcq_missed_at >= ev.last_mcq_correct_at)
        )

        # Mastered exclusion
        is_explicit_single_target = scope == "subtopic" and target_subtopic is not None and target_subtopic.id == s.id
        if overall_mastery >= MASTERED_THRESHOLD:
            if is_explicit_single_target:
                if not ev.failed_coding and not ev.missed_mcqs:
                    continue
            else:
                if not has_unresolved_coding_failure and not has_unresolved_mcq_miss:
                    continue

        gap_types: list[WeaknessGapType] = []
        if ev.failed_coding and (has_unresolved_coding_failure or overall_mastery < MASTERED_THRESHOLD or is_explicit_single_target):
            gap_types.append("coding_gap")
        elif coding_applicable and coding_score < 20.0 and (total_mcq_attempts > 0 or total_coding_attempts > 0):
            gap_types.append("coding_gap")

        if ev.missed_mcqs and (has_unresolved_mcq_miss or overall_mastery < MASTERED_THRESHOLD or is_explicit_single_target):
            gap_types.append("mcq_gap")

        if theory_score > 0 and total_mcq_attempts == 0 and total_coding_attempts == 0:
            gap_types.append("practice_gap")

        if (total_mcq_attempts > 0 or total_coding_attempts > 0) and theory_score == 0.0 and (
            overall_mastery < 50.0 or ev.failed_coding or ev.missed_mcqs
        ):
            gap_types.append("theory_gap")

        if not gap_types and overall_mastery < MASTERED_THRESHOLD:
            if coding_applicable and coding_score < float(s.coding_weight) * 0.5:
                gap_types.append("coding_gap")
            else:
                gap_types.append("mcq_gap")

        if not gap_types:
            continue

        evidence_notes: list[str] = []
        seen_notes: set[str] = set()
        for cf in sorted(ev.failed_coding, key=lambda x: x.submitted_at, reverse=True):
            note = _format_coding_evidence_note(cf)
            if note not in seen_notes:
                seen_notes.add(note)
                evidence_notes.append(note)
            if len(evidence_notes) >= 3:
                break

        if ev.missed_mcqs:
            by_subtype: dict[str, list[_McqMissRecord]] = {}
            for m in sorted(ev.missed_mcqs, key=lambda x: x.submitted_at, reverse=True):
                by_subtype.setdefault(m.subtype_label, []).append(m)
            for subtype, misses in by_subtype.items():
                preview = misses[0].stem_preview
                note = f'Missed {len(misses)} {subtype} MCQ(s): e.g. "{preview}"'
                if note not in seen_notes:
                    seen_notes.add(note)
                    evidence_notes.append(note)

        if "practice_gap" in gap_types:
            evidence_notes.append(
                f"Studied theory ({round(theory_score, 1)}/30) with 0 MCQ and 0 coding attempts yet."
            )
        elif "coding_gap" in gap_types and not ev.failed_coding and coding_applicable:
            evidence_notes.append(
                f"Low practical coding score ({round(coding_score, 1)}/{s.coding_weight}) with no verified passing challenge yet."
            )
        if "theory_gap" in gap_types:
            evidence_notes.append("Attempted practice with 0/30 AI Tutor theory coverage so far.")

        severity = _compute_severity_score(
            overall_mastery=overall_mastery,
            gap_types=gap_types,
            has_unresolved_coding_failure=has_unresolved_coding_failure,
            failed_coding_count=len(ev.failed_coding),
            has_unresolved_mcq_miss=has_unresolved_mcq_miss,
            missed_mcq_count=len(ev.missed_mcqs),
        )

        diff_mode = "practical" if ("coding_gap" in gap_types and coding_applicable) else "mcq"
        rec_diff: DifficultyLevel = resolve_adaptive_difficulty(
            db,
            student_id,
            diff_mode,
            language_slug,
            topic_id=ev.topic.id,
            subtopic_id=s.id,
        )

        weak_by_sub_id[s.id] = WeakSubtopicItem(
            subtopic_id=s.id,
            subtopic_slug=s.slug,
            subtopic_title=s.title,
            topic_id=ev.topic.id,
            topic_slug=ev.topic.slug,
            topic_title=ev.topic.title,
            overall_mastery=round(overall_mastery, 1),
            theory_score=round(theory_score, 1),
            mcq_score=round(mcq_score, 1),
            coding_score=round(coding_score, 1),
            coding_applicable=coding_applicable,
            gap_types=gap_types,
            severity_score=severity,
            evidence_notes=evidence_notes,
            recommended_difficulty=rec_diff,
        )

    # 6. Build available_filters across all touched topics/subtopics for this language
    filter_topics: list[WeaknessFilterTopicItem] = []
    for t in topics:
        t_subs = subs_by_topic_id.get(t.id, [])
        touched_subs = [s for s in t_subs if s.id in touched_sub_ids]
        if not touched_subs:
            continue
        sub_items: list[WeaknessFilterSubtopicItem] = []
        weak_count = 0
        for s in touched_subs:
            ev = ev_by_sub[s.id]
            mastery_pct = round(float(ev.mastery_rec.total_percent), 1) if ev.mastery_rec else 0.0
            is_weak = s.id in weak_by_sub_id
            if is_weak:
                weak_count += 1
            sub_items.append(
                WeaknessFilterSubtopicItem(
                    subtopic_id=s.id,
                    subtopic_slug=s.slug,
                    subtopic_title=s.title,
                    overall_mastery=mastery_pct,
                    is_weak=is_weak,
                )
            )
        filter_topics.append(
            WeaknessFilterTopicItem(
                topic_id=t.id,
                topic_slug=t.slug,
                topic_title=t.title,
                touched_subtopic_count=len(touched_subs),
                weak_subtopic_count=weak_count,
                subtopics=sub_items,
            )
        )

    # 7. Filter weak_subtopics and touched_subtopic_count by requested scope
    if scope == "subtopic" and target_subtopic is not None:
        scoped_touched_count = 1 if target_subtopic.id in touched_sub_ids else 0
        scoped_weak = [weak_by_sub_id[target_subtopic.id]] if target_subtopic.id in weak_by_sub_id else []
    elif scope == "topic" and target_topic is not None:
        topic_sub_ids = {s.id for s in subs_by_topic_id.get(target_topic.id, [])}
        scoped_touched_count = len(topic_sub_ids & touched_sub_ids)
        scoped_weak = [w for sid, w in weak_by_sub_id.items() if sid in topic_sub_ids]
    else:
        scoped_touched_count = len(touched_sub_ids)
        scoped_weak = list(weak_by_sub_id.values())

    topic_order = {t.id: t.sort_order for t in topics}
    sub_order = {s.id: (s.sort_order, s.slug) for s in subtopics}
    scoped_weak.sort(
        key=lambda w: (
            -w.severity_score,
            w.overall_mastery,
            topic_order.get(w.topic_id, 9999),
            sub_order.get(w.subtopic_id, (9999, w.subtopic_slug))[0],
            w.subtopic_slug,
        )
    )

    has_sufficient_data = len(scoped_weak) > 0
    empty_reason: WeaknessEmptyReason | None = None
    empty_message: str | None = None
    if not has_sufficient_data:
        lang_label = LANGUAGE_NAMES.get(language_slug, language_slug)
        if scoped_touched_count == 0:
            empty_reason = "no_activity_yet"
            empty_message = (
                f"No {lang_label} study, quiz, or coding activity recorded in this scope yet. "
                "Start a lesson in AI Tutor or take a quiz first."
            )
        else:
            empty_reason = "all_touched_topics_strong"
            empty_message = (
                f"All {scoped_touched_count} touched subtopic(s) in this {lang_label} scope are strong "
                "(>= 75% mastery with no unresolved failures)."
            )

    recommended_practice_mode: WeaknessPracticeMode = "mcq"
    if scoped_weak and "coding_gap" in scoped_weak[0].gap_types and scoped_weak[0].coding_applicable:
        recommended_practice_mode = "coding"

    return WeaknessDiagnosisResponse(
        language_slug=language_slug,
        scope=scope,
        topic_slug=target_topic.slug if target_topic else None,
        subtopic_slug=target_subtopic.slug if target_subtopic else None,
        has_sufficient_data=has_sufficient_data,
        touched_subtopic_count=scoped_touched_count,
        empty_reason=empty_reason,
        empty_message=empty_message,
        recommended_practice_mode=recommended_practice_mode,
        weak_subtopics=scoped_weak,
        available_filters=WeaknessAvailableFilters(topics=filter_topics),
    )


def build_weakness_focus_context(weak_items: list[WeakSubtopicItem]) -> tuple[str, str]:
    """Return (prompt_focus_block, one_line_summary) grounded in diagnosed weak subtopics."""
    if not weak_items:
        return "", ""
    lines: list[str] = []
    titles: list[str] = []
    for item in weak_items[:4]:
        titles.append(item.subtopic_title)
        gaps = ", ".join(item.gap_types)
        ev_str = "; ".join(item.evidence_notes[:2]) if item.evidence_notes else f"mastery {item.overall_mastery}%"
        lines.append(
            f"- {item.topic_title} -> {item.subtopic_title} "
            f"(mastery {item.overall_mastery}%, gaps: {gaps}): {ev_str}"
        )
    focus_block = "\n".join(lines)
    top_ev = weak_items[0].evidence_notes[0] if weak_items[0].evidence_notes else f"{weak_items[0].overall_mastery}% mastery"
    summary = f"Targeting {', '.join(titles)} ({top_ev})."
    return focus_block, summary
