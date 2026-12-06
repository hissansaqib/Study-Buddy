import json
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


def _get_or_create_subject(db: Session, slug: str, title: str, description: str, sort_order: int) -> Subject:
    obj = db.execute(select(Subject).where(Subject.slug == slug)).scalar_one_or_none()
    if obj is None:
        obj = Subject(slug=slug, title=title, description=description, sort_order=sort_order)
        db.add(obj)
        db.flush()
    return obj


def _get_or_create_language(db: Session, slug: str, name: str, sort_order: int) -> ProgrammingLanguage:
    obj = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == slug)).scalar_one_or_none()
    if obj is None:
        obj = ProgrammingLanguage(slug=slug, name=name, sort_order=sort_order)
        db.add(obj)
        db.flush()
    return obj


def _get_or_create_topic(
    db: Session,
    *,
    subject_id: str,
    language_id: str | None,
    slug: str,
    title: str,
    description: str,
    difficulty_level: str,
    sort_order: int,
) -> Topic:
    obj = db.execute(select(Topic).where(Topic.slug == slug)).scalar_one_or_none()
    if obj is None:
        obj = Topic(
            subject_id=subject_id,
            language_id=language_id,
            slug=slug,
            title=title,
            description=description,
            difficulty_level=difficulty_level,
            sort_order=sort_order,
        )
        db.add(obj)
        db.flush()
    return obj


def _get_or_create_subtopic(db: Session, topic_id: str, slug: str, title: str, sort_order: int) -> Subtopic:
    obj = db.execute(
        select(Subtopic).where(Subtopic.topic_id == topic_id, Subtopic.slug == slug)
    ).scalar_one_or_none()
    if obj is None:
        obj = Subtopic(topic_id=topic_id, slug=slug, title=title, sort_order=sort_order)
        db.add(obj)
        db.flush()
    return obj


def _get_or_create_concept(db: Session, slug: str, title: str, description: str) -> Concept:
    obj = db.execute(select(Concept).where(Concept.slug == slug)).scalar_one_or_none()
    if obj is None:
        obj = Concept(slug=slug, title=title, description=description)
        db.add(obj)
        db.flush()
    return obj


def _link_topic_concept(db: Session, topic_id: str, concept_id: str) -> None:
    obj = db.execute(
        select(TopicConcept).where(TopicConcept.topic_id == topic_id, TopicConcept.concept_id == concept_id)
    ).scalar_one_or_none()
    if obj is None:
        db.add(TopicConcept(topic_id=topic_id, concept_id=concept_id))
        db.flush()


def _get_or_create_objective(
    db: Session,
    *,
    topic_id: str,
    concept_id: str | None,
    slug: str,
    title: str,
    objective_kind: str,
    sort_order: int,
) -> LearningObjective:
    obj = db.execute(
        select(LearningObjective).where(LearningObjective.topic_id == topic_id, LearningObjective.slug == slug)
    ).scalar_one_or_none()
    if obj is None:
        obj = LearningObjective(
            topic_id=topic_id,
            concept_id=concept_id,
            slug=slug,
            title=title,
            objective_kind=objective_kind,
            sort_order=sort_order,
        )
        db.add(obj)
        db.flush()
    return obj


def _link_prerequisite(db: Session, topic_id: str, prereq_id: str, strength: str) -> None:
    obj = db.execute(
        select(TopicPrerequisite).where(
            TopicPrerequisite.topic_id == topic_id,
            TopicPrerequisite.prerequisite_topic_id == prereq_id,
        )
    ).scalar_one_or_none()
    if obj is None:
        db.add(TopicPrerequisite(topic_id=topic_id, prerequisite_topic_id=prereq_id, strength=strength))
        db.flush()


