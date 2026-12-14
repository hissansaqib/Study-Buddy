from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai_tutor import GENERAL_CATEGORIES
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

_EXPLICIT_CPP_DIRECTIVE_RE = re.compile(r"\b(?:in|using|with|for)\s+(?:c\+\+|cpp)\b", re.IGNORECASE)
_EXPLICIT_JAVA_DIRECTIVE_RE = re.compile(r"\b(?:in|using|with|for)\s+java\b", re.IGNORECASE)
_EXPLICIT_PY_DIRECTIVE_RE = re.compile(r"\b(?:in|using|with|for)\s+python\b", re.IGNORECASE)

_CPP_WORD_RE = re.compile(r"(?<![a-z0-9_])c\+\+(?![a-z0-9_])|\bcpp\b|\bcout\b|\biostream\b|\braii\b|\bnullptr\b", re.IGNORECASE)
_JAVA_WORD_RE = re.compile(r"\bjava\b|\bjvm\b|\bjavac\b|\barraylist\b|\bscanner\b", re.IGNORECASE)
_PY_WORD_RE = re.compile(r"\bpython\b|\basyncio\b|\bpytest\b|\bpydantic\b|\bvirtualenv\b|\bfastapi\b", re.IGNORECASE)
_PY_DEF_RE = re.compile(r"(?:^|\n)\s*def\s+[a-zA-Z_]\w*\s*\([^)]*\)\s*:", re.MULTILINE)

_CPP_SUBSTR_MARKERS = ("#include", "std::", "cin >>", "cin>>", "unique_ptr", "shared_ptr", "vector<")
_JAVA_SUBSTR_MARKERS = ("public static void main", "public class ", "system.out", "static void main")
_PY_SUBSTR_MARKERS = ("list comprehension", "__init__")

_ACRONYM_HIGH_SIGNAL_KWS = frozenset({"dsa", "oop", "stl", "bst", "bfs", "dfs", "raii", "gil", "jvm"})

_GENERAL_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Databases & SQL",
        ("sql", "sqlite", "postgres", "postgresql", "mysql", "database", "select ", "join ", "table", "schema", "index", "normalization", "nosql", "mongodb"),
    ),
    (
        "Debugging & Code Review",
        ("debug", "debugging", "error", "bug", "traceback", "stack trace", "segfault", "segmentation fault", "fix my code", "review", "refactor", "not working", "crash"),
    ),
    (
        "Lab & Assignment",
        ("assignment", "homework", "lab", "project", "rubric", "submission", "exercise", "problem statement"),
    ),
    (
        "Algorithms & Problem Solving",
        ("leetcode", "hackerrank", "codeforces", "competitive", "dynamic programming", "greedy", "backtracking", "problem solving"),
    ),
    (
        "Systems & CS Fundamentals",
        ("operating system", "os", "linux", "kernel", "cpu", "cache", "network", "tcp", "http", "compiler", "assembly", "virtual memory", "process", "docker", "podman"),
    ),
)


class _AITopicEnrichmentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=120)
    suggested_concept_slugs: list[str] = Field(default_factory=list, max_length=5)
    custom_concept_labels: list[str] = Field(default_factory=list, max_length=5)


@dataclass(frozen=True)
class ConversationClassificationContext:
    language_slug: str | None = None
    topic_id: str | None = None
    subtopic_id: str | None = None
    recent_messages: Sequence[str] = ()


@dataclass(frozen=True)
class CurriculumSubtopicMatch:
    language_slug: str | None
    topic_id: str
    topic_slug: str
    topic_title: str
    subtopic_id: str
    subtopic_slug: str
    subtopic_title: str
    concept_id: str | None
    score: int
    confidence: Literal["high", "medium", "low"]
    confidence_value: float
    is_broad_topic_fallback: bool = False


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
    confidence: Literal["high", "medium", "low"] = "low"
    confidence_score: float = 0.0
    matched_subtopics: tuple[CurriculumSubtopicMatch, ...] = field(default_factory=tuple)
    general_category: str | None = None


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _tokenize(text: str) -> set[str]:
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {tok for tok in raw_tokens if len(tok) >= 2 and tok not in _STOP_WORDS}


