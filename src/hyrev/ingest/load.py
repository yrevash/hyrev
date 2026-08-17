"""Write the parsed corpus into HydraDB, then prove it landed.

The write shapes here are not stylistic. HydraDB accepts exactly one `UNWIND` vertex
form and exactly one edge form (`plan/context/hydradb-capabilities.md` §4.3):

    MERGE (n {id: row.vertex}) SET n:Label, n.p = row.p     -- exactly ONE SET label
    MATCH (s:Node {id: row.src}), (d:Node {id: row.dst})    -- exactly ONE label each
      CREATE (s)-[:REL]->(d)

`SET n:Artifact, n:Node` is rejected, so every node takes a second, property-free pass
that adds the common `:Node` label. That second label is what lets one generic edge
statement serve all seven node types.

Usage:
    python -m hyrev.ingest.load --reset     # wipe what is there, then load
    python -m hyrev.ingest.load --verify    # acceptance checks only, no writes
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from hyrev import db
from hyrev.ingest import herb
from hyrev.ingest.ids import BLOCKS, IdMap

LABELS = list(BLOCKS)


def stream(cypher: str, params: dict | None = None, timeout: int = 300):
    """Read every row via NDJSON.

    `db.query` returns one HTTP page and drops `next_cursor` on the floor, so any read
    over the server's 1024-row page silently truncates. NDJSON makes the server drive
    pagination internally (§5.1), which is the only safe way to read 38,600 rows.
    """
    body = {"cell_id": db.CELL, "query": cypher, "page_size": 1024}
    if params:
        body["parameters"] = params
    req = urllib.request.Request(
        f"{db.HTTP}/v1/graphs/{db.GRAPH}/query",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {db.TOKEN}",
                 "X-Graph-Namespace": db.NAMESPACE,
                 "Content-Type": "application/json",
                 "Accept": "application/x-ndjson"},
    )
    rows = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for line in resp:
            obj = json.loads(line)
            if obj["type"] == "row":
                rows.append([v.get("value") for v in obj["values"]])
            elif obj["type"] == "error":          # terminal, but HTTP status is still 200
                raise db.HydraError(f"{obj['code']}: {obj['message']}\n{cypher[:300]}")
    return rows


DELETE_ORDER = ["Artifact", "Channel", "Release", "Role", "Product", "Customer", "Person"]
DELETE_CHUNK = 256

# `DETACH DELETE` on a loaded HERB graph runs at 3.4 nodes/s [measured: 256 artifacts in
# 75.3 s at 134,650 edges]. Wiping 39,642 nodes that way is ~3 hours, and because a chunk
# that overruns the 120 s server deadline dies half-applied, an interrupted wipe leaves
# the graph silently incomplete. Above this many nodes, recreating the store is the only
# sane reset — 30 s, and it cannot half-finish. See RESET_RECIPE.
DELETE_CEILING = 2_000

RESET_RECIPE = """\
  docker rm -f hydradb
  rm -rf .hydra/hydradb-data/cache .hydra/hydradb-data/icache
  mkdir -p .hydra/hydradb-data/cache .hydra/hydradb-data/icache
  docker run --rm --network hydranet --entrypoint sh quay.io/minio/mc:latest -c \\
    "mc alias set m http://minio:9000 minioadmin minioadmin && \\
     mc rb --force m/hydradb && mc mb -p m/hydradb"
  # then re-run the `docker run ... --name hydradb` block from
  # plan/context/hydradb-capabilities.md §7.2, and load with no --reset flag."""


def reset() -> int:
    """Delete every node this project owns, plus stray unlabelled smoke-test nodes.

    Necessary because `CREATE` on an edge that already exists makes a *parallel*
    relationship rather than a no-op, and each parallel relationship counts again as
    path evidence (§8.9). Re-loading without a reset would silently double every score.

    Only viable on a small graph — see `DELETE_CEILING`.
    """
    counts = {label: db.scalar(f"MATCH (n:{label}) RETURN count(*)") or 0
              for label in DELETE_ORDER}
    total = sum(counts.values())
    if total > DELETE_CEILING:
        raise SystemExit(
            f"refusing to DETACH DELETE {total} nodes: measured 3.4 nodes/s on a loaded "
            f"graph, so this is ~{total / 3.4 / 60:.0f} minutes and dies half-applied if a "
            f"chunk overruns the 120 s deadline. Recreate the store instead:\n"
            f"{RESET_RECIPE}")

    deleted = 0
    for label in DELETE_ORDER + ["Node"]:
        ids = [r[0] for r in stream(f"MATCH (n:{label}) RETURN n.id AS i")]
        for i in range(0, len(ids), DELETE_CHUNK):
            db.query("UNWIND $rows AS row MATCH (n {id: row.vertex}) DETACH DELETE n",
                     {"rows": [{"vertex": v} for v in ids[i:i + DELETE_CHUNK]]}, timeout=300)
        deleted += len(ids)
    strays = [p for p in (1, 2) if db.query("MATCH (n {id: $i}) RETURN n.id AS i", {"i": p})]
    if strays:                                 # left by the capabilities-doc §7.1 smoke test
        db.query("UNWIND $rows AS row MATCH (n {id: row.vertex}) DETACH DELETE n",
                 {"rows": [{"vertex": v} for v in strays]}, timeout=300)
    return deleted + len(strays)


