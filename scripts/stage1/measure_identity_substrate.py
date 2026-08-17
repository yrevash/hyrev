#!/usr/bin/env python3
"""Brief B / measurement 1 — is the structural-identity substrate actually there?

Answers, over the FULL HERB corpus (no sampling):
  1. Per artifact type: what fraction of records carry a resolvable eid_* actor?
  2. How many Slack messages carry zero resolvable identity?
  3. Are @eid_* mentions ambiguous, and do they resolve to real employees?
  4. How ambiguous is a *name* mention, and how much does product-team scoping help?

Run from .research/repos/HERB:
    python3 ../../../scripts/stage1/measure_identity_substrate.py
"""
import json, glob, re, collections, os, sys

EID = re.compile(r"eid_[0-9a-f]{8}")
DOCLINK = re.compile(r"archives/docs/([A-Za-z0-9_]+)")

root = os.getcwd()
if not os.path.isdir(os.path.join(root, "data", "products")):
    sys.exit(f"run me from the HERB repo root; data/products not found under {root}")

employees = json.load(open("data/metadata/employee.json"))
# employee.json shape check
if isinstance(employees, dict):
    emp_records = list(employees.values())
    emp_keys = list(employees.keys())
else:
    emp_records = employees
    emp_keys = None
print(f"employee.json: type={type(employees).__name__} n={len(emp_records)}")
print(f"  first record: {json.dumps(emp_records[0])[:300]}")
if emp_keys:
    print(f"  first key: {emp_keys[0]!r}")
print()

# Build eid -> name/role.  Tolerate either shape, fail loudly if neither.
eid2name, eid2role = {}, {}
for i, r in enumerate(emp_records):
    eid = r.get("employee_id") or r.get("eid") or r.get("id") or (emp_keys[i] if emp_keys else None)
    if eid is None:
        raise SystemExit(f"cannot find an eid field in employee record: {r!r}")
    name = r.get("name") or r.get("employee_name")
    if name is None:
        raise SystemExit(f"cannot find a name field in employee record: {r!r}")
    eid2name[eid] = name
    eid2role[eid] = r.get("role") or r.get("title")
print(f"eids: {len(eid2name)}  distinct names: {len(set(eid2name.values()))}")

name2eids = collections.defaultdict(set)
first2eids = collections.defaultdict(set)
last2eids = collections.defaultdict(set)
for e, n in eid2name.items():
    name2eids[n].add(e)
    parts = n.split()
    first2eids[parts[0]].add(e)
    last2eids[parts[-1]].add(e)
print(f"distinct first names: {len(first2eids)}  distinct last names: {len(last2eids)}")
print()

products = sorted(glob.glob("data/products/*.json"))
team_of = {}          # product -> set(eid)
prod_of_eid = collections.defaultdict(set)

stats = collections.Counter()
slack_mention_counts = collections.Counter()
unknown_eids = collections.Counter()
name_hits = collections.Counter()          # how many name strings found in slack text
name_ambiguity_global = []                 # candidates before team scoping
name_ambiguity_scoped = []                 # candidates after team scoping
chan_name_by_product = collections.defaultdict(set)
doclink_per_msg = collections.Counter()

for path in products:
    prod = os.path.basename(path)[:-5]
    d = json.load(open(path))
    team = set(d["team"])
    team_of[prod] = team
    for e in team:
        prod_of_eid[e].add(prod)

