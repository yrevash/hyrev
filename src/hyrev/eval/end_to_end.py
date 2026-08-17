"""End-to-end: scope -> graph retrieval -> per-type routing -> answer, HERB set F1.

This is the number that matters. `answers.py` measures the answer ceiling given
perfect retrieval; this measures what the system really does, and the gap is what
retrieval costs.

**Where the work happens.** The product scope reduction (38,600 -> ~1,300) is one
`algo.MSpaths` call executed inside HydraDB. The conversation re-rank used by the
`pr` route is a client-side pass over the artifacts that traversal returned — it is
a re-rank of graph output, not a substitute for it, and it is described that way in
the README rather than claimed as in-database work.

**Why routing by type rather than one global setting.** Measured: narrowing to the
top-N conversations takes `pr` from 0.100 to 0.250 but takes `person` from 0.271 to
0.224 and `company` from 0.589 to 0.516. `pr` is the only family whose answer is
named by an explicit in-conversation reference ("PR#7"), so narrowing finds it;
the others are answered by who spoke across the whole product, so narrowing loses
them. One global depth cannot serve both, and pretending otherwise costs score.

Zero LLM calls.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import defaultdict

from hyrev.eval.answers import f1_score_sets
from hyrev.eval.questions import dev_subset
from hyrev.query import traverse
from hyrev.query.answer import (ProductIndex, wants_argmax, answer_company,
                                answer_person, answer_pr, answer_url,
                                load_customers, load_employees)
from hyrev.query.conversations import Conversations, content_words
from hyrev.query.scope import Gazetteer

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")
PR_TOP_N = 10          # broad optimum: 6..14 all land within 0.003 of each other
PERSON_TOP_N = 8       # marginal (0.271 -> 0.275); kept because it is the measured
                       # optimum, but it is within noise and should not be oversold


def main():
    gaz = Gazetteer()
    employees = load_employees()
    customers = load_customers()
    dev = dev_subset()
    cache: dict[str, traverse.Retrieval] = {}
    scores: dict[str, list[float]] = defaultdict(list)
    t0 = time.time()

    for q in dev:
        if q.qtype == "content":
            continue
        scope = gaz.resolve(q.question)
        if not scope.product:
            scores[q.qtype].append(0.0)
            continue

        if scope.product not in cache:
            cache[scope.product] = traverse.product_scope(scope.product)
        evidence = cache[scope.product].artifacts
        idx = ProductIndex.get(scope.product)

        if q.qtype == "pr":
            # Route via the MENTIONS_PR relation: rank the conversations the
            # traversal returned, then take the PRs those conversations name.
            convs = Conversations.get(scope.product)
            qdocs = {i for i, x in idx.docs.items()
                     if x["type"].lower() in q.question.lower()}
            ranked = convs.score(content_words(q.question), set(scope.roles),
                                 qdocs, employees)
            bynum = {p["number"]: p for p in idx.prs.values()
                     if "/salesforce/" in p.get("link", "")}
            nums = convs.top_prs(ranked, PR_TOP_N)
            got = sorted({bynum[x]["link"] for x in nums if x in bynum})
        elif q.qtype == "person":
            # Narrowing helps person only in combination with the stricter
            # singular-argmax rule; with the looser rule it hurt, because a wide
            # argmax was silently compensating for wide retrieval.
            convs = Conversations.get(scope.product)
            qdocs = {i for i, x in idx.docs.items()
                     if x["type"].lower() in q.question.lower()}
            ranked = convs.score(content_words(q.question), set(scope.roles),
                                 qdocs, employees)
            non_slack = set(idx.docs) | set(idx.transcripts) | set(idx.chats) | \
                set(idx.urls) | set(idx.prs)
            ev = convs.top_ids(ranked, PERSON_TOP_N) | non_slack
            got = answer_person(scope.product, ev, scope.roles, employees,
                                aggregate=wants_argmax(q.question))
        elif q.qtype == "url":
            got = answer_url(scope.product, evidence,
                             external_only=bool(re.search(r"competitor", q.question, re.I)))
        elif q.qtype == "company":
            agg = "max" if re.search(r"\bmaximum|most|highest\b", q.question, re.I) else None
            got = answer_company(scope.product, evidence, customers, aggregate=agg)
        else:
            continue
        scores[q.qtype].append(f1_score_sets(got, q.ground_truth))

    wall = time.time() - t0
    oracle = {}
    if os.path.exists("results/answers_oracle.json"):
        oracle = json.load(open("results/answers_oracle.json")).get("by_type", {})

    print("=" * 74)
    print("END TO END — graph retrieval + per-type routing, dev subset, $0")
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
    print(f"  wall {wall:.1f} s   LLM calls: 0   spend: $0.00")
    print("=" * 74)

    os.makedirs("results", exist_ok=True)
    json.dump({"by_type": {t: {"n": len(v), "f1": sum(v) / len(v)} for t, v in scores.items()},
               "all": {"n": n, "f1": total / n}, "llm_calls": 0, "spend_usd": 0.0,
               "pr_top_n": PR_TOP_N},
              open("results/end_to_end.json", "w"), indent=1)
    print("-> results/end_to_end.json")


if __name__ == "__main__":
    main()
