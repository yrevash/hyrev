#!/usr/bin/env python3
"""Brief B — verify the recommended ER queries actually run in HydraDB.

Loads the identity sub-graph the ER stage produces (Person, Product, Channel +
MEMBER_OF, CHANNEL_OF, OWNS_CHANNEL) and runs the exact queries the
recommendation asks Stage 3 to emit, timing each one.

Requires a live node per plan/context/hydradb-capabilities.md §7.2.
Run from anywhere; reads HERB by absolute path.
"""
import json, urllib.request, urllib.error, re, glob, os, time, collections, sys

HERB = "/Users/hqpl/Desktop/hacks/hyrev/.research/repos/HERB"
BASE, TOKEN, GRAPH, CELL = "http://127.0.0.1:8443", "local-development-token-32-bytes", "default", "cell-0"
_HDR = {"Authorization": f"Bearer {TOKEN}", "X-Graph-Namespace": "default",
        "Content-Type": "application/json"}


def _post(body, accept=None):
    headers = dict(_HDR)
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(f"{BASE}/v1/graphs/{GRAPH}/query",
                                 data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            raise RuntimeError(f"HydraDB {e.code}: {json.loads(raw)['error']['message']}")
        except (ValueError, KeyError):
            raise RuntimeError(f"HydraDB {e.code}: {raw[:300]!r}")


def read(query, parameters=None):
    body = {"cell_id": CELL, "query": query, "page_size": 1024}
    if parameters:
        body["parameters"] = parameters
    cols, rows = None, []
    with _post(body, accept="application/x-ndjson") as resp:
        for line in resp:
            o = json.loads(line)
            if o["type"] == "header":
                cols = o["columns"]
            elif o["type"] == "row":
                rows.append(o["values"])
            elif o["type"] == "error":
                raise RuntimeError(f"HydraDB {o['code']}: {o['message']}")
    return cols, rows


def write_batch(query, rows, batch=1024):
    assert batch <= 1024
    for i in range(0, len(rows), batch):
        with _post({"cell_id": CELL, "query": query, "parameters": {"rows": rows[i:i + batch]}}):
            pass


def timed(label, fn):
    t = time.perf_counter()
    out = fn()
    ms = (time.perf_counter() - t) * 1000
    print(f"  {label:<58s} {ms:8.1f} ms")
    return out, ms


# ------------------------------------------------------------------ build
EID = re.compile(r"eid_[0-9a-f]{8}")
CREATED = re.compile(r"@'?(eid_[0-9a-f]{8})'?\s+created this channel")
norm = lambda s: re.sub(r"[^a-z]", "", s.lower())

emps = json.load(open(f"{HERB}/data/metadata/employee.json"))
persons = []
for eid, r in emps.items():
    persons.append(dict(eid=eid, name=r["name"], name_norm=norm(r["name"]),
                        role=r["role"], role_norm=norm(r["role"])))

products, memberships, channels, chan_of, owns = [], [], [], [], []
for p in sorted(glob.glob(f"{HERB}/data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    products.append(prod)
    for e in d["team"]:
        memberships.append((e, prod))
    seen = {}
    creator = {}
    for s in d["slack"]:
        cid = s["Channel"]["channelID"]
        seen[cid] = s["Channel"]["name"]
        m = CREATED.search(s["Message"]["User"]["text"])
        if m:
            creator[cid] = m.group(1)
    for cid, cn in seen.items():
        key = f"{prod}:{cid}"
        channels.append(dict(key=key, name=cn, kind=cn.split("-")[0],
                             slug=norm(cn.split("-")[1]) if len(cn.split("-")) == 3 else ""))
        chan_of.append((key, prod))
        if cid in creator:
            owns.append((creator[cid], key))

print(f"persons {len(persons)}  products {len(products)}  channels {len(channels)}")
print(f"MEMBER_OF {len(memberships)}  CHANNEL_OF {len(chan_of)}  OWNS_CHANNEL {len(owns)}")

# integer ids, deterministic, per plan/03-ARCHITECTURE.md §2
pid = {p["eid"]: 1_000_000 + i for i, p in enumerate(sorted(persons, key=lambda x: x["eid"]))}
prid = {p: 4_000_000 + i for i, p in enumerate(sorted(products))}
cid_ = {c["key"]: 6_000_000 + i for i, c in enumerate(sorted(channels, key=lambda x: x["key"]))}

print("\nloading …")
t0 = time.perf_counter()
# NOTE: `SET n:Node, n:Person, …` is REJECTED — "UNWIND vertex upsert requires
# exactly one SET label". plan/context/hydradb-capabilities.md §5.3's example is
# wrong. The common :Node label needs a second, property-free UNWIND pass.
write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Person, "
            "n.eid = row.eid, n.name = row.name, n.name_norm = row.name_norm, n.role = row.role",
            [dict(id=pid[p["eid"]], **{k: p[k] for k in ("eid", "name", "name_norm", "role")}) for p in persons])
write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Product, n.name = row.name",
            [dict(id=prid[p], name=p) for p in products])
write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Channel, "
            "n.key = row.key, n.name = row.name, n.kind = row.kind, n.slug = row.slug",
            [dict(id=cid_[c["key"]], **c) for c in channels])
# second pass: the shared :Node label, so one generic edge statement works
for ids in (pid.values(), prid.values(), cid_.values()):
    write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Node",
                [dict(id=i) for i in ids])
write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            "MERGE (s)-[r:MEMBER_OF {id: row.rid}]->(d)",
            [dict(src=pid[e], dst=prid[p], rid=i) for i, (e, p) in enumerate(memberships)])