# second pass now that team membership is known
for path in products:
    prod = os.path.basename(path)[:-5]
    d = json.load(open(path))
    team = team_of[prod]

    # ---- slack ----------------------------------------------------------
    for s in d["slack"]:
        stats["slack_total"] += 1
        u = s["Message"]["User"]
        uid = u["userId"]
        text = u["text"]
        author_ok = bool(EID.fullmatch(uid))
        if author_ok:
            stats["slack_author_eid"] += 1
            if uid not in eid2name:
                stats["slack_author_eid_unknown"] += 1
                unknown_eids[uid] += 1
            if uid in team:
                stats["slack_author_in_team"] += 1
        elif uid == "slack_admin_bot":
            stats["slack_author_bot"] += 1
        else:
            stats["slack_author_other"] += 1
            unknown_eids["NONEID:" + uid] += 1

        mentions = EID.findall(text)
        slack_mention_counts[len(mentions)] += 1
        if mentions:
            stats["slack_has_eid_mention"] += 1
        for m in set(mentions):
            stats["slack_mention_occurrences"] += 1
            if m not in eid2name:
                stats["slack_mention_unknown_eid"] += 1
                unknown_eids[m] += 1
            elif m not in team:
                stats["slack_mention_outside_team"] += 1

        if not author_ok and not mentions:
            stats["slack_zero_identity"] += 1

        dl = DOCLINK.findall(text)
        doclink_per_msg[len(dl)] += 1
        if dl:
            stats["slack_has_doclink"] += 1
            stats["slack_doclink_occurrences"] += len(dl)

        # name mentions in prose: exact full-name and bare-first-name matches
        for full, eids in name2eids.items():
            if full in text:
                name_hits["full"] += 1
                name_ambiguity_global.append(len(eids))
                name_ambiguity_scoped.append(len(eids & team))
        for fn, eids in first2eids.items():
            # word-boundary, and not part of a full name we already counted
            if re.search(rf"\b{re.escape(fn)}\b", text):
                name_hits["first"] += 1
                name_ambiguity_global.append(len(eids))
                name_ambiguity_scoped.append(len(eids & team))

        for rep in s.get("ThreadReplies") or []:
            stats["slack_threadreply_total"] += 1
            ru = rep.get("User", rep)
            rid = ru.get("userId")
            if rid and EID.fullmatch(rid):
                stats["slack_threadreply_author_eid"] += 1

        chan_name_by_product[prod].add(s["Channel"]["name"])

    # ---- documents ------------------------------------------------------
    for x in d["documents"]:
        stats["doc_total"] += 1
        a = x.get("author")
        if a and EID.fullmatch(str(a)):
            stats["doc_author_eid"] += 1
            if a in team:
                stats["doc_author_in_team"] += 1
            if a not in eid2name:
                stats["doc_author_unknown"] += 1
        else:
            stats["doc_author_missing"] += 1
        body_m = set(EID.findall(x.get("content") or ""))
        if body_m:
            stats["doc_body_has_eid"] += 1
            stats["doc_body_eid_occurrences"] += len(body_m)

    # ---- meeting transcripts -------------------------------------------
    for x in d["meeting_transcripts"]:
        stats["tr_total"] += 1
        p = x.get("participants")
        if isinstance(p, str):
            stats["tr_participants_str"] += 1
            p = json.loads(p.replace("'", '"'))
        if isinstance(p, list) and p:
            stats["tr_has_participants"] += 1
            stats["tr_participant_slots"] += len(p)
            for e in p:
                if e not in eid2name:
                    stats["tr_participant_unknown"] += 1
                elif e not in team:
                    stats["tr_participant_outside_team"] += 1
        else:
            stats["tr_participants_missing"] += 1

        txt = x.get("transcript") or ""
        if EID.search(txt):
            stats["tr_body_has_eid"] += 1
        # attendee block
        m = re.match(r"\s*Attendees\s*\n(.+?)\n\s*\n", txt, re.S)
        if m:
            stats["tr_has_attendee_block"] += 1
            names = [n.strip() for n in re.split(r"[,\n]", m.group(1)) if n.strip()]
            stats["tr_attendee_names"] += len(names)
            pset = set(p) if isinstance(p, list) else set()
            for n in names:
                g = name2eids.get(n, set())
                stats["tr_attendee_name_known"] += 1 if g else 0
                if not g:
                    stats["tr_attendee_name_unknown"] += 1
                    continue
                if len(g) == 1:
                    stats["tr_attendee_unique_globally"] += 1
                scoped_team = g & team
                scoped_part = g & pset
                stats["tr_attendee_unique_by_team"] += 1 if len(scoped_team) == 1 else 0
                stats["tr_attendee_unique_by_participants"] += 1 if len(scoped_part) == 1 else 0
                stats["tr_attendee_zero_by_participants"] += 1 if len(scoped_part) == 0 else 0
                stats["tr_attendee_cand_global"] += len(g)
                stats["tr_attendee_cand_team"] += len(scoped_team)
                stats["tr_attendee_cand_part"] += len(scoped_part)

    # ---- meeting chats --------------------------------------------------
    for x in d["meeting_chats"]:
        stats["mc_total"] += 1
        t = x.get("text") or ""
        if EID.search(t):
            stats["mc_has_eid"] += 1
            stats["mc_eid_occurrences"] += len(set(EID.findall(t)))
        else:
            stats["mc_zero_identity"] += 1

    # ---- prs ------------------------------------------------------------
    for x in d["prs"]:
        stats["pr_total"] += 1
        u = x.get("user")
        if isinstance(u, str):
            stats["pr_user_str"] += 1
        login = u.get("login") if isinstance(u, dict) else None
        if login:
            stats["pr_has_login"] += 1
            if EID.fullmatch(login):
                stats["pr_login_is_eid"] += 1
        rv = x.get("reviews")
        if isinstance(rv, list) and rv:
            stats["pr_has_reviews"] += 1
            stats["pr_review_slots"] += len(rv)
        blob = json.dumps(x)
        if EID.search(blob):
            stats["pr_record_has_eid"] += 1
        if "salesforce/" in (x.get("link") or ""):
            stats["pr_salesforce"] += 1

    # ---- urls -----------------------------------------------------------
    for x in d["urls"]:
        stats["url_total"] += 1
        if EID.search(json.dumps(x)):
            stats["url_has_eid"] += 1


