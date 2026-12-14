import json
import re
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.session import get_db, transaction_scope
from app.models.ai_tutor import GENERAL_CATEGORIES
from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    LearningObjective,
    ProgrammingLanguage,
    Subject,
    Subtopic,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.repositories.student_repo import get_local_student
from app.schemas.curriculum import (
    ConceptDetail,
    CurriculumFilterOptionsResponse,
    CurriculumProgressSummary,
    FilterLanguageOption,
    FilterSubtopicOption,
    FilterTopicOption,
    LanguageSummary,
    LearningObjectiveDetail,
    PrerequisiteDetail,
    PublishedContentDetail,
    SubjectSummary,
    SubtopicDetail,
    TopicCompletionStatus,
    TopicDetailResponse,
    TopicSummary,
    UnifiedSubtopicOption,
    UnifiedTopicOption,
)
from app.schemas.prerequisite import TopicReadinessResponse
from app.services.prerequisite_readiness import (
    TopicNotFoundError,
    resolve_topic_readiness,
)

router = APIRouter(prefix="/api/curriculum", tags=["curriculum"])

ELIGIBLE_CANONICAL_SOURCES = ("curated", "imported", "ai_reviewed")


@router.get("/subjects", response_model=list[SubjectSummary])
def list_subjects(db: Session = Depends(get_db)) -> list[SubjectSummary]:
    rows = db.execute(
        select(Subject).where(Subject.is_active.is_(True)).order_by(Subject.sort_order, Subject.slug)
    ).scalars().all()
    return [SubjectSummary.model_validate(r) for r in rows]


@router.get("/languages", response_model=list[LanguageSummary])
def list_languages(db: Session = Depends(get_db)) -> list[LanguageSummary]:
    rows = db.execute(
        select(ProgrammingLanguage)
        .where(ProgrammingLanguage.is_active.is_(True))
        .order_by(ProgrammingLanguage.sort_order, ProgrammingLanguage.slug)
    ).scalars().all()
    return [LanguageSummary.model_validate(r) for r in rows]