def infer_language_slug(
    text: str,
    explicit_language: str | None = None,
    preferred_language: str | None = None,
) -> str | None:
    """Resolve language in strict priority: (1) explicit text mention/syntax, (2) explicit_language, (3) preferred_language."""
    # 1a. Explicit directive ("in cpp", "in c++", "in java", "in python")
    dir_cpp = bool(_EXPLICIT_CPP_DIRECTIVE_RE.search(text))
    dir_java = bool(_EXPLICIT_JAVA_DIRECTIVE_RE.search(text))
    dir_py = bool(_EXPLICIT_PY_DIRECTIVE_RE.search(text))
    if dir_cpp and not dir_java and not dir_py:
        return "cpp"
    if dir_java and not dir_cpp and not dir_py:
        return "java"
    if dir_py and not dir_cpp and not dir_java:
        return "python"

    # 1b. Unmistakable language mentions or code syntax in text
    lowered = text.lower()
    cpp_hits = len(_CPP_WORD_RE.findall(text)) + sum(1 for m in _CPP_SUBSTR_MARKERS if m in lowered)
    java_hits = len(_JAVA_WORD_RE.findall(text)) + sum(1 for m in _JAVA_SUBSTR_MARKERS if m in lowered)
    py_hits = (
        len(_PY_WORD_RE.findall(text))
        + (1 if _PY_DEF_RE.search(text) else 0)
        + sum(1 for m in _PY_SUBSTR_MARKERS if m in lowered)
    )
    if cpp_hits > 0 and py_hits == 0 and java_hits == 0:
        return "cpp"
    if py_hits > 0 and cpp_hits == 0 and java_hits == 0:
        return "python"
    if java_hits > 0 and cpp_hits == 0 and py_hits == 0:
        return "java"

    # 2. Explicit language from workspace selector / conversation
    if explicit_language in ("python", "cpp", "java"):
        return explicit_language

    # 3. Student preferred language
    if preferred_language in ("python", "cpp", "java"):
        return preferred_language

    return None


def classify_general_category(text: str) -> str:
    lowered = f" {text.lower()} "
    for category, markers in _GENERAL_CATEGORY_RULES:
        for marker in markers:
            if " " in marker:
                if marker in lowered:
                    return category
            elif re.search(rf"\b{re.escape(marker)}\b", lowered):
                return category
    return GENERAL_CATEGORIES[-1]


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


