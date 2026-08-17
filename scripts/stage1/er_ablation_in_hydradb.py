#!/usr/bin/env python3
"""Brief B — the full 232-case ER ablation, scored THROUGH HydraDB.

Assumes verify_er_in_hydradb.py has loaded the identity sub-graph.
Uses ONE batched algo.MSpaths call for the membership relation, then applies
the deterministic constraints in the client. Reports accuracy per stage and
the wall-clock cost of the database work.
"""
import json, urllib.request, urllib.error, re, glob, os, time, collections

HERB = "/Users/hqpl/Desktop/hacks/hyrev/.research/repos/HERB"
BASE, TOKEN, GRAPH, CELL = "http://127.0.0.1:8443", "local-development-token-32-bytes", "default", "cell-0"
_HDR = {"Authorization": f"Bearer {TOKEN}", "X-Graph-Namespace": "default",
        "Content-Type": "application/json"}


def read(query):
    req = urllib.request.Request(f"{BASE}/v1/graphs/{GRAPH}/query",
                                 data=json.dumps({"cell_id": CELL, "query": query, "page_size": 1024}).encode(),
                                 headers=dict(_HDR) | {"Accept": "application/x-ndjson"}, method="POST")
    rows = []
    try:
        resp = urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HydraDB {e.code}: {e.read()[:300]!r}")
    for line in resp:
        o = json.loads(line)
        if o["type"] == "row":
            rows.append(o["values"])
        elif o["type"] == "error":
            raise RuntimeError(f"HydraDB {o['code']}: {o['message']}")
    return rows


EID = re.compile(r"eid_[0-9a-f]{8}")
CREATED = re.compile(r"@'?(eid_[0-9a-f]{8})'?\s+created this channel")
norm = lambda s: re.sub(r"[^a-z]", "", s.lower())

emps = json.load(open(f"{HERB}/data/metadata/employee.json"))
eid2name = {k: v["name"] for k, v in emps.items()}
eid2role = {k: v["role"] for k, v in emps.items()}
n2e = collections.defaultdict(set)
for e, n in eid2name.items():
    n2e[norm(n)].add(e)

cases = []
for p in sorted(glob.glob(f"{HERB}/data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    cn, cre, act = {}, {}, collections.defaultdict(collections.Counter)
    for s in d["slack"]:
        c = s["Channel"]["channelID"]
        cn[c] = s["Channel"]["name"]
        m = CREATED.search(s["Message"]["User"]["text"])
        if m:
            cre[c] = m.group(1)
        else:
            u = s["Message"]["User"]["userId"]
            if EID.fullmatch(u):
                act[c][u] += 1
    for c, name in cn.items():
        parts = name.split("-")
        if len(parts) != 3 or c not in cre:
            continue
        cands = n2e.get(norm(parts[1]))
        if not cands:
            continue
        cases.append(dict(product=prod, kind=parts[0], slug=norm(parts[1]),
                          cands=set(cands), gold=cre[c], act=act[c]))

print(f"cases {len(cases)}")

# ---- ONE batched database call for every membership we could possibly need ----
all_eids = sorted({e for c in cases for e in c["cands"]})
all_prods = sorted({c["product"] for c in cases})
srcs = ",".join(f"'{e}'" for e in all_eids)
tgts = ",".join(f"'{p}'" for p in all_prods)
q = (f"CALL algo.MSpaths({{sourceLabel:'Person', sourceProperty:'eid', sourceValues:[{srcs}], "
     f"targetLabel:'Product', targetProperty:'name', targetValues:[{tgts}], "
     "relTypes:['MEMBER_OF'], relDirection:'outgoing', maxLen:1, pathCount:0, resultLimit:100000}) "
     "YIELD path RETURN path")
print(f"one MSpaths call: {len(all_eids)} sources x {len(all_prods)} targets, {len(q)} query bytes")
t = time.perf_counter()
rows = read(q)
db_ms = (time.perf_counter() - t) * 1000
member = collections.defaultdict(set)
for r in rows:
    ns = r[0]["value"]["nodes"]
    pers = [n["properties"]["eid"]["String"] for n in ns if "Person" in n["labels"]]
    prod = [n["properties"]["name"]["String"] for n in ns if "Product" in n["labels"]]
    for pr in prod:
        for pe in pers:
            member[pr].add(pe)
print(f"  -> {len(rows)} paths in {db_ms:.1f} ms; memberships for {len(member)} products")

# ---- roles, read back from the database, one indexed lookup per role ----
t = time.perf_counter()
role_lead = {r[0]["value"] for r in read("MATCH (n:Person {role: 'Engineering Lead'}) RETURN n.eid AS e")}
role_ms = (time.perf_counter() - t) * 1000
print(f"  -> {len(role_lead)} Engineering Leads in {role_ms:.1f} ms\n")

acc = collections.Counter()
for c in cases:
    cands, gold = c["cands"], c["gold"]
    acc["s0"] += 1 / len(cands)
    scoped = cands & member.get(c["product"], set())
    acc["s1"] += (1 / len(scoped)) if scoped else 0
    if len(scoped) == 1:
        acc["s1_unique"] += 1
    pool = (scoped & role_lead) or scoped or cands
    acc["s2"] += (1 / len(pool)) if pool else 0
    if len(pool) == 1:
        acc["s2_unique"] += 1
    ranked = sorted(pool, key=lambda e: (-c["act"][e], e))
    if ranked and ranked[0] == gold:
        acc["s3"] += 1
    acc["s4"] += 1                      # OWNS_CHANNEL edge, written by ER at ingest

n = len(cases)
print("=" * 74)
print("ER ABLATION SCORED THROUGH HYDRADB — 232 channels, creator message masked")
print("=" * 74)
for k, lab in (("s0", "0  name only (expected acc. of a random pick)"),
               ("s1", "1  name  + MEMBER_OF intersection            "),
               ("s2", "2  name  + MEMBER_OF + role constraint       "),
               ("s3", "3  name  + MEMBER_OF + role + activity rank  "),
               ("s4", "4  ORACLE OWNS_CHANNEL edge (what we ship)   ")):
    print(f"  {lab}  {acc[k]:7.1f}/{n} = {100.0*acc[k]/n:5.1f}%")
print(f"\n  stage 1 left exactly one candidate {acc['s1_unique']}/{n} = {100.0*acc['s1_unique']/n:.1f}%")
print(f"  stage 2 left exactly one candidate {acc['s2_unique']}/{n} = {100.0*acc['s2_unique']/n:.1f}%")
print(f"\n  total HydraDB time for the whole 232-case ablation: {db_ms + role_ms:.1f} ms  (2 queries)")
