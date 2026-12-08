from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    ProgrammingLanguage,
    Topic,
    TopicConcept,
)
from app.models.learning_profile import (
    ConceptMasteryRecord,
    RecurringMistakeRecord,
)
from app.repositories.student_repo import get_local_student
from app.schemas.ai import LanguageSlug
from app.schemas.cross_language import (
    CommonMistakeItem,
    ConceptListItem,
    ConceptSummary,
    CrossLanguageAIOutput,
    CrossLanguageCompareRequest,
    CrossLanguageCompareResponse,
    CrossLanguageConceptListResponse,
    DifferenceItem,
    FallbackReason,
    LanguageComparisonPanel,
    LanguageMasterySummary,
    MappedTopicSummary,
    MappingStatus,
    MasteryScope,
    PersonalizationContextSummary,
)
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import build_trusted_provenance
from app.services.llm_provider import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry

SUPPORTED_LANGUAGES: tuple[LanguageSlug, ...] = ("python", "cpp", "java")
ELIGIBLE_CANONICAL_SOURCES: tuple[str, ...] = ("curated", "imported", "ai_reviewed")
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n([\s\S]*?)\n```$", re.IGNORECASE)


class ConceptNotFoundError(LookupError):
    """Raised when a requested curriculum concept does not exist or is inactive."""


_CURATED_FALLBACKS: dict[str, dict[str, Any]] = {
    "concept-variables-and-data-types": {
        "neutral_overview": (
            "Variables bind names to values in memory, while data types define what values "
            "can be represented and which operations are valid."
        ),
        "python": {
            "explanation": (
                "Python 3.12 uses dynamic typing: names reference objects whose types are checked at runtime, "
                "with optional static type hints for clarity and tooling."
            ),
            "code_example": "count = 5\npi: float = 3.14\nratio = 5 / 2  # 2.5 (float)",
            "example_notes": "Names do not require type declarations; `/` always produces a float and `//` performs floor division.",
            "common_mistakes": [
                {
                    "title": "Expecting Type Hints to Enforce Runtime Types",
                    "mistake": "x: int = '5'  # Python does not raise TypeError at assignment",
                    "correction": "x: int = int('5')  # Convert or validate explicitly",
                }
            ],
        },
        "cpp": {
            "explanation": (
                "C++20 uses static typing: every variable has a fixed compile-time type (explicit or deduced via `auto`) "
                "and should be initialized before use."
            ),
            "code_example": "int count = 5;\nconst double pi = 3.14;\nint quotient = 5 / 2; // 2 (integer truncation)",
            "example_notes": "Use `const` for immutable values and `double` when fractional division is needed (`5.0 / 2`).",
            "common_mistakes": [
                {
                    "title": "Reading Uninitialized Local Variables",
                    "mistake": "int x; std::cout << x;",
                    "correction": "int x = 0; std::cout << x;",
                }
            ],
        },
        "java": {
            "explanation": (
                "Java 25 uses static typing: every variable has a declared type (or local `var` inference) "
                "and primitive types are distinct from reference types (`String`, boxed types)."
            ),
            "code_example": "int count = 5;\nfinal double pi = 3.14;\nint quotient = 5 / 2; // 2 (integer truncation)",
            "example_notes": "Use `final` for immutable bindings and `double` (`5.0 / 2`) for floating-point division.",
            "common_mistakes": [
                {
                    "title": "Comparing Strings with `==` Instead of `.equals()`",
                    "mistake": "if (name == \"Ada\") { ... }",
                    "correction": "if (\"Ada\".equals(name)) { ... }",
                }
            ],
        },
        "syntax_differences": [
            {
                "aspect": "Type Declaration",
                "python": "Dynamic binding (`x = 5`) with optional hints (`x: int = 5`)",
                "cpp": "Explicit static type (`int x = 5;`) or `auto x = 5;`",
                "java": "Explicit static type (`int x = 5;`) or local `var x = 5;`",
            },
            {
                "aspect": "Constants",
                "python": "Convention (`UPPER_CASE`) or `typing.Final` (not runtime-enforced)",
                "cpp": "Compile-time enforced via `const` or `constexpr`",
                "java": "Compile-time enforced via `final`",
            },
        ],
        "semantic_differences": [
            {
                "aspect": "Division Operator (`/`)",
                "python": "`5 / 2` returns `2.5` (`float`); use `5 // 2` for integer floor division",
                "cpp": "`5 / 2` performs integer truncation and returns `2`",
                "java": "`5 / 2` performs integer truncation and returns `2`",
            },
            {
                "aspect": "Uninitialized Variables",
                "python": "Unbound names raise `NameError` at runtime",
                "cpp": "Reading an uninitialized local primitive is undefined behavior",
                "java": "Compiler rejects reading an uninitialized local variable (definite assignment)",
            },
        ],
    },
    "concept-control-flow": {
        "neutral_overview": (
            "Control flow determines the order in which statements execute using conditional branching "
            "and iteration."
        ),
        "python": {
            "explanation": (
                "Python 3.12 uses indentation to delimit blocks, `if/elif/else` for branching, "
                "and `for ... in` / `while` for iteration."
            ),
            "code_example": "for i in range(3):\n    if i % 2 == 0:\n        print(i, 'even')\n    else:\n        print(i, 'odd')",
            "example_notes": "`range(3)` iterates over `0, 1, 2`; indentation defines block scope.",
            "common_mistakes": [
                {
                    "title": "Inconsistent Indentation",
                    "mistake": "if True:\n  print('a')\n    print('b')",
                    "correction": "Use consistent 4-space indentation for every block.",
                }
            ],
        },
        "cpp": {
            "explanation": (
                "C++20 uses braces `{}` to delimit blocks, `if / else if / else` for branching, "
                "and counter-based or range-based `for` / `while` loops."
            ),
            "code_example": "for (int i = 0; i < 3; ++i) {\n    if (i % 2 == 0) {\n        std::cout << i << \" even\\n\";\n    } else {\n        std::cout << i << \" odd\\n\";\n    }\n}",
            "example_notes": "Conditions require parentheses `(...)`, and braces `{}` define lexical scope.",
            "common_mistakes": [
                {
                    "title": "Assignment (`=`) Instead of Equality (`==`) in `if`",
                    "mistake": "if (x = 0) { /* assigns 0 instead of comparing */ }",
                    "correction": "if (x == 0) { /* compares equality */ }",
                }
            ],
        },
        "java": {
            "explanation": (
                "Java 25 uses braces `{}` for blocks, strictly `boolean` conditions in `if / else if / else`, "
                "and `for`, enhanced `for-each`, and `while` loops."
            ),
            "code_example": "for (int i = 0; i < 3; i++) {\n    if (i % 2 == 0) {\n        System.out.println(i + \" even\");\n    } else {\n        System.out.println(i + \" odd\");\n    }\n}",
            "example_notes": "Java `if (...)` requires a `boolean` expression—integers cannot be used as truthy conditions.",
            "common_mistakes": [
                {
                    "title": "Using an Integer as a Boolean Condition",
                    "mistake": "if (count) { ... } // compile error in Java",
                    "correction": "if (count > 0) { ... }",
                }
            ],
        },
        "syntax_differences": [
            {
                "aspect": "Block Delimiters",
                "python": "Colon `:` and indentation",
                "cpp": "Curly braces `{ ... }` and semicolons `;`",
                "java": "Curly braces `{ ... }` and semicolons `;`",
            },
            {
                "aspect": "Chained Conditionals",
                "python": "`elif`",
                "cpp": "`else if`",
                "java": "`else if`",
            },
        ],
        "semantic_differences": [
            {
                "aspect": "Loop Variable Scope",
                "python": "Loop variables remain bound in the enclosing function scope after the loop",
                "cpp": "Variables declared in `for (int i = 0; ...)` are scoped strictly to the loop",
                "java": "Variables declared in `for (int i = 0; ...)` are scoped strictly to the loop",
            },
            {
                "aspect": "Truthiness",
                "python": "Empty collections (`[]`, `''`, `{}`) are falsy",
                "cpp": "Conditions convert to `bool`; containers are not implicitly truthy (use `.empty()`)",
                "java": "Only `boolean` expressions are valid in `if`/`while` (no implicit int/object truthiness)",
            },
        ],
    },
    "concept-manual-memory-management": {
        "neutral_overview": (
            "Memory management governs how program objects are allocated, accessed, and reclaimed "
            "over their lifetime."
        ),
        "python": {
            "explanation": (
                "Python 3.12 manages memory automatically via reference counting and a cyclic garbage collector; "
                "developers do not manually allocate or free raw pointers."
            ),
            "code_example": "data = [1, 2, 3]\n# Memory is reclaimed automatically when no references remain\ndel data",
            "example_notes": "Python has no dedicated manual memory management topic; use context managers (`with`) for deterministic resource cleanup.",
            "common_mistakes": [
                {
                    "title": "Holding Unintended References to Large Objects",
                    "mistake": "cache.append(large_list)  # prevents garbage collection",
                    "correction": "Clear or bound caches when objects are no longer needed.",
                }
            ],
        },
        "cpp": {
            "explanation": (
                "C++20 gives direct control over stack vs. heap lifetimes using pointers, references, "
                "and RAII smart pointers (`std::unique_ptr`, `std::shared_ptr`)."
            ),
            "code_example": "#include <memory>\nauto ptr = std::make_unique<int>(42);\n// Automatically freed when ptr leaves scope (RAII)",
            "example_notes": "Prefer `std::unique_ptr` over raw `new`/`delete` to avoid memory leaks and dangling pointers.",
            "common_mistakes": [
                {
                    "title": "Dereferencing a Null or Dangling Pointer",
                    "mistake": "int* p = nullptr; *p = 5;",
                    "correction": "Check `if (p != nullptr)` or use RAII/references.",
                }
            ],
        },
        "java": {
            "explanation": (
                "Java 25 allocates objects on the managed JVM heap and reclaims unreachable objects "
                "automatically via garbage collection—there are no raw pointers or manual `delete`."
            ),
            "code_example": "var list = new java.util.ArrayList<Integer>();\nlist.add(42); // GC-managed heap object",
            "example_notes": "Use `try-with-resources` (`AutoCloseable`) for deterministic cleanup of files/streams.",
            "common_mistakes": [
                {
                    "title": "Forgetting to Close I/O Resources",
                    "mistake": "var sc = new Scanner(System.in); // left open",
                    "correction": "Use `try (var sc = new Scanner(...)) { ... }` for files/streams.",
                }
            ],
        },
        "syntax_differences": [
            {
                "aspect": "Allocation & Cleanup",
                "python": "Automatic allocation and garbage collection",
                "cpp": "Stack allocation, RAII smart pointers (`std::make_unique`), or manual `new`/`delete`",
                "java": "Heap allocation via `new` with automatic JVM garbage collection",
            }
        ],
        "semantic_differences": [
            {
                "aspect": "Lifetime Determinism",
                "python": "Reclamation timing for cycles is non-deterministic (GC-driven)",
                "cpp": "Destructors run deterministically at scope exit (RAII)",
                "java": "Garbage collection timing is non-deterministic; use `try-with-resources` for I/O",
            }
        ],
    },
}