def _is_damerau_levenshtein_le_1(a: str, b: str) -> bool:
    """Fast O(n) check for Damerau-Levenshtein distance <= 1 between two lowercase tokens."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2:
            i, j = diffs
            return j == i + 1 and a[i] == b[j] and a[j] == b[i]
        return False
    # Ensure a is shorter by 1
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    i = j = 0
    skipped = False
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
        elif not skipped:
            skipped = True
            j += 1
        else:
            return False
    return True


def _fuzzy_token_matches(query_tokens: set[str], target_tokens: set[str]) -> set[str]:
    matched = set(query_tokens & target_tokens)
    alpha_query = [t for t in query_tokens if len(t) >= 5 and t.isalpha()]
    if not alpha_query:
        return matched
    for tt in target_tokens:
        if tt in matched or len(tt) < 5 or not tt.isalpha():
            continue
        if any(_is_damerau_levenshtein_le_1(qt, tt) for qt in alpha_query):
            matched.add(tt)
    return matched


def _score_keywords(
    lowered_query: str,
    query_tokens: set[str],
    keywords: list[str],
    seen_matched: set[str] | None = None,
) -> int:
    score = 0
    alpha_query = [t for t in query_tokens if len(t) >= 5 and t.isalpha()]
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
                score += 30 if kw in _ACRONYM_HIGH_SIGNAL_KWS else 15
                matched = True
            elif len(kw) >= 5 and kw.isalpha() and alpha_query:
                if any(_is_damerau_levenshtein_le_1(qt, kw) for qt in alpha_query):
                    score += 15
                    matched = True
        if matched and seen_matched is not None:
            seen_matched.add(kw)
    return score


_MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*$", re.MULTILINE)
_BOLD_LIST_TITLE_RE = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+\*\*([^*]{2,80}?)\*\*", re.MULTILINE)
_STANDALONE_BOLD_RE = re.compile(r"^\s*\*\*([^*]{2,80}?)\*\*:?\s*$", re.MULTILINE)
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)


def _extract_assistant_structured_signals(assistant_response: str) -> tuple[str, str]:
    headings: list[str] = []
    seen_h: set[str] = set()
    for pat in (_MD_HEADING_RE, _BOLD_LIST_TITLE_RE, _STANDALONE_BOLD_RE):
        for m in pat.finditer(assistant_response):
            raw_h = _normalize_whitespace(m.group(1)).rstrip(":").strip()
            if raw_h and raw_h.lower() not in seen_h:
                seen_h.add(raw_h.lower())
                headings.append(raw_h)
    prose = _CODE_FENCE_RE.sub(" ", assistant_response)
    prose = _normalize_whitespace(prose)[:600]
    return " | ".join(headings), prose


def _confidence_from_score(score: int) -> tuple[Literal["high", "medium", "low"], float]:
    if score >= 60:
        return "high", min(1.0, max(0.80, round(score / 100.0, 2)))
    if score >= 30:
        return "medium", round(0.55 + (score - 30) / 120.0, 2)
    return "low", round(max(0.0, min(0.54, score / 60.0)), 2)


def detect_curriculum_matches(
    db: Session,
    *,
    query: str,
    language_slug: str | None = None,
    preferred_language: str | None = None,
    conversation_context: ConversationClassificationContext | None = None,
    assistant_response: str | None = None,
) -> TopicDetectionResult:
    cleaned_query = _normalize_whitespace(query)
    if not cleaned_query:
        raise ValueError("Topic or prompt query cannot be empty.")

    ctx_lang = conversation_context.language_slug if conversation_context else None
    effective_lang = infer_language_slug(
        cleaned_query,
        explicit_language=language_slug or ctx_lang,
        preferred_language=preferred_language,
    )
    lowered_query = cleaned_query.lower()
    query_tokens = _tokenize(cleaned_query)

    structured_headings = ""
    reply_summary = ""
    if assistant_response and assistant_response.strip():
        structured_headings, reply_summary = _extract_assistant_structured_signals(assistant_response)
    lowered_headings = structured_headings.lower()
    heading_tokens = _tokenize(structured_headings)
    lowered_summary = reply_summary.lower()
    summary_tokens = _tokenize(reply_summary)
    has_assistant_signals = bool(structured_headings or reply_summary)

    # Load active languages, topics, subtopics, and concepts (read-only; never mutates canonical tables)
    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    topics = list(db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars())
    subtopics = list(
        db.execute(
            select(Subtopic)
            .where(Subtopic.is_active.is_(True))
            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
        ).scalars()
    )
    concepts = list(db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars())
    concept_by_id = {c.id: c for c in concepts}

    subs_by_topic: dict[str, list[Subtopic]] = {}
    for s in subtopics:
        subs_by_topic.setdefault(s.topic_id, []).append(s)

    best_topic: Topic | None = None
    best_subtopic: Subtopic | None = None
    best_score = 0
    candidate_subtopic_matches: list[CurriculumSubtopicMatch] = []
    heading_topic_matches: list[tuple[Topic, int, list[CurriculumSubtopicMatch], Subtopic | None]] = []

    def _score_subtopic(
        sub: Subtopic,
        topic_score: int,
        ctx_topic_match: bool,
        seen_topic_kws: set[str],
    ) -> int:
        sub_score = 0
        sub_slug_norm = sub.slug.lower()
        sub_title_norm = _normalize_whitespace(sub.title).lower()
        sub_title_tokens = _tokenize(sub_title_norm)
        sub_kws = _parse_keywords(getattr(sub, "keywords_json", "[]"))

        if lowered_query == sub_slug_norm or lowered_query == sub_title_norm:
            sub_score += 120
        elif sub_slug_norm in lowered_query or (sub_title_norm and sub_title_norm in lowered_query):
            sub_score += 65
        else:
            sub_overlap = _fuzzy_token_matches(query_tokens, sub_title_tokens)
            if len(sub_overlap) >= 2:
                sub_score += 14 * len(sub_overlap)
            elif len(sub_overlap) == 1 and (topic_score > 0 or ctx_topic_match):
                sub_score += 8
        sub_score += _score_keywords(
            lowered_query,
            query_tokens,
            sub_kws,
            None if ctx_topic_match else set(seen_topic_kws),
        )

        # Assistant structured headings / list titles carry high signal within active/taught topic
        if lowered_headings:
            if sub_title_norm and sub_title_norm in lowered_headings:
                sub_score += 45
            else:
                h_overlap = _fuzzy_token_matches(heading_tokens, sub_title_tokens)
                if len(h_overlap) >= 2:
                    sub_score += 20 * len(h_overlap)
                elif len(h_overlap) == 1 and (topic_score > 0 or ctx_topic_match):
                    sub_score += 16
            h_kw_score = _score_keywords(lowered_headings, heading_tokens, sub_kws, set())
            if h_kw_score > 0:
                sub_score += min(30, h_kw_score)
        elif lowered_summary:
            s_overlap = _fuzzy_token_matches(summary_tokens, sub_title_tokens)
            if len(s_overlap) >= 2:
                sub_score += 16

        if ctx_topic_match and sub_score >= 14:
            sub_score += 12
        return sub_score

    for topic in topics:
        topic_lang = lang_by_id.get(topic.language_id) if topic.language_id else None
        if effective_lang is not None and topic_lang is not None and topic_lang != effective_lang:
            continue

        score = 0
        topic_slug_norm = topic.slug.lower()
        topic_title_norm = _normalize_whitespace(topic.title).lower()
        base_topic_title = re.sub(r"\s*\([^)]*\)\s*$", "", topic_title_norm).strip()
        base_topic_tokens = _tokenize(base_topic_title or topic_title_norm)
        topic_kws = _parse_keywords(getattr(topic, "keywords_json", "[]"))

        if lowered_query == topic_slug_norm or lowered_query == topic_title_norm or lowered_query == base_topic_title:
            score += 100
        elif topic_slug_norm in lowered_query or (base_topic_title and base_topic_title in lowered_query):
            score += 50
        else:
            overlap = _fuzzy_token_matches(query_tokens, base_topic_tokens)
            if len(overlap) >= 2:
                score += 10 * len(overlap)

        seen_topic_kws: set[str] = set()
        score += _score_keywords(
            lowered_query,
            query_tokens,
            topic_kws,
            seen_topic_kws,
        )

        heading_topic_score = 0
        if lowered_headings:
            if base_topic_title and base_topic_title in lowered_headings:
                heading_topic_score += 45
            else:
                h_t_overlap = _fuzzy_token_matches(heading_tokens, base_topic_tokens)
                if len(h_t_overlap) >= 2:
                    heading_topic_score += 15 * len(h_t_overlap)
            heading_topic_score += _score_keywords(lowered_headings, heading_tokens, topic_kws, set())
            if score == 0 and heading_topic_score >= 30:
                score += min(45, heading_topic_score)

        ctx_topic_match = conversation_context is not None and conversation_context.topic_id == topic.id

        # Score subtopics under this topic
        topic_best_sub: Subtopic | None = None
        topic_best_sub_score = 0
        scored_subs: list[tuple[Subtopic, int]] = []
        for sub in subs_by_topic.get(topic.id, ()):
            sub_score = _score_subtopic(sub, score, ctx_topic_match, seen_topic_kws)
            if sub_score > 0:
                scored_subs.append((sub, sub_score))
            if sub_score > topic_best_sub_score:
                topic_best_sub_score = sub_score
                topic_best_sub = sub

        total_score = score + topic_best_sub_score
        if total_score > 0 and effective_lang is not None and topic_lang == effective_lang:
            total_score += 5
        if ctx_topic_match and topic_best_sub_score > 0:
            total_score += 15

        topic_sub_matches: list[CurriculumSubtopicMatch] = []
        if total_score >= 30:
            for sub, s_score in scored_subs:
                if s_score >= 15:
                    combined_s = score + s_score
                    conf_band, conf_val = _confidence_from_score(combined_s)
                    m_obj = CurriculumSubtopicMatch(
                        language_slug=topic_lang or effective_lang,
                        topic_id=topic.id,
                        topic_slug=topic.slug,
                        topic_title=topic.title,
                        subtopic_id=sub.id,
                        subtopic_slug=sub.slug,
                        subtopic_title=sub.title,
                        concept_id=sub.concept_id,
                        score=combined_s,
                        confidence=conf_band,
                        confidence_value=conf_val,
                        is_broad_topic_fallback=False,
                    )
                    candidate_subtopic_matches.append(m_obj)
                    topic_sub_matches.append(m_obj)

        if has_assistant_signals and heading_topic_score >= 30:
            heading_topic_matches.append((topic, heading_topic_score, topic_sub_matches, topic_best_sub))

        if total_score >= 30 and total_score > best_score:
            best_score = total_score
            best_topic = topic
            best_subtopic = topic_best_sub

    if has_assistant_signals and best_topic is not None:
        # Up to 4 subtopics within the active topic, plus up to 2 from heading-taught prerequisite topics
        primary_matches = [m for m in candidate_subtopic_matches if m.topic_id == best_topic.id]
        primary_matches.sort(key=lambda m: (-m.score, m.subtopic_slug))
        selected_matches: list[CurriculumSubtopicMatch] = primary_matches[:4]
        selected_sub_ids = {m.subtopic_id for m in selected_matches}

        for h_topic, h_score, h_subs, _ in sorted(heading_topic_matches, key=lambda x: -x[1]):
            if h_topic.id == best_topic.id:
                continue
            h_sorted = sorted(h_subs, key=lambda m: (-m.score, m.subtopic_slug))[:2]
            if h_sorted:
                for hm in h_sorted:
                    if hm.subtopic_id not in selected_sub_ids:
                        selected_sub_ids.add(hm.subtopic_id)
                        selected_matches.append(hm)
            else:
                t_subs = subs_by_topic.get(h_topic.id, ())
                if t_subs:
                    intro_s = t_subs[0]
                    if intro_s.id not in selected_sub_ids:
                        selected_sub_ids.add(intro_s.id)
                        t_lang = lang_by_id.get(h_topic.language_id) if h_topic.language_id else effective_lang
                        cb, cv = _confidence_from_score(h_score)
                        selected_matches.append(
                            CurriculumSubtopicMatch(
                                language_slug=t_lang or effective_lang,
                                topic_id=h_topic.id,
                                topic_slug=h_topic.slug,
                                topic_title=h_topic.title,
                                subtopic_id=intro_s.id,
                                subtopic_slug=intro_s.slug,
                                subtopic_title=intro_s.title,
                                concept_id=intro_s.concept_id,
                                score=h_score,
                                confidence=cb,
                                confidence_value=cv,
                                is_broad_topic_fallback=True,
                            )
                        )
        matched_subtopics: tuple[CurriculumSubtopicMatch, ...] = tuple(selected_matches)
    else:
        # Anti-inflation: cap strongly matched subtopics to max 2 per turn when no assistant signals
        candidate_subtopic_matches.sort(key=lambda m: (-m.score, m.subtopic_slug))
        matched_subtopics = tuple(candidate_subtopic_matches[:2])

    # Broad-topic fallback: if a topic matched broadly without a specific subtopic >= 15,
    # credit ONLY that topic's introductory/first subtopic.
    if best_topic is not None and not matched_subtopics:
        topic_subs = subs_by_topic.get(best_topic.id, [])
        intro_sub = best_subtopic or (topic_subs[0] if topic_subs else None)
        if intro_sub is not None:
            best_subtopic = intro_sub
            topic_lang = lang_by_id.get(best_topic.language_id) if best_topic.language_id else effective_lang
            conf_band, conf_val = _confidence_from_score(best_score)
            matched_subtopics = (
                CurriculumSubtopicMatch(
                    language_slug=topic_lang or effective_lang,
                    topic_id=best_topic.id,
                    topic_slug=best_topic.slug,
                    topic_title=best_topic.title,
                    subtopic_id=intro_sub.id,
                    subtopic_slug=intro_sub.slug,
                    subtopic_title=intro_sub.title,
                    concept_id=intro_sub.concept_id,
                    score=best_score,
                    confidence=conf_band,
                    confidence_value=conf_val,
                    is_broad_topic_fallback=True,
                ),
            )
    elif best_topic is not None and best_subtopic is None and matched_subtopics:
        first_m = matched_subtopics[0]
        best_subtopic = next(
            (s for s in subs_by_topic.get(best_topic.id, ()) if s.id == first_m.subtopic_id),
            None,
        )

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
    conf_band, conf_val = _confidence_from_score(best_score)

    if best_topic is not None:
        matched_lang = lang_by_id.get(best_topic.language_id) if best_topic.language_id else effective_lang
        auto_title = generate_auto_title(best_topic.title, language_slug=matched_lang)
        return TopicDetectionResult(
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
            confidence=conf_band,
            confidence_score=conf_val,
            matched_subtopics=matched_subtopics,
            general_category=None,
        )

    custom_title = cleaned_query[:MAX_CUSTOM_TOPIC_LEN].strip()
    custom_labels = _extract_custom_labels(cleaned_query)
    auto_title = generate_auto_title(custom_title, language_slug=effective_lang, prompt_text=cleaned_query)
    return TopicDetectionResult(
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
        confidence=conf_band,
        confidence_score=conf_val,
        matched_subtopics=(),
        general_category=classify_general_category(cleaned_query),
    )


def detect_topic_and_concepts(
    db: Session,
    *,
    query: str,
    language_slug: str | None = None,
    preferred_language: str | None = None,
    conversation_context: ConversationClassificationContext | None = None,
    provider: LLMProvider | None = None,
    use_ai: bool = False,
) -> TopicDetectionResult:
    deterministic = detect_curriculum_matches(
        db,
        query=query,
        language_slug=language_slug,
        preferred_language=preferred_language,
        conversation_context=conversation_context,
    )
    if not use_ai or provider is None:
        return deterministic

    cleaned_query = _normalize_whitespace(query)
    concepts = list(db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars())
    concept_by_slug = {c.slug: c for c in concepts}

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
            confidence=deterministic.confidence,
            confidence_score=deterministic.confidence_score,
            matched_subtopics=deterministic.matched_subtopics,
            general_category=deterministic.general_category,
        )
    except (AIAdmissionBusyError, LLMProviderError, TimeoutError, ValueError, Exception):
        return deterministic
