"""Abstention evaluation on the competitor-demo family — $0, no model.

This is the sharpest structural-abstention case in HERB and it is fully decidable
from typed edges, so it is worth scoring on its own rather than burying it in an
aggregate. Reads HERB directly so it can run before the graph is loaded.
"""
from __future__ import annotations

import glob
import json
import os

from hyrev.query.abstain import competitor_demo_evidence

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")


def main():
    tp = fp = tn = fn = 0
    gold_total = gold_recovered = 0
    mismatches = []

    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))

        answerable = any("competitor" in q["question"].lower() and q["ground_truth"]
                         for q in d["answerable_questions"])
        unanswerable = any("competitor" in (q if isinstance(q, str) else q.get("question", "")).lower()
                           for q in d["unanswerable_questions"])

        evidence = competitor_demo_evidence(d.get("urls", []))
        predicted_answerable = bool(evidence)

        if predicted_answerable and answerable:
            tp += 1
        elif predicted_answerable and not answerable:
            fp += 1
            mismatches.append((product, answerable, predicted_answerable, len(evidence)))
        elif not predicted_answerable and not answerable:
            tn += 1
        else:
            fn += 1
            mismatches.append((product, answerable, predicted_answerable, len(evidence)))

        if answerable:
            gold = set()
            for q in d["answerable_questions"]:
                if "competitor" in q["question"].lower() and q["type"] == "url":
                    gold |= set(q["ground_truth"])
            got = {u["link"] for u in d.get("urls", []) if u["id"] in evidence}
            gold_total += len(gold)
            gold_recovered += len(gold & got)

        assert not (answerable and unanswerable), f"{product} in both sets"

    n = tp + fp + tn + fn
    acc = (tp + tn) / n if n else 0.0
    print("=" * 62)
    print("STRUCTURAL ABSTENTION — competitor-demo family, all 30 products")
    print("=" * 62)
    print(f"  rule: Url.host != '{__import__('hyrev.query.abstain', fromlist=['x']).INTERNAL_HOST}'"
          f" AND '/demo' in path")
    print(f"  TP={tp}  FP={fp}  TN={tn}  FN={fn}   accuracy={acc:.3f}  n={n}")
    print(f"  gold URLs recovered: {gold_recovered}/{gold_total}")
    for m in mismatches:
        print(f"  MISMATCH {m[0]}: answerable={m[1]} predicted={m[2]} evidence={m[3]}")
    print("=" * 62)

    os.makedirs("results", exist_ok=True)
    json.dump({"tp": tp, "fp": fp, "tn": tn, "fn": fn, "accuracy": acc, "n": n,
               "gold_recovered": gold_recovered, "gold_total": gold_total},
              open("results/abstention.json", "w"), indent=1)
    print("-> results/abstention.json")
    return acc


if __name__ == "__main__":
    main()
