"""Load HERB questions and define the fixed dev subset.

The dev subset is frozen here and written to results/dev_subset.json so that every
number we report names the exact question set it was computed on. Tuning on the
full set and reporting the same number is the failure mode this file exists to
prevent (AGENT-BRIEF.md, "Measurement discipline").
"""
from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass, field

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")
DEV_SIZE = 200
DEV_SEED = "hyrev-dev-v1"          # changing this changes the subset; don't


@dataclass
class Question:
    qid: str                        # product::index, stable across runs
    product: str
    question: str
    qtype: str
    ground_truth: list
    citations: list = field(default_factory=list)
    answerable: bool = True


def load_all() -> list[Question]:
    """Every question in HERB, answerable and unanswerable, in a stable order."""
    out = []
    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))
        for i, q in enumerate(d["answerable_questions"]):
            out.append(Question(
                qid=f"{product}::a{i}", product=product, question=q["question"],
                qtype=q["type"], ground_truth=q["ground_truth"],
                citations=list(q["citations"]), answerable=True))
        for i, q in enumerate(d["unanswerable_questions"]):
            text = q if isinstance(q, str) else q.get("question", "")
            out.append(Question(
                qid=f"{product}::u{i}", product=product, question=text,
                qtype="unanswerable", ground_truth=[], citations=[], answerable=False))
    return out


def dev_subset(questions: list[Question] | None = None, size: int = DEV_SIZE) -> list[Question]:
    """A fixed, reproducible subset of ANSWERABLE questions, stratified by type.

    Deterministic without `random`: rank by a stable hash of (seed, qid) inside each
    type, then take a proportional share. Same input always yields the same subset,
    on any machine, in any Python version.
    """
    import hashlib

    questions = questions or load_all()
    answerable = [q for q in questions if q.answerable]
    by_type: dict[str, list[Question]] = {}
    for q in answerable:
        by_type.setdefault(q.qtype, []).append(q)

    def rank(q: Question) -> str:
        return hashlib.sha256(f"{DEV_SEED}:{q.qid}".encode()).hexdigest()

    chosen: list[Question] = []
    total = len(answerable)
    for qtype, qs in sorted(by_type.items()):
        share = max(1, round(size * len(qs) / total))
        chosen.extend(sorted(qs, key=rank)[:share])
    return sorted(chosen, key=lambda q: q.qid)


def write_dev_subset(path: str = "results/dev_subset.json") -> dict:
    qs = dev_subset()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    meta = {
        "seed": DEV_SEED,
        "size": len(qs),
        "by_type": {t: sum(1 for q in qs if q.qtype == t) for t in sorted({q.qtype for q in qs})},
        "qids": [q.qid for q in qs],
    }
    json.dump(meta, open(path, "w"), indent=1)
    return meta


if __name__ == "__main__":
    allq = load_all()
    ans = [q for q in allq if q.answerable]
    print(f"total questions: {len(allq)}  answerable: {len(ans)}  unanswerable: {len(allq)-len(ans)}")
    types = {}
    for q in ans:
        types[q.qtype] = types.get(q.qtype, 0) + 1
    print(f"answerable by type: {types}")
    cites = sorted(len(q.citations) for q in ans)
    print(f"citations per answerable question: min={cites[0]} median={cites[len(cites)//2]} max={cites[-1]}")
    meta = write_dev_subset()
    print(f"dev subset: n={meta['size']} by_type={meta['by_type']} -> results/dev_subset.json")
