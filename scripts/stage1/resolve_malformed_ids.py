#!/usr/bin/env python3
"""Brief B — the ONLY genuine entity-resolution instance in HERB.

22 of 33,632 Slack messages carry a `userId` that is neither a well-formed
eid_<8hex> nor `slack_admin_bot`. Two defects:

  a) 4 messages: the eid is wrapped in literal single quotes  -> strip
  b) 18 messages: the eid has only 7 hex chars (one dropped)  -> ambiguous string

(b) is a real ER problem: a corrupted key that must be matched back to a
canonical entity. This script resolves it by the collective method — candidate
generation from string edits, then a HARD relational constraint (the product
team the message appears in) — and reports how much each stage contributes.

Run from .research/repos/HERB.
"""
import json, glob, re, collections, os

STRICT = re.compile(r"^eid_[0-9a-f]{8}$")
emps = json.load(open("data/metadata/employee.json"))
eids = set(emps)


def candidates(bad):
    """String-level candidate generation: the canonical eids reachable from `bad`
    by (i) treating it as a prefix, or (ii) deleting one hex char from a real eid."""
    body = bad[4:]
    out = {e for e in eids if e.startswith(bad)}
    out |= {e for e in eids
            if len(e) == 12 and any(e[4:][:i] + e[4:][i + 1:] == body for i in range(8))}
    return out


st = collections.Counter()
rows = []
for p in sorted(glob.glob("data/products/*.json")):
    prod = os.path.basename(p)[:-5]
    d = json.load(open(p))
    team = set(d["team"])
    for s in d["slack"]:
        u = s["Message"]["User"]["userId"]
        if STRICT.match(u) or u == "slack_admin_bot":
            continue
        st["malformed"] += 1
        stripped = u.strip("'\"")
        if stripped != u and stripped in eids:
            st["fixed_by_strip"] += 1
            rows.append((prod, u, stripped, "strip", 1, 1, True))
            continue
        cands = candidates(stripped)
        scoped = cands & team
        st["needs_er"] += 1
        st["cand_string"] += len(cands)
        st["cand_scoped"] += len(scoped)
        st["unique_string"] += 1 if len(cands) == 1 else 0
        st["unique_scoped"] += 1 if len(scoped) == 1 else 0
        st["zero_scoped"] += 1 if len(scoped) == 0 else 0
        rows.append((prod, u, sorted(scoped), "collective", len(cands), len(scoped),
                     len(scoped) == 1))


def pct(a, b):
    return f"{a}/{b} = {100.0*a/b:.1f}%" if b else "n/a"


print("=" * 74)
print("THE ONLY REAL ER INSTANCE IN HERB — 22 malformed slack userIds")
print("=" * 74)
print(f"malformed userIds                     {st['malformed']} / 33632 = {100.0*st['malformed']/33632:.3f}%")
print(f"  (a) fixed by stripping quotes       {st['fixed_by_strip']}")
print(f"  (b) truncated -> needs resolution   {st['needs_er']}")
print()
print("stage contributions on the 18 that need resolution:")
print(f"  string candidates (prefix + 1-deletion): mean {st['cand_string']/max(st['needs_er'],1):.2f}"
      f"   uniquely resolved {pct(st['unique_string'], st['needs_er'])}")
print(f"  + product-team constraint (collective):  mean {st['cand_scoped']/max(st['needs_er'],1):.2f}"
      f"   uniquely resolved {pct(st['unique_scoped'], st['needs_er'])}")
print(f"  resolved to zero candidates:             {st['zero_scoped']}")
print()
seen = set()
for prod, bad, got, how, nc, ns, ok in rows:
    k = (prod, bad)
    if k in seen:
        continue
    seen.add(k)
    print(f"  {prod:16s} {bad!r:18s} -> {got}  [{how}] string_cands={nc} scoped={ns} unique={ok}")
print()
print("VERDICT: string-level candidate generation alone already yields a UNIQUE candidate")
print("for all 18 (a 7-hex prefix is unique inside a 530-key space). The product-team")
print("constraint adds no disambiguation here — but all 18 survive it, so it is a free")
print("consistency CHECK that would catch a bad match. Report it as a check, not a lift.")
