"""Independent check of Brief D's three load-bearing claims.

D concludes the plan's abstention rule destroys score and proposes a structural
replacement with a perfect confusion matrix. Both get verified, not trusted.

  claim 1: 'competitor' questions are answerable for exactly 10 products and
           unanswerable for 20, with ZERO products in both
  claim 2: the discriminator is the URL host — netloc != sf-internal.slack.com
           => external/competitor.  D reports TP=10 FP=0 TN=20 FN=0
  claim 3: 50 of 260 `person` questions have ground-truth eids off the product team
           (Brief B had said 10)

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import Counter
from urllib.parse import urlparse

products = {}
for path in sorted(glob.glob("data/products/*.json")):
    products[path.split("/")[-1][:-5]] = json.load(open(path))

# ---------- claims 1 & 2 ----------
ans_prod, unans_prod = set(), set()
n_ans_comp = 0
for name, d in products.items():
    for q in d["answerable_questions"]:
        if "competitor" in q["question"].lower():
            gt = q["ground_truth"]
            if gt and (not isinstance(gt, list) or len(gt) > 0):
                ans_prod.add(name)
                n_ans_comp += 1
    for q in d["unanswerable_questions"]:
        t = q if isinstance(q, str) else q.get("question", "")
        if "competitor" in t.lower():
            unans_prod.add(name)

print(f"answerable questions mentioning 'competitor' (non-empty gt): {n_ans_comp}")
print(f"products with an ANSWERABLE competitor question:   {len(ans_prod)}")
print(f"products with an UNANSWERABLE competitor question: {len(unans_prod)}")
print(f"products in BOTH sets: {len(ans_prod & unans_prod)}  -> {sorted(ans_prod & unans_prod)}")

# exact-text collisions across the two sets
ans_text, unans_text = set(), set()
for name, d in products.items():
    for q in d["answerable_questions"]:
        if "competitor" in q["question"].lower():
            ans_text.add(q["question"].strip().lower())
    for q in d["unanswerable_questions"]:
        t = (q if isinstance(q, str) else q.get("question", "")).strip().lower()
        if "competitor" in t:
            unans_text.add(t)
print(f"exact question strings appearing in BOTH answerable and unanswerable: "
      f"{len(ans_text & unans_text)}")

# ---------- claim 2: the URL-host discriminator ----------
INTERNAL = "sf-internal.slack.com"
tp = fp = tn = fn = 0
rows = []
for name, d in products.items():
    hosts = Counter()
    for u in d.get("urls", []):
        link = u.get("link", "")
        try:
            h = urlparse(link).netloc.lower()
        except ValueError:
            h = ""
        if h:
            hosts[h] += 1
    has_external = any(h != INTERNAL for h in hosts)
    truth = name in ans_prod          # competitor question is ANSWERABLE here
    if has_external and truth:
        tp += 1
    elif has_external and not truth:
        fp += 1
    elif (not has_external) and (not truth):
        tn += 1
    else:
        fn += 1
    rows.append((name, truth, has_external, dict(hosts)))

print(f"\nURL-host rule  (external host present => competitor question answerable)")
print(f"  TP={tp}  FP={fp}  TN={tn}  FN={fn}   over {len(products)} products")
for name, truth, pred, hosts in sorted(rows):
    if truth != pred:
        print(f"  MISMATCH {name}: answerable={truth} predicted={pred} hosts={hosts}")

print("\n  distinct URL hosts across all 30 products:")
allh = Counter()
for _, _, _, h in rows:
    allh.update(h)
for h, c in allh.most_common(12):
    print(f"    {h:<40} {c}")

# ---------- claim 3 ----------
off_team_q = 0
off_team_eids = set()
roles = Counter()
emp = json.load(open("data/metadata/employee.json"))
emps = emp if isinstance(emp, dict) else {e["id"]: e for e in emp}
n_person = 0
for name, d in products.items():
    team = set(d.get("team") or [])
    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        n_person += 1
        gt = [g for g in q["ground_truth"] if str(g).startswith("eid_")]
        off = [g for g in gt if g not in team]
        if off:
            off_team_q += 1
            off_team_eids |= set(off)
            for g in off:
                rec = emps.get(g)
                if isinstance(rec, dict):
                    roles[rec.get("role", "?")] += 1

print(f"\n`person` questions total: {n_person}")
print(f"  with >=1 ground-truth eid OFF the product team: {off_team_q}")
print(f"  distinct off-team eids: {len(off_team_eids)}")
print(f"  their roles: {dict(roles)}")
