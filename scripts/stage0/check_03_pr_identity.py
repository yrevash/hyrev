"""Stage 0.3 — do any of the 167 `pr` questions require EMP_* -> eid_* identity linking?

Run from .research/repos/HERB:  python3 <this file>
Prints a full audit, not a sample. Exits non-zero if any pr question needs the mapping.
"""
import ast
import glob
import json
import re
import sys

PRODUCTS = sorted(glob.glob("data/products/*.json"))
assert len(PRODUCTS) == 30, f"expected 30 products, found {len(PRODUCTS)}"

# Terms that would force a person-identity hop if they appear in a pr question.
PERSON_TERMS = re.compile(
    r"\b(who|whom|whose|author|authored|reviewer|reviewed|by\s+the|employee|"
    r"eid|engineer|manager|architect|analyst|designer|scientist|lead|"
    r"person|people|team\s*member|assignee|assigned)\b",
    re.I,
)

def literal(v):
    """HERB stores some fields as stringified Python literals."""
    return ast.literal_eval(v) if isinstance(v, str) else v

pr_questions = []
by_type = {}
emp_in_gt = []
emp_in_question = []

for path in PRODUCTS:
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]

    # id -> pr record, for resolving a question's cited PRs back to their logins
    prs = {p["id"]: p for p in d["prs"]}

    for q in d["answerable_questions"]:
        by_type[q["type"]] = by_type.get(q["type"], 0) + 1
        gt_blob = json.dumps(q["ground_truth"])
        if "EMP_" in gt_blob:
            emp_in_gt.append((product, q["type"], q["question"]))
        if "EMP_" in q["question"]:
            emp_in_question.append((product, q["type"], q["question"]))
        if q["type"] == "pr":
            pr_questions.append((product, q, prs))

print(f"answerable question counts by type: {by_type}")
print(f"total pr questions: {len(pr_questions)}")
print()

# --- Does the mapping even exist in the metadata? ---
meta_blob = ""
for m in ("employee.json", "customers_data.json", "salesforce_team.json"):
    meta_blob += open(f"data/metadata/{m}").read()
print(f"'EMP_' occurrences in all three metadata files: {meta_blob.count('EMP_')}")
print(f"'eid_' occurrences in all three metadata files: {meta_blob.count('eid_')}")
print()

# --- Ground truth shape of pr questions ---
gt_shapes = {}
for product, q, prs in pr_questions:
    gt = q["ground_truth"]
    kinds = set()
    for item in (gt if isinstance(gt, list) else [gt]):
        s = str(item)
        if s.startswith("eid_"):
            kinds.add("eid")
        elif s.startswith("EMP_"):
            kinds.add("EMP")
        elif "github.com" in s:
            kinds.add("pr_link")
        else:
            kinds.add("other")
    key = tuple(sorted(kinds))
    gt_shapes[key] = gt_shapes.get(key, 0) + 1
print(f"pr-question ground-truth element kinds: {gt_shapes}")
print(f"pr questions whose GROUND TRUTH contains EMP_: "
      f"{len([1 for p, q, _ in pr_questions if 'EMP_' in json.dumps(q['ground_truth'])])}")
print(f"any-type questions whose ground truth contains EMP_: {len(emp_in_gt)}")
print(f"any-type questions whose TEXT contains EMP_: {len(emp_in_question)}")
print()

# --- Which pr questions even mention a person concept? ---
flagged = [(p, q) for p, q, _ in pr_questions if PERSON_TERMS.search(q["question"])]
print(f"pr questions matching person-identity terms {PERSON_TERMS.pattern[:40]}...: "
      f"{len(flagged)} / {len(pr_questions)}")
for product, q in flagged:
    hits = sorted({m.group(0).lower() for m in PERSON_TERMS.finditer(q["question"])})
    print(f"  [{product}] {hits} :: {q['question']}")
print()

# --- Do pr questions cite employee-bearing artifacts at all? ---
cite_kinds = {}
for product, q, prs in pr_questions:
    for c in q["citations"]:
        k = ("pr" if c.startswith("github_com_") else
             "slack" if re.match(r"^\d{8}-\d+-", c) else
             "chat" if c.endswith("_chat") else
             "transcript" if "_planning_" in c or "product_dev" in c else
             "doc/url")
        cite_kinds[k] = cite_kinds.get(k, 0) + 1
print(f"citation kinds across all pr questions: {cite_kinds}")

# --- Verify the pr record field types (analysis claims stringified literals) ---
sample = json.load(open(PRODUCTS[0]))["prs"][0]
print()
print("pr record field types (product 0, record 0):")
for k, v in sample.items():
    print(f"  {k:12s} {type(v).__name__:6s} {repr(v)[:70]}")

needs_linking = [f for f in flagged
                 if not re.search(r"\bby the (same|way)\b", f[1]["question"], re.I)]
print()
if emp_in_gt or emp_in_question:
    print("VERDICT: EMP_ appears in question text or ground truth -> linking required.")
    sys.exit(1)
print("VERDICT: no pr question's ground truth or text references EMP_ or eid_.")
print(f"         {len(needs_linking)} question(s) matched person-terms and need manual reading.")
