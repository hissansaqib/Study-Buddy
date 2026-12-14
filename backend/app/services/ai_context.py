import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.ai_tutor import TopicConversation
from app.models.curriculum import Concept, ProgrammingLanguage, Subtopic, Topic, TopicConcept
from app.models.learning_profile import (
    ConceptMasteryRecord,
    LearningProfile,
    RecurringMistakeRecord,
    SubtopicMasteryRecord,
)
from app.repositories.student_repo import get_local_student

MAX_HISTORY_TURNS = 20
PDF_MAX_HISTORY_TURNS = 12


@dataclass(frozen=True)
class ContextSourceRef:
    source_type: str
    source_id: str | None = None


@dataclass(frozen=True)
class CurriculumContextRef:
    topic_slug: str
    language_slug: str | None
    difficulty_level: str


@dataclass(frozen=True)
class OpenTopicContextRef:
    custom_topic_title: str
    language_slug: str | None
    confirmed_concept_slugs: tuple[str, ...] = ()
    custom_concept_labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class MasteryContextItem:
    concept_slug: str
    concept_title: str
    language_slug: str | None
    mastery_state: str
    mastery_score: float
    evidence_count: int


@dataclass(frozen=True)
class MistakeContextItem:
    mistake_key: str
    description: str
    language_slug: str | None
    occurrence_count: int


@dataclass(frozen=True)
class ProfileContextSummary:
    theoretical_score: float
    practical_score: float
    confidence_level: str
    concept_masteries: tuple[MasteryContextItem, ...] = ()
    recurring_mistakes: tuple[MistakeContextItem, ...] = ()
    transfer_notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class StudentPreferenceContext:
    preferred_language: str
    preferred_explanation_style: str
    preferred_difficulty: str


@dataclass(frozen=True)
class ConversationTurn:
    role: str
    content: str
    created_at: str


@dataclass(frozen=True)
class AIRequestContext:
    context_type: str
    curriculum: CurriculumContextRef | None
    explicit_facts: tuple[tuple[str, str], ...]
    provenance: tuple[ContextSourceRef, ...]
    preferences: StudentPreferenceContext | None = None
    conversation_history: tuple[ConversationTurn, ...] = ()
    open_topic: OpenTopicContextRef | None = None
    profile_summary: ProfileContextSummary | None = None


