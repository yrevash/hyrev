#!/usr/bin/env python3
"""Brief B / measurement 4 — two claims in plan/03-ARCHITECTURE.md §3, tested.

(a) "Channel slug -> person" is called the flagship ER demo.
    Q1: what do channel names actually look like, corpus-wide?
    Q2: if a slug person exists, is it already given structurally
        (the slack_admin_bot 'X created this channel' message carries an eid)?

(b) Given the actors reachable from a question's citations, is the ground-truth
    person set simply {actor : actor.role == the role named in the question}?
    If yes, the ER problem is a role filter, not an identity problem.

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os, statistics

EID = re.compile(r"eid_[0-9a-f]{8}")
CREATED = re.compile(r"@'?(eid_[0-9a-f]{8})'?\s+created this channel")

emps = json.load(open("data/metadata/employee.json"))
eid2name = {k: v["name"] for k, v in emps.items()}
eid2role = {k: v["role"] for k, v in emps.items()}
roles = sorted(set(eid2role.values()))
name2eids = collections.defaultdict(set)
for e, n in eid2name.items():
    name2eids[n].add(e)
norm = lambda s: re.sub(r"[^a-z]", "", s.lower())
normname2eids = collections.defaultdict(set)
for e, n in eid2name.items():
    normname2eids[norm(n)].add(e)

print(f"distinct employee roles: {len(roles)}")
print("  " + " | ".join(roles))
print()

# ---------------------------------------------------------------- (a)
chan_shapes = collections.Counter()
chan_creator = {}
chan_slug_person = collections.Counter()
chan_names = set()
slug_resolution = collections.Counter()
chan_of_product = collections.defaultdict(set)

for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    team = set(d["team"])
    for s in d["slack"]:
        cn = s["Channel"]["name"]
        cid = s["Channel"]["channelID"]
        chan_names.add((prod, cn, cid))
        chan_of_product[prod].add(cn)
        m = CREATED.search(s["Message"]["User"]["text"])
        if m:
            chan_creator[(prod, cid)] = m.group(1)

print("=" * 78)
print("(a) CHANNEL NAMES — what shape are they really?")
print("=" * 78)
print(f"distinct (product, channel) pairs: {len(chan_names)}")
for prod, cn, cid in sorted(chan_names)[:12]:
    print(f"   {prod:18s} {cn:34s} {cid}")
parts_hist = collections.Counter(len(cn.split("-")) for _, cn, _ in chan_names)
print(f"hyphen-part histogram: {dict(sorted(parts_hist.items()))}")
prefixes = collections.Counter(cn.split("-")[0] for _, cn, _ in chan_names)
print(f"prefixes: {dict(prefixes.most_common(10))}")

# does any channel name contain a person name token?
slug_channels = []
for prod, cn, cid in chan_names:
    for tok in cn.split("-"):
        if norm(tok) in normname2eids and len(norm(tok)) > 4:
            slug_channels.append((prod, cn, cid, tok, normname2eids[norm(tok)]))
print(f"channels whose name embeds a normalised employee full name: {len(slug_channels)}")
for prod, cn, cid, tok, cands in slug_channels[:8]:
    print(f"   {cn:34s} slug={tok!r} -> {len(cands)} candidate eids")
print()
print(f"channels with an explicit 'created this channel' eid: {len(chan_creator)} / {len(chan_names)}"
      f" = {100.0*len(chan_creator)/len(chan_names):.1f}%")
print()

# ---------------------------------------------------------------- (b)
art = {}
for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    for s in d["slack"]:
        u = s["Message"]["User"]
        who = set(EID.findall(u["text"]))
        if EID.fullmatch(u["userId"]):
            who.add(u["userId"])
        art[s["id"]] = who
    for x in d["documents"]:
        art[x["id"]] = {x["author"]}
    for x in d["meeting_transcripts"]:
        art[x["id"]] = set(x["participants"])
    for x in d["meeting_chats"]:
        art[x["id"]] = set()
    for x in d["prs"]:
        who = set()
        if EID.fullmatch(x["user"]["login"]):
            who.add(x["user"]["login"])
        for r in x["reviews"]:
            rl = (r.get("user") or {}).get("login", "")
            if EID.fullmatch(rl):
                who.add(rl)
        art[x["id"]] = who
    for x in d["urls"]:
        art[x["id"]] = set()

st = collections.Counter()
prec, rec, f1s = [], [], []
role_found = collections.Counter()
examples = []

for p in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(p))
    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        st["n"] += 1
        gt = set(q["ground_truth"])
        actors = set()
        for aid in q["citations"]:
            actors |= art.get(aid, set())

        # find the role named in the question, longest match wins
        qt = q["question"]
        hits = [r for r in roles if r.lower() in qt.lower()]
        # also singularise "Managers" -> "Manager"
        if not hits:
            hits = [r for r in roles if r.lower().rstrip("s") in qt.lower().rstrip("s")]
        hits.sort(key=len, reverse=True)
        if hits:
            st["role_named"] += 1
            role_found[hits[0]] += 1
            pred = {e for e in actors if eid2role.get(e) == hits[0]}
        else:
            st["no_role_named"] += 1
            pred = actors

        tp = len(pred & gt)
        p_ = tp / len(pred) if pred else 0.0
        r_ = tp / len(gt) if gt else 1.0
        f_ = 2 * p_ * r_ / (p_ + r_) if (p_ + r_) else 0.0
        prec.append(p_); rec.append(r_); f1s.append(f_)
        if f_ == 1.0:
            st["exact"] += 1
        elif len(examples) < 5:
            examples.append((qt[:95], hits[:1], sorted(gt), sorted(pred)[:8], round(f_, 3)))

print("=" * 78)
print("(b) IS THE ANSWER JUST {cited actors} FILTERED BY THE ROLE IN THE QUESTION?")
print("=" * 78)
print(f"person questions {st['n']}   role term found in question: {st['role_named']}   not found: {st['no_role_named']}")
print(f"EXACT set match (F1 == 1.0): {st['exact']}/{st['n']} = {100.0*st['exact']/st['n']:.1f}%")
print(f"mean precision {statistics.mean(prec):.4f}   mean recall {statistics.mean(rec):.4f}   mean F1 {statistics.mean(f1s):.4f}")
print(f"roles matched (top 10): {dict(role_found.most_common(10))}")
print()
if examples:
    print("non-exact examples:")
    for qt, role, gt, pred, f_ in examples:
        print(f"  F1={f_}  role={role}\n    Q: {qt}\n    gt   {gt}\n    pred {pred}")
