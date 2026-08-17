"""End-to-end: scope -> graph retrieval -> answer projection, scored with HERB's F1.

This is the number that actually matters. `answers.py --oracle` measures the answer
ceiling given perfect retrieval; this measures what the system really does, and the
gap between them is exactly how much retrieval is costing us.

Zero LLM calls: the four set-typed families are projections over the graph, and
`content` is excluded because it is the only family that genuinely needs a judge.
"""
from __future__ import annotations

import json
import os
import re
import time

from hyrev.eval.answers import f1_score_sets
from hyrev.eval.questions import dev_subset
from hyrev.query import refine as refine_mod
from hyrev.query import traverse
from hyrev.query.answer import (AGGREGATE_Q, answer_company, answer_person,
                                answer_pr, answer_url, load_customers, load_employees)
from hyrev.query.scope import Gazetteer


def main():
    gaz = Gazetteer()
    employees = load_employees()
    customers = load_customers()
    dev = dev_subset()
    cache: dict[str, traverse.Retrieval] = {}

    scores: dict[str, list[float]] = {}
    t0 = time.time()
    llm_calls = 0

    for q in dev:
        if q.qtype == "content":
            continue
        scope = gaz.resolve(q.question)
        if not scope.product:
            scores.setdefault(q.qtype, []).append(0.0)
            continue
        if scope.product not in cache:
            cache[scope.product] = traverse.product_scope(scope.product)
        evidence, _ = refine_mod.refine(cache[scope.product].artifacts, scope, gaz)

        if q.qtype == "person":
            got = answer_person(scope.product, evidence, scope.roles, employees,
                                aggregate=bool(AGGREGATE_Q.search(q.question)))
        elif q.qtype == "url":
            got = answer_url(scope.product, evidence,
                             external_only=bool(re.search(r"competitor", q.question, re.I)))
        elif q.qtype == "pr":
            got = answer_pr(scope.product, evidence)
        elif q.qtype == "company":
            agg = "max" if re.search(r"\bmaximum|most|highest\b", q.question, re.I) else None
            got = answer_company(scope.product, evidence, customers, aggregate=agg)
        else:
            continue
        scores.setdefault(q.qtype, []).append(f1_score_sets(got, q.ground_truth))

    wall = time.time() - t0
    oracle = {}
    if os.path.exists("results/answers_oracle.json"):
        oracle = json.load(open("results/answers_oracle.json")).get("by_type", {})

    print("=" * 74)
    print("END TO END — graph retrieval + answer projection, dev subset, $0")
    print("=" * 74)
    print(f"  {'type':<9} {'n':>4}  {'F1':>6}   {'oracle F1':>9}   {'retrieval cost':>14}")
    total, n = 0.0, 0
    for t in sorted(scores):
        v = scores[t]
        f1 = sum(v) / len(v)
        orc = oracle.get(t, {}).get("f1")
        gap = f"{orc - f1:+.3f}" if orc is not None else "—"
        print(f"  {t:<9} {len(v):>4}  {f1:>6.3f}   "
              f"{(f'{orc:.3f}' if orc is not None else '—'):>9}   {gap:>14}")
        total += sum(v)
        n += len(v)
    print(f"  {'ALL':<9} {n:>4}  {total/n:>6.3f}")
    print()
    print(f"  wall {wall:.1f} s   LLM calls: {llm_calls}   spend: $0.00")
    print("  'oracle F1' = same projection given gold citations. The gap is what")
    print("  retrieval costs us; F1 above is extraction-free (see answers.py).")
    print("=" * 74)

    os.makedirs("results", exist_ok=True)
    json.dump({"by_type": {t: {"n": len(v), "f1": sum(v) / len(v)} for t, v in scores.items()},
               "all": {"n": n, "f1": total / n}, "llm_calls": llm_calls, "spend_usd": 0.0},
              open("results/end_to_end.json", "w"), indent=1)
    print("-> results/end_to_end.json")


if __name__ == "__main__":
    main()
