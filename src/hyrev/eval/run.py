"""Phase 3 evaluation: graph retrieval vs BM25 on the frozen dev subset.

This is the go/no-go gate. Recall must reach 0.85 AND clearly beat BM25, or the
thesis is wrong and we stop rather than build a UI over broken retrieval.

Recall near 1.0 is treated as a bug signal, not a triumph: if precision collapses
at the same time we are simply returning every artifact in the product, which is
not retrieval. Precision is printed on every row for exactly that reason.
"""
from __future__ import annotations

import json
import os
import statistics
import time

from hyrev.eval import retrieval
from hyrev.eval.questions import dev_subset, load_all
from hyrev.query import route as route_mod
from hyrev.query import traverse
from hyrev.query.answer import load_employees
from hyrev.query.scope import Gazetteer


_EMP = None


def retrieve_for(q, gaz: Gazetteer, cache: dict) -> tuple[set[str], float, str]:
    """Scope, walk, then route. Returns the evidence the system ACTUALLY uses.

    Measuring product-scope here while the pipeline answers from routed evidence
    would understate precision and misdescribe the system, so this scores the
    same set the answer layer sees.
    """
    global _EMP
    if _EMP is None:
        _EMP = load_employees()
    s = gaz.resolve(q.question)
    if not s.product:
        return set(), 0.0, ""
    if s.product not in cache:
        cache[s.product] = traverse.product_scope(s.product)
    r = cache[s.product]
    routed, _ = route_mod.route(s.product, q.qtype, q.question, s.roles, _EMP, r.artifacts)
    return r.artifacts, routed, r.ms, r.cypher


def preflight():
    """Fail loudly if the graph is not in the shape retrieval assumes.

    Without this, a missing `key` property makes every traversal return the empty
    set, which reads as "recall 0.0" rather than "you queried the wrong property".
    A silent zero is far more expensive than a crash.
    """
    from hyrev import db

    if not db.readyz():
        raise SystemExit("HydraDB is not ready — run `just up`")

    n_art = db.scalar("MATCH (n:Artifact) RETURN count(*) AS c") or 0
    if n_art == 0:
        raise SystemExit("graph has 0 Artifact nodes — run `just ingest` first")
    if n_art != 38600:
        print(f"  WARNING: {n_art} Artifact nodes, expected 38,600 — ingest may be incomplete")

    for label, prop in [("Product", "key"), ("Artifact", "key"), ("Artifact", "kind")]:
        rows = db.query(f"MATCH (n:{label}) RETURN n.{prop} AS v")
        present = sum(1 for r in rows[:500]
                      if isinstance(r[0], dict) and r[0].get("type") != "null")
        if present == 0:
            raise SystemExit(
                f"{label}.{prop} is missing on every sampled node. Retrieval selects on it, "
                f"so every traversal would silently return nothing. Fix ingest, do not "
                f"work around this.")
    print(f"preflight OK — {n_art:,} artifacts, selector properties present")


def main(gate_recall: float = 0.85):
    preflight()
    gaz = Gazetteer()
    dev = dev_subset()
    allq = {q.qid: q for q in load_all()}

    gold = {q.qid: set(q.citations) for q in dev if q.citations}
    qtype = {q.qid: q.qtype for q in dev}

    results: dict[str, set[str]] = {}
    routed_results: dict[str, set[str]] = {}
    lat: list[float] = []
    cache: dict[str, traverse.Retrieval] = {}
    sample_cypher = ""

    t0 = time.time()
    for q in dev:
        arts, routed, ms, cy = retrieve_for(q, gaz, cache)
        results[q.qid] = arts
        routed_results[q.qid] = routed
        if ms:
            lat.append(ms)
        if cy and not sample_cypher:
            sample_cypher = cy
    wall = time.time() - t0

    s = retrieval.score(results, gold)
    sr = retrieval.score(routed_results, gold)
    print("=" * 72)
    print("GRAPH RETRIEVAL — dev subset (results/dev_subset.json)")
    print("=" * 72)
    print("  STAGE 1 — graph traversal (algo.MSpaths, in-database). This is what the")
    print("  gate tests: can the graph reach the complete evidence set at all?")
    print(f"    {s}")
    print()
    print("  STAGE 2 — after per-type routing. This is the set answers are built from.")
    print("  It deliberately trades evidence recall for answer quality: end-to-end F1")
    print("  goes 0.306 -> 0.352 with routing on. Both numbers are reported because")
    print("  quoting only stage 1 while answering from stage 2 would be misleading.")
    print(f"    {sr}")
    print()
    print("  per question type (stage 2, routed):")
    for t, ts in retrieval.by_type(routed_results, gold, qtype).items():
        print(f"    {t:<10} {ts}")

    if lat:
        lat.sort()
        p50 = lat[len(lat) // 2]
        p95 = lat[int(len(lat) * 0.95)] if len(lat) > 1 else lat[0]
        print(f"\n  traversal latency: p50={p50:.0f} ms  p95={p95:.0f} ms  "
              f"({len(cache)} distinct product scopes, {wall:.1f} s total)")

    bm25_path = "results/bm25_baseline.json"
    bm = json.load(open(bm25_path)) if os.path.exists(bm25_path) else {}
    best_bm = max((v["recall"] for v in bm.values()), default=0.0)
    best_bm_k = max(bm, key=lambda k: bm[k]["recall"], default=None) if bm else None
    if bm:
        print(f"\n  BM25 best recall: {best_bm:.3f} at k={best_bm_k} "
              f"(precision {bm[best_bm_k]['precision']:.3f})")

    print()
    print("=" * 72)
    passed = s.recall >= gate_recall and s.recall > best_bm
    print(f"GATE (stage 1, graph traversal)  recall >= {gate_recall} and > BM25 : "
          f"{'PASS' if passed else 'FAIL'}")
    print(f"    graph {s.recall:.3f}  vs  BM25 {best_bm:.3f}")
    print(f"    after routing: {sr.recall:.3f} recall at {sr.precision:.3f} precision "
          f"(vs {s.precision:.3f} before) — a deliberate trade, see end_to_end.json")
    if s.recall > 0.98 and s.precision < 0.1:
        print("  WARNING: recall near 1.0 with very low precision — this usually means")
        print("  the traversal is returning every artifact in the product. Investigate.")
    print("=" * 72)

    os.makedirs("results", exist_ok=True)
    json.dump({
        "n": s.n, "recall": s.recall, "precision": s.precision, "f1": s.f1,
        "mean_retrieved": s.mean_retrieved, "mean_gold": s.mean_gold,
        "routed": {"recall": sr.recall, "precision": sr.precision, "f1": sr.f1,
                   "mean_retrieved": sr.mean_retrieved},
        "by_type": {t: {"n": v.n, "recall": v.recall, "precision": v.precision, "f1": v.f1}
                    for t, v in retrieval.by_type(routed_results, gold, qtype).items()},
        "bm25_best_recall": best_bm, "bm25_best_k": best_bm_k,
        "gate_pass": passed, "sample_cypher": sample_cypher,
        "latency_p50_ms": statistics.median(lat) if lat else None,
    }, open("results/retrieval.json", "w"), indent=1)
    print("-> results/retrieval.json")
    return passed


if __name__ == "__main__":
    main()