def _strip_optional_json_fence(raw_text: str) -> str:
    stripped = raw_text.strip()
    match = _FENCE_RE.match(stripped)
    return match.group(1).strip() if match else stripped


def _resolve_mapped_topics(
    db: Session,
    concept_id: str,
    source_language: LanguageSlug = "python",
    target_language: LanguageSlug = "cpp",
) -> tuple[dict[LanguageSlug, Topic | None], MappingStatus, str | None]:
    rows = db.execute(
        select(Topic, ProgrammingLanguage.slug)
        .join(TopicConcept, TopicConcept.topic_id == Topic.id)
        .join(ProgrammingLanguage, ProgrammingLanguage.id == Topic.language_id)
        .where(
            TopicConcept.concept_id == concept_id,
            Topic.is_active.is_(True),
            ProgrammingLanguage.is_active.is_(True),
            ProgrammingLanguage.slug.in_(SUPPORTED_LANGUAGES),
        )
        .order_by(Topic.sort_order, Topic.slug)
    ).all()

    mapped: dict[LanguageSlug, Topic | None] = {"python": None, "cpp": None, "java": None}
    for topic, lang_slug in rows:
        if lang_slug in mapped and mapped[lang_slug] is None:  # type: ignore[index]
            mapped[lang_slug] = topic  # type: ignore[index]

    has_src = mapped[source_language] is not None
    has_tgt = mapped[target_language] is not None
    if has_src and has_tgt:
        return mapped, "complete", None
    if has_src or has_tgt:
        missing_lang = target_language if has_src else source_language
        note = (
            f"No dedicated {missing_lang} curriculum topic is currently mapped to this concept; "
            f"showing cross-language context for comparison without fabricating a curriculum topic."
        )
        return mapped, "partial", note
    return (
        mapped,
        "unmapped",
        f"No {source_language} or {target_language} curriculum topics are currently mapped to this concept; showing general comparison.",
    )


