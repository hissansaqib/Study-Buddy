import json
from dataclasses import dataclass
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    LearningObjective,
    ProgrammingLanguage,
    Subject,
    Subtopic,
    Topic,
    TopicConcept,
    TopicPrerequisite,
)
from app.schemas.curriculum_import import CurriculumImportPackage


class CurriculumImportError(ValueError):
    """Raised when a curriculum import package fails validation or conflicts with immutable versions."""


@dataclass(frozen=True)
class ImportSummary:
    created: int
    unchanged: int
    updated: int
    dry_run: bool


def _check_unique(items: list, attr: str, label: str) -> set[str]:
    seen: set[str] = set()
    for item in items:
        val = getattr(item, attr)
        if val in seen:
            raise CurriculumImportError(f"Duplicate {label}.{attr}: '{val}'")
        seen.add(val)
    return seen


def validate_curriculum_package(pkg: CurriculumImportPackage, db: Session | None = None) -> None:
    subject_slugs = _check_unique(pkg.subjects, "slug", "subject")
    lang_slugs = _check_unique(pkg.languages, "slug", "language")
    concept_slugs = _check_unique(pkg.concepts, "slug", "concept")
    topic_slugs = _check_unique(pkg.topics, "slug", "topic")
    _check_unique(pkg.content_items, "slug", "content_item")

    if db is not None:
        subject_slugs |= set(db.execute(select(Subject.slug)).scalars().all())
        lang_slugs |= set(db.execute(select(ProgrammingLanguage.slug)).scalars().all())
        concept_slugs |= set(db.execute(select(Concept.slug)).scalars().all())
        topic_slugs |= set(db.execute(select(Topic.slug)).scalars().all())

    topic_lang: dict[str, str | None] = {t.slug: t.language_slug for t in pkg.topics}
    if db is not None:
        lang_by_id = {r.id: r.slug for r in db.execute(select(ProgrammingLanguage)).scalars().all()}
        for t in db.execute(select(Topic)).scalars().all():
            topic_lang.setdefault(t.slug, lang_by_id.get(t.language_id) if t.language_id else None)

    obj_slugs_by_topic: dict[str, set[str]] = {}
    for t in pkg.topics:
        if t.subject_slug not in subject_slugs:
            raise CurriculumImportError(f"Topic '{t.slug}' references unknown subject '{t.subject_slug}'")
        if t.language_slug is not None and t.language_slug not in lang_slugs:
            raise CurriculumImportError(f"Topic '{t.slug}' references unknown language '{t.language_slug}'")
        _check_unique(t.subtopics, "slug", f"topic[{t.slug}].subtopic")
        obj_slugs = _check_unique(t.objectives, "slug", f"topic[{t.slug}].objective")
        obj_slugs_by_topic[t.slug] = obj_slugs
        for cs in t.concept_slugs:
            if cs not in concept_slugs:
                raise CurriculumImportError(f"Topic '{t.slug}' references unknown concept '{cs}'")
        for obj in t.objectives:
            if obj.concept_slug is not None and obj.concept_slug not in concept_slugs:
                raise CurriculumImportError(f"Objective '{obj.slug}' references unknown concept '{obj.concept_slug}'")
        for p in t.prerequisites:
            if p.topic_slug == t.slug:
                raise CurriculumImportError(f"Topic '{t.slug}' cannot have a self-prerequisite")
            if p.topic_slug not in topic_slugs:
                raise CurriculumImportError(f"Topic '{t.slug}' references unknown prerequisite '{p.topic_slug}'")
            p_lang = topic_lang.get(p.topic_slug)
            if t.language_slug is not None and p_lang is not None and t.language_slug != p_lang:
                raise CurriculumImportError(
                    f"Topic '{t.slug}' ({t.language_slug}) cannot depend on '{p.topic_slug}' ({p_lang})"
                )

    # Cycle detection (DFS 3-color)
    adj: dict[str, list[str]] = {t.slug: [p.topic_slug for p in t.prerequisites] for t in pkg.topics}
    state: dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=visited

    def dfs(node: str) -> None:
        state[node] = 1
        for nxt in adj.get(node, []):
            if state.get(nxt) == 1:
                raise CurriculumImportError(f"Prerequisite cycle detected involving '{node}' -> '{nxt}'")
            if state.get(nxt, 0) == 0:
                dfs(nxt)
        state[node] = 2

    for slug in adj:
        if state.get(slug, 0) == 0:
            dfs(slug)

    for ci in pkg.content_items:
        if ci.topic_slug is not None and ci.topic_slug not in topic_slugs:
            raise CurriculumImportError(f"ContentItem '{ci.slug}' references unknown topic '{ci.topic_slug}'")
        if ci.concept_slug is not None and ci.concept_slug not in concept_slugs:
            raise CurriculumImportError(f"ContentItem '{ci.slug}' references unknown concept '{ci.concept_slug}'")
        if ci.language_slug is not None and ci.language_slug not in lang_slugs:
            raise CurriculumImportError(f"ContentItem '{ci.slug}' references unknown language '{ci.language_slug}'")
        if ci.learning_objective_slug is not None and ci.topic_slug is not None:
            known_objs = obj_slugs_by_topic.get(ci.topic_slug, set())
            if db is not None:
                t_row = db.execute(select(Topic).where(Topic.slug == ci.topic_slug)).scalar_one_or_none()
                if t_row is not None:
                    known_objs = known_objs | set(
                        db.execute(
                            select(LearningObjective.slug).where(LearningObjective.topic_id == t_row.id)
                        ).scalars().all()
                    )
            if ci.learning_objective_slug not in known_objs:
                raise CurriculumImportError(
                    f"ContentItem '{ci.slug}' references unknown objective '{ci.learning_objective_slug}'"
                )
        if ci.content_role == "canonical" and ci.version.status == "published" and ci.version.source_type == "ai_generated":
            raise CurriculumImportError(
                f"ContentItem '{ci.slug}' cannot publish unreviewed 'ai_generated' content as canonical"
            )