def _rows_for(label: str, bucket: dict[str, dict], idmap: IdMap):
    """Node rows plus the SET clause for them. Fails if a label's schema is ragged."""
    props = sorted(next(iter(bucket.values())))
    rows = []
    for key, node in bucket.items():
        if sorted(node) != props:
            raise ValueError(f"{label}:{key!r} has properties {sorted(node)}, expected {props}")
        row = {"vertex": idmap[(label, key)]}
        row.update({p: node[p] for p in props})
        rows.append(row)
    sets = ", ".join(f"n.{p} = row.{p}" for p in props)
    return rows, f"UNWIND $rows AS row MERGE (n {{id: row.vertex}}) SET n:{label}, {sets}"


def load(corpus: herb.Corpus, idmap: IdMap) -> dict[str, float]:
    timings: dict[str, float] = {}

    t = time.perf_counter()
    written = 0
    for label in sorted(corpus.nodes):
        rows, cypher = _rows_for(label, corpus.nodes[label], idmap)
        written += db.write_batch(cypher, rows)
    timings["nodes_typed"] = time.perf_counter() - t
    print(f"  typed node pass   {written:7d} rows in {timings['nodes_typed']:6.1f}s")

    t = time.perf_counter()
    common = [{"vertex": idmap[ref]} for ref in sorted(corpus.keys())]
    db.write_batch("UNWIND $rows AS row MERGE (n {id: row.vertex}) SET n:Node", common)
    timings["nodes_common"] = time.perf_counter() - t
    print(f"  :Node label pass  {len(common):7d} rows in {timings['nodes_common']:6.1f}s")

    t = time.perf_counter()
    for rel in sorted(corpus.edges):
        t1 = time.perf_counter()
        rows = [{"src": idmap[s], "dst": idmap[d]} for s, d in corpus.edges[rel]]
        db.write_batch(
            "UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            f"CREATE (s)-[:{rel}]->(d)", rows)
        print(f"  {rel:16s} {len(rows):7d} edges in {time.perf_counter() - t1:6.1f}s")
    timings["edges"] = time.perf_counter() - t
    return timings


# ------------------------------------------------------------------ verification


def verify(corpus: herb.Corpus, idmap: IdMap) -> bool:
    ok = True
    line = "=" * 78
    print(line)
    print("PHASE 1 ACCEPTANCE")
    print(line)

    print("node counts (in-database):")
    expected = {lab: len(corpus.nodes[lab]) for lab in corpus.nodes}
    expected["Node"] = sum(expected.values())
    for label in sorted(expected):
        got = db.scalar(f"MATCH (n:{label}) RETURN count(*)")
        flag = "OK " if got == expected[label] else "BAD"
        ok &= got == expected[label]
        print(f"  {flag} {label:10s} {got:7d}   expected {expected[label]:7d}")

    print("\nedge counts by relation type (in-database):")
    total = 0
    for rel in sorted(corpus.edges):
        s_label, d_label = corpus.edges[rel][0][0][0], corpus.edges[rel][0][1][0]
        got = db.scalar(f"MATCH (a:{s_label})-[:{rel}]->(b:{d_label}) RETURN count(*)")
        want = len(corpus.edges[rel])
        ok &= got == want
        total += got
        print(f"  {'OK ' if got == want else 'BAD'} {rel:16s} {got:7d}   expected {want:7d}")
    print(f"      {'TOTAL':16s} {total:7d}")

    print("\nzero-orphan proof — artifacts reached from the 30 Product nodes:")
    reached = set()
    for prod in sorted(corpus.nodes["Product"]):
        rows = stream("MATCH (p:Product {key: $k})<-[:ABOUT_PRODUCT]-(a) RETURN a.id AS i",
                      {"k": prod})
        reached.update(r[0] for r in rows)
    want = {idmap[("Artifact", k)] for k in corpus.nodes["Artifact"]}
    orphans = want - reached
    strays = reached - want
    ok &= not orphans and not strays
    print(f"  artifacts in the corpus                        {len(want)}")
    print(f"  artifacts reachable via ABOUT_PRODUCT          {len(reached)}")
    print(f"  artifacts with NO ABOUT_PRODUCT edge (orphans) {len(orphans)}")
    print(f"  non-artifact nodes reached (should be 0)       {len(strays)}")
    return ok


def spot_check(corpus: herb.Corpus, idmap: IdMap, n: int = 10, seed: int = 20260817) -> bool:
    """Read n random artifacts back out of the graph and diff every field vs the JSON."""
    import random

    rng = random.Random(seed)
    source = {}
    for path in herb.actors.product_files():
        prod = herb.actors.product_name(path)
        data = json.load(open(path))
        for array, kind in herb.KINDS.items():
            seen: dict[str, int] = {}
            for rec in data[array]:
                seen[rec["id"]] = seen.get(rec["id"], 0) + 1
                ukey = f"{prod}/{kind}/{rec['id']}"
                if seen[rec["id"]] > 1:
                    ukey = f"{ukey}#{seen[rec['id']]}"
                source[ukey] = (kind, prod, rec)

    # A uniform sample is 87% Slack and says almost nothing about the other five kinds,
    # so draw both: n uniform (as the acceptance criterion asks) and one per kind.
    all_keys = sorted(corpus.nodes["Artifact"])
    picks = rng.sample(all_keys, n)
    by_kind: dict[str, list[str]] = {}
    for k in all_keys:
        by_kind.setdefault(corpus.nodes["Artifact"][k]["kind"], []).append(k)
    picks += [rng.choice(v) for _, v in sorted(by_kind.items())]

    print("\nspot check — %d uniform + %d stratified (one per kind) artifacts, "
          "field by field against the source JSON:" % (n, len(by_kind)))
    ok = True
    for ukey in picks:
        vid = idmap[("Artifact", ukey)]
        got = stream("MATCH (a {id: $i}) RETURN a.key AS k, a.ukey AS u, a.kind AS kd, "
                     "a.product AS p, a.date AS d, a.link AS l, a.doctype AS dt, a.state AS s",
                     {"i": vid})
        if len(got) != 1:
            print(f"  BAD {ukey}: {len(got)} rows returned"); ok = False; continue
        k, u, kd, p, d, l, dt, s = got[0]
        kind, prod, rec = source[ukey]
        exp = corpus.nodes["Artifact"][ukey]
        fields = {"key": (k, rec["id"]), "ukey": (u, ukey), "kind": (kd, kind),
                  "product": (p, prod), "date": (d, exp["date"]), "link": (l, exp["link"]),
                  "doctype": (dt, exp["doctype"]), "state": (s, exp["state"])}
        bad = {f: v for f, v in fields.items() if v[0] != v[1]}
        # cross-check the two properties that must come straight off the record
        raw_date = {"slack": lambda r: r["Message"]["User"]["timestamp"],
                    "document": lambda r: r["date"], "transcript": lambda r: r["date"],
                    "pr": lambda r: r["created_at"]}.get(kind, lambda r: "")(rec)
        if raw_date != exp["date"]:
            bad["date_vs_raw_record"] = (exp["date"], raw_date)
        ok &= not bad
        print(f"  {'OK ' if not bad else 'BAD'} id={vid} {ukey}")
        print(f"        key={k!r} kind={kd!r} product={p!r} date={d!r}")
        print(f"        link={l[:58]!r} doctype={dt!r} state={s!r}")
        if bad:
            print(f"        MISMATCH {bad}")
    return ok


def main() -> None:
    args = set(sys.argv[1:])
    print("HERB -> HydraDB ingest.  LLM calls: 0.  Network calls: HydraDB only.")
    if not db.readyz():
        raise SystemExit("HydraDB is not ready on :9090/readyz")

    t0 = time.perf_counter()
    corpus = herb.build()
    t_parse = time.perf_counter() - t0

    t = time.perf_counter()
    idmap = IdMap.build(corpus.keys(), previous=IdMap.load_if_exists())
    path = idmap.save()
    t_ids = time.perf_counter() - t
    print(f"\nparse {t_parse:.2f}s   id map {t_ids:.2f}s -> {path} "
          f"({len(idmap)} ids, {path.stat().st_size} bytes)")

    if "--verify" not in args:
        if "--reset" in args:
            t = time.perf_counter()
            n = reset()
            print(f"\nreset: deleted {n} pre-existing nodes in {time.perf_counter() - t:.1f}s")
        elif db.scalar("MATCH (n:Artifact) RETURN count(*)"):
            raise SystemExit("graph already holds artifacts; pass --reset to reload")
        print("\nwriting:")
        timings = load(corpus, idmap)
        print(f"\nnodes {timings['nodes_typed'] + timings['nodes_common']:.1f}s   "
              f"edges {timings['edges']:.1f}s   "
              f"TOTAL INGEST {time.perf_counter() - t0:.1f}s wall clock")

    print()
    ok = verify(corpus, idmap)
    ok &= spot_check(corpus, idmap)
    print("\n" + ("ALL PHASE 1 ACCEPTANCE CHECKS PASSED" if ok else "*** FAILURES ABOVE ***"))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
