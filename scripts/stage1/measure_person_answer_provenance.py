#!/usr/bin/env python3
"""Brief B / measurement 3 — the decisive one.

For every `person` question (260 of them), can the ground-truth eid set be
recovered from the CITED artifacts using STRUCTURED FIELDS ONLY — i.e. with
zero name resolution, zero string matching, zero model?

Structured actor channels, in order of directness:
  S1  slack   Message.User.userId            (an eid_* on 96.1% of messages)
  S2  slack   @eid_* inside Message text
  S3  document author
  S4  transcript participants[]
  S5  pr      user.login / reviews[].user.login  (eid on salesforce/* PRs)

Anything a name-resolution stage could add is, by definition, only reachable
via S6 = a prose name string. This script measures how much of the answer
lives in S6 and nowhere else. If that number is ~0, the entire lexical branch
of the entity-resolution literature is irrelevant to this benchmark.

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os, statistics

EID = re.compile(r"eid_[0-9a-f]{8}")

emps = json.load(open("data/metadata/employee.json"))
eid2name = {k: v["name"] for k, v in emps.items()}
eid2role = {k: v["role"] for k, v in emps.items()}
name2eids = collections.defaultdict(set)
first2eids = collections.defaultdict(set)
for e, n in eid2name.items():
    name2eids[n].add(e)
    first2eids[n.split()[0]].add(e)

# ---- index every artifact by id, recording its structured actors -----------
art = {}                    # aid -> dict(kind, actors_by_channel, text, product)
prod_team = {}

for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    prod_team[prod] = set(d["team"])

    for s in d["slack"]:
        u = s["Message"]["User"]
        uid = u["userId"]
        art[s["id"]] = dict(kind="slack", product=prod, text=u["text"],
                            S1={uid} if EID.fullmatch(uid) else set(),
                            S2=set(EID.findall(u["text"])),
                            S3=set(), S4=set(), S5=set())
    for x in d["documents"]:
        art[x["id"]] = dict(kind="document", product=prod, text=x.get("content") or "",
                            S1=set(), S2=set(), S3={x["author"]}, S4=set(), S5=set())
    for x in d["meeting_transcripts"]:
        art[x["id"]] = dict(kind="transcript", product=prod, text=x["transcript"],
                            S1=set(), S2=set(), S3=set(), S4=set(x["participants"]), S5=set())
    for x in d["meeting_chats"]:
        art[x["id"]] = dict(kind="meeting_chat", product=prod, text=x.get("text") or "",
                            S1=set(), S2=set(), S3=set(), S4=set(), S5=set())
    for x in d["prs"]:
        who = set()
        lg = x["user"]["login"]
        if EID.fullmatch(lg):
            who.add(lg)
        for r in x["reviews"]:
            rl = (r.get("user") or {}).get("login", "")
            if EID.fullmatch(rl):
                who.add(rl)
        art[x["id"]] = dict(kind="pr", product=prod, text=(x.get("summary") or ""),
                            S1=set(), S2=set(), S3=set(), S4=set(), S5=who)
    for x in d["urls"]:
        art[x["id"]] = dict(kind="url", product=prod, text=x.get("description") or "",
                            S1=set(), S2=set(), S3=set(), S4=set(), S5=set())

print(f"indexed artifacts: {len(art)}")
kinds = collections.Counter(a["kind"] for a in art.values())
print(f"  by kind: {dict(kinds)}")
print()

# ---- walk every person question -------------------------------------------
st = collections.Counter()
covered_frac, cand_sizes, gt_sizes = [], [], []
missing_examples = []
per_channel_hits = collections.Counter()
cite_missing = collections.Counter()

for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        st["person_q"] += 1
        gt = set(q["ground_truth"])
        gt_sizes.append(len(gt))
        cites = q["citations"]
        st["cited_slots"] += len(cites)

        struct = set()
        chan = collections.defaultdict(set)
        prose_names = set()
        for aid in cites:
            a = art.get(aid)
            if a is None:
                st["citation_not_found"] += 1
                cite_missing[aid[:20]] += 1
                continue
            for c in ("S1", "S2", "S3", "S4", "S5"):
                chan[c] |= a[c]
                struct |= a[c]
            # names appearing in prose on this artifact
            for nm in name2eids:
                if nm in a["text"]:
                    prose_names.add(nm)

        cand_sizes.append(len(struct))
        hit = gt & struct
        covered_frac.append(len(hit) / len(gt) if gt else 1.0)
        if hit == gt:
            st["gt_fully_covered_by_structured"] += 1
        st["gt_eids_total"] += len(gt)
        st["gt_eids_in_structured"] += len(hit)

        for c in ("S1", "S2", "S3", "S4", "S5"):
            per_channel_hits[c] += len(gt & chan[c])
            per_channel_hits[c + "_cands"] += len(chan[c])

        miss = gt - struct
        if miss:
            st["q_with_missing"] += 1
            st["gt_eids_missing"] += len(miss)
            # would a prose NAME have recovered them?
            recoverable = {e for e in miss if eid2name[e] in prose_names}
            st["missing_recoverable_by_name"] += len(recoverable)
            if len(missing_examples) < 6:
                missing_examples.append((q["question"][:90], sorted(miss)[:4],
                                         [eid2name[e] for e in sorted(miss)[:4]],
                                         sorted(recoverable)[:4]))


def pct(a, b):
    return f"{a}/{b} = {100.0*a/b:.1f}%" if b else "n/a"


print("=" * 78)
print("DECISIVE: CAN `person` ANSWERS BE BUILT FROM STRUCTURED FIELDS ALONE?")
print("=" * 78)
print(f"person questions: {st['person_q']}   citations referenced: {st['cited_slots']}"
      f"   citation ids not found in corpus: {st['citation_not_found']} {dict(cite_missing.most_common(3))}")
print(f"ground-truth eids, total across all questions: {st['gt_eids_total']}")
print(f"  present in a structured actor field of a cited artifact: "
      f"{pct(st['gt_eids_in_structured'], st['gt_eids_total'])}")
print(f"  MISSING from every structured field:                     "
      f"{pct(st['gt_eids_missing'], st['gt_eids_total'])}")
print(f"  ... of those, recoverable by matching a prose NAME:      "
      f"{pct(st['missing_recoverable_by_name'], max(st['gt_eids_missing'],1))}")
print()
print(f"questions whose FULL answer set is covered by structured fields: "
      f"{pct(st['gt_fully_covered_by_structured'], st['person_q'])}")
print(f"per-question coverage: mean {statistics.mean(covered_frac):.4f}  "
      f"median {statistics.median(covered_frac):.4f}  min {min(covered_frac):.4f}")
print()
print("candidate-set size from cited artifacts (the recall/precision tension):")
print(f"  |structured eids reachable| mean {statistics.mean(cand_sizes):.1f}  "
      f"median {statistics.median(cand_sizes)}  max {max(cand_sizes)}")
print(f"  |ground truth|              mean {statistics.mean(gt_sizes):.1f}  "
      f"median {statistics.median(gt_sizes)}  max {max(gt_sizes)}")
print(f"  => naive 'return everyone cited' precision would be ~"
      f"{statistics.mean(gt_sizes)/statistics.mean(cand_sizes):.3f}")
print()
print("which structured channel supplies the answer eids (double-counted across channels):")
for c, label in (("S1", "slack userId"), ("S2", "@eid in slack text"),
                 ("S3", "document author"), ("S4", "transcript participants"),
                 ("S5", "PR author/reviewer")):
    print(f"  {c} {label:26s} gt hits {per_channel_hits[c]:5d}   candidates offered {per_channel_hits[c+'_cands']:6d}")
print()
if missing_examples:
    print("examples of ground-truth eids NOT in any structured field:")
    for q, miss, names, rec in missing_examples:
        print(f"  Q: {q}")
        print(f"     missing {miss} names {names}  name-recoverable {rec}")
