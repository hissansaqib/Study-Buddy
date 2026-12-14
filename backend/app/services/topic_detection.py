from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, ProgrammingLanguage, Subtopic, Topic, TopicConcept
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.llm_provider import LLMProvider, LLMProviderError, LLMRequest

MAX_CUSTOM_TOPIC_LEN = 200
MAX_AUTO_TITLE_LEN = 200
MAX_SUGGESTED_CONCEPTS = 5
MAX_CUSTOM_CONCEPT_LABELS = 5

_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "explain",
        "for",
        "from",
        "help",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "please",
        "teach",
        "that",
        "the",
        "this",
        "to",
        "understand",
        "what",
        "why",
        "with",
        "you",
    }
)

_QUESTION_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:can\s+you\s+)?(?:explain|what\s+is|what\s+are|how\s+does|how\s+do|"
    r"teach\s+me(?:\s+about)?|help\s+me\s+understand|tell\s+me\s+about)\s+",
    re.IGNORECASE,
)

_CPP_MARKERS = (
    "c++",
    "cpp",
    "std::",
    "nullptr",
    "unique_ptr",
    "shared_ptr",
    "vector<",
    "raii",
    "iostream",
    "cout",
)

_PYTHON_MARKERS = (
    "python",
    "asyncio",
    "pytest",
    "pydantic",
    "virtualenv",
    "list comprehension",
    "__init__",
    "fastapi",
)

_JAVA_MARKERS = (
    "java",
    "public class",
    "system.out",
    "arraylist",
    "scanner",
    "jvm",
    "javac",
    "static void main",
)


class _AITopicEnrichmentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=120)
    suggested_concept_slugs: list[str] = Field(default_factory=list, max_length=5)
    custom_concept_labels: list[str] = Field(default_factory=list, max_length=5)


@dataclass(frozen=True)
class TopicDetectionResult:
    matched_topic_id: str | None
    matched_topic_slug: str | None
    matched_topic_title: str | None
    custom_topic_title: str | None
    language_slug: str | None
    suggested_concept_slugs: tuple[str, ...]
    custom_concept_labels: tuple[str, ...]
    auto_title: str
    detection_source: Literal["deterministic", "ai_enriched"] = "deterministic"
    matched_language_slug: str | None = None
    matched_subtopic_id: str | None = None
    matched_subtopic_slug: str | None = None
    matched_subtopic_title: str | None = None


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _tokenize(text: str) -> set[str]:
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {tok for tok in raw_tokens if len(tok) >= 2 and tok not in _STOP_WORDS}


def infer_language_slug(text: str, explicit_language: str | None = None) -> str | None:
    if explicit_language in ("python", "cpp", "java"):
        return explicit_language
    lowered = f" {text.lower()} "
    cpp_hits = sum(1 for marker in _CPP_MARKERS if marker in lowered)
    py_hits = sum(1 for marker in _PYTHON_MARKERS if marker in lowered)
    java_hits = sum(1 for marker in _JAVA_MARKERS if marker in lowered)
    if cpp_hits > 0 and py_hits == 0 and java_hits == 0:
        return "cpp"
    if py_hits > 0 and cpp_hits == 0 and java_hits == 0:
        return "python"
    if java_hits > 0 and cpp_hits == 0 and py_hits == 0:
        return "java"
    return None


def generate_auto_title(
    topic_title: str | None,
    *,
    language_slug: str | None = None,
    prompt_text: str | None = None,
) -> str:
    base = _normalize_whitespace(topic_title or "")
    if not base and prompt_text:
        cleaned_prompt = _normalize_whitespace(prompt_text)
        cleaned_prompt = _QUESTION_PREFIX_RE.sub("", cleaned_prompt).strip()
        cleaned_prompt = cleaned_prompt.rstrip("?.!,:; ")
        if len(cleaned_prompt) > 80:
            cleaned_prompt = cleaned_prompt[:80].rsplit(" ", 1)[0].strip() or cleaned_prompt[:80].strip()
        base = cleaned_prompt

    if not base:
        base = "General Programming Chat"

    if base and base[0].islower():
        base = base[0].upper() + base[1:]

    lowered = base.lower()
    if language_slug == "python" and "python" not in lowered:
        candidate = f"Python: {base}"
    elif language_slug == "cpp" and "c++" not in lowered and "cpp" not in lowered:
        candidate = f"C++: {base}"
    elif language_slug == "java" and "java" not in lowered:
        candidate = f"Java: {base}"
    else:
        candidate = base

    if len(candidate) > MAX_AUTO_TITLE_LEN:
        candidate = candidate[:MAX_AUTO_TITLE_LEN].rstrip()
    return candidate


def _extract_custom_labels(query: str) -> tuple[str, ...]:
    tokens = [tok for tok in re.findall(r"[A-Za-z0-9_+#]+", query) if tok.lower() not in _STOP_WORDS]
    deduped: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if len(tok) < 2:
            continue
        key = tok.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(tok[:80])
        if len(deduped) >= MAX_CUSTOM_CONCEPT_LABELS:
            break
    return tuple(deduped)


