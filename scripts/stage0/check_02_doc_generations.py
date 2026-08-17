"""Stage 0.2 — do the document generations contradict, or merely extend?

Run from .research/repos/HERB:  python3 <this file>

For every (product, doc_type) group it orders the generations by date and measures:
  - section headings: kept / added / dropped
  - sentences: verbatim survival rate from generation N into N+1
  - numeric claims: same section + same unit + different value  <- the contradiction signal

Extension  => later generation is a superset; survival high, no numeric conflicts.
Contradiction => a stated value is replaced by an incompatible one.
"""
import glob
import json
import re
from collections import defaultdict

PRODUCTS = sorted(glob.glob("data/products/*.json"))

SECTION = re.compile(r"^([A-Z][A-Za-z /&'-]{3,60}):\s", re.M)
# number + the unit/context word that follows it, e.g. "13.2 %", "$23.05 billion"
NUMERIC = re.compile(r"(\$?\d[\d,]*\.?\d*)\s*(%|percent|billion|million|CAGR|users|ms|seconds?|days?|weeks?|months?)", re.I)


def sections(text):
    """Split a HERB document into {heading: body}. Headings are 'Title: ' at line start."""
    marks = list(SECTION.finditer(text))
    if not marks:
        return {"_whole": text}
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out[m.group(1).strip()] = text[m.end():end].strip()
    return out


def sents(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 25]


def norm(s):
    return re.sub(r"\s+", " ", s.strip().lower())


# ---- group documents by (product, doc_type), ordered by date ----
groups = defaultdict(list)
for path in PRODUCTS:
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]
    for doc in d["documents"]:
        groups[(product, doc["type"])].append(doc)
for k in groups:
    groups[k].sort(key=lambda x: x["date"])

print(f"{len(PRODUCTS)} products, {sum(len(v) for v in groups.values())} documents, "
      f"{len(groups)} (product, doc_type) groups")
gen_counts = defaultdict(int)
for k, v in groups.items():
    gen_counts[len(v)] += 1
print(f"generations per group: {dict(gen_counts)}")
print()

tot_pairs = 0
survive_num = survive_den = 0
head_kept = head_added = head_dropped = 0
grew = shrank = 0
numeric_conflicts = []
heading_drops = []

for (product, dtype), docs in sorted(groups.items()):
    for a, b in zip(docs, docs[1:]):
        tot_pairs += 1
        sa, sb = sections(a["content"]), sections(b["content"])

        ka, kb = set(sa), set(sb)
        head_kept += len(ka & kb)
        head_added += len(kb - ka)
        head_dropped += len(ka - kb)
        if ka - kb:
            heading_drops.append((product, dtype, a["id"], b["id"], sorted(ka - kb)))

        # sentence survival: how much of A appears verbatim in B
        b_blob = norm(b["content"])
        a_sents = sents(a["content"])
        kept = sum(1 for s in a_sents if norm(s) in b_blob)
        survive_num += kept
        survive_den += len(a_sents)

        if len(b["content"]) > len(a["content"]):
            grew += 1
        else:
            shrank += 1

        # numeric conflict: same section, same unit, different value
        for h in ka & kb:
            va = defaultdict(set)
            vb = defaultdict(set)
            for val, unit in NUMERIC.findall(sa[h]):
                va[unit.lower()].add(val)
            for val, unit in NUMERIC.findall(sb[h]):
                vb[unit.lower()].add(val)
            for unit in set(va) & set(vb):
                if va[unit] != vb[unit] and not (va[unit] <= vb[unit]):
                    numeric_conflicts.append(
                        (product, dtype, h, unit, sorted(va[unit]), sorted(vb[unit]),
                         a["id"], b["id"]))

print(f"consecutive generation pairs compared: {tot_pairs}")
print(f"later generation is LONGER in {grew}/{tot_pairs} pairs, shorter in {shrank}")
print()
print(f"section headings  kept={head_kept}  added={head_added}  dropped={head_dropped}")
print(f"sentence survival A->B: {survive_num}/{survive_den} = "
      f"{survive_num / survive_den:.3f} verbatim")
print()
print(f"numeric conflicts (same section, same unit, value replaced): {len(numeric_conflicts)}")
for c in numeric_conflicts[:25]:
    print(f"  [{c[0]}/{c[1]}] section={c[2]!r} unit={c[3]!r}: {c[4]} -> {c[5]}")
    print(f"      {c[6]}  ->  {c[7]}")
print()
print(f"groups where a section was DROPPED between generations: {len(heading_drops)}")
for h in heading_drops[:15]:
    print(f"  [{h[0]}/{h[1]}] {h[2]} -> {h[3]}  dropped={h[4]}")
