"""Bonus — build the canonical product -> release map from document ids and dates.

herb-data-analysis.md §8 Q4 asks whether a canonical release list exists.
It does not, but it is fully derivable: a release == a document codename, and
release order == the date order of that codename's documents.

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import defaultdict

GEN_PREFIX = re.compile(r"^(final|latest|new)_")
GEN_SUFFIX = re.compile(r"_final$")
DOCTYPE = re.compile(
    r"^(.*?)_(market_research_report|product_vision_document|"
    r"product_requirements_document|technical_specifications_document|"
    r"system_design_document)$")

rows = []
for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]
    rel = defaultdict(lambda: {"docs": 0, "first": "9999", "last": "0000", "gens": set()})
    for doc in d["documents"]:
        stripped = GEN_SUFFIX.sub("", GEN_PREFIX.sub("", doc["id"]))
        m = DOCTYPE.match(stripped)
        if not m:
            raise SystemExit(f"unparsed document id: {doc['id']}")
        code = m.group(1)
        gen = (GEN_PREFIX.match(doc["id"]).group(1) if GEN_PREFIX.match(doc["id"])
               else ("final" if doc["id"].endswith("_final") else "base"))
        r = rel[code]
        r["docs"] += 1
        r["first"] = min(r["first"], doc["date"][:10])
        r["last"] = max(r["last"], doc["date"][:10])
        r["gens"].add(gen)
    ordered = sorted(rel.items(), key=lambda kv: kv[1]["first"])
    rows.append((product, ordered))

n_multi = sum(1 for _, o in rows if len(o) > 1)
print(f"products with more than one release codename: {n_multi}/{len(rows)}")
print()
print(f"{'product':<22} {'#':<2} {'release':<16} {'docs':<5} {'window':<24} generations")
for product, ordered in rows:
    for i, (code, r) in enumerate(ordered):
        label = "latest" if i == len(ordered) - 1 else f"prev-{len(ordered)-1-i}"
        print(f"{product:<22} {i:<2} {code:<16} {r['docs']:<5} "
              f"{r['first']}..{r['last']}  {label:<7} {sorted(r['gens'])}")