@router.get("/topics", response_model=list[TopicSummary])
def list_topics(
    subject_slug: str | None = Query(default=None),
    language_slug: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TopicSummary]:
    stmt = select(Topic).where(Topic.is_active.is_(True))

    if subject_slug is not None:
        subj = db.execute(
            select(Subject).where(Subject.slug == subject_slug, Subject.is_active.is_(True))
        ).scalar_one_or_none()
        if subj is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found.")
        stmt = stmt.where(Topic.subject_id == subj.id)

    if language_slug is not None:
        lang = db.execute(
            select(ProgrammingLanguage).where(
                ProgrammingLanguage.slug == language_slug,
                ProgrammingLanguage.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if lang is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Programming language not found.")
        stmt = stmt.where(or_(Topic.language_id == lang.id, Topic.language_id.is_(None)))

    topics = db.execute(stmt.order_by(Topic.sort_order, Topic.slug)).scalars().all()
    if not topics:
        return []

    topic_ids = [t.id for t in topics]
    lang_map = {
        r.id: r.slug
        for r in db.execute(select(ProgrammingLanguage)).scalars().all()
    }
    sub_counts = dict(
        db.execute(
            select(Subtopic.topic_id, func.count(Subtopic.id))
            .where(Subtopic.topic_id.in_(topic_ids), Subtopic.is_active.is_(True))
            .group_by(Subtopic.topic_id)
        ).all()
    )
    prereq_counts = dict(
        db.execute(
            select(TopicPrerequisite.topic_id, func.count(TopicPrerequisite.id))
            .where(TopicPrerequisite.topic_id.in_(topic_ids))
            .group_by(TopicPrerequisite.topic_id)
        ).all()
    )

    return [
        TopicSummary(
            id=t.id,
            slug=t.slug,
            title=t.title,
            description=t.description,
            difficulty_level=t.difficulty_level,
            sort_order=t.sort_order,
            language_slug=lang_map.get(t.language_id) if t.language_id else None,
            subtopic_count=sub_counts.get(t.id, 0),
            prerequisite_count=prereq_counts.get(t.id, 0),
        )
        for t in topics
    ]


@router.get("/topics/{topic_slug}", response_model=TopicDetailResponse)
def get_topic_detail(topic_slug: str, db: Session = Depends(get_db)) -> TopicDetailResponse:
    topic = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")

    subj = db.execute(select(Subject).where(Subject.id == topic.subject_id)).scalar_one()
    lang_map = {
        r.id: r.slug
        for r in db.execute(select(ProgrammingLanguage)).scalars().all()
    }

    subtopics = db.execute(
        select(Subtopic)
        .where(Subtopic.topic_id == topic.id, Subtopic.is_active.is_(True))
        .order_by(Subtopic.sort_order, Subtopic.slug)
    ).scalars().all()

    concepts = db.execute(
        select(Concept)
        .join(TopicConcept, TopicConcept.concept_id == Concept.id)
        .where(TopicConcept.topic_id == topic.id, Concept.is_active.is_(True))
        .order_by(Concept.slug)
    ).scalars().all()

    objectives = db.execute(
        select(LearningObjective)
        .where(LearningObjective.topic_id == topic.id, LearningObjective.is_active.is_(True))
        .order_by(LearningObjective.sort_order, LearningObjective.slug)
    ).scalars().all()

    prereq_rows = db.execute(
        select(Topic.slug, Topic.title, TopicPrerequisite.strength)
        .join(TopicPrerequisite, TopicPrerequisite.prerequisite_topic_id == Topic.id)
        .where(TopicPrerequisite.topic_id == topic.id, Topic.is_active.is_(True))
        .order_by(Topic.sort_order, Topic.slug)
    ).all()

    concept_ids = [c.id for c in concepts]
    topic_or_concept_filter = (
        or_(ContentItem.topic_id == topic.id, ContentItem.concept_id.in_(concept_ids))
        if concept_ids
        else (ContentItem.topic_id == topic.id)
    )

    content_rows = db.execute(
        select(ContentItem, ContentVersion)
        .join(ContentVersion, ContentItem.current_published_version_id == ContentVersion.id)
        .where(
            topic_or_concept_filter,
            ContentItem.is_active.is_(True),
            ContentItem.content_role == "canonical",
            ContentVersion.status == "published",
            ContentVersion.source_type.in_(ELIGIBLE_CANONICAL_SOURCES),
        )
        .order_by(ContentItem.sort_order, ContentItem.slug)
    ).all()

    return TopicDetailResponse(
        id=topic.id,
        slug=topic.slug,
        title=topic.title,
        description=topic.description,
        difficulty_level=topic.difficulty_level,
        sort_order=topic.sort_order,
        subject_slug=subj.slug,
        language_slug=lang_map.get(topic.language_id) if topic.language_id else None,
        subtopics=[SubtopicDetail.model_validate(s) for s in subtopics],
        concepts=[ConceptDetail.model_validate(c) for c in concepts],
        learning_objectives=[LearningObjectiveDetail.model_validate(o) for o in objectives],
        prerequisites=[
            PrerequisiteDetail(topic_slug=slug, topic_title=title, strength=strength)
            for slug, title, strength in prereq_rows
        ],
        content_items=[
            PublishedContentDetail(
                id=item.id,
                slug=item.slug,
                content_type=item.content_type,
                language_slug=lang_map.get(item.language_id) if item.language_id else None,
                sort_order=item.sort_order,
                version_id=ver.id,
                version_number=ver.version_number,
                title=ver.title,
                body=json.loads(ver.body_json),
                source_type=ver.source_type,
            )
            for item, ver in content_rows
        ],
    )


@router.get("/progress", response_model=CurriculumProgressSummary)
def get_curriculum_progress(db: Session = Depends(get_db)) -> CurriculumProgressSummary:
    total_topics = db.execute(select(func.count(Topic.id)).where(Topic.is_active.is_(True))).scalar_one()
    student = get_local_student(db)
    if student is None:
        return CurriculumProgressSummary(
            total_topics=total_topics,
            completed_count=0,
            completed_topic_slugs=[],
        )
    slugs = list(
        db.execute(
            select(Topic.slug)
            .join(TopicCompletion, TopicCompletion.topic_id == Topic.id)
            .where(TopicCompletion.student_id == student.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order, Topic.slug)
        ).scalars().all()
    )
    return CurriculumProgressSummary(
        total_topics=total_topics,
        completed_count=len(slugs),
        completed_topic_slugs=slugs,
    )


@router.post("/topics/{topic_slug}/complete", response_model=TopicCompletionStatus)
def mark_topic_complete(topic_slug: str, db: Session = Depends(get_db)) -> TopicCompletionStatus:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    topic = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")

    with transaction_scope(db):
        existing = db.execute(
            select(TopicCompletion).where(
                TopicCompletion.student_id == student.id,
                TopicCompletion.topic_id == topic.id,
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = TopicCompletion(student_id=student.id, topic_id=topic.id)
            db.add(existing)
            db.flush()

    return TopicCompletionStatus(
        topic_slug=topic.slug,
        completed=True,
        completed_at=existing.completed_at.isoformat(),
    )


@router.delete("/topics/{topic_slug}/complete", response_model=TopicCompletionStatus)
def undo_topic_complete(topic_slug: str, db: Session = Depends(get_db)) -> TopicCompletionStatus:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    topic = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")

    with transaction_scope(db):
        existing = db.execute(
            select(TopicCompletion).where(
                TopicCompletion.student_id == student.id,
                TopicCompletion.topic_id == topic.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            db.delete(existing)

    return TopicCompletionStatus(topic_slug=topic.slug, completed=False, completed_at=None)


@router.get("/topics/{topic_slug}/readiness", response_model=TopicReadinessResponse)
def get_topic_readiness(topic_slug: str, db: Session = Depends(get_db)) -> TopicReadinessResponse:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    try:
        return resolve_topic_readiness(db, student_id=student.id, topic_slug=topic_slug)
    except TopicNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.") from exc


def _clean_topic_title(title: str) -> str:
    return re.sub(r"\s*\((?:Python|C\+\+|C\+\+ STL|Java(?:\s+25)?)\)\s*$", "", title, flags=re.IGNORECASE).strip() or title


def _norm_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


@router.get("/filter-options", response_model=CurriculumFilterOptionsResponse)
def get_curriculum_filter_options(db: Session = Depends(get_db)) -> CurriculumFilterOptionsResponse:
    target_langs = ("python", "cpp", "java")
    langs = list(
        db.execute(
            select(ProgrammingLanguage)
            .where(ProgrammingLanguage.slug.in_(target_langs), ProgrammingLanguage.is_active.is_(True))
            .order_by(ProgrammingLanguage.sort_order.asc(), ProgrammingLanguage.slug.asc())
        ).scalars()
    )
    lang_by_id = {l.id: l.slug for l in langs}
    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.language_id.in_(list(lang_by_id.keys())), Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars()
    )
    topic_ids = [t.id for t in topics]
    subs_by_topic: dict[str, list[Subtopic]] = {}
    if topic_ids:
        for s in db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id.in_(topic_ids), Subtopic.is_active.is_(True))
            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
        ).scalars():
            subs_by_topic.setdefault(s.topic_id, []).append(s)

    concepts = {
        c.id: c
        for c in db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars()
    }
    topic_concept_links: dict[str, list[str]] = {}
    if topic_ids:
        for tid, cid in db.execute(
            select(TopicConcept.topic_id, TopicConcept.concept_id).where(TopicConcept.topic_id.in_(topic_ids))
        ).all():
            if cid in concepts:
                topic_concept_links.setdefault(tid, []).append(cid)

    # Group topics into unified cross-language topics by primary shared concept or normalized base title
    unified_buckets: dict[str, dict] = {}
    for t in topics:
        t_lang = lang_by_id.get(t.language_id) if t.language_id else None
        if not t_lang:
            continue
        clean_title = _clean_topic_title(t.title)
        cids = topic_concept_links.get(t.id, [])
        primary_concept = concepts[cids[0]] if len(cids) == 1 else None
        if primary_concept is not None:
            bucket_key = f"concept:{primary_concept.slug}"
            bucket_title = primary_concept.title
            bucket_slug = primary_concept.slug
            concept_slug: str | None = primary_concept.slug
        else:
            norm = _norm_key(clean_title)
            bucket_key = f"title:{norm}"
            bucket_title = clean_title
            bucket_slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-") or t.slug
            concept_slug = concepts[cids[0]].slug if cids else None

        bucket = unified_buckets.setdefault(
            bucket_key,
            {
                "concept_slug": concept_slug,
                "slug": bucket_slug,
                "title": bucket_title,
                "stage": t.stage,
                "sort_order": t.sort_order,
                "language_topic_slugs": {},
                "sub_buckets": {},
            },
        )
        bucket["language_topic_slugs"][t_lang] = t.slug
        for s in subs_by_topic.get(t.id, []):
            s_key = _norm_key(s.title)
            s_bucket = bucket["sub_buckets"].setdefault(
                s_key,
                {
                    "slug": s.slug,
                    "title": s.title,
                    "language_subtopic_slugs": {},
                },
            )
            s_bucket["language_subtopic_slugs"][t_lang] = s.slug

    unified_topics = [
        UnifiedTopicOption(
            concept_slug=b["concept_slug"],
            slug=b["slug"],
            title=b["title"],
            stage=b["stage"],
            language_topic_slugs=b["language_topic_slugs"],
            subtopics=[
                UnifiedSubtopicOption(
                    slug=sb["slug"],
                    title=sb["title"],
                    language_subtopic_slugs=sb["language_subtopic_slugs"],
                )
                for sb in b["sub_buckets"].values()
            ],
        )
        for b in unified_buckets.values()
    ]

    return CurriculumFilterOptionsResponse(
        languages=[FilterLanguageOption(slug=l.slug, name=l.name) for l in langs],
        topics=[
            FilterTopicOption(
                slug=t.slug,
                title=_clean_topic_title(t.title),
                language_slug=lang_by_id[t.language_id],  # type: ignore[index]
                stage=t.stage,
                subtopics=[
                    FilterSubtopicOption(
                        slug=s.slug,
                        title=s.title,
                        mcq_weight=int(s.mcq_weight),
                        coding_weight=int(s.coding_weight),
                    )
                    for s in subs_by_topic.get(t.id, [])
                ],
            )
            for t in topics
            if t.language_id in lang_by_id
        ],
        unified_topics=unified_topics,
        general_categories=list(GENERAL_CATEGORIES),
    )