def assemble_ai_context(
    db: Session | None = None,
    *,
    context_type: str,
    topic_slug: str | None = None,
    explicit_facts: dict[str, str] | None = None,
    include_student_preferences: bool = False,
    conversation_history: list[ConversationTurn] | None = None,
    custom_topic_title: str | None = None,
    language_slug: str | None = None,
    confirmed_concept_slugs: list[str] | None = None,
    custom_concept_labels: list[str] | None = None,
    include_learning_profile: bool = False,
    max_mastery_items: int = 5,
    max_mistake_items: int = 5,
    max_history_turns: int = MAX_HISTORY_TURNS,
    pdf_document_id: str | None = None,
) -> AIRequestContext:
    """Assemble deterministic, minimized AI context from explicitly requested sources."""
    facts = tuple(sorted((str(k), str(v)) for k, v in (explicit_facts or {}).items()))

    if context_type == "diagnostic":
        return AIRequestContext(
            context_type="diagnostic",
            curriculum=None,
            explicit_facts=facts,
            provenance=(ContextSourceRef(source_type="diagnostic", source_id="context_free"),),
        )

    curriculum_ref: CurriculumContextRef | None = None
    open_topic_ref: OpenTopicContextRef | None = None
    preferences_ref: StudentPreferenceContext | None = None
    profile_summary: ProfileContextSummary | None = None
    provenance: list[ContextSourceRef] = []
    topic_concept_ids: set[str] = set()

    if topic_slug is not None and db is not None:
        topic = db.execute(
            select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is not None:
            lang_slug: str | None = None
            if topic.language_id is not None:
                lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                lang_slug = lang.slug if lang else None
            curriculum_ref = CurriculumContextRef(
                topic_slug=topic.slug,
                language_slug=lang_slug,
                difficulty_level=topic.difficulty_level,
            )
            provenance.append(ContextSourceRef(source_type="curriculum_topic", source_id=topic.id))
            topic_concept_ids = set(
                db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == topic.id)).scalars()
            )

    cleaned_custom_title = (custom_topic_title or "").strip()
    confirmed_tuple = tuple(s.strip() for s in (confirmed_concept_slugs or []) if s.strip())
    custom_labels_tuple = tuple(lbl.strip() for lbl in (custom_concept_labels or []) if lbl.strip())
    if curriculum_ref is None and cleaned_custom_title:
        open_topic_ref = OpenTopicContextRef(
            custom_topic_title=cleaned_custom_title,
            language_slug=language_slug,
            confirmed_concept_slugs=confirmed_tuple,
            custom_concept_labels=custom_labels_tuple,
        )
        provenance.append(ContextSourceRef(source_type="open_topic", source_id=None))

    student = get_local_student(db) if (db is not None and (include_student_preferences or include_learning_profile)) else None

    if include_student_preferences and student is not None and student.settings is not None:
        preferences_ref = StudentPreferenceContext(
            preferred_language=student.settings.preferred_language,
            preferred_explanation_style=student.settings.preferred_explanation_style,
            preferred_difficulty=student.settings.preferred_difficulty,
        )
        provenance.append(ContextSourceRef(source_type="student_settings", source_id=student.settings.id))

    if include_learning_profile and db is not None and student is not None:
        profile = db.execute(
            select(LearningProfile).where(LearningProfile.student_id == student.id)
        ).scalar_one_or_none()
        if profile is not None:
            effective_lang = language_slug or (curriculum_ref.language_slug if curriculum_ref else None)

            mastery_stmt = (
                select(ConceptMasteryRecord, Concept)
                .join(Concept, Concept.id == ConceptMasteryRecord.concept_id)
                .where(
                    ConceptMasteryRecord.student_id == student.id,
                    Concept.is_active.is_(True),
                )
            )
            if effective_lang in ("python", "cpp", "java"):
                mastery_stmt = mastery_stmt.where(
                    or_(
                        ConceptMasteryRecord.language_slug == effective_lang,
                        ConceptMasteryRecord.language_slug.is_(None),
                    )
                )
            mastery_rows = list(db.execute(mastery_stmt).all())

            confirmed_set = set(confirmed_tuple)
            mastery_rows.sort(
                key=lambda pair: (
                    0
                    if (pair[1].slug in confirmed_set or pair[1].id in topic_concept_ids)
                    else 1,
                    0 if pair[0].language_slug == effective_lang else 1,
                    -pair[0].evidence_count,
                    pair[1].slug,
                )
            )
            mastery_items = tuple(
                MasteryContextItem(
                    concept_slug=concept.slug,
                    concept_title=concept.title,
                    language_slug=record.language_slug,
                    mastery_state=record.mastery_state,
                    mastery_score=round(float(record.mastery_score), 3),
                    evidence_count=int(record.evidence_count),
                )
                for record, concept in mastery_rows[: max(0, max_mastery_items)]
            )

            mistake_stmt = select(RecurringMistakeRecord).where(
                RecurringMistakeRecord.student_id == student.id,
                RecurringMistakeRecord.resolved_at.is_(None),
            )
            if effective_lang in ("python", "cpp", "java"):
                mistake_stmt = mistake_stmt.where(
                    or_(
                        RecurringMistakeRecord.language_slug == effective_lang,
                        RecurringMistakeRecord.language_slug.is_(None),
                    )
                )
            mistake_stmt = mistake_stmt.order_by(
                RecurringMistakeRecord.occurrence_count.desc(),
                RecurringMistakeRecord.last_seen_at.desc(),
            ).limit(max(0, max_mistake_items))
            mistake_items = tuple(
                MistakeContextItem(
                    mistake_key=m.mistake_key,
                    description=m.description[:160],
                    language_slug=m.language_slug,
                    occurrence_count=int(m.occurrence_count),
                )
                for m in db.execute(mistake_stmt).scalars()
            )

            transfer_notes_list: list[str] = []
            if effective_lang in ("python", "cpp", "java") and topic_concept_ids:
                other_langs = [l for l in ("python", "cpp", "java") if l != effective_lang]
                other_rows = list(
                    db.execute(
                        select(ConceptMasteryRecord, Concept)
                        .join(Concept, Concept.id == ConceptMasteryRecord.concept_id)
                        .where(
                            ConceptMasteryRecord.student_id == student.id,
                            ConceptMasteryRecord.concept_id.in_(topic_concept_ids),
                            ConceptMasteryRecord.language_slug.in_(other_langs),
                            ConceptMasteryRecord.mastery_state.in_(("proficient", "mastered")),
                            Concept.is_active.is_(True),
                        )
                        .order_by(Concept.slug, ConceptMasteryRecord.language_slug)
                        .limit(4)
                    ).all()
                )
                for rec, concept in other_rows:
                    other_lang = rec.language_slug
                    transfer_notes_list.append(
                        f"Prior {other_lang} familiarity on {concept.slug} ({rec.mastery_state}); "
                        f"focus on {effective_lang} syntax/practical differences without assuming {effective_lang} proficiency"
                    )

            profile_summary = ProfileContextSummary(
                theoretical_score=round(float(profile.theoretical_score), 3),
                practical_score=round(float(profile.practical_score), 3),
                confidence_level=profile.confidence_level,
                concept_masteries=mastery_items,
                recurring_mistakes=mistake_items,
                transfer_notes=tuple(transfer_notes_list),
            )
            provenance.append(ContextSourceRef(source_type="learning_profile", source_id=profile.id))

    bounded_history: tuple[ConversationTurn, ...] = ()
    if conversation_history:
        effective_limit = max(1, max_history_turns)
        bounded_history = tuple(conversation_history[-effective_limit:])
        provenance.append(ContextSourceRef(source_type="permanent_conversation", source_id=None))

    if pdf_document_id is not None:
        provenance.append(ContextSourceRef(source_type="pdf_document", source_id=pdf_document_id))

    if facts:
        provenance.append(ContextSourceRef(source_type="explicit_facts", source_id=None))

    return AIRequestContext(
        context_type=context_type,
        curriculum=curriculum_ref,
        explicit_facts=facts,
        provenance=tuple(provenance),
        preferences=preferences_ref,
        conversation_history=bounded_history,
        open_topic=open_topic_ref,
        profile_summary=profile_summary,
    )