def _load_mastery_by_language(
    db: Session,
    student_id: str | None,
    concept_id: str,
) -> dict[MasteryScope, LanguageMasterySummary]:
    result: dict[MasteryScope, LanguageMasterySummary] = {
        "conceptual": LanguageMasterySummary(),
        "python": LanguageMasterySummary(),
        "cpp": LanguageMasterySummary(),
        "java": LanguageMasterySummary(),
    }
    if student_id is None:
        return result

    records = db.execute(
        select(ConceptMasteryRecord).where(
            ConceptMasteryRecord.student_id == student_id,
            ConceptMasteryRecord.concept_id == concept_id,
        )
    ).scalars().all()

    for rec in records:
        scope: MasteryScope | None = None
        if rec.language_slug is None:
            scope = "conceptual"
        elif rec.language_slug == "python":
            scope = "python"
        elif rec.language_slug == "cpp":
            scope = "cpp"
        elif rec.language_slug == "java":
            scope = "java"
        if scope is not None:
            result[scope] = LanguageMasterySummary(
                mastery_state=rec.mastery_state,
                mastery_score=round(float(rec.mastery_score), 4),
                evidence_count=int(rec.evidence_count),
            )
    return result


def _load_recurring_mistakes_by_language(
    db: Session,
    student_id: str | None,
    concept_id: str,
) -> dict[LanguageSlug, list[str]]:
    mistakes: dict[LanguageSlug, list[str]] = {"python": [], "cpp": [], "java": []}
    if student_id is None:
        return mistakes

    rows = db.execute(
        select(RecurringMistakeRecord)
        .where(
            RecurringMistakeRecord.student_id == student_id,
            RecurringMistakeRecord.concept_id == concept_id,
            RecurringMistakeRecord.resolved_at.is_(None),
            RecurringMistakeRecord.language_slug.in_(SUPPORTED_LANGUAGES),
        )
        .order_by(RecurringMistakeRecord.occurrence_count.desc(), RecurringMistakeRecord.last_seen_at.desc())
    ).scalars().all()

    for row in rows:
        lang = row.language_slug
        if lang in mistakes and len(mistakes[lang]) < 3:  # type: ignore[index]
            mistakes[lang].append(row.description)  # type: ignore[index]
    return mistakes


