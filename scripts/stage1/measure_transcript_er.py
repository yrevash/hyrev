#!/usr/bin/env python3
"""Brief B / measurement 2 — the transcript name->eid task, measured exactly.

`meeting_transcripts` gives us BOTH sides of an entity-resolution problem:
  * `transcript` opens with "Attendees\n<comma-separated NAMES>\nTranscript\n..."
  * `participants` holds the corresponding eid_* list

So we can score name->eid resolution against free ground truth. This script
measures, over all 321 transcripts:

  A. Is |attendee names| == |participants|?  (is it a clean bijection task?)
  B. Per-name candidate counts under four progressively tighter scopes.
  C. Whether one-to-one ASSIGNMENT (Hungarian / greedy on a bipartite graph)
     beats independent per-name lookup, which is the collective-ER claim.
  D. Speaker turns "Name: utterance" inside the body — same task, harder.

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os, sys, itertools, statistics

EID = re.compile(r"eid_[0-9a-f]{8}")
SPEAKER = re.compile(r"^([A-Z][a-z]+ [A-Z][a-z]+):", re.M)

emps = json.load(open("data/metadata/employee.json"))
eid2name = {k: v["name"] for k, v in emps.items()}
eid2role = {k: v["role"] for k, v in emps.items()}
name2eids = collections.defaultdict(set)
for e, n in eid2name.items():
    name2eids[n].add(e)

team_of, prod_of = {}, {}
for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    team_of[prod] = set(d["team"])
    prod_of[prod] = d


def split_attendees(text):
    """Exact format: 'Attendees\\n<names>\\nTranscript\\n'."""
    m = re.match(r"\s*Attendees\s*\n(.*?)\n\s*Transcript\s*\n", text, re.S)
    if not m:
        return None
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


st = collections.Counter()
len_match = collections.Counter()
cand_global, cand_team, cand_part = [], [], []
dup_names_per_meeting = []
assign_exact, assign_total = 0, 0
per_name_correct, per_name_total = 0, 0
assign_name_correct = 0
speaker_stats = collections.Counter()
name_unknown = collections.Counter()

for prod, d in prod_of.items():
    team = team_of[prod]
    for t in d["meeting_transcripts"]:
        st["tr"] += 1
        names = split_attendees(t["transcript"])
        if names is None:
            st["no_attendee_block"] += 1
            continue
        st["has_attendee_block"] += 1
        parts = t["participants"]
        pset = set(parts)
        st["name_slots"] += len(names)
        st["part_slots"] += len(parts)
        len_match["equal" if len(names) == len(parts) else
                  ("more_names" if len(names) > len(parts) else "more_parts")] += 1

        # duplicate names inside one meeting = provably ambiguous by name alone
        c = collections.Counter(names)
        dups = sum(v - 1 for v in c.values() if v > 1)
        dup_names_per_meeting.append(dups)
        if dups:
            st["meetings_with_duplicate_names"] += 1
        st["duplicate_name_slots"] += dups

        # the true assignment: names in order should correspond to participants in order?
        ordered_ok = len(names) == len(parts) and all(
            eid2name.get(e) == n for n, e in zip(names, parts))
        st["order_aligned"] += 1 if ordered_ok else 0

        # ---- B. candidate counts under scopes ---------------------------
        for n in names:
            g = name2eids.get(n)
            if not g:
                st["name_unknown"] += 1
                name_unknown[n] += 1
                continue
            per_name_total += 1
            cand_global.append(len(g))
            cand_team.append(len(g & team))
            cand_part.append(len(g & pset))
            if len(g & pset) == 1:
                st["unique_within_participants"] += 1
                per_name_correct += 1     # the single survivor is correct by construction
            elif len(g & pset) == 0:
                st["zero_within_participants"] += 1
            if len(g & team) == 1:
                st["unique_within_team"] += 1
            if len(g) == 1:
                st["unique_globally"] += 1

        # ---- C. one-to-one assignment vs independent lookup -------------
        # Ground truth: multiset of participant eids. A name slot is "correct"
        # if it is assigned an eid whose name matches AND no eid is used twice.
        if len(names) == len(parts):
            assign_total += 1
            # greedy assignment: process names by ascending candidate count
            avail = collections.Counter(parts)
            order = sorted(range(len(names)),
                           key=lambda i: len(name2eids.get(names[i], set()) & pset))
            got = {}
            ok = True
            for i in order:
                cands = [e for e in (name2eids.get(names[i], set()) & pset) if avail[e] > 0]
                if not cands:
                    ok = False
                    continue
                pick = sorted(cands)[0]
                avail[pick] -= 1
                got[i] = pick
            if ok and len(got) == len(names):
                assign_exact += 1
            for i, e in got.items():
                if eid2name.get(e) == names[i]:
                    assign_name_correct += 1

        # ---- D. speaker turns ------------------------------------------
        body = t["transcript"].split("Transcript\n", 1)[-1]
        spk = SPEAKER.findall(body)
        speaker_stats["turns"] += len(spk)
        for s in set(spk):
            speaker_stats["distinct_speakers"] += 1
            g = name2eids.get(s, set())
            if not g:
                speaker_stats["speaker_name_unknown"] += 1
            elif s in names:
                speaker_stats["speaker_in_attendee_list"] += 1
                if len(g & pset) == 1:
                    speaker_stats["speaker_unique_in_participants"] += 1
            else:
                speaker_stats["speaker_not_in_attendee_list"] += 1


def pct(a, b):
    return f"{a}/{b} = {100.0*a/b:.1f}%" if b else "n/a"


print("=" * 78)
print("A · IS THE ATTENDEE BLOCK A CLEAN BIJECTION TASK?")
print("=" * 78)
print(f"transcripts {st['tr']}   with a parsable Attendees block {pct(st['has_attendee_block'], st['tr'])}")
print(f"name slots {st['name_slots']}   participant slots {st['part_slots']}")
print(f"|names| vs |participants|: {dict(len_match)}")
print(f"attendee list order == participants order (name-for-name): {pct(st['order_aligned'], st['has_attendee_block'])}")
print(f"meetings containing a DUPLICATE name {pct(st['meetings_with_duplicate_names'], st['has_attendee_block'])}"
      f"  duplicate slots {st['duplicate_name_slots']}")
print(f"names not in employee.json: {st['name_unknown']}  e.g. {name_unknown.most_common(5)}")
print()

print("=" * 78)
print("B · CANDIDATES PER NAME UNDER PROGRESSIVE SCOPING (n = %d name slots)" % per_name_total)
print("=" * 78)
for label, arr in (("global (name only)", cand_global),
                   ("scoped to PRODUCT TEAM", cand_team),
                   ("scoped to PARTICIPANTS", cand_part)):
    print(f"  {label:26s} mean {statistics.mean(arr):6.2f}  median {statistics.median(arr):5.1f}  "
          f"max {max(arr):3d}  unique {pct(sum(1 for x in arr if x==1), len(arr))}")
print(f"  zero candidates within participants: {pct(st['zero_within_participants'], per_name_total)}")
print()

print("=" * 78)
print("C · INDEPENDENT LOOKUP vs ONE-TO-ONE ASSIGNMENT")
print("=" * 78)
print(f"independent lookup, scoped to participants:  uniquely resolved {pct(per_name_correct, per_name_total)}")
print(f"meetings where |names| == |participants|: {assign_total}")
print(f"  greedy 1-1 assignment covered every name slot in {pct(assign_exact, assign_total)} of them")
print(f"  name-consistent assignments made: {assign_name_correct}")
print()

print("=" * 78)
print("D · SPEAKER TURNS INSIDE THE BODY")
print("=" * 78)
print(f"speaker turns matched by '^Name: ': {speaker_stats['turns']}")
print(f"distinct (meeting, speaker) pairs: {speaker_stats['distinct_speakers']}")
print(f"  speaker name unknown to employee.json: {speaker_stats['speaker_name_unknown']}")
print(f"  speaker IS in that meeting's attendee list: {pct(speaker_stats['speaker_in_attendee_list'], speaker_stats['distinct_speakers'])}")
print(f"  speaker NOT in the attendee list:          {pct(speaker_stats['speaker_not_in_attendee_list'], speaker_stats['distinct_speakers'])}")
print(f"  speaker uniquely resolvable inside participants: {pct(speaker_stats['speaker_unique_in_participants'], speaker_stats['distinct_speakers'])}")