def format_profile_context_for_prompt(ctx: AIRequestContext) -> str:
    """Render a compact, privacy-safe profile summary without leaking unrelated or temp-chat data."""
    if ctx.profile_summary is None:
        return ""
    ps = ctx.profile_summary
    parts = [
        f"Profile(theoretical={ps.theoretical_score:.2f}, practical={ps.practical_score:.2f}, confidence={ps.confidence_level})"
    ]
    if ps.concept_masteries:
        mastery_str = "; ".join(
            f"{m.concept_slug}[{m.language_slug or 'conceptual'}]={m.mastery_state}"
            for m in ps.concept_masteries
        )
        parts.append(f"Mastery: {mastery_str}")
    if ps.recurring_mistakes:
        mistake_str = "; ".join(
            f"{mk.mistake_key}({mk.occurrence_count}x)"
            for mk in ps.recurring_mistakes
        )
        parts.append(f"UnresolvedMistakes: {mistake_str}")
    if ps.transfer_notes:
        parts.append(f"CrossLangTransfer: {'; '.join(ps.transfer_notes)}")
    return " | ".join(parts)


def _parse_json_str_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if isinstance(item, str) and item.strip()]
    except Exception:
        pass
    return []


def build_student_memory_prompt_block(
    db: Session,
    *,
    student_id: str,
    current_language: str | None,
    current_topic_text: str,
    current_conversation_id: str | None = None,
    matched_topic_slug: str | None = None,
    matched_subtopic_id: str | None = None,
    detected_concept_slugs: list[str] | tuple[str, ...] | None = None,
    resolved_prerequisite_slugs: set[str] | None = None,
) -> str:
    """Build a compact (<= 1,100-char) cross-language memory, mastery, and prerequisite prompt block."""
    from app.services.prerequisite_readiness import TopicNotFoundError, resolve_topic_readiness
    from app.services.topic_detection import detect_topic_and_concepts

    cleaned_topic = current_topic_text.strip()
    detection = None
    if cleaned_topic:
        try:
            detection = detect_topic_and_concepts(
                db,
                query=cleaned_topic,
                language_slug=current_language if current_language in ("python", "cpp", "java") else None,
                use_ai=False,
            )
        except ValueError:
            detection = None

    effective_lang = (
        current_language
        if current_language in ("python", "cpp", "java")
        else (detection.language_slug if detection and detection.language_slug in ("python", "cpp", "java") else None)
    )
    resolved_topic_slug = matched_topic_slug or (detection.matched_topic_slug if detection else None)
    resolved_subtopic_id = matched_subtopic_id or (detection.matched_subtopic_id if detection else None)

    active_concept_slugs: set[str] = {
        s.strip() for s in (detected_concept_slugs or ()) if isinstance(s, str) and s.strip()
    }
    if detection is not None:
        active_concept_slugs.update(detection.suggested_concept_slugs)

    topic_row: Topic | None = None
    if resolved_topic_slug:
        topic_row = db.execute(
            select(Topic).where(Topic.slug == resolved_topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic_row is not None:
            linked_slugs = db.execute(
                select(Concept.slug)
                .join(TopicConcept, TopicConcept.concept_id == Concept.id)
                .where(TopicConcept.topic_id == topic_row.id, Concept.is_active.is_(True))
            ).scalars()
            active_concept_slugs.update(linked_slugs)

    if resolved_subtopic_id:
        sub_concept_slug = db.execute(
            select(Concept.slug)
            .join(Subtopic, Subtopic.concept_id == Concept.id)
            .where(Subtopic.id == resolved_subtopic_id, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if sub_concept_slug:
            active_concept_slugs.add(sub_concept_slug)

    # Load ConceptMasteryRecord + SubtopicMasteryRecord (kept strictly separate by language)
    mastery_rows = list(
        db.execute(
            select(ConceptMasteryRecord, Concept)
            .join(Concept, Concept.id == ConceptMasteryRecord.concept_id)
            .where(
                ConceptMasteryRecord.student_id == student_id,
                Concept.is_active.is_(True),
            )
        ).all()
    )
    sub_mastery_rows = list(
        db.execute(
            select(SubtopicMasteryRecord, Subtopic)
            .join(Subtopic, Subtopic.id == SubtopicMasteryRecord.subtopic_id)
            .where(SubtopicMasteryRecord.student_id == student_id, Subtopic.is_active.is_(True))
        ).all()
    )

    # Load recent studied conversations (excluding current_conversation_id)
    conv_stmt = select(TopicConversation).where(TopicConversation.student_id == student_id)
    if current_conversation_id:
        conv_stmt = conv_stmt.where(TopicConversation.id != current_conversation_id)
    recent_convs = list(
        db.execute(conv_stmt.order_by(TopicConversation.updated_at.desc()).limit(8)).scalars()
    )

    topic_ids = [c.topic_id for c in recent_convs if c.topic_id]
    topic_concepts_map: dict[str, list[str]] = {}
    if topic_ids:
        for tid, cslug in db.execute(
            select(TopicConcept.topic_id, Concept.slug)
            .join(Concept, Concept.id == TopicConcept.concept_id)
            .where(TopicConcept.topic_id.in_(topic_ids), Concept.is_active.is_(True))
        ).all():
            topic_concepts_map.setdefault(tid, []).append(cslug)

    concept_title_by_slug: dict[str, str] = {c.slug: c.title for _, c in mastery_rows}
    if active_concept_slugs:
        for c_slug, c_title in db.execute(
            select(Concept.slug, Concept.title).where(
                Concept.slug.in_(active_concept_slugs),
                Concept.is_active.is_(True),
            )
        ).all():
            concept_title_by_slug[c_slug] = c_title

    lang_display = {"python": "Python", "cpp": "C++", "java": "Java"}
    sections: list[str] = []

    # 1. Cross-Language Bridging from SubtopicMasteryRecord (>= 30% on shared Concept)
    bridge_injected = False
    if effective_lang in ("python", "cpp", "java") and active_concept_slugs and sub_mastery_rows:
        concept_id_to_slug = {
            c.id: c.slug
            for c in db.execute(
                select(Concept).where(Concept.slug.in_(active_concept_slugs), Concept.is_active.is_(True))
            ).scalars()
        }
        sub_topic_ids = {sub.topic_id for _, sub in sub_mastery_rows}
        sub_topic_concepts: dict[str, set[str]] = {}
        if sub_topic_ids:
            for tid, cslug in db.execute(
                select(TopicConcept.topic_id, Concept.slug)
                .join(Concept, Concept.id == TopicConcept.concept_id)
                .where(TopicConcept.topic_id.in_(sub_topic_ids), Concept.is_active.is_(True))
            ).all():
                sub_topic_concepts.setdefault(tid, set()).add(cslug)

        # Aggregate (concept_slug, other_lang) -> list[total_percent]
        bridge_pcts: dict[tuple[str, str], list[float]] = {}
        for rec, sub in sub_mastery_rows:
            if rec.language_slug == effective_lang or rec.language_slug not in ("python", "cpp", "java"):
                continue
            matched_c_slugs: set[str] = set()
            if sub.concept_id and sub.concept_id in concept_id_to_slug:
                matched_c_slugs.add(concept_id_to_slug[sub.concept_id])
            matched_c_slugs.update(sub_topic_concepts.get(sub.topic_id, set()) & active_concept_slugs)
            for cslug in matched_c_slugs:
                bridge_pcts.setdefault((cslug, rec.language_slug), []).append(float(rec.total_percent))

        best_bridge: tuple[float, str, str] | None = None
        for (cslug, other_lang), pcts in bridge_pcts.items():
            avg_pct = sum(pcts) / len(pcts)
            if avg_pct >= 30.0:
                if best_bridge is None or avg_pct > best_bridge[0]:
                    best_bridge = (avg_pct, cslug, other_lang)

        if best_bridge is not None:
            pct_int = int(round(best_bridge[0]))
            c_title = concept_title_by_slug.get(best_bridge[1], best_bridge[1])
            other_name = lang_display.get(best_bridge[2], best_bridge[2])
            target_name = lang_display.get(effective_lang, effective_lang)
            c_lower = c_title.lower()
            sections.append(
                f"CROSS-LANGUAGE BRIDGE: The student already has {pct_int}% mastery of {c_title} in {other_name}. "
                f"Do not waste time re-explaining basic {c_lower} theory from scratch. "
                f"Warmly reference their prior knowledge (e.g., 'Just like the {c_lower} we covered in {other_name}, "
                f"{target_name} handles this by...') and focus on {target_name} syntax, idioms, and key differences."
            )
            bridge_injected = True

    # Fallback: Prior Cross-Language Knowledge from ConceptMasteryRecord / recent_convs
    if not bridge_injected and effective_lang in ("python", "cpp", "java") and active_concept_slugs:
        prior_by_concept: dict[str, set[str]] = {}
        for rec, concept in mastery_rows:
            if (
                concept.slug in active_concept_slugs
                and rec.language_slug in ("python", "cpp", "java")
                and rec.language_slug != effective_lang
                and (rec.evidence_count > 0 or rec.mastery_state in ("developing", "proficient", "mastered"))
            ):
                prior_by_concept.setdefault(concept.slug, set()).add(rec.language_slug)

        for conv in recent_convs:
            if conv.language_slug in ("python", "cpp", "java") and conv.language_slug != effective_lang:
                conv_slugs = set(_parse_json_str_list(conv.detected_concept_slugs_json))
                if conv.topic_id:
                    conv_slugs.update(topic_concepts_map.get(conv.topic_id, ()))
                for slug in conv_slugs & active_concept_slugs:
                    prior_by_concept.setdefault(slug, set()).add(conv.language_slug)

        if prior_by_concept:
            items: list[str] = []
            for slug in sorted(prior_by_concept.keys())[:3]:
                langs = sorted(prior_by_concept[slug])
                label = concept_title_by_slug.get(slug, slug)
                items.append(f"{label} ({', '.join(langs)})")
            sections.append(
                f"Prior Cross-Language Knowledge: Student already studied {', '.join(items)}. "
                f"Do NOT assume {effective_lang} mastery, but skip re-teaching basic concept theory from scratch; "
                f"focus on {effective_lang} syntax, idioms, and behavioral differences."
            )

    # Current-language subtopic mastery summary (theory vs MCQ/Coding)
    if effective_lang in ("python", "cpp", "java") and sub_mastery_rows:
        target_recs = [
            (rec, sub)
            for rec, sub in sub_mastery_rows
            if rec.language_slug == effective_lang
            and (
                (resolved_subtopic_id is not None and sub.id == resolved_subtopic_id)
                or (topic_row is not None and sub.topic_id == topic_row.id)
            )
        ]
        if target_recs:
            avg_theory = sum(float(r.theory_score) for r, _ in target_recs) / len(target_recs)
            avg_mcq = sum(float(r.mcq_score) for r, _ in target_recs) / len(target_recs)
            avg_cod = sum(float(r.coding_score) for r, _ in target_recs) / len(target_recs)
            avg_tot = sum(float(r.total_percent) for r, _ in target_recs) / len(target_recs)
            sections.append(
                f"Current {lang_display.get(effective_lang, effective_lang)} Mastery: "
                f"{avg_tot:.0f}% (theory {avg_theory:.0f}/30, MCQ {avg_mcq:.0f}, coding {avg_cod:.0f})."
            )

    # 2. Known Mistakes to Watch For
    mistake_stmt = select(RecurringMistakeRecord).where(
        RecurringMistakeRecord.student_id == student_id,
        RecurringMistakeRecord.resolved_at.is_(None),
    )
    if effective_lang in ("python", "cpp", "java"):
        mistake_stmt = mistake_stmt.where(
            or_(
                RecurringMistakeRecord.language_slug == effective_lang,
                RecurringMistakeRecord.language_slug.is_(None),
            )
        )
    mistakes = list(
        db.execute(
            mistake_stmt.order_by(
                RecurringMistakeRecord.occurrence_count.desc(),
                RecurringMistakeRecord.last_seen_at.desc(),
            ).limit(3)
        ).scalars()
    )
    if mistakes:
        mistake_parts = [
            f"{m.mistake_key} ({m.language_slug or 'general'}, {m.occurrence_count}x): {m.description[:75]}"
            for m in mistakes
        ]
        sections.append(f"Known Mistakes to Watch For: {'; '.join(mistake_parts)}.")

    # 3. Prerequisite Check
    if resolved_topic_slug:
        try:
            readiness = resolve_topic_readiness(db, student_id=student_id, topic_slug=resolved_topic_slug)
            resolved_set = resolved_prerequisite_slugs or set()
            unmet = [
                it
                for it in readiness.prerequisites
                if it.is_blocker and it.topic_slug not in resolved_set
            ]
            if not unmet:
                unmet = [
                    it
                    for it in readiness.prerequisites
                    if it.readiness_state in ("unknown", "insufficient_evidence")
                    and it.topic_slug not in resolved_set
                ]
            if unmet and not bridge_injected:
                names = ", ".join(it.topic_title for it in unmet[:3])
                sections.append(
                    f"Prerequisite Check: Unmet prerequisite(s) for {readiness.topic_title}: {names}. "
                    f'Start your reply with a short 2-line italicized note naming the missing prerequisite(s) and asking '
                    f'"Would you like to quickly cover [prerequisite] first, or continue directly with [topic]?" '
                    f"before giving a helpful starting overview."
                )
        except TopicNotFoundError:
            pass
    else:
        known_items: list[str] = []
        seen_known: set[str] = set()
        for rec, concept in mastery_rows:
            if rec.mastery_state in ("developing", "proficient", "mastered") or rec.evidence_count > 0:
                tag = f"{concept.title} ({rec.language_slug or 'conceptual'})"
                if tag not in seen_known:
                    seen_known.add(tag)
                    known_items.append(tag)
            if len(known_items) >= 4:
                break
        if len(known_items) < 4:
            for conv in recent_convs:
                tag = conv.title[:40]
                if tag not in seen_known:
                    seen_known.add(tag)
                    known_items.append(tag)
                if len(known_items) >= 4:
                    break
        known_summary = ", ".join(known_items) if known_items else "none yet"
        sections.append(
            f"Prerequisite Check: Recorded prior topics/concepts: {known_summary}. "
            "If the student asks for an advanced topic whose foundational prerequisites are absent, "
            'start with a short 2-line italicized note naming the missing prerequisite(s) and asking '
            '"Would you like to quickly cover [prerequisite] first, or continue directly with [topic]?" '
            "before giving a helpful starting overview."
        )

    combined = "\n".join(sections)
    if len(combined) > 1100:
        combined = combined[:1097].rstrip() + "..."
    return combined


def estimate_tokens_conservative(text: str, *, chars_per_token: float = 3.2) -> int:
    if not text:
        return 0
    return math.ceil(len(text) / chars_per_token)


def trim_chat_history_for_context(
    system_prompt: str,
    history_messages: Sequence,
    latest_user_message,
    *,
    num_ctx: int = 8192,
    chars_per_token: float = 3.2,
    reserved_output_tokens: int = 1024,
) -> list:
    """Preserve system_prompt + full latest_user_message (up to 16k chars), trimming oldest history to fit num_ctx."""
    from app.services.llm_provider import LLMChatMessage

    budget = max(0, (num_ctx - reserved_output_tokens) - estimate_tokens_conservative(system_prompt, chars_per_token=chars_per_token) - estimate_tokens_conservative(latest_user_message.content, chars_per_token=chars_per_token))
    kept_reversed: list = []
    used = 0
    for msg in reversed(history_messages):
        cost = estimate_tokens_conservative(msg.content, chars_per_token=chars_per_token) + 8
        if used + cost > budget:
            break
        kept_reversed.append(msg)
        used += cost
    kept_reversed.reverse()
    return [LLMChatMessage(role="system", content=system_prompt), *kept_reversed, latest_user_message]


def build_deterministic_rolling_summary(
    trimmed_messages: Sequence,
    existing_summary: str | None = None,
    *,
    max_chars: int = 900,
) -> str:
    """Build a compact deterministic summary of trimmed older turns with zero LLM latency."""
    lines: list[str] = []
    if existing_summary and existing_summary.strip():
        lines.append(existing_summary.strip()[:350])

    for msg in trimmed_messages[-8:]:
        role = getattr(msg, "role", "user")
        content = re.sub(r"\s+", " ", str(getattr(msg, "content", "") or "")).strip()
        if not content:
            continue
        prefix = "Student" if role == "user" else "Tutor"
        snippet = content[:130] + ("..." if len(content) > 130 else "")
        lines.append(f"- {prefix}: {snippet}")

    combined = "\n".join(lines).strip()
    if len(combined) > max_chars:
        combined = combined[: max_chars - 3].rstrip() + "..."
    return combined


def trim_chat_history_with_summary(
    system_prompt: str,
    history_messages: Sequence,
    latest_user_message,
    *,
    existing_summary: str | None = None,
    num_ctx: int = 8192,
    chars_per_token: float = 3.2,
    reserved_output_tokens: int = 1024,
) -> tuple[list, list, str | None]:
    """Trim history to fit num_ctx and inject a rolling summary whenever older turns are trimmed."""
    effective_reserved = min(max(256, reserved_output_tokens), 2048)
    raw_trimmed = trim_chat_history_for_context(
        system_prompt,
        history_messages,
        latest_user_message,
        num_ctx=num_ctx,
        chars_per_token=chars_per_token,
        reserved_output_tokens=effective_reserved,
    )
    kept_count = max(0, len(raw_trimmed) - 2)
    trimmed_older = list(history_messages[: max(0, len(history_messages) - kept_count)])

    effective_summary: str | None = None
    if trimmed_older:
        effective_summary = (
            existing_summary.strip()
            if existing_summary and existing_summary.strip()
            else build_deterministic_rolling_summary(trimmed_older)
        )
    elif existing_summary and existing_summary.strip() and len(history_messages) >= 8:
        effective_summary = existing_summary.strip()

    if not effective_summary:
        return raw_trimmed, trimmed_older, None

    augmented_system = f"{system_prompt}\n\nEarlier Conversation Summary:\n{effective_summary}"
    final_messages = trim_chat_history_for_context(
        augmented_system,
        history_messages,
        latest_user_message,
        num_ctx=num_ctx,
        chars_per_token=chars_per_token,
        reserved_output_tokens=effective_reserved,
    )
    final_kept_count = max(0, len(final_messages) - 2)
    final_trimmed_older = list(history_messages[: max(0, len(history_messages) - final_kept_count)])
    return final_messages, final_trimmed_older, effective_summary