def _parse_keywords(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item).strip().lower() for item in parsed if isinstance(item, str) and item.strip()]
    except Exception:
        pass
    return []


def _score_keywords(
    lowered_query: str,
    query_tokens: set[str],
    keywords: list[str],
    seen_matched: set[str] | None = None,
) -> int:
    score = 0
    for kw in keywords:
        if seen_matched is not None and kw in seen_matched:
            continue
        matched = False
        if " " in kw or "-" in kw or "::" in kw:
            if kw in lowered_query:
                score += 35
                matched = True
        else:
            if kw in query_tokens or (len(kw) >= 4 and kw in lowered_query):
                score += 15
                matched = True
        if matched and seen_matched is not None:
            seen_matched.add(kw)
    return score


def detect_topic_and_concepts(
    db: Session,
    *,
    query: str,
    language_slug: str | None = None,
    provider: LLMProvider | None = None,
    use_ai: bool = False,
) -> TopicDetectionResult:
    cleaned_query = _normalize_whitespace(query)
    if not cleaned_query:
        raise ValueError("Topic or prompt query cannot be empty.")

    effective_lang = infer_language_slug(cleaned_query, explicit_language=language_slug)
    lowered_query = cleaned_query.lower()
    query_tokens = _tokenize(cleaned_query)

    # Load active languages, topics, subtopics, and concepts (read-only; never mutates canonical tables)
    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    topics = list(db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars())
    subtopics = list(db.execute(select(Subtopic).where(Subtopic.is_active.is_(True))).scalars())
    concepts = list(db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars())
    concept_by_slug = {c.slug: c for c in concepts}
    concept_by_id = {c.id: c for c in concepts}

    subs_by_topic: dict[str, list[Subtopic]] = {}
    for s in subtopics:
        subs_by_topic.setdefault(s.topic_id, []).append(s)

    best_topic: Topic | None = None
    best_subtopic: Subtopic | None = None
    best_score = 0

    for topic in topics:
        topic_lang = lang_by_id.get(topic.language_id) if topic.language_id else None
        if effective_lang is not None and topic_lang is not None and topic_lang != effective_lang:
            continue

        score = 0
        topic_slug_norm = topic.slug.lower()
        topic_title_norm = _normalize_whitespace(topic.title).lower()
        # Strip trailing language suffix like " (Python)" for natural matching
        base_topic_title = re.sub(r"\s*\([^)]*\)\s*$", "", topic_title_norm).strip()

        if lowered_query == topic_slug_norm or lowered_query == topic_title_norm or lowered_query == base_topic_title:
            score += 100
        elif topic_slug_norm in lowered_query or (base_topic_title and base_topic_title in lowered_query):
            score += 50
        else:
            overlap = query_tokens & _tokenize(base_topic_title or topic_title_norm)
            if len(overlap) >= 2:
                score += 10 * len(overlap)

        seen_topic_kws: set[str] = set()
        score += _score_keywords(
            lowered_query,
            query_tokens,
            _parse_keywords(getattr(topic, "keywords_json", "[]")),
            seen_topic_kws,
        )

        # Score subtopics under this topic
        topic_best_sub: Subtopic | None = None
        topic_best_sub_score = 0
        for sub in subs_by_topic.get(topic.id, ()):
            sub_score = 0
            sub_slug_norm = sub.slug.lower()
            sub_title_norm = _normalize_whitespace(sub.title).lower()
            if lowered_query == sub_slug_norm or lowered_query == sub_title_norm:
                sub_score += 120
            elif sub_slug_norm in lowered_query or (sub_title_norm and sub_title_norm in lowered_query):
                sub_score += 65
            else:
                sub_overlap = query_tokens & _tokenize(sub_title_norm)
                if len(sub_overlap) >= 2:
                    sub_score += 14 * len(sub_overlap)
                elif len(sub_overlap) == 1 and score > 0:
                    sub_score += 8
            sub_score += _score_keywords(
                lowered_query,
                query_tokens,
                _parse_keywords(getattr(sub, "keywords_json", "[]")),
                set(seen_topic_kws),
            )
            if sub_score > topic_best_sub_score:
                topic_best_sub_score = sub_score
                topic_best_sub = sub

        total_score = score + topic_best_sub_score
        if total_score > 0 and effective_lang is not None and topic_lang == effective_lang:
            total_score += 5

        if total_score >= 30 and total_score > best_score:
            best_score = total_score
            best_topic = topic
            best_subtopic = topic_best_sub

    suggested_slugs: list[str] = []
    seen_slugs: set[str] = set()

    if best_subtopic is not None and getattr(best_subtopic, "concept_id", None):
        c = concept_by_id.get(best_subtopic.concept_id)  # type: ignore[arg-type]
        if c is not None and c.slug not in seen_slugs:
            seen_slugs.add(c.slug)
            suggested_slugs.append(c.slug)

    if best_topic is not None:
        linked_ids = list(
            db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == best_topic.id)).scalars()
        )
        for cid in linked_ids:
            c = concept_by_id.get(cid)
            if c is not None and c.slug not in seen_slugs:
                seen_slugs.add(c.slug)
                suggested_slugs.append(c.slug)

    for concept in concepts:
        if len(suggested_slugs) >= MAX_SUGGESTED_CONCEPTS:
            break
        c_title = _normalize_whitespace(concept.title).lower()
        c_tokens = _tokenize(c_title)
        if (
            concept.slug.lower() in lowered_query
            or c_title in lowered_query
            or (c_tokens and c_tokens.issubset(query_tokens))
        ):
            if concept.slug not in seen_slugs:
                seen_slugs.add(concept.slug)
                suggested_slugs.append(concept.slug)

    suggested_tuple = tuple(suggested_slugs[:MAX_SUGGESTED_CONCEPTS])

    if best_topic is not None:
        matched_lang = lang_by_id.get(best_topic.language_id) if best_topic.language_id else effective_lang
        auto_title = generate_auto_title(best_topic.title, language_slug=matched_lang)
        deterministic = TopicDetectionResult(
            matched_topic_id=best_topic.id,
            matched_topic_slug=best_topic.slug,
            matched_topic_title=best_topic.title,
            custom_topic_title=None,
            language_slug=matched_lang,
            suggested_concept_slugs=suggested_tuple,
            custom_concept_labels=(),
            auto_title=auto_title,
            detection_source="deterministic",
            matched_language_slug=matched_lang,
            matched_subtopic_id=best_subtopic.id if best_subtopic else None,
            matched_subtopic_slug=best_subtopic.slug if best_subtopic else None,
            matched_subtopic_title=best_subtopic.title if best_subtopic else None,
        )
    else:
        custom_title = cleaned_query[:MAX_CUSTOM_TOPIC_LEN].strip()
        custom_labels = _extract_custom_labels(cleaned_query)
        auto_title = generate_auto_title(custom_title, language_slug=effective_lang, prompt_text=cleaned_query)
        deterministic = TopicDetectionResult(
            matched_topic_id=None,
            matched_topic_slug=None,
            matched_topic_title=None,
            custom_topic_title=custom_title,
            language_slug=effective_lang,
            suggested_concept_slugs=suggested_tuple,
            custom_concept_labels=custom_labels,
            auto_title=auto_title,
            detection_source="deterministic",
            matched_language_slug=effective_lang,
        )

    if not use_ai or provider is None:
        return deterministic

    # Optional non-blocking AI enrichment: failures/timeouts/invalid JSON fall back cleanly.
    try:
        available_slugs = ", ".join(sorted(concept_by_slug.keys())) or "(none)"
        prompt = (
            "Classify this programming study query into JSON with exact keys: "
            '"title" (concise 2-6 word title), '
            '"suggested_concept_slugs" (array of matching slugs from ['
            + available_slugs
            + "]), and "
            '"custom_concept_labels" (array of 0-5 short topic tags). '
            f"Query: {cleaned_query}"
        )
        with ai_admission.admit():
            res = provider.generate(
                LLMRequest(
                    prompt=prompt,
                    temperature=0.0,
                    max_tokens=256,
                    response_format="json",
                )
            )
        parsed = _AITopicEnrichmentOutput.model_validate(json.loads(res.text))
        merged_suggestions = list(deterministic.suggested_concept_slugs)
        for slug in parsed.suggested_concept_slugs:
            s = slug.strip()
            if s in concept_by_slug and s not in merged_suggestions and len(merged_suggestions) < MAX_SUGGESTED_CONCEPTS:
                merged_suggestions.append(s)

        merged_labels = list(deterministic.custom_concept_labels)
        if deterministic.matched_topic_id is None:
            for lbl in parsed.custom_concept_labels:
                cleaned_lbl = _normalize_whitespace(lbl)[:80]
                if (
                    cleaned_lbl
                    and all(existing.lower() != cleaned_lbl.lower() for existing in merged_labels)
                    and len(merged_labels) < MAX_CUSTOM_CONCEPT_LABELS
                ):
                    merged_labels.append(cleaned_lbl)

        enriched_title = deterministic.auto_title
        if parsed.title and parsed.title.strip():
            enriched_title = generate_auto_title(
                parsed.title.strip(),
                language_slug=deterministic.language_slug,
            )

        return TopicDetectionResult(
            matched_topic_id=deterministic.matched_topic_id,
            matched_topic_slug=deterministic.matched_topic_slug,
            matched_topic_title=deterministic.matched_topic_title,
            custom_topic_title=deterministic.custom_topic_title,
            language_slug=deterministic.language_slug,
            suggested_concept_slugs=tuple(merged_suggestions),
            custom_concept_labels=tuple(merged_labels),
            auto_title=enriched_title,
            detection_source="ai_enriched",
            matched_language_slug=deterministic.matched_language_slug,
            matched_subtopic_id=deterministic.matched_subtopic_id,
            matched_subtopic_slug=deterministic.matched_subtopic_slug,
            matched_subtopic_title=deterministic.matched_subtopic_title,
        )
    except (AIAdmissionBusyError, LLMProviderError, TimeoutError, ValueError, Exception):
        return deterministic
