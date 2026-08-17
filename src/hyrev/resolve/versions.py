"""`SUPERSEDES` — the document generation chain, one per (product, doctype).

Ordering is by **`date`, never by the id prefix**, and that is the whole point of the
module. `latest_` marks the newest draft in a one-release product but the *older* release
in TrendForce, where `new_daix_market_research_report` (2026-03-27) supersedes
`latest_daix_market_research_report` (2025-04-05), which in turn supersedes
`dprox_market_research_report_final` (2025-02-23). A loader that trusted the prefix would
invert that chain and answer every "latest version" question backwards
(`plan/context/herb-data-analysis.md` §8.5).

Edge direction is **newer -> older**: `(new) -[:SUPERSEDES]-> (old)`.

Usage:
    python -m hyrev.resolve.versions            # compute, write, verify
    python -m hyrev.resolve.versions --verify   # verify only
"""
from __future__ import annotations

import collections
import sys
import time

from hyrev import db
from hyrev.ingest import herb
from hyrev.ingest.ids import IdMap


def chains(corpus: herb.Corpus) -> dict[tuple[str, str], list[str]]:
    """(product, doctype) -> artifact ukeys, oldest first.

    Chains span releases: TrendForce's Market Research Report runs dprox -> daix, three
    generations across two releases, because "the previous version of this document" is
    a question the benchmark asks and the answer does not stop at a release boundary.
    """
    groups: dict[tuple[str, str], list[tuple[str, str]]] = collections.defaultdict(list)
    for ukey, node in corpus.nodes["Artifact"].items():
        if node["kind"] == "document":
            groups[(node["product"], node["doctype"])].append((node["date"], ukey))
    out = {}
    for group, items in sorted(groups.items()):
        dates = [d for d, _ in items]
        if len(set(dates)) != len(dates):
            raise ValueError(f"{group} has documents sharing a date; order is undefined: {items}")
        out[group] = [ukey for _, ukey in sorted(items)]
    return out


def edges(corpus: herb.Corpus) -> list[tuple[str, str]]:
    """Consecutive (newer, older) ukey pairs across every chain."""
    pairs = []
    for ordered in chains(corpus).values():
        pairs += [(ordered[i + 1], ordered[i]) for i in range(len(ordered) - 1)]
    return pairs


def write(corpus: herb.Corpus, idmap: IdMap) -> float:
    existing = db.scalar("MATCH (a:Artifact)-[:SUPERSEDES]->(b:Artifact) RETURN count(*)")
    if existing:
        raise SystemExit(
            f"{existing} SUPERSEDES edges already exist. CREATE would add parallel "
            f"relationships, not skip them (hydradb-capabilities.md §8.9). Re-run "
            f"`python -m hyrev.ingest.load --reset` first.")
    rows = [{"src": idmap[("Artifact", new)], "dst": idmap[("Artifact", old)]}
            for new, old in edges(corpus)]
    t = time.perf_counter()
    db.write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
                   "CREATE (s)-[:SUPERSEDES]->(d)", rows)
    return time.perf_counter() - t


def main() -> None:
    corpus = herb.build()
    idmap = IdMap.load()
    ch = chains(corpus)
    pairs = edges(corpus)

    if "--verify" not in sys.argv[1:]:
        dt = write(corpus, idmap)
        print(f"wrote {len(pairs)} SUPERSEDES edges in {dt:.2f}s   (0 LLM calls)")

    line = "=" * 78
    print(line)
    print("PHASE 2 ACCEPTANCE · SUPERSEDES CHAINS")
    print(line)
    lengths = collections.Counter(len(v) for v in ch.values())
    multi = [g for g, v in ch.items() if len(v) > 1]
    print(f"(product, doctype) groups            {len(ch)}   (30 products x 5 doc types)")
    print(f"chain lengths                        {dict(sorted(lengths.items()))}")
    print(f"groups with >1 generation            {len(multi)}")
    print(f"groups with >1 generation that have a chain  "
          f"{sum(1 for g in multi if len(ch[g]) - 1 > 0)}")
    print(f"SUPERSEDES edges                     {len(pairs)}")

    in_db = db.scalar("MATCH (a:Artifact)-[:SUPERSEDES]->(b:Artifact) RETURN count(*)")
    print(f"SUPERSEDES edges in HydraDB          {in_db}")
    assert in_db == len(pairs), f"{in_db} edges in the graph, {len(pairs)} computed"
    assert len(multi) == len(ch), "some (product, doctype) group has only one generation"

    print("\nthe trap, read back out of the graph — TrendForce / Market Research Report.")
    print("id prefix order would be dprox < latest < new; date order is what we stored:")
    for ukey in ch[("TrendForce", "Market Research Report")]:
        vid = idmap[("Artifact", ukey)]
        row = db.query("MATCH (a {id: $i}) RETURN a.key AS k, a.date AS d, a.state AS s",
                       {"i": vid})[0]
        nxt = db.query("MATCH (a {id: $i})<-[:SUPERSEDES]-(b) RETURN b.key AS k", {"i": vid})
        sup = nxt[0][0]["value"] if nxt else "(newest)"
        print(f"  {row[0]['value']:46s} {row[1]['value'][:10]}  gen={row[2]['value']:6s} "
              f"<- superseded by {sup}")

    shapes = collections.Counter()
    for (prod, _), v in ch.items():
        shapes[(prod, len(v))] += 1
    per_product = collections.Counter(n for (_, n), c in shapes.items() for _ in range(c // 5))
    print(f"\nchain length is a property of the product, not the doc type: "
          f"{dict(sorted(per_product.items()))} (length -> products, x5 doc types each)")
    print("ALL SUPERSEDES CHECKS PASSED")


if __name__ == "__main__":
    main()
