#!/usr/bin/env python3
"""Brief B — adjudicating the coordinator's 1033/1053 against my 1053/1053.

The coordinator's extraction list was:
    slack Message.User.userId, slack ThreadReplies[].User.userId,
    documents.author, meeting_transcripts.participants,
    prs.user.login, prs.reviews[].user.login
It does NOT include eid_* strings inside slack message TEXT, which is channel S2
in measure_person_answer_provenance.py and `MENTIONED_IN` in the recommended
pipeline. This script tests whether that omission is the whole difference.

Also answers the coordinator's follow-ups:
  - are ThreadReplies ever populated?
  - do question types OTHER than `person` depend on text mentions?
  - how many questions cite a meeting_chat?
  - are the rescued eids really off-team?

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os, statistics

EID = re.compile(r"eid_[0-9a-f]{8}")

emps = json.load(open("data/metadata/employee.json"))
eid2role = {k: v["role"] for k, v in emps.items()}
eid2name = {k: v["name"] for k, v in emps.items()}

art = {}          # aid -> {channel: set(eid)}
art_kind = {}
art_text = {}
team_of = {}
thread_replies_seen = collections.Counter()

for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    team_of[prod] = set(d["team"])

    for s in d["slack"]:
        u = s["Message"]["User"]
        sender = {u["userId"]} if EID.fullmatch(u["userId"]) else set()
        text_m = set(EID.findall(u["text"]))
        tr_send, tr_text = set(), set()
        reps = s.get("ThreadReplies") or []
        thread_replies_seen["messages_with_replies"] += 1 if reps else 0
        thread_replies_seen["reply_records"] += len(reps)
        for rep in reps:
            ru = rep.get("User", rep)
            rid = ru.get("userId")
            if rid and EID.fullmatch(rid):
                tr_send.add(rid)
            tr_text |= set(EID.findall(ru.get("text", "")))
        art[s["id"]] = dict(SENDER=sender | tr_send, TEXT=text_m | tr_text,
                            AUTHOR=set(), PARTS=set(), PR=set())
        art_kind[s["id"]] = "slack"
        art_text[s["id"]] = u["text"]

    for x in d["documents"]:
        art[x["id"]] = dict(SENDER=set(), TEXT=set(EID.findall(x.get("content") or "")),
                            AUTHOR={x["author"]}, PARTS=set(), PR=set())
        art_kind[x["id"]] = "document"
    for x in d["meeting_transcripts"]:
        art[x["id"]] = dict(SENDER=set(), TEXT=set(EID.findall(x["transcript"])),
                            AUTHOR=set(), PARTS=set(x["participants"]), PR=set())
        art_kind[x["id"]] = "transcript"
    for x in d["meeting_chats"]:
        art[x["id"]] = dict(SENDER=set(), TEXT=set(EID.findall(x.get("text") or "")),
                            AUTHOR=set(), PARTS=set(), PR=set())
        art_kind[x["id"]] = "meeting_chat"
    for x in d["prs"]:
        who = set()
        if EID.fullmatch(x["user"]["login"]):
            who.add(x["user"]["login"])
        for r in x["reviews"]:
            rl = (r.get("user") or {}).get("login", "")
            if EID.fullmatch(rl):
                who.add(rl)
        art[x["id"]] = dict(SENDER=set(), TEXT=set(), AUTHOR=set(), PARTS=set(), PR=who)
        art_kind[x["id"]] = "pr"
    for x in d["urls"]:
        art[x["id"]] = dict(SENDER=set(), TEXT=set(), AUTHOR=set(), PARTS=set(), PR=set())
        art_kind[x["id"]] = "url"


def reach(cites, channels):
    out = set()
    for aid in cites:
        a = art.get(aid)
        if a:
            for c in channels:
                out |= a[c]
    return out


COORD = ("SENDER", "AUTHOR", "PARTS", "PR")            # the coordinator's list
MINE = ("SENDER", "AUTHOR", "PARTS", "PR", "TEXT")     # mine, incl. text mentions

print("=" * 78)
print("1 · REPRODUCING BOTH NUMBERS ON THE SAME CODE PATH")
print("=" * 78)
tot = coord_hit = mine_hit = 0
rescued_qs, rescued_eids = [], set()
for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        gt = set(q["ground_truth"])
        tot += len(gt)
        c = gt & reach(q["citations"], COORD)
        m = gt & reach(q["citations"], MINE)
        coord_hit += len(c)
        mine_hit += len(m)
        if m - c:
            rescued_qs.append((prod, q["question"], sorted(m - c)))
            rescued_eids |= (m - c)

print(f"ground-truth person eids, total: {tot}")
print(f"  coordinator's channel set (no slack text): {coord_hit}/{tot} = {100.0*coord_hit/tot:.1f}%")
print(f"  my channel set (WITH slack text mentions): {mine_hit}/{tot} = {100.0*mine_hit/tot:.1f}%")
print(f"  eids recovered ONLY by the text channel:   {tot - coord_hit if mine_hit==tot else mine_hit-coord_hit}")
print(f"  questions affected: {len(rescued_qs)}")
print()
for prod, qq, miss in rescued_qs:
    roles = {eid2role[e] for e in miss}
    off = [e for e in miss if e not in team_of[prod]]
    print(f"  {prod:16s} {qq[:64]:64s} {miss} roles={roles} off_team={len(off)}/{len(miss)}")
print()

print("=" * 78)
print("2 · ARE ThreadReplies EVER POPULATED?")
print("=" * 78)
print(f"  slack messages with a non-empty ThreadReplies: {thread_replies_seen['messages_with_replies']}")
print(f"  total reply records in the corpus:             {thread_replies_seen['reply_records']}")
print("  -> the coordinator's ThreadReplies extractor is correct but contributes nothing.")
print()

print("=" * 78)
print("3 · DO OTHER QUESTION TYPES DEPEND ON TEXT MENTIONS?")
print("=" * 78)
print("  (only `person` has eid ground truth; for the others we ask whether the")
print("   text channel changes the reachable ACTOR set at all)")
bytype = collections.Counter()
delta = collections.Counter()
for p in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(p))
    for q in d["answerable_questions"]:
        t = q["type"]
        bytype[t] += 1
        c = reach(q["citations"], COORD)
        m = reach(q["citations"], MINE)
        if m - c:
            delta[t] += 1
        if t == "person":
            continue
        gt = set(q["ground_truth"]) if isinstance(q["ground_truth"], list) else set()
        if any(isinstance(g, str) and EID.fullmatch(g) for g in gt):
            delta[t + "_HAS_EID_GT"] += 1
for t in sorted(bytype):
    print(f"  {t:9s} n={bytype[t]:4d}   questions whose actor set grows with the text channel: {delta[t]}")
print(f"  any non-person question with an eid in ground truth: "
      f"{ {k: v for k, v in delta.items() if k.endswith('_HAS_EID_GT')} or 'none'}")
print()

print("=" * 78)
print("4 · MEETING_CHAT CITATIONS — the remaining identity blind spot")
print("=" * 78)
mc_q = collections.Counter()
mc_slots = 0
mc_only = 0
for p in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(p))
    for q in d["answerable_questions"]:
        k = [aid for aid in q["citations"] if art_kind.get(aid) == "meeting_chat"]
        if k:
            mc_q[q["type"]] += 1
            mc_slots += len(k)
            if len(k) == len(q["citations"]):
                mc_only += 1
print(f"  answerable questions citing >=1 meeting_chat: {sum(mc_q.values())}/815  by type {dict(mc_q)}")
print(f"  meeting_chat citation slots: {mc_slots}")
print(f"  questions citing ONLY meeting_chats: {mc_only}")
print()

print("=" * 78)
print("5 · THE TEXT-MENTION CHANNEL, CORPUS-WIDE")
print("=" * 78)
n_slack = sum(1 for k, v in art_kind.items() if v == "slack")
with_text = sum(1 for k, v in art_kind.items() if v == "slack" and art[k]["TEXT"])
sender_only = sum(1 for k, v in art_kind.items() if v == "slack" and art[k]["SENDER"] and not art[k]["TEXT"])
text_not_sender = sum(1 for k, v in art_kind.items() if v == "slack"
                      and art[k]["TEXT"] - art[k]["SENDER"])
print(f"  slack messages                                  {n_slack}")
print(f"  with >=1 eid in text                            {with_text} = {100.0*with_text/n_slack:.1f}%")
print(f"  whose text names someone OTHER than the sender  {text_not_sender} = {100.0*text_not_sender/n_slack:.1f}%")
print(f"  sender known but no eid in text                 {sender_only}")