def _load_canonical_content(
    db: Session,
    concept_id: str,
    mapped_topics: dict[LanguageSlug, Topic | None],
) -> tuple[list[dict[str, Any]], dict[LanguageSlug, list[dict[str, Any]]]]:
    topic_ids = [t.id for t in mapped_topics.values() if t is not None]
    topic_lang_by_id = {t.id: lang for lang, t in mapped_topics.items() if t is not None}

    filter_expr = (
        or_(ContentItem.concept_id == concept_id, ContentItem.topic_id.in_(topic_ids))
        if topic_ids
        else (ContentItem.concept_id == concept_id)
    )

    rows = db.execute(
        select(ContentItem, ContentVersion)
        .join(ContentVersion, ContentItem.current_published_version_id == ContentVersion.id)
        .where(
            filter_expr,
            ContentItem.is_active.is_(True),
            ContentItem.content_role == "canonical",
            ContentVersion.status == "published",
            ContentVersion.source_type.in_(ELIGIBLE_CANONICAL_SOURCES),
        )
        .order_by(ContentItem.sort_order, ContentItem.slug)
    ).all()

    neutral_items: list[dict[str, Any]] = []
    lang_items: dict[LanguageSlug, list[dict[str, Any]]] = {"python": [], "cpp": [], "java": []}

    for item, ver in rows:
        try:
            body = json.loads(ver.body_json)
        except Exception:
            body = {}
        entry = {
            "content_type": item.content_type,
            "title": ver.title,
            "body": body if isinstance(body, dict) else {},
        }
        if item.topic_id and item.topic_id in topic_lang_by_id:
            lang_items[topic_lang_by_id[item.topic_id]].append(entry)
        elif item.concept_id == concept_id and item.language_id is None:
            neutral_items.append(entry)

    return neutral_items, lang_items


