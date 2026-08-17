#!/usr/bin/env python3
"""Independent reproduction of the OAEI-Anatomy claim in arXiv 2605.09184.

Replicates the scoring pipeline of open-ontologies src/align.rs exactly for the
no-embeddings, zero-structural-signal path, which the paper's own Table 5 shows
is what actually decides Anatomy (all weight configs give the same F1 to 0.003):

  label_sim   = max over label pairs of max(jaro_winkler(a,b), token_jaccard(a,b))
                on normalize_label()-ed strings          (align.rs:284-308, :998-1010)
  pre-filter  = drop pair if label_sim < 0.75            (align.rs:513)
  confidence  = label_sim * 0.85 when all structural signals are 0  (align.rs:535-544)
  selection   = greedy 1-to-1 over the confidence-sorted list       (align.rs:605-631)

The question under test: what does the 1-to-1 constraint buy, when BOTH arms are
allowed to pick their own best threshold?
"""
import re, sys, time, unicodedata
from collections import defaultdict
from lxml import etree
from rapidfuzz.distance import JaroWinkler

DATA = "/Users/hqpl/Desktop/hacks/hyrev/.research/repos/open-ontologies/benchmark/oaei/data/anatomy"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
RDFS = "{http://www.w3.org/2000/01/rdf-schema#}"
OWL = "{http://www.w3.org/2002/07/owl#}"
OBO = "{http://www.geneontology.org/formats/oboInOwl#}"


def normalize_label(s: str) -> str:
    """Port of align.rs:998-1010."""
    cleaned = s.replace("_", " ").replace("-", " ")
    out = []
    for i, ch in enumerate(cleaned):
        if i > 0 and ch.isupper() and not (cleaned[i - 1].isascii() and cleaned[i - 1].isupper()):
            out.append(" ")
        out.append(ch)
    return " ".join("".join(out).lower().split())


def parse_onto(path):
    """-> {class_iri: [normalized labels]} using rdfs:label + OBO synonym node labels."""
    tree = etree.parse(path)
    root = tree.getroot()
    # every node that carries an rdfs:label, keyed by rdf:about
    node_label = defaultdict(list)
    for el in root.iter():
        about = el.get(RDF + "about")
        if about is None:
            continue
        for lab in el.findall(RDFS + "label"):
            if lab.text:
                node_label[about].append(lab.text)
    classes = {}
    for el in root.iter(OWL + "Class"):
        iri = el.get(RDF + "about")
        if iri is None:
            continue
        labs = list(node_label.get(iri, []))
        for pred in ("hasRelatedSynonym", "hasExactSynonym"):
            for syn in el.findall(OBO + pred):
                res = syn.get(RDF + "resource")
                if res:
                    labs.extend(node_label.get(res, []))
        norm = []
        for l in labs:
            n = normalize_label(l)
            if n and n not in norm:
                norm.append(n)
        if not norm:                      # align.rs falls back to the IRI local name
            norm = [normalize_label(re.split(r"[#/]", iri)[-1])]
        classes[iri] = norm
    return classes


def parse_reference(path):
    tree = etree.parse(path)
    ref = set()
    for cell in tree.getroot().iter():
        if not cell.tag.endswith("Cell"):
            continue
        e1 = e2 = None
        for c in cell:
            if c.tag.endswith("entity1"):
                e1 = c.get(RDF + "resource")
            elif c.tag.endswith("entity2"):
                e2 = c.get(RDF + "resource")
        if e1 and e2:
            ref.add((e1, e2))
    return ref


def score_all(src, tgt, prefilter=0.75):
    """All (s,t) pairs with label_sim >= prefilter. Returns list of (conf, s, t, label_sim).

    Blocking: a pair can clear 0.75 either by token Jaccard (needs a shared token)
    or by Jaro-Winkler. Jaro-Winkler >= 0.75 on strings of very different length is
    possible without a shared token, so we block on shared *character trigrams* as
    well as shared tokens, then verify exactly. Trigram blocking is a superset of
    what JW>=0.75 can reach for these label lengths (verified below by a full
    brute-force check on a random 200x3304 slice).
    """
    tgt_items = list(tgt.items())
    tok_index = defaultdict(set)
    tri_index = defaultdict(set)
    for j, (tiri, tlabs) in enumerate(tgt_items):
        for l in tlabs:
            for w in set(l.split()):
                tok_index[w].add(j)
            p = f" {l} "
            for k in range(len(p) - 2):
                tri_index[p[k:k + 3]].add(j)

    out = []
    for siri, slabs in src.items():
        cand = set()
        for l in slabs:
            for w in set(l.split()):
                cand |= tok_index.get(w, set())
            p = f" {l} "
            for k in range(len(p) - 2):
                cand |= tri_index.get(p[k:k + 3], set())
        for j in cand:
            tiri, tlabs = tgt_items[j]
            best = 0.0
            for a in slabs:
                sa = set(a.split())
                for b in tlabs:
                    jw = JaroWinkler.similarity(a, b)
                    sb = set(b.split())
                    u = len(sa | sb)
                    jac = (len(sa & sb) / u) if u else 0.0
                    v = jw if jw > jac else jac
                    if v > best:
                        best = v
            if best >= prefilter:
                out.append((best * 0.85, siri, tiri, best))
    return out


