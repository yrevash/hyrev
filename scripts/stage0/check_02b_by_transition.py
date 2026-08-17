"""Stage 0.2b — split the generation diff by transition kind.

Two structurally different things were being averaged together in 0.2:
  REVISION      same release codename, same author  (draft -> final -> latest)
  NEW_RELEASE   codename changes, author changes    (dprox -> daix)

A REVISION that contradicts is a conflict-resolution problem.
A NEW_RELEASE that differs is just versioning, and is handled by scoping, not truth discovery.

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import re
from collections import defaultdict

SECTION = re.compile(r"^([A-Z][A-Za-z /&'-]{3,60}):\s", re.M)
GEN_PREFIX = re.compile(r"^(final|latest|new)_")
GEN_SUFFIX = re.compile(r"_final$")
DOCTYPE_SUFFIX = re.compile(
    r"_(market_research_report|product_vision_document|product_requirements_document|"
    r"technical_specifications_document|system_design_document)$")


def codename(doc_id):
    """Strip generation markers and the doc-type suffix, leaving the release codename."""
    s = GEN_PREFIX.sub("", doc_id)
    s = GEN_SUFFIX.sub("", s)
    s = DOCTYPE_SUFFIX.sub("", s)
    return DOCTYPE_SUFFIX.sub("", s)


def sections(text):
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


groups = defaultdict(list)
for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    product = path.split("/")[-1][:-5]
    for doc in d["documents"]:
        groups[(product, doc["type"])].append(doc)
for k in groups:
    groups[k].sort(key=lambda x: x["date"])

stats = {k: dict(pairs=0, kept=0, added=0, dropped=0, surv_n=0, surv_d=0,
                 same_author=0, days=[])
         for k in ("REVISION", "NEW_RELEASE")}
examples = defaultdict(list)

for (product, dtype), docs in sorted(groups.items()):
    for a, b in zip(docs, docs[1:]):
        kind = "REVISION" if codename(a["id"]) == codename(b["id"]) else "NEW_RELEASE"
        s = stats[kind]
        s["pairs"] += 1
        if a["author"] == b["author"]:
            s["same_author"] += 1
        s["days"].append((b["date"][:10], a["date"][:10]))

        sa, sb = sections(a["content"]), sections(b["content"])
        ka, kb = set(sa), set(sb)
        s["kept"] += len(ka & kb)
        s["added"] += len(kb - ka)
        s["dropped"] += len(ka - kb)

        b_blob = norm(b["content"])
        a_sents = sents(a["content"])
        s["surv_n"] += sum(1 for x in a_sents if norm(x) in b_blob)
        s["surv_d"] += len(a_sents)

        examples[kind].append((product, dtype, a["id"], b["id"],
                               len(ka & kb), len(kb - ka), len(ka - kb)))

for kind, s in stats.items():
    print(f"=== {kind} ===")
    print(f"  pairs: {s['pairs']}   same author on both sides: "
          f"{s['same_author']}/{s['pairs']}")
    print(f"  section headings kept={s['kept']} added={s['added']} dropped={s['dropped']}")
    print(f"  verbatim sentence survival: {s['surv_n']}/{s['surv_d']} = "
          f"{s['surv_n'] / s['surv_d']:.3f}")
    kd = [e for e in examples[kind] if e[6] > 0]
    print(f"  pairs that dropped at least one section: {len(kd)}/{s['pairs']}")
    print()

print("=== the 3 numeric conflicts from 0.2, in context ===")
targets = [("CoachForce", "Market Research Report", "Market Opportunities"),
           ("FeedbackForce", "Product Vision Document", "Market Opportunity"),
           ("SupportForce", "Market Research Report", "Market Trends")]
for product, dtype, head in targets:
    docs = groups[(product, dtype)]
    print(f"\n--- {product} / {dtype} / {head!r} ---")
    for doc in docs:
        body = sections(doc["content"]).get(head)
        kind = "" if doc is docs[0] else \
            ("REVISION" if codename(docs[docs.index(doc) - 1]["id"]) == codename(doc["id"])
             else "NEW_RELEASE")
        print(f"  [{doc['id']}] ({kind})")
        print(f"    {body if body else '<section absent>'}")