def _build_personalization(
    mastery: dict[MasteryScope, LanguageMasterySummary],
    mistakes: dict[LanguageSlug, list[str]],
    source_language: LanguageSlug,
    target_language: LanguageSlug,
) -> PersonalizationContextSummary:
    src_m = mastery[source_language]
    tgt_m = mastery[target_language]

    if src_m.evidence_count > 0 and (tgt_m.evidence_count == 0 or src_m.mastery_score >= tgt_m.mastery_score):
        anchor: LanguageSlug = source_language
        note = (
            f"Bridging from your {source_language} progress ({src_m.mastery_state}) to {target_language} "
            f"({tgt_m.mastery_state}); {source_language} and {target_language} mastery remain tracked separately."
        )
    elif tgt_m.evidence_count > 0:
        anchor = target_language
        note = (
            f"Bridging from your {target_language} progress ({tgt_m.mastery_state}) to {source_language} "
            f"({src_m.mastery_state}); {source_language} and {target_language} mastery remain tracked separately."
        )
    else:
        anchor = source_language
        note = (
            f"No language-specific mastery evidence recorded yet; comparing {source_language} "
            f"and {target_language} side by side with neutral framing."
        )

    return PersonalizationContextSummary(
        anchor_language=anchor,
        mastery_by_language=mastery,
        recurring_mistakes_by_language=mistakes,
        personalization_note=note,
    )


