#!/usr/bin/env python3
"""Brief B / experiment — a REAL entity-resolution benchmark with free exact labels.

Task: given the channel name `develop-iansmith-TrendForce`, decide WHICH of the
~6 employees named "Ian Smith" it belongs to.

Ground truth is free and exact: every channel carries a slack_admin_bot message
"@'eid_XXXX' created this channel ...", and in 232/232 cases that eid's name
equals the slug. We MASK that message and try to recover the eid from
relational context only. This is textbook collective / graph-based entity
resolution and it is scored, not asserted.

Systems compared (all deterministic, all $0, no LLM, no embeddings):
  0  random among name candidates          (attribute-only lower bound)
  1  name + product-team intersection      (plan/03-ARCHITECTURE.md §3a)
  2  + channel activity rank
  3  + collective relational score         (recommended)
  4  oracle: read the creator message      (what we should actually ship)

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os, random, statistics

EID = re.compile(r"eid_[0-9a-f]{8}")
CREATED = re.compile(r"@'?(eid_[0-9a-f]{8})'?\s+created this channel")
norm = lambda s: re.sub(r"[^a-z]", "", s.lower())

emps = json.load(open("data/metadata/employee.json"))
eid2name = {k: v["name"] for k, v in emps.items()}
eid2role = {k: v["role"] for k, v in emps.items()}
eid2org = {k: v.get("org") for k, v in emps.items()}
eid2loc = {k: v.get("location") for k, v in emps.items()}
n2e = collections.defaultdict(set)
for e, n in eid2name.items():
    n2e[norm(n)].add(e)

# ---------------------------------------------------------------- load
cases = []          # one per slug channel
for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    team = set(d["team"])
    by_chan = collections.defaultdict(list)
    cname, creator = {}, {}
    for s in d["slack"]:
        cid = s["Channel"]["channelID"]
        cname[cid] = s["Channel"]["name"]
        by_chan[cid].append(s)
        m = CREATED.search(s["Message"]["User"]["text"])
        if m:
            creator[cid] = m.group(1)
    for cid, cn in cname.items():
        parts = cn.split("-")
        if len(parts) != 3:
            continue
        slug = norm(parts[1])
        cands = n2e.get(slug)
        if not cands or cid not in creator:
            continue
        # MASK the creator message: keep only messages that are not the bot notice
        msgs = [s for s in by_chan[cid]
                if not CREATED.search(s["Message"]["User"]["text"])]
        cases.append(dict(product=prod, channel=cn, cid=cid, kind=parts[0],
                          slug=slug, cands=set(cands), team=team,
                          gold=creator[cid], msgs=msgs,
                          all_msgs=by_chan[cid]))

print(f"cases (slug channels with exact free labels): {len(cases)}")
print(f"products covered: {len({c['product'] for c in cases})}")
print(f"candidate-set size: mean {statistics.mean(len(c['cands']) for c in cases):.2f}  "
      f"max {max(len(c['cands']) for c in cases)}")
print(f"channel kinds: {dict(collections.Counter(c['kind'] for c in cases))}")
print()

# global role prior for channel creators, computed LEAVE-ONE-OUT to avoid leakage
role_counts = collections.Counter(eid2role[c["gold"]] for c in cases)
print(f"creator role distribution (for reference only; used leave-one-out): {dict(role_counts.most_common())}")
kind_role = collections.defaultdict(collections.Counter)
for c in cases:
    kind_role[c["kind"]][eid2role[c["gold"]]] += 1
print("creator role by channel kind:")
for k, cc in kind_role.items():
    print(f"  {k:9s} {dict(cc.most_common(4))}")
print()


def channel_actor_counts(case):
    """Who speaks in this channel, and who is @-mentioned, with the bot notice removed."""
    spoke, mentioned = collections.Counter(), collections.Counter()
    for s in case["msgs"]:
        u = s["Message"]["User"]
        if EID.fullmatch(u["userId"]):
            spoke[u["userId"]] += 1
        for m in set(EID.findall(u["text"])):
            mentioned[m] += 1
    return spoke, mentioned


def first_speaker(case):
    for s in sorted(case["msgs"], key=lambda x: x["Message"]["User"]["timestamp"]):
        u = s["Message"]["User"]["userId"]
        if EID.fullmatch(u):
            return u
    return None


results = collections.Counter()
rng = random.Random(0)
detail = []

for i, c in enumerate(cases):
    cands = c["cands"]
    gold = c["gold"]
    spoke, mentioned = channel_actor_counts(c)
    fs = first_speaker(c)

    # leave-one-out role prior per channel kind
    loo = collections.Counter(kind_role[c["kind"]])
    loo[eid2role[gold]] -= 1
    tot = sum(loo.values()) or 1

    # -- system 0: attribute only ------------------------------------
    results["s0"] += 1 / len(cands)          # expected accuracy of a random pick

    # -- system 1: name + product team -------------------------------
    scoped = cands & c["team"]
    if len(scoped) == 1 and next(iter(scoped)) == gold:
        results["s1"] += 1
    elif len(scoped) > 1:
        results["s1"] += 1 / len(scoped)     # expected accuracy of a random tiebreak
    results["s1_unique"] += 1 if len(scoped) == 1 else 0
    results["s1_zero"] += 1 if len(scoped) == 0 else 0

    # -- system 2: + channel activity rank ---------------------------
    pool = scoped or cands
    ranked = sorted(pool, key=lambda e: (-spoke[e], -mentioned[e], e))
    if ranked and ranked[0] == gold:
        results["s2"] += 1

    # -- system 3: collective relational score -----------------------
    def score(e):
        s = 0.0
        s += 6.0 * (e in c["team"])                 # relational: on the product team
        s += 3.0 * (spoke[e] > 0)                   # relational: active in THIS channel
        s += 1.5 * min(spoke[e], 20) / 20.0         # graded activity
        s += 2.0 * (mentioned[e] > 0)               # relational: addressed in THIS channel
        s += 2.5 * (fs == e)                        # the creator usually opens the channel
        s += 2.0 * loo[eid2role[e]] / tot           # role prior for this channel kind
        return s
    ranked3 = sorted(cands, key=lambda e: (-score(e), e))
    if ranked3[0] == gold:
        results["s3"] += 1
    # margin, for the abstention story
    if len(ranked3) > 1:
        m = score(ranked3[0]) - score(ranked3[1])
        detail.append((m, ranked3[0] == gold))

    # -- system 4: oracle (read the message we masked) ---------------
    m = None
    for s in c["all_msgs"]:
        mm = CREATED.search(s["Message"]["User"]["text"])
        if mm:
            m = mm.group(1)
            break
    if m == gold:
        results["s4"] += 1

n = len(cases)
print("=" * 78)
print("ENTITY RESOLUTION ACCURACY — 232 channels, exact free labels, creator msg MASKED")
print("=" * 78)
rows = [("0  name only (random among candidates)", results["s0"]),
        ("1  name + product-team intersection   ", results["s1"]),
        ("2  + channel activity rank            ", results["s2"]),
        ("3  + collective relational score      ", results["s3"]),
        ("4  ORACLE: read the creator message   ", results["s4"])]
for label, v in rows:
    print(f"  {label}  {v:7.1f}/{n} = {100.0*v/n:5.1f}%")
print()
print(f"  (system 1 detail: team scoping left exactly one candidate in "
      f"{results['s1_unique']}/{n} = {100.0*results['s1_unique']/n:.1f}% of cases, "
      f"zero candidates in {results['s1_zero']})")
print()

# margin -> precision curve, the abstention evidence
detail.sort(reverse=True)
print("system 3: precision at margin thresholds (the abstention curve)")
for thr in (0.0, 0.5, 1.0, 2.0, 3.0, 5.0):
    sel = [ok for m, ok in detail if m >= thr]
    if sel:
        print(f"  margin >= {thr:4.1f}: coverage {len(sel):3d}/{len(detail)} = {100.0*len(sel)/len(detail):5.1f}%"
              f"   precision {100.0*sum(sel)/len(sel):5.1f}%")
