"""Independent check of Brief B's two load-bearing claims.

Brief B concludes HERB has NO entity-resolution problem. That cuts a planned phase,
so it gets verified independently rather than taken on trust.

  claim 1: 0 of 1,514 questions contain any employee name
  claim 2: every ground-truth `person` eid sits in a structured actor field of a cited artifact

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import Counter

emp = json.load(open("data/metadata/employee.json"))
emps = emp.values() if isinstance(emp, dict) else emp
names, firsts, lasts = set(), set(), set()
for e in emps:
    n = e["name"] if isinstance(e, dict) else str(e)
    names.add(n)
    parts = n.split()
    if parts:
        firsts.add(parts[0])
        lasts.add(parts[-1])
print(f"employees: {len(list(emps))}  distinct full names: {len(names)}  "
      f"first: {len(firsts)}  last: {len(lasts)}")

# ---------- claim 1 ----------
full_hits, first_hits, last_hits = [], [], []
n_q = 0
for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    qs = [q["question"] for q in d["answerable_questions"]]
    qs += [q if isinstance(q, str) else q.get("question", "")
           for q in d["unanswerable_questions"]]
    for q in qs:
        n_q += 1
        for nm in names:
            if nm.lower() in q.lower():
                full_hits.append((nm, q))
        for nm in firsts:
            if re.search(rf"\b{re.escape(nm)}\b", q, re.I):
                first_hits.append((nm, q))
        for nm in lasts:
            if re.search(rf"\b{re.escape(nm)}\b", q, re.I):
                last_hits.append((nm, q))

print(f"\nCLAIM 1 — questions scanned: {n_q}")
print(f"  containing a full employee name : {len(full_hits)}")
print(f"  containing any employee FIRST name: {len(first_hits)}")
print(f"  containing any employee LAST name : {len(last_hits)}")
for nm, q in (full_hits + first_hits + last_hits)[:10]:
    print(f"    {nm!r} :: {q[:110]}")

# ---------- claim 2 ----------
def actor_eids(art, kind):
    """Every eid reachable from a STRUCTURED field (never from prose)."""
    out = set()
    if kind == "slack":
        u = art["Message"]["User"].get("userId", "")
        if isinstance(u, str) and u.startswith("eid_"):
            out.add(u)
        for r in art.get("ThreadReplies") or []:
            ru = (r.get("User") or {}).get("userId", "")
            if isinstance(ru, str) and ru.startswith("eid_"):
                out.add(ru)
    elif kind == "documents":
        a = art.get("author", "")
        if isinstance(a, str) and a.startswith("eid_"):
            out.add(a)
    elif kind == "meeting_transcripts":
        p = art.get("participants") or []
        out |= {x for x in p if isinstance(x, str) and x.startswith("eid_")}
    elif kind == "prs":
        lg = (art.get("user") or {}).get("login", "")
        if isinstance(lg, str) and lg.startswith("eid_"):
            out.add(lg)
        for r in art.get("reviews") or []:
            rl = ((r or {}).get("user") or {}).get("login", "")
            if isinstance(rl, str) and rl.startswith("eid_"):
                out.add(rl)
    return out

KINDS = ["slack", "documents", "meeting_transcripts", "prs", "urls", "meeting_chats"]
tot_gt = covered = 0
uncovered_q = 0
per_source = Counter()
pr_eid_logins = 0
pr_total = 0

for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    index, kind_of = {}, {}
    for k in KINDS:
        for art in d.get(k, []):
            aid = art.get("id") or art["Message"]["User"]["utteranceID"]
            index[aid] = art
            kind_of[aid] = k
    for art in d["prs"]:
        pr_total += 1
        if str((art.get("user") or {}).get("login", "")).startswith("eid_"):
            pr_eid_logins += 1

    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        pool = set()
        for c in q["citations"]:
            art = index.get(c)
            if art is not None:
                pool |= actor_eids(art, kind_of[c])
                if actor_eids(art, kind_of[c]):
                    per_source[kind_of[c]] += 1
        gt = [g for g in q["ground_truth"] if str(g).startswith("eid_")]
        tot_gt += len(gt)
        miss = [g for g in gt if g not in pool]
        covered += len(gt) - len(miss)
        if miss:
            uncovered_q += 1

print(f"\nCLAIM 2 — ground-truth person eids: {tot_gt}")
print(f"  found in a STRUCTURED actor field of a cited artifact: {covered} "
      f"({covered/tot_gt*100:.1f}%)")
print(f"  person questions with at least one uncovered eid: {uncovered_q}")
print(f"  citations contributing actors, by source: {dict(per_source)}")
print(f"\nPRs whose user.login is an eid_ (not EMP_): {pr_eid_logins}/{pr_total}")