def _build_deterministic_fallback(
    concept: Concept,
    mapped_topics: dict[LanguageSlug, Topic | None],
    neutral_items: list[dict[str, Any]],
    lang_items: dict[LanguageSlug, list[dict[str, Any]]],
    mistakes_by_lang: dict[LanguageSlug, list[str]],
) -> tuple[
    str,
    dict[LanguageSlug, LanguageComparisonPanel],
    list[DifferenceItem],
    list[DifferenceItem],
]:
    curated = _CURATED_FALLBACKS.get(concept.slug)

    neutral_overview = concept.description.strip() or f"Core programming concept: {concept.title}."
    for item in neutral_items:
        md = item["body"].get("markdown")
        if isinstance(md, str) and md.strip():
            neutral_overview = md.strip()
            break
    if curated and not neutral_items:
        neutral_overview = curated["neutral_overview"]

    panels: dict[LanguageSlug, LanguageComparisonPanel] = {}
    for lang in SUPPORTED_LANGUAGES:
        topic = mapped_topics[lang]
        curated_lang = curated[lang] if curated else None
        canonical_for_lang = lang_items[lang]

        code_parts: list[str] = []
        canonical_mistakes: list[CommonMistakeItem] = []
        for c_item in canonical_for_lang:
            ctype = c_item["content_type"]
            body = c_item["body"]
            if ctype in ("syntax_reference", "code_demonstration"):
                code = body.get("code")
                if isinstance(code, str) and code.strip():
                    code_parts.append(code.strip())
            elif ctype == "common_mistake":
                m_txt = body.get("mistake")
                c_txt = body.get("correction")
                if isinstance(m_txt, str) and isinstance(c_txt, str):
                    canonical_mistakes.append(
                        CommonMistakeItem(title=c_item["title"], mistake=m_txt, correction=c_txt)
                    )

        if curated_lang:
            explanation = curated_lang["explanation"]
            example_notes = curated_lang["example_notes"]
            code_example = "\n\n".join(code_parts) if code_parts else curated_lang["code_example"]
            common_mistakes = canonical_mistakes or [
                CommonMistakeItem.model_validate(m) for m in curated_lang["common_mistakes"]
            ]
        else:
            lang_label = "Python 3.12" if lang == "python" else "C++20"
            explanation = (
                topic.description.strip()
                if topic and topic.description.strip()
                else f"How {concept.title} is expressed in {lang_label}."
            )
            code_example = (
                "\n\n".join(code_parts)
                if code_parts
                else f"# {concept.title} in {lang_label}" if lang == "python" else f"// {concept.title} in {lang_label}"
            )
            example_notes = f"Canonical curriculum summary for {lang_label}."
            common_mistakes = canonical_mistakes

        for personal_mistake in mistakes_by_lang[lang]:
            if len(common_mistakes) < 10:
                common_mistakes.append(
                    CommonMistakeItem(
                        title="Recurring Personal Mistake",
                        mistake=personal_mistake,
                        correction=f"Review this pattern carefully when writing {lang} code.",
                    )
                )

        panels[lang] = LanguageComparisonPanel(
            language_slug=lang,
            topic_slug=topic.slug if topic else None,
            topic_title=topic.title if topic else None,
            explanation=explanation,
            code_example=code_example,
            example_notes=example_notes,
            common_mistakes=common_mistakes,
        )

    if curated:
        syntax_diffs = [DifferenceItem.model_validate(d) for d in curated["syntax_differences"]]
        semantic_diffs = [DifferenceItem.model_validate(d) for d in curated["semantic_differences"]]
    else:
        syntax_diffs = [
            DifferenceItem(
                aspect="Typing & Delimiters",
                python="Dynamic typing with indentation-delimited blocks",
                cpp="Static typing with brace-delimited blocks and semicolons",
            )
        ]
        semantic_diffs = [
            DifferenceItem(
                aspect="Execution Model",
                python="Interpreted runtime with automatic garbage collection",
                cpp="Ahead-of-time compiled with deterministic RAII lifetimes",
            )
        ]

    return neutral_overview, panels, syntax_diffs, semantic_diffs


def _format_canonical_context(
    mapped_topics: dict[LanguageSlug, Topic | None],
    neutral_items: list[dict[str, Any]],
    lang_items: dict[LanguageSlug, list[dict[str, Any]]],
) -> str:
    lines: list[str] = []
    for lang in SUPPORTED_LANGUAGES:
        t = mapped_topics[lang]
        lines.append(f"- {lang}_topic: {t.slug} ({t.title})" if t else f"- {lang}_topic: none (unmapped)")
    for item in neutral_items[:3]:
        lines.append(f"- neutral[{item['content_type']}]: {item['title']}")
    for lang in SUPPORTED_LANGUAGES:
        for item in lang_items[lang][:4]:
            lines.append(f"- {lang}[{item['content_type']}]: {item['title']}")
    return "\n".join(lines)


