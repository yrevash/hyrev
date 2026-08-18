"""`content` evaluation — local model, $0, reported as indicative only.

238 of HERB's 815 answerable questions are prose and need generation. This runs
them through a LOCAL model (ollama / qwen2.5:7b) so the project's zero-spend
property holds, and scores them with the SAME local model as judge.

That self-judging is a real weakness and is labelled as such everywhere it appears:
`indicative_only: true` in the JSON, and kept out of the README's headline table.
It is evidence that the content path WORKS end to end, not evidence of its quality
relative to the paper's gpt-4o-judged 32.96.
"""
from __future__ import annotations

import json
import os
import sys
import time

from hyrev.eval.questions import dev_subset
from hyrev.query import content
from hyrev.query.answer import load_employees
from hyrev.query.scope import Gazetteer


def main(limit: int | None = None):
    if not content.available():
        raise SystemExit("ollama is not serving on 127.0.0.1:11434 — start it, or skip content")

    gaz = Gazetteer()
    employees = load_employees()
    qs = [q for q in dev_subset() if q.qtype == "content"]
    if limit:
        qs = qs[:limit]

    scores, empties, rows = [], 0, []
    t0 = time.time()
    for i, q in enumerate(qs, 1):
        scope = gaz.resolve(q.question)
        product = scope.product or q.product
        try:
            ans, used = content.answer(product, q.question, scope.roles, employees)
        except Exception as e:                     # a dead model must not look like a zero
            print(f"  [{i}/{len(qs)}] GENERATION FAILED: {e}", flush=True)
            continue
        if not ans or len(ans.strip()) < 3:
            empties += 1
            scores.append(0)
            rows.append({"qid": q.qid, "score": 0, "empty": True})
            print(f"  [{i}/{len(qs)}] empty answer", flush=True)
            continue
        s = content.judge(q.question, q.ground_truth, ans)
        scores.append(s)
        rows.append({"qid": q.qid, "score": s, "evidence": len(used),
                     "answer": ans[:400]})
        print(f"  [{i}/{len(qs)}] score={s:<3} ev={len(used):<4} {q.question[:58]}", flush=True)

    wall = time.time() - t0
    avg = sum(scores) / len(scores) if scores else 0.0
    print()
    print("=" * 70)
    print(f"CONTENT — local model ({content.MODEL}), self-judged, $0")
    print("=" * 70)
    print(f"  n={len(scores)}  mean score={avg:.1f}/100  empty answers={empties}")
    print(f"  wall {wall/60:.1f} min   API spend $0.00")
    print("  INDICATIVE ONLY: generated and judged by the same local 7B model, so")
    print("  this is NOT comparable to the paper's gpt-4o-judged 32.96. It shows the")
    print("  content path works end to end, not how good it is.")
    print("=" * 70)

    os.makedirs("results", exist_ok=True)
    json.dump({"model": content.MODEL, "judge": content.MODEL, "indicative_only": True,
               "n": len(scores), "mean_score_0_100": avg, "empty_answers": empties,
               "spend_usd": 0.0, "wall_minutes": wall / 60, "rows": rows},
              open("results/content.json", "w"), indent=1)
    print("-> results/content.json")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
