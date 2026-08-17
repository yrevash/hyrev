"""Stage 0.2c — is conflict resolution actually DEMANDED by the benchmark?

Whether contradictions exist matters less than whether any question is scored on
resolving one. Two tests:
  1. Do any of the 1,514 questions use conflict/change/discrepancy language?
  2. For questions citing multiple generations of the same document, does the
     ground truth match the latest generation, or does it need reconciliation?
Plus a bounded sweep of slack for explicit reversal language.

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import Counter, defaultdict

CONFLICT_Q = re.compile(
    r"\b(conflict|contradict|discrepan|inconsistent|inconsistenc|disagree|"
    r"differ|difference|changed|changes|revis|updated|outdated|stale|"
    r"which version|correct value|reconcil|mismatch)\w*", re.I)

REVERSAL = re.compile(
    r"\b(actually|correction|scratch that|i was wrong|not correct|"
    r"we reverted|reverting|no longer|changed my mind|disregard|"
    r"that'?s wrong|misspoke|earlier i said|update:)\b", re.I)

GEN_PREFIX = re.compile(r"^(final|latest|new)_")
GEN_SUFFIX = re.compile(r"_final$")
DOCTYPE = re.compile(
    r"_(market_research_report|product_vision_document|product_requirements_document|"
    r"technical_specifications_document|system_design_document)$")


def doc_family(doc_id):
    """(codename-stripped family key) so generations of the same doc group together."""
    s = GEN_SUFFIX.sub("", GEN_PREFIX.sub("", doc_id))
    m = DOCTYPE.search(s)
    return m.group(1) if m else None


ans_hits, unans_hits = [], []
n_ans = n_unans = 0
multi_gen_questions = 0
multi_gen_by_type = Counter()
slack_reversals = []
n_slack = 0

for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]
    doc_ids = {doc["id"] for doc in d["documents"]}

    for q in d["answerable_questions"]:
        n_ans += 1
        if CONFLICT_Q.search(q["question"]):
            ans_hits.append((product, q["type"], q["question"],
                             sorted({m.group(0).lower() for m in CONFLICT_Q.finditer(q["question"])})))
        # does this question cite 2+ generations of the SAME document family?
        fams = defaultdict(set)
        for c in q["citations"]:
            if c in doc_ids:
                f = doc_family(c)
                if f:
                    fams[f].add(c)
        if any(len(v) > 1 for v in fams.values()):
            multi_gen_questions += 1
            multi_gen_by_type[q["type"]] += 1

    for q in d["unanswerable_questions"]:
        n_unans += 1
        text = q if isinstance(q, str) else q.get("question", "")
        if CONFLICT_Q.search(text):
            unans_hits.append((product, text))

    for utt in d["slack"]:
        n_slack += 1
        t = utt["Message"]["User"]["text"]
        if REVERSAL.search(t):
            slack_reversals.append((product, utt["id"],
                                    sorted({m.group(0).lower() for m in REVERSAL.finditer(t)}),
                                    t[:160]))

print(f"answerable questions scanned: {n_ans}")
print(f"unanswerable questions scanned: {n_unans}")
print(f"slack messages scanned: {n_slack}")
print()
print(f"answerable questions using conflict/change language: {len(ans_hits)}")
for h in ans_hits[:40]:
    print(f"  [{h[0]}/{h[1]}] {h[3]} :: {h[2]}")
print()
print(f"unanswerable questions using conflict/change language: {len(unans_hits)}")
for h in unans_hits[:20]:
    print(f"  [{h[0]}] {h[1]}")
print()
print(f"questions citing 2+ generations of the SAME document: {multi_gen_questions} "
      f"/ {n_ans}   by type: {dict(multi_gen_by_type)}")
print()
print(f"slack messages with explicit reversal/correction language: "
      f"{len(slack_reversals)} / {n_slack} ({len(slack_reversals)/n_slack*100:.2f}%)")
for h in slack_reversals[:20]:
    print(f"  [{h[0]}] {h[2]} :: {h[3]}")
