"""Experiment D: Topic Tagging with Typos & Multi-Turn Context — N = 40 messages."""

from __future__ import annotations

import json
import time
from typing import Any

from eval.datasets import EXP_D_MESSAGES
from eval.env_utils import DisposableEnv
from eval.metrics import pct_with_ci


def _naive_exact_keyword_matcher(
    query: str,
    catalog_rows: list[dict[str, Any]],
) -> set[str]:
    """~20-line baseline: case-insensitive exact substring match, no fuzzy matching, no multi-turn context."""
    q = f" {query.lower()} "
    best_score = 0
    best_slugs: set[str] = set()
    for row in catalog_rows:
        score = 0
        if row["title_lower"] in q:
            score += 3
        for kw in row["keywords"]:
            if len(kw) >= 3 and kw in q:
                score += 2
        if score > best_score:
            best_score = score
            best_slugs = {row["slug"]}
        elif score > 0 and score == best_score:
            best_slugs.add(row["slug"])
    return best_slugs


def _compute_micro_f1(preds: list[set[str]], truths: list[set[str]]) -> float:
    tp = fp = fn = 0
    for pred, truth in zip(preds, truths):
        tp += len(pred & truth)
        fp += len(pred - truth)
        fn += len(truth - pred)
    if (2 * tp + fp + fn) == 0:
        return 0.0
    return round((2 * tp) / (2 * tp + fp + fn), 4)


def run_experiment_d(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from sqlalchemy import select

    from app.models.curriculum import ProgrammingLanguage, Subtopic, Topic
    from app.services.topic_detection import ConversationClassificationContext, detect_topic_and_concepts

    with env.SessionLocal() as db:
        langs = {r.id: r.slug for r in db.execute(select(ProgrammingLanguage)).scalars()}
        topics = {r.id: r for r in db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars()}
        topics_by_slug = {t.slug: t for t in topics.values()}
        subtopics = list(db.execute(select(Subtopic).where(Subtopic.is_active.is_(True))).scalars())

        catalog_rows: list[dict[str, Any]] = []
        for s in subtopics:
            kws: list[str] = []
            if s.keywords_json:
                try:
                    loaded = json.loads(s.keywords_json)
                    if isinstance(loaded, list):
                        kws = [str(k).strip().lower() for k in loaded if str(k).strip()]
                except Exception:
                    pass
            t = topics.get(s.topic_id)
            lang_slug = langs.get(t.language_id) if t and t.language_id else None
            catalog_rows.append(
                {
                    "slug": s.slug,
                    "language": lang_slug,
                    "title_lower": s.title.lower(),
                    "keywords": kws,
                }
            )

        b_preds: list[set[str]] = []
        sb_preds: list[set[str]] = []
        truths: list[set[str]] = []
        rows: list[dict[str, Any]] = []
        failure_notes: list[str] = []

        subset_stats: dict[str, dict[str, int]] = {
            "clean": {"total": 0, "b_ok": 0, "sb_ok": 0},
            "typo": {"total": 0, "b_ok": 0, "sb_ok": 0},
            "multi_turn": {"total": 0, "b_ok": 0, "sb_ok": 0},
        }

        for item in EXP_D_MESSAGES:
            truth = set(item["expected_subtopics"])
            truths.append(truth)
            subset = item["subset"]
            subset_stats[subset]["total"] += 1

            # Baseline (no language filter/fuzzy/context)
            b_set = _naive_exact_keyword_matcher(item["query"], catalog_rows)
            b_preds.append(b_set)
            b_ok = b_set == truth
            if b_ok:
                subset_stats[subset]["b_ok"] += 1

            # Study Buddy
            ctx = None
            if subset == "multi_turn":
                ctx_topic = topics_by_slug.get(item.get("context_topic_slug", ""))
                ctx = ConversationClassificationContext(
                    language_slug=item.get("context_language"),
                    topic_id=ctx_topic.id if ctx_topic else None,
                    recent_messages=tuple(item.get("recent_messages", [])),
                )

            t0 = time.perf_counter()
            res = detect_topic_and_concepts(
                db,
                query=item["query"],
                conversation_context=ctx,
                use_ai=False,
            )
            elapsed = time.perf_counter() - t0

            sb_set: set[str] = set()
            if res.matched_subtopics:
                sb_set = {m.subtopic_slug for m in res.matched_subtopics}
            elif res.matched_subtopic_slug:
                sb_set = {res.matched_subtopic_slug}

            sb_preds.append(sb_set)
            sb_ok = sb_set == truth or (truth.issubset(sb_set) and len(sb_set) == 1)
            # Exact set match check
            sb_exact = sb_set == truth
            if sb_exact:
                subset_stats[subset]["sb_ok"] += 1
            else:
                failure_notes.append(
                    f"{item['id']} ({subset}): '{item['query']}' -> got {sorted(sb_set)}, expected {sorted(truth)}"
                )

            rows.append(
                {
                    "experiment_id": "D",
                    "item_id": item["id"],
                    "language": item["language"],
                    "input": item["query"],
                    "baseline_output": ",".join(sorted(b_set)),
                    "study_buddy_output": ",".join(sorted(sb_set)),
                    "ground_truth": ",".join(sorted(truth)),
                    "baseline_pass": b_ok,
                    "study_buddy_pass": sb_exact,
                    "latency_s": round(elapsed, 4),
                    "notes": f"subset={subset};conf={res.confidence}",
                }
            )

    b_total_ok = sum(v["b_ok"] for v in subset_stats.values())
    sb_total_ok = sum(v["sb_ok"] for v in subset_stats.values())
    n_total = len(EXP_D_MESSAGES)

    summary = {
        "status": "completed",
        "N": n_total,
        "baseline": {
            "exact_set_accuracy": pct_with_ci(b_total_ok, n_total),
            "micro_f1": _compute_micro_f1(b_preds, truths),
        },
        "study_buddy": {
            "exact_set_accuracy": pct_with_ci(sb_total_ok, n_total),
            "micro_f1": _compute_micro_f1(sb_preds, truths),
        },
        "subsets": {
            k: {
                "N": v["total"],
                "baseline": pct_with_ci(v["b_ok"], v["total"]),
                "study_buddy": pct_with_ci(v["sb_ok"], v["total"]),
            }
            for k, v in subset_stats.items()
        },
        "failure_notes": failure_notes,
    }
    return summary, rows