write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            "MERGE (s)-[r:CHANNEL_OF {id: row.rid}]->(d)",
            [dict(src=cid_[c], dst=prid[p], rid=i) for i, (c, p) in enumerate(chan_of)])
write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            "MERGE (s)-[r:OWNS_CHANNEL {id: row.rid}]->(d)",
            [dict(src=pid[e], dst=cid_[c], rid=i) for i, (e, c) in enumerate(owns)])
print(f"loaded in {time.perf_counter()-t0:.1f}s")

# ------------------------------------------------------------------ verify
print("\n" + "=" * 78)
print("THE RESOLUTION ABLATION, RUN IN HYDRADB")
print("=" * 78)

# pick a real hard case
target_slug, target_prod = None, None
for c in channels:
    if c["slug"]:
        cands = [p for p in persons if p["name_norm"] == c["slug"]]
        if len(cands) >= 6:
            target_slug = c["slug"]
            target_prod = [pr for k, pr in chan_of if k == c["key"]][0]
            target_chan = c["key"]
            break
print(f"case: channel slug {target_slug!r} on product {target_prod!r}\n")

# stage 1 — name only. Inline map form, NO label+WHERE (hydradb-capabilities.md §6.2).
(cols, r1), _ = timed("1  name only        MATCH (n:Person {name_norm:...})",
                      lambda: read(f"MATCH (n:Person {{name_norm: '{target_slug}'}}) RETURN n.eid AS eid, n.role AS role"))
print(f"     -> {len(r1)} candidates")

eids = [x[0]["value"] for x in r1]

# stage 2 — name + product team, as a bounded MSpaths (the shape Brief A measured)
srcs = ",".join(f"'{e}'" for e in eids)
q2 = (f"CALL algo.MSpaths({{sourceLabel:'Person', sourceProperty:'eid', sourceValues:[{srcs}], "
      f"targetLabel:'Product', targetProperty:'name', targetValues:['{target_prod}'], "
      "relTypes:['MEMBER_OF'], relDirection:'outgoing', maxLen:1, pathCount:0, resultLimit:100000}) "
      "YIELD path RETURN path")
(cols, r2), _ = timed("2  + product team   algo.MSpaths maxLen:1 pathCount:0", lambda: read(q2))
survivors = sorted({n["properties"]["eid"]["String"]
                    for row in r2 for n in row[0]["value"]["nodes"] if "Person" in n["labels"]})
print(f"     -> {len(survivors)} survive the MEMBER_OF intersection: {survivors}")

# stage 3 — + role constraint (post-filter in the client; role is a Person property)
role_of = {x[0]["value"]: x[1]["value"] for x in r1}
final = [e for e in survivors if role_of[e] == "Engineering Lead"]
print(f"     -> {len(final)} survive the role constraint: {final}")

# stage 4 — the oracle edge that ER actually produced, read back
q4 = (f"MATCH (c:Channel {{key: '{target_chan}'}})<-[:OWNS_CHANNEL]-(p) RETURN p.eid AS eid, p.name AS name")
(cols, r4), _ = timed("4  OWNS_CHANNEL edge written by the ER stage", lambda: read(q4))
print(f"     -> {[ (x[0]['value'], x[1]['value']) for x in r4 ]}")

# ------------------------------------------------------------------ scale
print("\n" + "=" * 78)
print("BATCHED FORM — all 232 slug channels at once (what the demo actually runs)")
print("=" * 78)
slug_channels = [c for c in channels if c["slug"] and any(p["name_norm"] == c["slug"] for p in persons)]
all_eids = sorted({p["eid"] for p in persons
                   if any(p["name_norm"] == c["slug"] for c in slug_channels)})
all_prods = sorted(set(products))
srcs = ",".join(f"'{e}'" for e in all_eids)
tgts = ",".join(f"'{p}'" for p in all_prods)
qb = (f"CALL algo.MSpaths({{sourceLabel:'Person', sourceProperty:'eid', sourceValues:[{srcs}], "
      f"targetLabel:'Product', targetProperty:'name', targetValues:[{tgts}], "
      "relTypes:['MEMBER_OF'], relDirection:'outgoing', maxLen:1, pathCount:0, resultLimit:100000}) "
      "YIELD path RETURN path")
print(f"  sourceValues {len(all_eids)} x targetValues {len(all_prods)}   query bytes {len(qb)}")
(cols, rb), ms = timed(f"batched MSpaths {len(all_eids)}x{len(all_prods)}", lambda: read(qb))
pairs = {(n["properties"]["eid"]["String"], m["properties"]["name"]["String"])
         for row in rb
         for n in row[0]["value"]["nodes"] if "Person" in n["labels"]
         for m in row[0]["value"]["nodes"] if "Product" in m["labels"]}
print(f"     -> {len(rb)} paths, {len(pairs)} (person, product) memberships recovered")

print("\n" + "=" * 78)
print("NEGATIVE CONTROL — the abstention primitive, on a person with no team link")
print("=" * 78)
q5 = ("CALL algo.MSpaths({sourceLabel:'Person', sourceProperty:'eid', sourceValues:['eid_00000000'], "
      "targetLabel:'Product', targetProperty:'name', targetValues:['TrendForce'], "
      "relTypes:['MEMBER_OF'], relDirection:'outgoing', maxLen:2, pathCount:0, resultLimit:1000}) "
      "YIELD path RETURN path")
(cols, r5), _ = timed("nonexistent eid -> MSpaths", lambda: read(q5))
print(f"     -> {len(r5)} rows (0 == provable abstention)")