def pct(a, b):
    return f"{a}/{b} = {100.0*a/b:.1f}%" if b else "n/a"


print("=" * 78)
print("1 · ACTOR COVERAGE PER ARTIFACT TYPE (full corpus, no sampling)")
print("=" * 78)
st = stats
print(f"slack        n={st['slack_total']}")
print(f"  author is eid_*        {pct(st['slack_author_eid'], st['slack_total'])}")
print(f"  author is slack_admin_bot {pct(st['slack_author_bot'], st['slack_total'])}")
print(f"  author other           {pct(st['slack_author_other'], st['slack_total'])}")
print(f"  author eid unknown to employee.json  {st['slack_author_eid_unknown']}")
print(f"  author eid IS on the product team    {pct(st['slack_author_in_team'], st['slack_author_eid'])}")
print(f"  text carries >=1 @eid  {pct(st['slack_has_eid_mention'], st['slack_total'])}")
print(f"  ZERO resolvable identity (no eid author, no eid in text)  {pct(st['slack_zero_identity'], st['slack_total'])}")
print(f"  distinct-eid mention occurrences  {st['slack_mention_occurrences']}")
print(f"    of those, eid not in employee.json {st['slack_mention_unknown_eid']}")
print(f"    of those, eid not on this product's team {st['slack_mention_outside_team']}")
print(f"  mention-count histogram {dict(sorted(slack_mention_counts.items()))}")
print(f"  thread replies n={st['slack_threadreply_total']} with eid author {st['slack_threadreply_author_eid']}")
print(f"  messages carrying a doc link  {pct(st['slack_has_doclink'], st['slack_total'])}  occurrences={st['slack_doclink_occurrences']}")
print()
print(f"documents    n={st['doc_total']}")
print(f"  author is eid_*        {pct(st['doc_author_eid'], st['doc_total'])}")
print(f"  author missing/other   {st['doc_author_missing']}   unknown eid {st['doc_author_unknown']}")
print(f"  author on product team {pct(st['doc_author_in_team'], st['doc_author_eid'])}")
print(f"  body text contains eid {pct(st['doc_body_has_eid'], st['doc_total'])}")
print()
print(f"transcripts  n={st['tr_total']}")
print(f"  has participants list  {pct(st['tr_has_participants'], st['tr_total'])}  (str-typed: {st['tr_participants_str']})")
print(f"  participant slots      {st['tr_participant_slots']}  unknown {st['tr_participant_unknown']}  off-team {st['tr_participant_outside_team']}")
print(f"  body contains eid      {pct(st['tr_body_has_eid'], st['tr_total'])}")
print(f"  has Attendees block    {pct(st['tr_has_attendee_block'], st['tr_total'])}")
print()
print(f"meeting_chats n={st['mc_total']}")
print(f"  contains an eid        {pct(st['mc_has_eid'], st['mc_total'])}")
print(f"  ZERO identity          {pct(st['mc_zero_identity'], st['mc_total'])}")
print()
print(f"prs          n={st['pr_total']}")
print(f"  user.login present     {pct(st['pr_has_login'], st['pr_total'])}   login is an eid: {st['pr_login_is_eid']}")
print(f"  reviews non-empty      {pct(st['pr_has_reviews'], st['pr_total'])}  review slots {st['pr_review_slots']}")
print(f"  whole record contains any eid_*  {st['pr_record_has_eid']}")
print(f"  link under salesforce/ {pct(st['pr_salesforce'], st['pr_total'])}")
print()
print(f"urls         n={st['url_total']}  contains eid {st['url_has_eid']}")
print()