def _get_or_create_canonical_content(
    db: Session,
    *,
    slug: str,
    content_type: str,
    title: str,
    payload: dict,
    topic_id: str | None = None,
    concept_id: str | None = None,
    learning_objective_id: str | None = None,
    language_id: str | None = None,
    sort_order: int = 1,
) -> ContentItem:
    item = db.execute(select(ContentItem).where(ContentItem.slug == slug)).scalar_one_or_none()
    if item is not None:
        return item

    item = ContentItem(
        slug=slug,
        content_type=content_type,
        topic_id=topic_id,
        concept_id=concept_id,
        learning_objective_id=learning_objective_id,
        language_id=language_id,
        content_role="canonical",
        sort_order=sort_order,
    )
    db.add(item)
    db.flush()

    v1 = ContentVersion(
        content_item_id=item.id,
        version_number=1,
        title=title,
        body_json=json.dumps(payload),
        status="published",
        source_type="curated",
        creator_type="human",
        review_decision="not_required",
    )
    db.add(v1)
    db.flush()
    item.current_published_version_id = v1.id
    db.flush()
    return item


def seed_representative_curriculum(db: Session) -> None:
    """Idempotently seed a small representative C++ and Python curriculum."""
    with transaction_scope(db):
        subj = _get_or_create_subject(
            db,
            "programming-fundamentals",
            "Programming Fundamentals",
            "Core programming concepts across C++ and Python.",
            1,
        )
        cpp = _get_or_create_language(db, "cpp", "C++", 1)
        py = _get_or_create_language(db, "python", "Python", 2)

        t_decomp = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=None,
            slug="problem-decomposition",
            title="Problem Decomposition",
            description="Breaking problems into smaller steps.",
            difficulty_level="beginner",
            sort_order=1,
        )
        _get_or_create_subtopic(db, t_decomp.id, "breaking-down-problems", "Breaking Down Problems", 1)

        t_cpp_vars = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=cpp.id,
            slug="cpp-variables-and-types",
            title="Variables & Types (C++)",
            description="Static types, const, and auto in C++.",
            difficulty_level="beginner",
            sort_order=1,
        )
        _get_or_create_subtopic(db, t_cpp_vars.id, "cpp-primitive-types", "Primitive Types & Sizes", 1)
        _get_or_create_subtopic(db, t_cpp_vars.id, "cpp-const-and-auto", "const and auto", 2)

        t_py_vars = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=py.id,
            slug="python-variables-and-types",
            title="Variables & Types (Python)",
            description="Dynamic typing and type hints in Python.",
            difficulty_level="beginner",
            sort_order=1,
        )
        _get_or_create_subtopic(db, t_py_vars.id, "python-dynamic-typing", "Dynamic Typing & References", 1)
        _get_or_create_subtopic(db, t_py_vars.id, "python-type-hints", "Type Hints", 2)

        t_cpp_cf = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=cpp.id,
            slug="cpp-control-flow",
            title="Control Flow (C++)",
            description="Conditionals and loops in C++.",
            difficulty_level="beginner",
            sort_order=2,
        )
        _get_or_create_subtopic(db, t_cpp_cf.id, "cpp-conditionals-and-loops", "Conditionals & Loops", 1)

        t_py_cf = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=py.id,
            slug="python-control-flow",
            title="Control Flow (Python)",
            description="Conditionals and loops in Python.",
            difficulty_level="beginner",
            sort_order=2,
        )
        _get_or_create_subtopic(db, t_py_cf.id, "python-conditionals-and-loops", "Conditionals & Loops", 1)

        t_cpp_mem = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=cpp.id,
            slug="cpp-pointers-and-memory",
            title="Pointers & Memory (C++)",
            description="Addresses, pointers, and manual memory.",
            difficulty_level="intermediate",
            sort_order=3,
        )
        _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=py.id,
            slug="python-list-comprehensions",
            title="List Comprehensions (Python)",
            description="Concise list construction in Python.",
            difficulty_level="intermediate",
            sort_order=3,
        )

        c_vars = _get_or_create_concept(
            db,
            "concept-variables-and-data-types",
            "Variables and Data Types",
            "Named storage and value representations.",
        )
        c_cf = _get_or_create_concept(
            db,
            "concept-control-flow",
            "Control Flow",
            "Branching and iteration.",
        )
        c_mem = _get_or_create_concept(
            db,
            "concept-manual-memory-management",
            "Manual Memory Management",
            "Explicit memory allocation and lifetime.",
        )

        _link_topic_concept(db, t_cpp_vars.id, c_vars.id)
        _link_topic_concept(db, t_py_vars.id, c_vars.id)
        _link_topic_concept(db, t_cpp_cf.id, c_cf.id)
        _link_topic_concept(db, t_py_cf.id, c_cf.id)
        _link_topic_concept(db, t_cpp_mem.id, c_mem.id)

        _get_or_create_objective(
            db,
            topic_id=t_cpp_vars.id,
            concept_id=c_vars.id,
            slug="obj-vars-conceptual",
            title="Explain what a variable stores in memory",
            objective_kind="conceptual",
            sort_order=1,
        )
        obj_cpp_syn = _get_or_create_objective(
            db,
            topic_id=t_cpp_vars.id,
            concept_id=c_vars.id,
            slug="obj-cpp-declare-primitive-vars",
            title="Declare primitive and const variables in C++",
            objective_kind="syntax",
            sort_order=2,
        )
        _get_or_create_objective(
            db,
            topic_id=t_py_vars.id,
            concept_id=c_vars.id,
            slug="obj-python-assign-vars",
            title="Assign variables and add type hints in Python",
            objective_kind="coding",
            sort_order=1,
        )

        _link_prerequisite(db, t_cpp_vars.id, t_decomp.id, "advisory")
        _link_prerequisite(db, t_cpp_cf.id, t_cpp_vars.id, "mandatory")
        _link_prerequisite(db, t_py_cf.id, t_py_vars.id, "mandatory")
        _link_prerequisite(db, t_cpp_mem.id, t_cpp_vars.id, "mandatory")

        _get_or_create_canonical_content(
            db,
            slug="lecture-variables-neutral",
            content_type="lecture_section",
            title="What Is a Variable?",
            payload={"markdown": "A variable binds a name to a value."},
            concept_id=c_vars.id,
            sort_order=1,
        )
        _get_or_create_canonical_content(
            db,
            slug="syntax-cpp-variables",
            content_type="syntax_reference",
            title="C++ Variable Declarations",
            payload={"code": "int x = 5;\nconst double pi = 3.14;"},
            topic_id=t_cpp_vars.id,
            language_id=cpp.id,
            sort_order=1,
        )
        _get_or_create_canonical_content(
            db,
            slug="syntax-python-variables",
            content_type="syntax_reference",
            title="Python Variable Assignments",
            payload={"code": "x = 5\npi: float = 3.14"},
            topic_id=t_py_vars.id,
            language_id=py.id,
            sort_order=1,
        )
        _get_or_create_canonical_content(
            db,
            slug="demo-cpp-int-division",
            content_type="code_demonstration",
            title="C++ Integer Division",
            payload={"code": "int a = 5, b = 2;\nstd::cout << (a / b);", "expected_output": "2"},
            topic_id=t_cpp_vars.id,
            language_id=cpp.id,
            sort_order=2,
        )
        _get_or_create_canonical_content(
            db,
            slug="mistake-cpp-uninit-var",
            content_type="common_mistake",
            title="Reading Uninitialized Local Variables",
            payload={"mistake": "int x; std::cout << x;", "correction": "int x = 0;"},
            topic_id=t_cpp_vars.id,
            language_id=cpp.id,
            sort_order=3,
        )
        _get_or_create_canonical_content(
            db,
            slug="question-cpp-int-div",
            content_type="question_item",
            title="Predict Output: 5 / 2 in C++",
            payload={"prompt": "What does `5 / 2` evaluate to in C++?", "answer": "2"},
            topic_id=t_cpp_vars.id,
            learning_objective_id=obj_cpp_syn.id,
            language_id=cpp.id,
            sort_order=4,
        )
        _get_or_create_canonical_content(
            db,
            slug="revision-cpp-variables",
            content_type="revision_asset",
            title="Quick Recap: C++ Variables",
            payload={"summary": "Use explicit types (`int`, `double`), `const` for constants, and initialize before use."},
            topic_id=t_cpp_vars.id,
            language_id=cpp.id,
            sort_order=5,
        )
