#!/usr/bin/env python3
"""recall+ for the reproduced open-ontologies Anatomy pipeline.

OAEI defines recall+ as recall restricted to NON-TRIVIAL reference correspondences:
"The matched entities in a non-trivial correspondence do not have the same
normalized label" (oaei.ontologymatching.org/2025/results/anatomy/).
StringEquiv scores recall+ = 0.000 by construction; every OAEI system is judged
on how far above that it gets. The 2605.09184 paper never reports recall+.
"""
from oa_repro_anatomy import parse_onto, parse_reference, score_all, greedy_1to1, prf, DATA

mouse = parse_onto(f"{DATA}/mouse.owl")
human = parse_onto(f"{DATA}/human.owl")
ref = parse_reference(f"{DATA}/reference.rdf")

# Trivial = the two entities share a normalized *label* (rdfs:label only, as OAEI
# normalizes labels, not synonyms). Recompute primary labels without synonyms.
import re
from lxml import etree
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
RDFS = "{http://www.w3.org/2000/01/rdf-schema#}"
OWL = "{http://www.w3.org/2002/07/owl#}"
from oa_repro_anatomy import normalize_label


def primary_labels(path):
    root = etree.parse(path).getroot()
    out = {}
    for el in root.iter(OWL + "Class"):
        iri = el.get(RDF + "about")
        if iri is None:
            continue
        labs = [normalize_label(l.text) for l in el.findall(RDFS + "label") if l.text]
        out[iri] = labs
    return out


ml = primary_labels(f"{DATA}/mouse.owl")
hl = primary_labels(f"{DATA}/human.owl")

trivial = {(s, t) for (s, t) in ref if set(ml.get(s, [])) & set(hl.get(t, []))}
nontrivial = ref - trivial
print(f"reference {len(ref)}  trivial {len(trivial)}  non-trivial {len(nontrivial)}")
print("(OAEI 2025 StringEquiv alignment size = 946, recall = 0.622 -> ~943 trivial; close.)\n")

cands = score_all(mouse, human)
matched = greedy_1to1(cands)

print(f"{'config':34s} {'n':>6} {'P':>6} {'R':>6} {'F1':>6} {'R+':>7}")
for name, src, thr in [
    ("no 1-to-1 @0.80 (paper Tbl5 'No')", cands, 0.80),
    ("no 1-to-1 @0.84 (its own best)   ", cands, 0.84),
    ("greedy/stable @0.79 (its best)   ", matched, 0.79),
    ("greedy/stable @0.80 (paper Tbl5) ", matched, 0.80),
]:
    pred = {(s, t) for c, s, t, _ in src if c >= thr}
    _, _, _, p, r, f = prf(pred, ref)
    rp = len(pred & nontrivial) / len(nontrivial)
    print(f"{name:34s} {len(pred):6d} {p:6.3f} {r:6.3f} {f:6.3f} {rp:7.3f}")

print()
print("OAEI 2025 Anatomy official, for scale (P / F / R / R+):")
for row in [("Matcha", .951, .941, .931, .82), ("Agent-OM", .959, .920, .883, .698),
            ("ALIN", .942, .912, .884, .70), ("LogMapLLM", .964, .899, .842, .588),
            ("LogMap", .917, .881, .848, .602), ("LogMapLite", .962, .828, .728, .288),
            ("StringEquiv", .997, .766, .622, .000)]:
    print(f"  {row[0]:14s} P={row[1]:.3f} F={row[2]:.3f} R={row[3]:.3f} R+={row[4]:.3f}")
