"""Stage 0.2d — what makes an unanswerable question unanswerable?

Spotted while running 0.2c: the SAME question template appears in both the
answerable and unanswerable sets for the same product and document, differing
only in the role named. If unanswerability is "this role never commented on this
document", abstention is a graph property (edge absent), not a confidence score.

Also confirms whether the 90 person-questions that cite multiple generations of
one document take the UNION of generations (extension) or need reconciliation.

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import defaultdict

ROLE_TEMPLATE = re.compile(
    r"^What are the changes suggested by (.+?) to improve the (.+?) for (.+?)\?$")

pairs = defaultdict(lambda: {"ans": set(), "unans": set()})
n_ans_tmpl = n_unans_tmpl = 0

# --- template overlap between answerable and unanswerable ---
for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]

    for q in d["answerable_questions"]:
        m = ROLE_TEMPLATE.match(q["question"].strip())
        if m:
            n_ans_tmpl += 1
            pairs[(m.group(3), m.group(2))]["ans"].add(m.group(1))
    for q in d["unanswerable_questions"]:
        text = q if isinstance(q, str) else q.get("question", "")
        m = ROLE_TEMPLATE.match(text.strip())
        if m:
            n_unans_tmpl += 1
            pairs[(m.group(3), m.group(2))]["unans"].add(m.group(1))

print(f"'changes suggested by <role>' questions — answerable: {n_ans_tmpl}, "
      f"unanswerable: {n_unans_tmpl}")
print(f"(product, document) slots covered by this template: {len(pairs)}")
overlap = [k for k, v in pairs.items() if v["ans"] & v["unans"]]
both = [k for k, v in pairs.items() if v["ans"] and v["unans"]]
print(f"slots that appear in BOTH sets (different roles): {len(both)}")
print(f"slots where the SAME role is both answerable and unanswerable: {len(overlap)}")
print()
for k in both[:4]:
    print(f"  {k[0]} / {k[1]}")
    print(f"    answerable roles   : {sorted(pairs[k]['ans'])}")
    print(f"    unanswerable roles : {sorted(pairs[k]['unans'])}")
print()
print("=> unanswerability here is 'this role left no feedback on this document',")
print("   i.e. the absence of an edge, not low similarity.")
print()

# --- do multi-generation person questions take the union? ---
GEN_PREFIX = re.compile(r"^(final|latest|new)_")
GEN_SUFFIX = re.compile(r"_final$")
DOCTYPE = re.compile(
    r"_(market_research_report|product_vision_document|product_requirements_document|"
    r"technical_specifications_document|system_design_document)$")

union_ok = latest_ok = neither = 0
checked = 0
for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    docs = {doc["id"]: doc for doc in d["documents"]}

    for q in d["answerable_questions"]:
        if q["type"] != "person":
            continue
        fams = defaultdict(list)
        for c in q["citations"]:
            if c in docs:
                m = DOCTYPE.search(GEN_SUFFIX.sub("", GEN_PREFIX.sub("", c)))
                if m:
                    fams[m.group(1)].append(c)
        multi = [v for v in fams.values() if len(v) > 1]
        if not multi:
            continue
        checked += 1
        cited = [c for v in multi for c in v]
        cited.sort(key=lambda c: docs[c]["date"])
        gt = set(q["ground_truth"])
        authors_all = {docs[c]["author"] for c in cited}
        author_latest = {docs[cited[-1]]["author"]}
        if authors_all <= gt and len(authors_all) > 1:
            union_ok += 1
        elif author_latest <= gt:
            latest_ok += 1
        else:
            neither += 1

print(f"person questions citing 2+ generations of one document: {checked}")
print(f"  ground truth contains EVERY generation's author (union): {union_ok}")
print(f"  contains only the latest generation's author:            {latest_ok}")
print(f"  contains neither:                                        {neither}")
print()
print("=> union means the generations ACCUMULATE contributors; nothing is superseded.")