def import_curriculum(
    db: Session,
    pkg: CurriculumImportPackage,
    *,
    dry_run: bool = False,
) -> ImportSummary:
    validate_curriculum_package(pkg, db=db)

    if dry_run:
        return ImportSummary(created=0, unchanged=0, updated=0, dry_run=True)

    created = 0
    unchanged = 0
    updated = 0

    with transaction_scope(db):
        subj_map: dict[str, Subject] = {
            r.slug: r for r in db.execute(select(Subject)).scalars().all()
        }
        for s in pkg.subjects:
            existing = subj_map.get(s.slug)
            if existing is None:
                existing = Subject(slug=s.slug, title=s.title, description=s.description, sort_order=s.sort_order)
                db.add(existing)
                db.flush()
                subj_map[s.slug] = existing
                created += 1
            elif (existing.title, existing.description, existing.sort_order) != (s.title, s.description, s.sort_order):
                existing.title, existing.description, existing.sort_order = s.title, s.description, s.sort_order
                updated += 1
            else:
                unchanged += 1

        lang_map: dict[str, ProgrammingLanguage] = {
            r.slug: r for r in db.execute(select(ProgrammingLanguage)).scalars().all()
        }
        for l in pkg.languages:
            existing = lang_map.get(l.slug)
            if existing is None:
                existing = ProgrammingLanguage(slug=l.slug, name=l.name, sort_order=l.sort_order)
                db.add(existing)
                db.flush()
                lang_map[l.slug] = existing
                created += 1
            elif (existing.name, existing.sort_order) != (l.name, l.sort_order):
                existing.name, existing.sort_order = l.name, l.sort_order
                updated += 1
            else:
                unchanged += 1

        concept_map: dict[str, Concept] = {
            r.slug: r for r in db.execute(select(Concept)).scalars().all()
        }
        for c in pkg.concepts:
            existing = concept_map.get(c.slug)
            if existing is None:
                existing = Concept(slug=c.slug, title=c.title, description=c.description)
                db.add(existing)
                db.flush()
                concept_map[c.slug] = existing
                created += 1
            elif (existing.title, existing.description) != (c.title, c.description):
                existing.title, existing.description = c.title, c.description
                updated += 1
            else:
                unchanged += 1

        topic_map: dict[str, Topic] = {
            r.slug: r for r in db.execute(select(Topic)).scalars().all()
        }
        for t in pkg.topics:
            subj = subj_map[t.subject_slug]
            lang_id = lang_map[t.language_slug].id if t.language_slug else None
            existing = topic_map.get(t.slug)
            if existing is None:
                existing = Topic(
                    subject_id=subj.id,
                    language_id=lang_id,
                    slug=t.slug,
                    title=t.title,
                    description=t.description,
                    difficulty_level=t.difficulty_level,
                    sort_order=t.sort_order,
                )
                db.add(existing)
                db.flush()
                topic_map[t.slug] = existing
                created += 1
            elif (
                existing.subject_id,
                existing.language_id,
                existing.title,
                existing.description,
                existing.difficulty_level,
                existing.sort_order,
            ) != (subj.id, lang_id, t.title, t.description, t.difficulty_level, t.sort_order):
                existing.subject_id = subj.id
                existing.language_id = lang_id
                existing.title = t.title
                existing.description = t.description
                existing.difficulty_level = t.difficulty_level
                existing.sort_order = t.sort_order
                updated += 1
            else:
                unchanged += 1

            for sub in t.subtopics:
                sub_row = db.execute(
                    select(Subtopic).where(Subtopic.topic_id == existing.id, Subtopic.slug == sub.slug)
                ).scalar_one_or_none()
                if sub_row is None:
                    db.add(Subtopic(topic_id=existing.id, slug=sub.slug, title=sub.title, sort_order=sub.sort_order))
                    db.flush()
                    created += 1
                elif (sub_row.title, sub_row.sort_order) != (sub.title, sub.sort_order):
                    sub_row.title, sub_row.sort_order = sub.title, sub.sort_order
                    updated += 1
                else:
                    unchanged += 1

            for cs in t.concept_slugs:
                c_row = concept_map[cs]
                tc = db.execute(
                    select(TopicConcept).where(TopicConcept.topic_id == existing.id, TopicConcept.concept_id == c_row.id)
                ).scalar_one_or_none()
                if tc is None:
                    db.add(TopicConcept(topic_id=existing.id, concept_id=c_row.id))
                    db.flush()
                    created += 1
                else:
                    unchanged += 1

            for obj in t.objectives:
                c_id = concept_map[obj.concept_slug].id if obj.concept_slug else None
                obj_row = db.execute(
                    select(LearningObjective).where(
                        LearningObjective.topic_id == existing.id,
                        LearningObjective.slug == obj.slug,
                    )
                ).scalar_one_or_none()
                if obj_row is None:
                    db.add(
                        LearningObjective(
                            topic_id=existing.id,
                            concept_id=c_id,
                            slug=obj.slug,
                            title=obj.title,
                            description=obj.description,
                            objective_kind=obj.objective_kind,
                            sort_order=obj.sort_order,
                        )
                    )
                    db.flush()
                    created += 1
                elif (obj_row.title, obj_row.description, obj_row.objective_kind, obj_row.concept_id, obj_row.sort_order) != (
                    obj.title,
                    obj.description,
                    obj.objective_kind,
                    c_id,
                    obj.sort_order,
                ):
                    obj_row.title = obj.title
                    obj_row.description = obj.description
                    obj_row.objective_kind = obj.objective_kind
                    obj_row.concept_id = c_id
                    obj_row.sort_order = obj.sort_order
                    updated += 1
                else:
                    unchanged += 1

        for t in pkg.topics:
            t_row = topic_map[t.slug]
            for p in t.prerequisites:
                p_row = topic_map[p.topic_slug]
                tp = db.execute(
                    select(TopicPrerequisite).where(
                        TopicPrerequisite.topic_id == t_row.id,
                        TopicPrerequisite.prerequisite_topic_id == p_row.id,
                    )
                ).scalar_one_or_none()
                if tp is None:
                    db.add(
                        TopicPrerequisite(
                            topic_id=t_row.id,
                            prerequisite_topic_id=p_row.id,
                            strength=p.strength,
                        )
                    )
                    db.flush()
                    created += 1
                elif tp.strength != p.strength:
                    tp.strength = p.strength
                    updated += 1
                else:
                    unchanged += 1

        for ci in pkg.content_items:
            t_id = topic_map[ci.topic_slug].id if ci.topic_slug else None
            c_id = concept_map[ci.concept_slug].id if ci.concept_slug else None
            l_id = lang_map[ci.language_slug].id if ci.language_slug else None
            obj_id = None
            if ci.learning_objective_slug and t_id:
                obj_row = db.execute(
                    select(LearningObjective).where(
                        LearningObjective.topic_id == t_id,
                        LearningObjective.slug == ci.learning_objective_slug,
                    )
                ).scalar_one()
                obj_id = obj_row.id

            item = db.execute(select(ContentItem).where(ContentItem.slug == ci.slug)).scalar_one_or_none()
            if item is None:
                item = ContentItem(
                    slug=ci.slug,
                    content_type=ci.content_type,
                    content_role=ci.content_role,
                    topic_id=t_id,
                    concept_id=c_id,
                    learning_objective_id=obj_id,
                    language_id=l_id,
                    sort_order=ci.sort_order,
                )
                db.add(item)
                db.flush()
                created += 1

            v = ci.version
            body_str = json.dumps(v.body, sort_keys=True)
            ver = db.execute(
                select(ContentVersion).where(
                    ContentVersion.content_item_id == item.id,
                    ContentVersion.version_number == v.version_number,
                )
            ).scalar_one_or_none()

            if ver is not None:
                existing_body = json.dumps(json.loads(ver.body_json), sort_keys=True)
                if ver.title == v.title and existing_body == body_str:
                    unchanged += 1
                    continue
                raise CurriculumImportError(
                    f"ContentItem '{ci.slug}' version {v.version_number} is immutable and cannot be modified in place; bump version_number."
                )

            new_ver = ContentVersion(
                content_item_id=item.id,
                version_number=v.version_number,
                title=v.title,
                body_json=body_str,
                status=v.status,
                source_type=v.source_type,
                creator_type=v.creator_type,
                review_decision=v.review_decision,
                model_identifier=v.model_identifier,
            )
            db.add(new_ver)
            db.flush()
            if ci.content_role == "canonical" and v.status == "published":
                if item.current_published_version_id is not None:
                    old_ver = db.execute(
                        select(ContentVersion).where(ContentVersion.id == item.current_published_version_id)
                    ).scalar_one_or_none()
                    if old_ver is not None and old_ver.status == "published":
                        old_ver.status = "superseded"
                item.current_published_version_id = new_ver.id
                updated += 1
            else:
                created += 1

    return ImportSummary(created=created, unchanged=unchanged, updated=updated, dry_run=False)
