"""Retrieval scoring against HERB's `citations`.

Pure set comparison, no model, $0. Note carefully what this metric is and is not:
HERB itself NEVER scores retrieval — `citations` is only ever carried through its
code (oracle_eval.py:97, rag.py:205) and never compared against anything, and the
published 32.96 is an *answer* score. So this number is ours, defined here, and it
is not comparable to any published figure. That is exactly why the BM25 baseline in
bm25.py is not optional: it is the only baseline that exists.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Score:
    n: int
    recall: float
    precision: float
    f1: float
    mean_retrieved: float
    mean_gold: float

    def __str__(self) -> str:
        return (f"n={self.n}  recall={self.recall:.3f}  precision={self.precision:.3f}  "
                f"f1={self.f1:.3f}  |retrieved|={self.mean_retrieved:.1f}  |gold|={self.mean_gold:.1f}")


def score_one(retrieved: set[str], gold: set[str]) -> tuple[float, float]:
    """(recall, precision) for one question. Empty gold is skipped by the caller."""
    if not gold:
        return (0.0, 0.0)
    hit = len(retrieved & gold)
    recall = hit / len(gold)
    precision = hit / len(retrieved) if retrieved else 0.0
    return recall, precision


def score(results: dict[str, set[str]], gold: dict[str, set[str]]) -> Score:
    """Macro-averaged over questions — every question counts once regardless of size.

    Macro, not micro, because a question with 683 citations must not drown out 200
    questions with 11. Precision is always reported alongside recall: recall near
    1.0 with low precision means we returned everything, which is a bug, not a win.
    """
    rs, ps, nret, ngold = [], [], [], []
    for qid, g in gold.items():
        if not g:
            continue
        r, p = score_one(results.get(qid, set()), g)
        rs.append(r)
        ps.append(p)
        nret.append(len(results.get(qid, set())))
        ngold.append(len(g))
    if not rs:
        raise ValueError("no questions with non-empty gold citations — nothing to score")
    recall = sum(rs) / len(rs)
    precision = sum(ps) / len(ps)
    f1 = 2 * recall * precision / (recall + precision) if (recall + precision) else 0.0
    return Score(len(rs), recall, precision, f1,
                 sum(nret) / len(nret), sum(ngold) / len(ngold))


def by_type(results: dict[str, set[str]], gold: dict[str, set[str]],
            qtype: dict[str, str]) -> dict[str, Score]:
    """Per-question-type breakdown. Required by the Phase 3 acceptance criteria."""
    out = {}
    for t in sorted(set(qtype.values())):
        sub_gold = {q: g for q, g in gold.items() if qtype.get(q) == t}
        if sub_gold:
            out[t] = score(results, sub_gold)
    return out