def _format_profile_context(personalization: PersonalizationContextSummary) -> str:
    m = personalization.mastery_by_language
    lines = [
        f"anchor_language={personalization.anchor_language}",
        f"conceptual_mastery={m['conceptual'].mastery_state} (evidence={m['conceptual'].evidence_count})",
        f"python_mastery={m['python'].mastery_state} (score={m['python'].mastery_score:.2f}, evidence={m['python'].evidence_count})",
        f"cpp_mastery={m['cpp'].mastery_state} (score={m['cpp'].mastery_score:.2f}, evidence={m['cpp'].evidence_count})",
        f"java_mastery={m['java'].mastery_state} (score={m['java'].mastery_score:.2f}, evidence={m['java'].evidence_count})",
    ]
    for lang in SUPPORTED_LANGUAGES:
        if personalization.recurring_mistakes_by_language[lang]:
            lines.append(
                f"{lang}_recurring_mistakes=" + "; ".join(personalization.recurring_mistakes_by_language[lang])
            )
    return "\n".join(lines)


def list_cross_language_concepts(db: Session) -> CrossLanguageConceptListResponse:
    """List active concepts with Python/C++ mapping status and separated per-language mastery."""
    student = get_local_student(db)
    student_id = student.id if student else None

    concepts = db.execute(
        select(Concept).where(Concept.is_active.is_(True)).order_by(Concept.slug)
    ).scalars().all()

    items: list[ConceptListItem] = []
    for concept in concepts:
        mapped_topics, mapping_status, _ = _resolve_mapped_topics(db, concept.id)
        mastery = _load_mastery_by_language(db, student_id, concept.id)
        items.append(
            ConceptListItem(
                id=concept.id,
                slug=concept.slug,
                title=concept.title,
                description=concept.description,
                mapping_status=mapping_status,
                mapped_topics={
                    lang: (
                        MappedTopicSummary(
                            slug=t.slug,
                            title=t.title,
                            difficulty_level=t.difficulty_level,
                        )
                        if t is not None
                        else None
                    )
                    for lang, t in mapped_topics.items()
                },
                mastery_by_language=mastery,
            )
        )
    return CrossLanguageConceptListResponse(concepts=items)


