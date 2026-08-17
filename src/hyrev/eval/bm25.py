"""BM25 lexical baseline — the only baseline that exists for this metric.

HERB publishes no retrieval number, so "graph traversal beats vector RAG" is not a
claim we can make against a published figure. What we CAN do is build an honest
lexical baseline on the identical dev subset and the identical artifact corpus, and
report the difference.

Fairness rules applied here, so nobody can say the baseline was strawmanned:
  - Artifact text is built exactly the way HERB's own oracle_eval.py builds it
    (oracle_eval.py:60-92), so BM25 sees the same content our graph indexes.
  - BM25 is scored PER PRODUCT, not over all 38,600 artifacts. Every HERB question
    is product-scoped, so a global index would be a strawman: it would lose on
    scope alone rather than on ranking. Per-product is the strongest fair form.
  - Reported at several k, including k far above the median gold size of 52, so the
    comparison is not rigged by truncating at a small k.
"""
from __future__ import annotations

import glob
import json
import os
import re

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")
TOKEN = re.compile(r"[a-z0-9_]+")


def artifact_texts(product_json: dict) -> dict[str, str]:
    """id -> searchable text, mirroring HERB's oracle_eval.py content_map."""
    m: dict[str, str] = {}
    for u in product_json["slack"]:
        uid = u["Message"]["User"]
        # Top-level "id", NOT User.utteranceID: the dataset field is actually spelled
        # "utterranceID" (double r), so HERB's own oracle_eval.py:61 KeyErrors on its
        # own data. The top-level id carries the same value and is spelled correctly.
        m[u["id"]] = f"{uid['userId']}: {uid['text']}"
    for d in product_json["documents"]:
        m[d["id"]] = (f"Doc ID: {d['id']}\nLink: {d['document_link']}\n{d['date']}\n"
                      f"Author: {d['author']}\n\n{d['type']}\n{d['content']}")
    for d in product_json["meeting_transcripts"]:
        m[d["id"]] = (f"Meeting ID: {d['id']}\n{d['date']}\n"
                      f"Participants: {d['participants']}\n\n{d['transcript']}")
    for d in product_json["meeting_chats"]:
        m[d["id"]] = f"Meeting ID: {d['id']}\n\nChats:\n{d['text']}"
    for u in product_json["urls"]:
        m[u["id"]] = f"URL: {u['link']}\n\nDescription: {u['description']}"
    for pr in product_json["prs"]:
        s = (f"Title: {pr['title']}\nAuthor: {pr['user']['login']}\n"
             f"Created At: {pr['created_at']}\nState: {pr['state']}\n"
             f"Mergeable: {pr['mergeable']}\nMerged: {pr['merged']}\n"
             f"Link: {pr['link']}\nSummary: {pr['summary']}\n\nReviews:\n")
        for r in pr["reviews"]:
            s += (f"- {r['state']} by {r['user']['login']} at "
                  f"{r.get('submitted_at')}: {r.get('comment')}\n")
        m[pr["id"]] = s
    return m


def tok(s: str) -> list[str]:
    return TOKEN.findall(s.lower())


def run(ks=(10, 20, 50, 100, 200, 500), qids: set[str] | None = None):
    """Returns {k: {qid: retrieved_ids}} plus the gold map, for the dev subset."""
    from rank_bm25 import BM25Okapi

    results: dict[int, dict[str, set[str]]] = {k: {} for k in ks}
    gold: dict[str, set[str]] = {}
    qtype: dict[str, str] = {}

    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))
        texts = artifact_texts(d)
        ids = list(texts)
        corpus = [tok(texts[i]) for i in ids]
        bm = BM25Okapi(corpus)

        for i, q in enumerate(d["answerable_questions"]):
            qid = f"{product}::a{i}"
            if qids is not None and qid not in qids:
                continue
            if not q["citations"]:
                continue
            gold[qid] = set(q["citations"])
            qtype[qid] = q["type"]
            scores = bm.get_scores(tok(q["question"]))
            order = sorted(range(len(ids)), key=lambda j: -scores[j])
            for k in ks:
                results[k][qid] = {ids[j] for j in order[:k]}
    return results, gold, qtype


if __name__ == "__main__":
    from hyrev.eval import retrieval
    from hyrev.eval.questions import dev_subset

    dev = {q.qid for q in dev_subset()}
    res, gold, qtype = run(qids=dev)
    print(f"BM25 per-product lexical baseline, dev subset n={len(gold)}")
    print(f"{'k':>5}  {'recall':>7}  {'precision':>9}  {'f1':>6}")
    best = None
    for k in sorted(res):
        s = retrieval.score(res[k], gold)
        print(f"{k:>5}  {s.recall:>7.3f}  {s.precision:>9.3f}  {s.f1:>6.3f}")
        if best is None or s.recall > best[1].recall:
            best = (k, s)
    print(f"\nbest recall: k={best[0]}  {best[1]}")
    os.makedirs("results", exist_ok=True)
    json.dump({str(k): {"recall": retrieval.score(res[k], gold).recall,
                        "precision": retrieval.score(res[k], gold).precision,
                        "f1": retrieval.score(res[k], gold).f1} for k in sorted(res)},
              open("results/bm25_baseline.json", "w"), indent=1)
    print("-> results/bm25_baseline.json")