print("=" * 78)
print("2 · ARE eid_* MENTIONS AMBIGUOUS?")
print("=" * 78)
print(f"eid mentions that do not exist in employee.json: {st['slack_mention_unknown_eid']}")
print(f"eids are canonical keys -> ambiguity is 0 by construction unless unknown.")
print(f"unknown/odd actor tokens seen: {dict(list(unknown_eids.items())[:20])}")
print()

print("=" * 78)
print("3 · NAME MENTIONS IN PROSE — the lexical trap, quantified")
print("=" * 78)
n = len(name_ambiguity_global)
if n:
    import statistics
    print(f"name-string hits in slack text: {n}  (full-name {name_hits['full']}, first-name {name_hits['first']})")
    print(f"  candidates BEFORE team scoping: mean {statistics.mean(name_ambiguity_global):.2f}  median {statistics.median(name_ambiguity_global)}  max {max(name_ambiguity_global)}")
    print(f"  candidates AFTER  team scoping: mean {statistics.mean(name_ambiguity_scoped):.2f}  median {statistics.median(name_ambiguity_scoped)}  max {max(name_ambiguity_scoped)}")
    uniq_before = sum(1 for x in name_ambiguity_global if x == 1)
    uniq_after = sum(1 for x in name_ambiguity_scoped if x == 1)
    zero_after = sum(1 for x in name_ambiguity_scoped if x == 0)
    print(f"  uniquely resolved BEFORE scoping: {pct(uniq_before, n)}")
    print(f"  uniquely resolved AFTER  scoping: {pct(uniq_after, n)}")
    print(f"  resolved to ZERO after scoping (mention of a non-team person): {pct(zero_after, n)}")
print()

print("=" * 78)
print("4 · TRANSCRIPT ATTENDEE NAME -> eid  (the free-ground-truth experiment)")
print("=" * 78)
tot = st['tr_attendee_names']
print(f"attendee name slots: {tot}")
print(f"  name unknown to employee.json  {pct(st['tr_attendee_name_unknown'], tot)}")
known = tot - st['tr_attendee_name_unknown']
print(f"  unique GLOBALLY (name alone)          {pct(st['tr_attendee_unique_globally'], known)}")
print(f"  unique when scoped to PRODUCT TEAM    {pct(st['tr_attendee_unique_by_team'], known)}")
print(f"  unique when scoped to PARTICIPANTS    {pct(st['tr_attendee_unique_by_participants'], known)}")
print(f"  ZERO candidates within participants   {pct(st['tr_attendee_zero_by_participants'], known)}")
if known:
    print(f"  mean candidates: global {st['tr_attendee_cand_global']/known:.2f}  team {st['tr_attendee_cand_team']/known:.2f}  participants {st['tr_attendee_cand_part']/known:.2f}")
print()

print("=" * 78)
print("5 · TEAM SIZES — how much scope reduction is available")
print("=" * 78)
sizes = sorted(len(t) for t in team_of.values())
print(f"products {len(team_of)}  team size min {sizes[0]} median {sizes[len(sizes)//2]} max {sizes[-1]}")
multi = sum(1 for e, ps in prod_of_eid.items() if len(ps) > 1)
print(f"employees on >1 product team: {multi}/{len(prod_of_eid)}")
print(f"employees on 0 product teams: {len(eid2name) - len(prod_of_eid)}")

# names that stay ambiguous inside a single team
amb_in_team = 0
tot_in_team = 0
for prod, team in team_of.items():
    byname = collections.defaultdict(set)
    for e in team:
        if e in eid2name:
            byname[eid2name[e]].add(e)
    for nm, es in byname.items():
        tot_in_team += 1
        if len(es) > 1:
            amb_in_team += 1
print(f"(product, name) pairs where the name STILL maps to >1 teammate: {pct(amb_in_team, tot_in_team)}")