def compare_cross_language_concept(
    db: Session,
    req: CrossLanguageCompareRequest,
    *,
    provider: LLMProvider | None = None,
) -> CrossLanguageCompareResponse:
    """Compare a language-neutral concept across Python 3.12 and C++20 with local AI + deterministic fallback."""
    concept = db.execute(
        select(Concept).where(Concept.slug == req.concept_slug, Concept.is_active.is_(True))
    ).scalar_one_or_none()
    if concept is None:
        raise ConceptNotFoundError(f"Concept '{req.concept_slug}' not found.")

    student = get_local_student(db)
    student_id = student.id if student else None

    difficulty = req.difficulty or (
        student.settings.preferred_difficulty if student and student.settings else "beginner"
    )
    explanation_style = req.explanation_style or (
        student.settings.preferred_explanation_style if student and student.settings else "step_by_step"
    )

    mapped_topics, mapping_status, mapping_notes = _resolve_mapped_topics(
        db, concept.id, req.source_language, req.target_language
    )
    mastery = _load_mastery_by_language(db, student_id, concept.id)
    mistakes_by_lang = _load_recurring_mistakes_by_language(db, student_id, concept.id)
    neutral_items, lang_items = _load_canonical_content(db, concept.id, mapped_topics)
    personalization = _build_personalization(mastery, mistakes_by_lang, req.source_language, req.target_language)

    concept_summary = ConceptSummary(
        id=concept.id,
        slug=concept.slug,
        title=concept.title,
        description=concept.description,
    )

    fallback_reason: FallbackReason | None = None
    if not req.use_ai or "java" in (req.source_language, req.target_language):
        fallback_reason = "ai_disabled"
    else:
        template = prompt_registry.get("cross_language_compare", 1)
        rendered_prompt = template.render(
            concept_title=concept.title,
            concept_description=concept.description,
            source_language=req.source_language,
            target_language=req.target_language,
            mapping_status=mapping_status,
            difficulty=difficulty,
            explanation_style=explanation_style,
            canonical_context=_format_canonical_context(mapped_topics, neutral_items, lang_items),
            profile_context=_format_profile_context(personalization),
        )
        llm_provider = provider or OllamaProvider()
        try:
            with ai_admission.admit():
                llm_resp = llm_provider.generate(LLMRequest(prompt=rendered_prompt))
            candidate = _strip_optional_json_fence(llm_resp.text)
            parsed = CrossLanguageAIOutput.model_validate(json.loads(candidate))
            provenance = build_trusted_provenance(
                task_family="cross_language_explanation",
                template=template,
                llm_response=llm_resp,
                concept_slug=concept.slug,
            )
            log_ai_event(
                event="cross_language_compare",
                status_code="ok",
                provider=llm_resp.provider,
                model=llm_resp.model,
                duration_ms=llm_resp.duration_ms,
                template_id=template.template_id,
                template_version=template.version,
            )
            panels: dict[LanguageSlug, LanguageComparisonPanel] = {
                "python": LanguageComparisonPanel(
                    language_slug="python",
                    topic_slug=mapped_topics["python"].slug if mapped_topics["python"] else None,
                    topic_title=mapped_topics["python"].title if mapped_topics["python"] else None,
                    explanation=parsed.python_explanation,
                    code_example=parsed.python_code_example,
                    example_notes=parsed.python_example_notes,
                    common_mistakes=parsed.python_common_mistakes,
                ),
                "cpp": LanguageComparisonPanel(
                    language_slug="cpp",
                    topic_slug=mapped_topics["cpp"].slug if mapped_topics["cpp"] else None,
                    topic_title=mapped_topics["cpp"].title if mapped_topics["cpp"] else None,
                    explanation=parsed.cpp_explanation,
                    code_example=parsed.cpp_code_example,
                    example_notes=parsed.cpp_example_notes,
                    common_mistakes=parsed.cpp_common_mistakes,
                ),
            }
            return CrossLanguageCompareResponse(
                concept=concept_summary,
                source_language=req.source_language,
                target_language=req.target_language,
                mapping_status=mapping_status,
                mapping_notes=mapping_notes,
                generation_source="ai",
                fallback_reason=None,
                provenance=provenance,
                personalization=personalization,
                neutral_overview=parsed.neutral_overview,
                languages=panels,
                syntax_differences=parsed.syntax_differences,
                semantic_differences=parsed.semantic_differences,
            )
        except AIAdmissionBusyError:
            fallback_reason = "ai_busy"
            log_ai_event(
                event="cross_language_compare",
                status_code="ai_busy",
                template_id=template.template_id,
                template_version=template.version,
            )
        except LLMTimeoutError:
            fallback_reason = "ai_timeout"
            log_ai_event(
                event="cross_language_compare",
                status_code="ai_timeout",
                template_id=template.template_id,
                template_version=template.version,
            )
        except LLMProviderError:
            fallback_reason = "ai_unavailable"
            log_ai_event(
                event="cross_language_compare",
                status_code="ai_unavailable",
                template_id=template.template_id,
                template_version=template.version,
            )
        except (ValueError, ValidationError, TypeError):
            fallback_reason = "ai_invalid_output"
            log_ai_event(
                event="cross_language_compare",
                status_code="ai_invalid_output",
                template_id=template.template_id,
                template_version=template.version,
            )
        except Exception:
            fallback_reason = "ai_unavailable"
            log_ai_event(
                event="cross_language_compare",
                status_code="ai_unavailable",
                template_id=template.template_id,
                template_version=template.version,
            )

    neutral_overview, fallback_panels, syntax_diffs, semantic_diffs = _build_deterministic_fallback(
        concept,
        mapped_topics,
        neutral_items,
        lang_items,
        mistakes_by_lang,
    )
    return CrossLanguageCompareResponse(
        concept=concept_summary,
        source_language=req.source_language,
        target_language=req.target_language,
        mapping_status=mapping_status,
        mapping_notes=mapping_notes,
        generation_source="fallback",
        fallback_reason=fallback_reason,
        provenance=None,
        personalization=personalization,
        neutral_overview=neutral_overview,
        languages=fallback_panels,
        syntax_differences=syntax_diffs,
        semantic_differences=semantic_diffs,
    )
