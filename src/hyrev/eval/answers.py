"""Answer-projection evaluation, scored with HERB's own set-F1. Zero LLM calls.

Run in ORACLE mode (gold citations as the evidence set) this measures the ceiling:
how well we answer if retrieval were perfect. That separates two failure modes that
are otherwise impossible to tell apart — bad retrieval vs bad answer projection —
and it needs no graph, so it can run before ingest finishes.

f1_score_sets is reimplemented exactly as HERB defines it (evaluate.py:143-181),
including the normalize() that strips articles and punctuation, so the numbers are
computed the same way even though we skip the gpt-4o extraction step.
"""
from __future__ import annotations

import glob
import json
import os
import re
import string
from collections import defaultdict

from hyrev.query.answer import (ProductIndex, answer_company, answer_person,
                                answer_pr, answer_url, load_customers, load_employees)
from hyrev.query.scope import Gazetteer

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")


def normalize(answer: str) -> str:
    """Port of HERB evaluate.py:143-153, verbatim in behaviour."""
    text = answer.lower()
    text = "".join(ch for ch in text if ch not in set(string.punctuation))
    text = re.sub(r"\b(a|an|the)\b", " ", text)
    return " ".join(text.split())


def f1_score_sets(y_true, y_pred) -> float:
    """Port of HERB evaluate.py:170-181. Symmetric, so argument order is harmless."""
    a = {normalize(str(e)) for e in y_true}
    b = {normalize(str(e)) for e in y_pred}
    tp = len(a & b)
    fp = len(b - a)
    fn = len(a - b)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return 2 * p * r / (p + r) if p + r else 0.0


def main(oracle: bool = True):
    gaz = Gazetteer()
    employees = load_employees()
    customers = load_customers()
    scores: dict[str, list[float]] = defaultdict(list)

    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))
        for q in d["answerable_questions"]:
            qtype = q["type"]
            if qtype == "content":
                continue                     # needs a judge; not scored here
            evidence = set(q["citations"]) if oracle else set()
            scope = gaz.resolve(q["question"])

            if qtype == "person":
                from hyrev.query.answer import AGGREGATE_Q
                got = answer_person(product, evidence, scope.roles, employees,
                                    aggregate=bool(AGGREGATE_Q.search(q["question"])))
            elif qtype == "url":
                external = bool(re.search(r"competitor", q["question"], re.I))
                got = answer_url(product, evidence, external_only=external)
            elif qtype == "pr":
                got = answer_pr(product, evidence, scope.statuses or None)
            elif qtype == "company":
                agg = "max" if re.search(r"\bmaximum|most|highest\b", q["question"], re.I) else None
                got = answer_company(product, evidence, customers, aggregate=agg)
            else:
                continue
            scores[qtype].append(f1_score_sets(got, q["ground_truth"]))

    mode = "ORACLE (gold citations as evidence)" if oracle else "RETRIEVED"
    print("=" * 66)
    print(f"ANSWER PROJECTION — {mode}, extraction-free set F1, $0")
    print("=" * 66)
    total, n = 0.0, 0
    for t in sorted(scores):
        v = scores[t]
        print(f"  {t:<9} n={len(v):<4} F1={sum(v)/len(v):.3f}")
        total += sum(v)
        n += len(v)
    print(f"  {'ALL':<9} n={n:<4} F1={total/n:.3f}")
    print("  note: 'extraction-free' — HERB's harness runs answers through gpt-4o to")
    print("  extract ids first. We emit exact sets, so this is an upper bound on it.")
    print("=" * 66)

    os.makedirs("results", exist_ok=True)
    json.dump({"mode": "oracle" if oracle else "retrieved",
               "by_type": {t: {"n": len(v), "f1": sum(v) / len(v)} for t, v in scores.items()},
               "all": {"n": n, "f1": total / n}},
              open(f"results/answers_{'oracle' if oracle else 'retrieved'}.json", "w"), indent=1)
    print(f"-> results/answers_{'oracle' if oracle else 'retrieved'}.json")


if __name__ == "__main__":
    main(oracle=True)
