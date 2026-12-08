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
        java = _get_or_create_language(db, "java", "Java", 3)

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
        t_py_comp = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=py.id,
            slug="python-list-comprehensions",
            title="List Comprehensions (Python)",
            description="Concise list construction in Python.",
            difficulty_level="intermediate",
            sort_order=3,
        )
        t_java_vars = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=java.id,
            slug="java-variables-and-types",
            title="Variables & Types (Java)",
            description="Primitive types, String, final, and var in Java 25.",
            difficulty_level="beginner",
            sort_order=1,
        )
        _get_or_create_subtopic(db, t_java_vars.id, "java-primitives-and-string", "Primitives & String", 1)
        t_java_cf = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=java.id,
            slug="java-control-flow",
            title="Control Flow (Java)",
            description="Boolean conditions, if/else, and loops in Java 25.",
            difficulty_level="beginner",
            sort_order=2,
        )
        _get_or_create_subtopic(db, t_java_cf.id, "java-conditionals-and-loops", "Conditionals & Loops", 1)
        t_java_methods = _get_or_create_topic(
            db,
            subject_id=subj.id,
            language_id=java.id,
            slug="java-methods-and-classes",
            title="Methods & Classes (Java)",
            description="Static methods, parameter passing, and Main class structure in Java 25.",
            difficulty_level="intermediate",
            sort_order=3,
        )
        _get_or_create_subtopic(db, t_java_methods.id, "java-static-methods", "Static Methods & Entry Point", 1)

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
        _link_topic_concept(db, t_java_vars.id, c_vars.id)
        _link_topic_concept(db, t_java_cf.id, c_cf.id)

        _link_prerequisite(db, t_java_vars.id, t_decomp.id, "recommended")
        _link_prerequisite(db, t_java_cf.id, t_java_vars.id, "required")
        _link_prerequisite(db, t_java_methods.id, t_java_cf.id, "required")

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

        # Curated WS-04 Assessment Question Bank (MCQs & Output Prediction)
        curated_questions = [
            # Problem Decomposition (language-neutral conceptual MCQ)
            (
                "mcq-decomp-subproblems",
                "MCQ: Why Decompose a Problem?",
                {
                    "question_kind": "mcq",
                    "prompt": "What is the primary benefit of breaking a programming problem into smaller subproblems before writing code?",
                    "options": [
                        "Each smaller part can be reasoned about, implemented, and tested independently.",
                        "It guarantees the program will run in O(1) time complexity.",
                        "It removes the need to handle invalid inputs or edge cases.",
                        "It forces the compiler to inline every function automatically.",
                    ],
                    "correct_option_index": 0,
                    "explanation": "Decomposition reduces cognitive load and lets you verify each subproblem independently before combining them.",
                    "misconception_note": "Decomposition improves clarity and testability; it does not automatically change asymptotic time complexity.",
                    "difficulty_level": "beginner",
                },
                t_decomp.id,
                None,
                None,
                10,
            ),
            # Python Variables & Types
            (
                "mcq-py-vars-rebind",
                "MCQ: Python Variable Rebinding",
                {
                    "question_kind": "mcq",
                    "prompt": "In Python, what happens when you execute `x = 10` followed by `x = 'ten'`?",
                    "options": [
                        "A TypeError is raised because `x` was already bound to an integer.",
                        "The name `x` is rebound to a `str` object `'ten'`.",
                        "The integer `10` in memory is mutated into `'ten'`.",
                        "Python converts `'ten'` into an integer automatically.",
                    ],
                    "correct_option_index": 1,
                    "explanation": "Python variables are name bindings to objects; rebinding `x` points the name to a new `str` object.",
                    "misconception_note": "Dynamic typing attaches types to runtime objects rather than fixing a variable name's type at compile time.",
                    "difficulty_level": "beginner",
                },
                t_py_vars.id,
                c_vars.id,
                py.id,
                11,
            ),
            (
                "mcq-py-vars-type-hints",
                "MCQ: Python Type Hints at Runtime",
                {
                    "question_kind": "mcq",
                    "prompt": "How does standard CPython treat type annotations such as `count: int = 5` at runtime?",
                    "options": [
                        "It rejects assigning a string to `count` later with a CompileError.",
                        "It stores annotations as metadata without enforcing them at runtime.",
                        "It allocates a fixed 32-bit C integer on the stack.",
                        "It strips all type errors during `pip install`.",
                    ],
                    "correct_option_index": 1,
                    "explanation": "Python type hints aid readability and static type checkers (like mypy/pyright) without runtime enforcement by default.",
                    "misconception_note": "Type hints do not turn Python into a statically enforced runtime language.",
                    "difficulty_level": "beginner",
                },
                t_py_vars.id,
                c_vars.id,
                py.id,
                12,
            ),
            (
                "op-py-vars-aliasing",
                "Output Prediction: Python List Aliasing",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Python snippet print?",
                    "code_snippet": "a = [1, 2]\nb = a\nb.append(3)\nprint(len(a), len(b))",
                    "expected_output": "3 3",
                    "explanation": "`b = a` binds both names to the same list object, so mutating through `b` is visible through `a`.",
                    "misconception_note": "Assignment in Python copies a reference to the object, not a deep copy of the list.",
                    "difficulty_level": "beginner",
                },
                t_py_vars.id,
                c_vars.id,
                py.id,
                13,
            ),
            (
                "op-py-vars-int-div",
                "Output Prediction: Python True vs Floor Division",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Python snippet print?",
                    "code_snippet": "a = 5\nb = 2\nprint(a // b, a / b)",
                    "expected_output": "2 2.5",
                    "explanation": "In Python 3, `//` performs floor division (`2`) while `/` always performs float division (`2.5`).",
                    "misconception_note": "Unlike C++ integer division, Python's `/` operator produces a `float` even for two `int` operands.",
                    "difficulty_level": "beginner",
                },
                t_py_vars.id,
                c_vars.id,
                py.id,
                14,
            ),
            # Python Control Flow
            (
                "mcq-py-cf-range",
                "MCQ: Python range() Bounds",
                {
                    "question_kind": "mcq",
                    "prompt": "Which sequence of integers does `list(range(1, 5))` produce in Python?",
                    "options": [
                        "[1, 2, 3, 4, 5]",
                        "[0, 1, 2, 3, 4]",
                        "[1, 2, 3, 4]",
                        "[2, 3, 4, 5]",
                    ],
                    "correct_option_index": 2,
                    "explanation": "`range(start, stop)` includes `start` (`1`) and excludes `stop` (`5`), yielding `1, 2, 3, 4`.",
                    "misconception_note": "Off-by-one confusion often comes from assuming `stop` is inclusive.",
                    "difficulty_level": "beginner",
                },
                t_py_cf.id,
                c_cf.id,
                py.id,
                15,
            ),
            (
                "op-py-cf-loop-sum",
                "Output Prediction: Python Loop Accumulator",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Python loop print?",
                    "code_snippet": "total = 0\nfor i in range(1, 5):\n    if i % 2 == 0:\n        total += i\nprint(total)",
                    "expected_output": "6",
                    "explanation": "`range(1, 5)` yields `1, 2, 3, 4`. Only even values (`2` and `4`) are added, giving `6`.",
                    "misconception_note": "`5` is excluded by `range(1, 5)`.",
                    "difficulty_level": "beginner",
                },
                t_py_cf.id,
                c_cf.id,
                py.id,
                16,
            ),
            # Python List Comprehensions
            (
                "mcq-py-comp-filter",
                "MCQ: List Comprehension Filtering",
                {
                    "question_kind": "mcq",
                    "prompt": "What is the result of `[x * 2 for x in [1, 2, 3, 4] if x > 2]`?",
                    "options": [
                        "[2, 4, 6, 8]",
                        "[6, 8]",
                        "[3, 4]",
                        "[4, 6, 8]",
                    ],
                    "correct_option_index": 1,
                    "explanation": "Only `3` and `4` satisfy `x > 2`, and each is multiplied by `2` to produce `[6, 8]`.",
                    "misconception_note": "The `if` clause filters input elements before the output expression `x * 2` is evaluated.",
                    "difficulty_level": "intermediate",
                },
                t_py_comp.id,
                None,
                py.id,
                17,
            ),
            (
                "op-py-comp-squares",
                "Output Prediction: Python List Comprehension",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Python snippet print?",
                    "code_snippet": "vals = [n * n for n in range(1, 4)]\nprint(vals)",
                    "expected_output": "[1, 4, 9]",
                    "explanation": "`range(1, 4)` produces `1, 2, 3`, and squaring each element yields `[1, 4, 9]`.",
                    "misconception_note": "Remember `range(1, 4)` stops before `4`.",
                    "difficulty_level": "intermediate",
                },
                t_py_comp.id,
                None,
                py.id,
                18,
            ),
            # C++ Variables & Types
            (
                "mcq-cpp-vars-const",
                "MCQ: C++ const Variables",
                {
                    "question_kind": "mcq",
                    "prompt": "What happens if a C++ program attempts to reassign a variable declared as `const int limit = 10;`?",
                    "options": [
                        "The compiler rejects the reassignment with a compile-time error.",
                        "The value silently stays `10` at runtime.",
                        "It triggers a Python-style `TypeError` exception.",
                        "It is allowed once inside a `for` loop.",
                    ],
                    "correct_option_index": 0,
                    "explanation": "`const` enforces immutability at compile time, so any reassignment fails compilation.",
                    "misconception_note": "C++ checks `const` correctness during compilation rather than ignoring it at runtime.",
                    "difficulty_level": "beginner",
                },
                t_cpp_vars.id,
                c_vars.id,
                cpp.id,
                19,
            ),
            (
                "op-cpp-vars-int-div",
                "Output Prediction: C++ Integer Division",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this C++ code print?",
                    "code_snippet": "int a = 7;\nint b = 2;\nstd::cout << (a / b) << \" \" << (a % b);",
                    "expected_output": "3 1",
                    "explanation": "Dividing two `int` values in C++ truncates toward zero (`7 / 2 == 3`), and `%` yields the remainder (`1`).",
                    "misconception_note": "C++ `/` on two `int` operands does not return `3.5`.",
                    "difficulty_level": "beginner",
                },
                t_cpp_vars.id,
                c_vars.id,
                cpp.id,
                20,
            ),
            # C++ Control Flow
            (
                "mcq-cpp-cf-break",
                "MCQ: C++ switch Fallthrough",
                {
                    "question_kind": "mcq",
                    "prompt": "Why is `break;` typically placed at the end of each `case` block in a C++ `switch` statement?",
                    "options": [
                        "Without `break;`, execution falls through into subsequent `case` blocks.",
                        "C++ refuses to compile any `switch` without `break;`.",
                        "`break;` resets the switched variable back to `0`.",
                        "`break;` exits `main()` immediately.",
                    ],
                    "correct_option_index": 0,
                    "explanation": "In C++, `switch` labels are jump targets; omitting `break;` causes control to continue into the next `case`.",
                    "misconception_note": "Unlike `if`/`else if`, `switch` cases do not implicitly stop at the next `case` label.",
                    "difficulty_level": "beginner",
                },
                t_cpp_cf.id,
                c_cf.id,
                cpp.id,
                21,
            ),
            (
                "op-cpp-cf-for-loop",
                "Output Prediction: C++ for Loop",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this C++ loop print?",
                    "code_snippet": "int sum = 0;\nfor (int i = 0; i < 4; ++i) {\n    sum += i;\n}\nstd::cout << sum;",
                    "expected_output": "6",
                    "explanation": "`i` takes values `0, 1, 2, 3` (`i < 4` stops before `4`), so `sum` becomes `0 + 1 + 2 + 3 = 6`.",
                    "misconception_note": "Strict `< 4` excludes `4` from the sum.",
                    "difficulty_level": "beginner",
                },
                t_cpp_cf.id,
                c_cf.id,
                cpp.id,
                22,
            ),
            # C++ Pointers & Memory
            (
                "mcq-cpp-mem-address-of",
                "MCQ: C++ Address-Of & Dereference",
                {
                    "question_kind": "mcq",
                    "prompt": "Given `int x = 42; int* p = &x;`, what does `*p` evaluate to?",
                    "options": [
                        "The memory address of `p` itself.",
                        "The value stored in `x` (`42`).",
                        "A copy of the address of `x` as an integer.",
                        "A null pointer (`nullptr`).",
                    ],
                    "correct_option_index": 1,
                    "explanation": "`&x` obtains the address of `x`, and `*p` dereferences that pointer to access `x`'s value (`42`).",
                    "misconception_note": "`&` takes an address, while unary `*` in an expression dereferences a pointer.",
                    "difficulty_level": "intermediate",
                },
                t_cpp_mem.id,
                c_mem.id,
                cpp.id,
                23,
            ),
            (
                "op-cpp-mem-pointer-write",
                "Output Prediction: C++ Pointer Mutation",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this C++ snippet print?",
                    "code_snippet": "int x = 10;\nint* p = &x;\n*p = 25;\nstd::cout << x;",
                    "expected_output": "25",
                    "explanation": "`p` points to `x`, so assigning `*p = 25` modifies `x` directly to `25`.",
                    "misconception_note": "Writing through `*p` mutates the pointee `x`, not the pointer address.",
                    "difficulty_level": "intermediate",
                },
                t_cpp_mem.id,
                c_mem.id,
                cpp.id,
                24,
            ),
            (
                "mcq-java-vars-types",
                "Java String Equality Check",
                {
                    "question_kind": "mcq",
                    "prompt": "In Java, which expression safely compares the text content of two `String` variables `a` and `b`?",
                    "options": [
                        "`a.equals(b)` (or `Objects.equals(a, b)`)",
                        "`a == b`",
                        "`a === b`",
                        "`String.same(a, b)`",
                    ],
                    "correct_option_index": 0,
                    "explanation": "`==` compares object references in Java, whereas `.equals()` compares string character content.",
                    "misconception_note": "Using `==` on `String` compares memory references rather than characters.",
                    "difficulty_level": "beginner",
                },
                t_java_vars.id,
                c_vars.id,
                java.id,
                25,
            ),
            (
                "mcq-java-cf-boolean",
                "Java Conditional Expression Type",
                {
                    "question_kind": "mcq",
                    "prompt": "What happens if you write `int n = 1; if (n) { ... }` in Java 25?",
                    "options": [
                        "Compile-time error because `if` requires a `boolean` expression",
                        "It executes the branch because `1` is truthy",
                        "It throws a `ClassCastException` at runtime",
                        "It implicitly converts `n` to `n != 0`",
                    ],
                    "correct_option_index": 0,
                    "explanation": "Java requires a `boolean` condition in `if` and `while`; integers do not convert implicitly to `boolean`.",
                    "misconception_note": "Unlike C++, Java does not treat non-zero integers as `true`.",
                    "difficulty_level": "beginner",
                },
                t_java_cf.id,
                c_cf.id,
                java.id,
                26,
            ),
            (
                "mcq-java-methods-static",
                "Java Program Entry Point",
                {
                    "question_kind": "mcq",
                    "prompt": "Which method signature is the standard JVM entry point in `Main.java`?",
                    "options": [
                        "`public static void main(String[] args)`",
                        "`public void start(String args)`",
                        "`static int main()`",
                        "`private static void main()`",
                    ],
                    "correct_option_index": 0,
                    "explanation": "The JVM invokes `public static void main(String[] args)` on the `Main` class.",
                    "misconception_note": "Omitting `public` or `static` prevents the JVM from launching `Main`.",
                    "difficulty_level": "intermediate",
                },
                t_java_methods.id,
                None,
                java.id,
                27,
            ),
            (
                "op-java-vars-division",
                "Output Prediction: Java Integer Division",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Java snippet print?",
                    "code_snippet": "int a = 7;\nint b = 2;\nSystem.out.println(a / b);",
                    "expected_output": "3",
                    "explanation": "Dividing two `int` values in Java performs integer division and truncates the fractional part to `3`.",
                    "misconception_note": "`int / int` in Java returns `int`, not `double`.",
                    "difficulty_level": "beginner",
                },
                t_java_vars.id,
                c_vars.id,
                java.id,
                28,
            ),
            (
                "op-java-cf-loop",
                "Output Prediction: Java for-loop Accumulator",
                {
                    "question_kind": "output_prediction",
                    "prompt": "What exact output does this Java loop print?",
                    "code_snippet": "int sum = 0;\nfor (int i = 1; i <= 4; i++) {\n    if (i % 2 == 0) sum += i;\n}\nSystem.out.println(sum);",
                    "expected_output": "6",
                    "explanation": "The even values in `1..4` are `2` and `4`, so `sum` becomes `2 + 4 = 6`.",
                    "misconception_note": "The loop condition `i <= 4` includes `4`.",
                    "difficulty_level": "beginner",
                },
                t_java_cf.id,
                c_cf.id,
                java.id,
                29,
            ),
        ]
        for q_slug, q_title, q_payload, q_topic_id, q_concept_id, q_lang_id, q_order in curated_questions:
            _get_or_create_canonical_content(
                db,
                slug=q_slug,
                content_type="question_item",
                title=q_title,
                payload=q_payload,
                topic_id=q_topic_id,
                concept_id=q_concept_id,
                language_id=q_lang_id,
                sort_order=q_order,
            )

        # Curated WS-05 Practical Coding Challenges (each with 2 visible + 2 hidden test cases)
        curated_challenges = [
            (
                "challenge-py-vars-sum",
                "Challenge: Sum Two Integers (Python)",
                {
                    "question_kind": "practical",
                    "instructions": "Read two integers from standard input (one per line) and print their sum.",
                    "constraints": "Use integer conversion `int(input())`. Output only the integer sum.",
                    "starter_code": "a = int(input())\nb = int(input())\n# Print the sum of a and b\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "3\n5\n", "expected_stdout": "8", "description": "Positive integers", "is_hidden": False},
                        {"id": "vis-2", "stdin": "-4\n10\n", "expected_stdout": "6", "description": "Negative and positive", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0\n0\n", "expected_stdout": "0", "description": "Zeroes", "is_hidden": True},
                        {"id": "hid-2", "stdin": "-15\n-25\n", "expected_stdout": "-40", "description": "Two negatives", "is_hidden": True},
                    ],
                },
                t_py_vars.id,
                c_vars.id,
                py.id,
                30,
            ),
            (
                "challenge-py-cf-even-sum",
                "Challenge: Sum of Even Numbers up to N (Python)",
                {
                    "question_kind": "practical",
                    "instructions": "Read a non-negative integer N from stdin and print the sum of all even integers from 0 to N inclusive.",
                    "constraints": "0 <= N <= 1000. Print a single integer.",
                    "starter_code": "n = int(input())\ntotal = 0\n# Accumulate even numbers from 0 to n inclusive\nprint(total)\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "6\n", "expected_stdout": "12", "description": "N = 6 (2 + 4 + 6)", "is_hidden": False},
                        {"id": "vis-2", "stdin": "5\n", "expected_stdout": "6", "description": "N = 5 (2 + 4)", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0\n", "expected_stdout": "0", "description": "N = 0 boundary", "is_hidden": True},
                        {"id": "hid-2", "stdin": "10\n", "expected_stdout": "30", "description": "N = 10", "is_hidden": True},
                    ],
                },
                t_py_cf.id,
                c_cf.id,
                py.id,
                31,
            ),
            (
                "challenge-py-comp-squares",
                "Challenge: Squares of Positive Numbers (Python)",
                {
                    "question_kind": "practical",
                    "instructions": "Read space-separated integers from a single line of stdin and print a Python list of squares for strictly positive values (> 0).",
                    "constraints": "Use a list comprehension and print the resulting list.",
                    "starter_code": "nums = [int(x) for x in input().split()]\n# Build squares of strictly positive integers\n",
                    "difficulty_level": "intermediate",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "-2 1 3 0\n", "expected_stdout": "[1, 9]", "description": "Mixed values", "is_hidden": False},
                        {"id": "vis-2", "stdin": "2 4\n", "expected_stdout": "[4, 16]", "description": "All positive", "is_hidden": False},
                        {"id": "hid-1", "stdin": "-5 0 -1\n", "expected_stdout": "[]", "description": "No positive numbers", "is_hidden": True},
                        {"id": "hid-2", "stdin": "5\n", "expected_stdout": "[25]", "description": "Single positive", "is_hidden": True},
                    ],
                },
                t_py_comp.id,
                None,
                py.id,
                32,
            ),
            (
                "challenge-cpp-vars-sum",
                "Challenge: Sum Two Integers (C++)",
                {
                    "question_kind": "practical",
                    "instructions": "Read two `int` values from `std::cin` and print their sum to `std::cout`.",
                    "constraints": "Standard C++20 (`<iostream>`). Print only the integer sum.",
                    "starter_code": "#include <iostream>\n\nint main() {\n    int a = 0, b = 0;\n    std::cin >> a >> b;\n    // Print the sum of a and b\n    return 0;\n}\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "3 5\n", "expected_stdout": "8", "description": "Positive integers", "is_hidden": False},
                        {"id": "vis-2", "stdin": "-4 10\n", "expected_stdout": "6", "description": "Negative and positive", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0 0\n", "expected_stdout": "0", "description": "Zeroes", "is_hidden": True},
                        {"id": "hid-2", "stdin": "-15 -25\n", "expected_stdout": "-40", "description": "Two negatives", "is_hidden": True},
                    ],
                },
                t_cpp_vars.id,
                c_vars.id,
                cpp.id,
                33,
            ),
            (
                "challenge-cpp-cf-even-sum",
                "Challenge: Sum of Even Numbers up to N (C++)",
                {
                    "question_kind": "practical",
                    "instructions": "Read a non-negative integer `n` from `std::cin` and print the sum of all even integers from `0` to `n` inclusive.",
                    "constraints": "0 <= n <= 1000. Print a single integer.",
                    "starter_code": "#include <iostream>\n\nint main() {\n    int n = 0;\n    std::cin >> n;\n    int total = 0;\n    // Accumulate even numbers from 0 to n inclusive\n    std::cout << total;\n    return 0;\n}\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "6\n", "expected_stdout": "12", "description": "n = 6 (2 + 4 + 6)", "is_hidden": False},
                        {"id": "vis-2", "stdin": "5\n", "expected_stdout": "6", "description": "n = 5 (2 + 4)", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0\n", "expected_stdout": "0", "description": "n = 0 boundary", "is_hidden": True},
                        {"id": "hid-2", "stdin": "10\n", "expected_stdout": "30", "description": "n = 10", "is_hidden": True},
                    ],
                },
                t_cpp_cf.id,
                c_cf.id,
                cpp.id,
                34,
            ),
            (
                "challenge-cpp-mem-swap",
                "Challenge: Swap Two Integers via Pointers (C++)",
                {
                    "question_kind": "practical",
                    "instructions": "Complete `swap_ints(int* a, int* b)` so it swaps the values pointed to by `a` and `b`, then print the swapped values.",
                    "constraints": "Modify values through pointers in `swap_ints`; output `x y` separated by a space.",
                    "starter_code": "#include <iostream>\n\nvoid swap_ints(int* a, int* b) {\n    // Swap values pointed to by a and b\n}\n\nint main() {\n    int x = 0, y = 0;\n    std::cin >> x >> y;\n    swap_ints(&x, &y);\n    std::cout << x << \" \" << y;\n    return 0;\n}\n",
                    "difficulty_level": "intermediate",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "10 20\n", "expected_stdout": "20 10", "description": "Distinct integers", "is_hidden": False},
                        {"id": "vis-2", "stdin": "-3 7\n", "expected_stdout": "7 -3", "description": "Negative and positive", "is_hidden": False},
                        {"id": "hid-1", "stdin": "5 5\n", "expected_stdout": "5 5", "description": "Equal values", "is_hidden": True},
                        {"id": "hid-2", "stdin": "0 -9\n", "expected_stdout": "-9 0", "description": "Zero and negative", "is_hidden": True},
                    ],
                },
                t_cpp_mem.id,
                c_mem.id,
                cpp.id,
                35,
            ),
            (
                "challenge-java-vars-sum",
                "Challenge: Sum Two Integers (Java)",
                {
                    "question_kind": "practical",
                    "instructions": "Read two integers from `System.in` using `Scanner` and print their sum.",
                    "constraints": "Keep `public class Main` in `Main.java`. Print only the integer sum.",
                    "starter_code": "import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        // Print the sum of a and b\n    }\n}\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "3 5\n", "expected_stdout": "8", "description": "Positive integers", "is_hidden": False},
                        {"id": "vis-2", "stdin": "-4 10\n", "expected_stdout": "6", "description": "Negative and positive", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0 0\n", "expected_stdout": "0", "description": "Zeroes", "is_hidden": True},
                        {"id": "hid-2", "stdin": "-15 -25\n", "expected_stdout": "-40", "description": "Two negatives", "is_hidden": True},
                    ],
                },
                t_java_vars.id,
                c_vars.id,
                java.id,
                36,
            ),
            (
                "challenge-java-cf-even-sum",
                "Challenge: Sum of Even Numbers up to N (Java)",
                {
                    "question_kind": "practical",
                    "instructions": "Read a non-negative integer `n` from `System.in` and print the sum of all even integers from `0` to `n` inclusive.",
                    "constraints": "0 <= n <= 1000. Keep `public class Main` and print a single integer.",
                    "starter_code": "import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int n = sc.nextInt();\n        int total = 0;\n        // Accumulate even numbers from 0 to n inclusive\n        System.out.println(total);\n    }\n}\n",
                    "difficulty_level": "beginner",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "6\n", "expected_stdout": "12", "description": "n = 6 (2 + 4 + 6)", "is_hidden": False},
                        {"id": "vis-2", "stdin": "5\n", "expected_stdout": "6", "description": "n = 5 (2 + 4)", "is_hidden": False},
                        {"id": "hid-1", "stdin": "0\n", "expected_stdout": "0", "description": "n = 0 boundary", "is_hidden": True},
                        {"id": "hid-2", "stdin": "10\n", "expected_stdout": "30", "description": "n = 10", "is_hidden": True},
                    ],
                },
                t_java_cf.id,
                c_cf.id,
                java.id,
                37,
            ),
            (
                "challenge-java-methods-max",
                "Challenge: Max of Three Integers Method (Java)",
                {
                    "question_kind": "practical",
                    "instructions": "Implement `static int maxOfThree(int a, int b, int c)` in `Main` and print the maximum of three input integers.",
                    "constraints": "Keep `public class Main` and `maxOfThree`. Print only the maximum integer.",
                    "starter_code": "import java.util.Scanner;\n\npublic class Main {\n    static int maxOfThree(int a, int b, int c) {\n        // Return the largest of a, b, and c\n        return a;\n    }\n\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        int c = sc.nextInt();\n        System.out.println(maxOfThree(a, b, c));\n    }\n}\n",
                    "difficulty_level": "intermediate",
                    "test_cases": [
                        {"id": "vis-1", "stdin": "3 9 5\n", "expected_stdout": "9", "description": "Middle largest", "is_hidden": False},
                        {"id": "vis-2", "stdin": "-10 -3 -7\n", "expected_stdout": "-3", "description": "All negative", "is_hidden": False},
                        {"id": "hid-1", "stdin": "4 4 4\n", "expected_stdout": "4", "description": "All equal", "is_hidden": True},
                        {"id": "hid-2", "stdin": "100 20 99\n", "expected_stdout": "100", "description": "First largest", "is_hidden": True},
                    ],
                },
                t_java_methods.id,
                None,
                java.id,
                38,
            ),
        ]
        for ch_slug, ch_title, ch_payload, ch_topic_id, ch_concept_id, ch_lang_id, ch_order in curated_challenges:
            _get_or_create_canonical_content(
                db,
                slug=ch_slug,
                content_type="question_item",
                title=ch_title,
                payload=ch_payload,
                topic_id=ch_topic_id,
                concept_id=ch_concept_id,
                language_id=ch_lang_id,
                sort_order=ch_order,
            )