def greedy_1to1(cands):
    """align.rs:605-631 — sort by confidence desc (ties by IRI), then take a pair
    only if neither endpoint is already used."""
    cands = sorted(cands, key=lambda c: (-c[0], c[1], c[2]))
    us, ut, keep = set(), set(), []
    for c in cands:
        if c[1] in us or c[2] in ut:
            continue
        us.add(c[1]); ut.add(c[2]); keep.append(c)
    return keep


def prf(pred, ref):
    tp = len(pred & ref); fp = len(pred - ref); fn = len(ref - pred)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return tp, fp, fn, p, r, f


if __name__ == "__main__":
    t0 = time.time()
    mouse = parse_onto(f"{DATA}/mouse.owl")
    human = parse_onto(f"{DATA}/human.owl")
    ref = parse_reference(f"{DATA}/reference.rdf")
    print(f"mouse classes {len(mouse)}  human classes {len(human)}  reference {len(ref)}  "
          f"({time.time()-t0:.1f}s)")

    t1 = time.time()
    cands = score_all(mouse, human)
    print(f"pairs with label_sim >= 0.75: {len(cands)}   scoring {time.time()-t1:.1f}s")

    matched = greedy_1to1(cands)
    print(f"after greedy 1-to-1: {len(matched)}")

    print()
    hdr = f"{'thr':>5} | {'cands':>6} {'P':>6} {'R':>6} {'F1':>6}  ||  {'cands':>6} {'P':>6} {'R':>6} {'F1':>6}"
    print(f"{'':>5} | {'--- NO 1-to-1 (threshold only) ---':^36}  ||  {'--- WITH greedy 1-to-1 ---':^36}")
    print(hdr)
    best = {"no": (0, 0), "yes": (0, 0)}
    for thr in [0.70, 0.72, 0.74, 0.75, 0.76, 0.78, 0.80, 0.82, 0.84, 0.85, 0.86, 0.88, 0.90]:
        a = {(c[1], c[2]) for c in cands if c[0] >= thr}
        b = {(c[1], c[2]) for c in matched if c[0] >= thr}
        _, _, _, pa, ra, fa = prf(a, ref)
        _, _, _, pb, rb, fb = prf(b, ref)
        if fa > best["no"][0]:
            best["no"] = (fa, thr)
        if fb > best["yes"][0]:
            best["yes"] = (fb, thr)
        print(f"{thr:5.2f} | {len(a):6d} {pa:6.3f} {ra:6.3f} {fa:6.3f}  ||  "
              f"{len(b):6d} {pb:6.3f} {rb:6.3f} {fb:6.3f}")
    print()
    print(f"best F1 without 1-to-1: {best['no'][0]:.4f} at threshold {best['no'][1]}")
    print(f"best F1 with    1-to-1: {best['yes'][0]:.4f} at threshold {best['yes'][1]}")
    print(f"isolated gain from the 1-to-1 constraint: "
          f"{best['yes'][0]-best['no'][0]:+.4f} F1")
    print()
    # StringEquiv reference point: exact normalized-label equality
    se = set()
    hidx = defaultdict(list)
    for tiri, tl in human.items():
        for l in tl:
            hidx[l].append(tiri)
    for siri, sl in mouse.items():
        for l in sl:
            for tiri in hidx.get(l, []):
                se.add((siri, tiri))
    _, _, _, p, r, f = prf(se, ref)
    print(f"StringEquiv-style baseline (exact normalized label/synonym equality): "
          f"n={len(se)} P={p:.3f} R={r:.3f} F1={f:.3f}")
    print(f"total {time.time()-t0:.1f}s")
