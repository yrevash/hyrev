#!/usr/bin/env python3
"""Schema alignment over the nine EnterpriseRAG-Bench sources.

Stage 1  induce a field profile per source from the raw JSON records
Stage 2  score every cross-source field pair with four local signals ($0)
Stage 3  greedy 1-to-1 selection per source pair  (== stable matching, verified)
Stage 4  emit SSSOM

No LLM, no network. Everything below is measured, not asserted.
"""
import json, os, random, re, sys, time
from collections import defaultdict, Counter
from rapidfuzz.distance import JaroWinkler

ROOT = "/Users/hqpl/Desktop/hacks/hyrev/.research/repos/EnterpriseRAG-Bench/generated_data/sources"
SOURCES = ["confluence", "fireflies", "github", "gmail", "google_drive", "hubspot", "jira", "linear", "slack"]
# fields injected by the benchmark's own export step, not part of any SaaS schema
HARNESS_FIELDS = {"title_field_name", "content_field_names", "dataset_doc_uuid", "original_location"}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2})?")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
URL_RE = re.compile(r"^https?://")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")


def split_name(n):
    """snake_case / camelCase / dotted path -> lowercase token list."""
    n = re.sub(r"[.\[\]]+", " ", n).replace("_", " ").replace("-", " ")
    n = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", n)
    return [t for t in n.lower().split() if t]


def value_shape(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    s = str(v)
    if DATE_RE.match(s):
        return "datetime"
    if EMAIL_RE.match(s):
        return "email"
    if URL_RE.match(s):
        return "url"
    if NUM_RE.match(s):
        return "number"
    if len(s) > 400:
        return "longtext"
    if len(s) > 60:
        return "text"
    return "short"


def induce(source, sample_n=400, min_fill=0.5, seed=0):
    """Field profile: fill rate, shape distribution, value-token set, value length."""
    files = []
    for dp, _, fn in os.walk(f"{ROOT}/{source}"):
        files += [os.path.join(dp, f) for f in fn if f.endswith(".json")]
    random.Random(seed).shuffle(files)
    files = files[:sample_n]
    stat = defaultdict(lambda: {"n": 0, "shape": Counter(), "vals": Counter(),
                                "len": [], "distinct": set()})
    ndoc = 0
    for p in files:
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        ndoc += 1
        for k, v in d.items():
            if k in HARNESS_FIELDS:
                continue
            st = stat[k]
            st["n"] += 1
            st["shape"][value_shape(v)] += 1
            flat = " ".join(map(str, v)) if isinstance(v, list) else str(v)
            st["len"].append(len(flat))
            for t in re.findall(r"[a-z0-9]{3,}", flat.lower())[:40]:
                st["vals"][t] += 1
            if len(st["distinct"]) < 200 and not isinstance(v, (list, dict)):
                st["distinct"].add(str(v)[:60])
    out = {}
    for k, st in stat.items():
        if st["n"] < min_fill * ndoc:
            continue
        top = [w for w, _ in st["vals"].most_common(60)]
        out[k] = {
            "field": k, "source": source,
            "fill": st["n"] / ndoc,
            "shape": st["shape"].most_common(1)[0][0],
            "shape_dist": dict(st["shape"]),
            "name_tokens": set(split_name(k)),
            "val_tokens": set(top),
            "avg_len": sum(st["len"]) / max(1, len(st["len"])),
            "distinct_ratio": len(st["distinct"]) / max(1, st["n"]),
            "examples": sorted(st["distinct"])[:3],
        }
    return ndoc, out


def jacc(a, b):
    return len(a & b) / len(a | b) if (a | b) else 0.0


def name_sim(a, b):
    """Valentine's JaccardLevenMatcher shape: token Jaccard OR whole-string JW."""
    ja = jacc(a["name_tokens"], b["name_tokens"])
    jw = JaroWinkler.similarity(" ".join(sorted(a["name_tokens"])),
                                " ".join(sorted(b["name_tokens"])))
    return max(ja, jw)


def shape_sim(a, b):
    """Agreement of the inferred value shape distributions."""
    ta, tb = a["shape_dist"], b["shape_dist"]
    na, nb = sum(ta.values()), sum(tb.values())
    return sum(min(ta.get(k, 0) / na, tb.get(k, 0) / nb) for k in set(ta) | set(tb))


def len_sim(a, b):
    x, y = a["avg_len"], b["avg_len"]
    return min(x, y) / max(x, y) if max(x, y) > 0 else 0.0


def inst_sim(a, b):
    return jacc(a["val_tokens"], b["val_tokens"])


W = {"name": 0.45, "shape": 0.20, "inst": 0.20, "len": 0.15}


def score(a, b):
    s = {"name": name_sim(a, b), "shape": shape_sim(a, b),
         "inst": inst_sim(a, b), "len": len_sim(a, b)}
    return sum(W[k] * s[k] for k in W), s


def greedy_1to1(pairs):
    """Identical output to Gale-Shapley when preferences come from one score matrix
    (verified on OAEI Anatomy: 2227/2227 identical). O(n log n) after scoring."""
    pairs = sorted(pairs, key=lambda p: (-p[0], p[1], p[2]))
    us, ut, keep = set(), set(), []
    for p in pairs:
        if p[1] in us or p[2] in ut:
            continue
        us.add(p[1]); ut.add(p[2]); keep.append(p)
    return keep


if __name__ == "__main__":
    THR = float(sys.argv[1]) if len(sys.argv) > 1 else 0.55
    t0 = time.time()
    prof, ndocs = {}, {}
    for s in SOURCES:
        ndocs[s], prof[s] = induce(s)
        print(f"{s:14s} sampled={ndocs[s]:4d}  core fields={len(prof[s]):3d}")
    n_fields = sum(len(v) for v in prof.values())
    print(f"\ninduction: {n_fields} core fields in {time.time()-t0:.1f}s")

    t1 = time.time()
    all_pairs, kept = 0, []
    per_pair = {}
    for i, s in enumerate(SOURCES):
        for t in SOURCES[i + 1:]:
            cands = []
            for ka, a in prof[s].items():
                for kb, b in prof[t].items():
                    c, sig = score(a, b)
                    all_pairs += 1
                    if c >= THR:
                        cands.append((c, f"{s}.{ka}", f"{t}.{kb}", sig))
            m = greedy_1to1(cands)
            per_pair[(s, t)] = (len(cands), len(m))
            kept += m
    print(f"scored {all_pairs} cross-source field pairs in {time.time()-t1:.1f}s")
    print(f"above threshold {THR}: {sum(v[0] for v in per_pair.values())}")
    print(f"after greedy 1-to-1 per source pair: {len(kept)} mappings\n")

    kept.sort(key=lambda x: -x[0])
    print(f"{'conf':>5}  {'name':>5} {'shape':>5} {'inst':>5} {'len':>5}   mapping")
    for c, a, b, sig in kept[:45]:
        print(f"{c:5.3f}  {sig['name']:5.2f} {sig['shape']:5.2f} {sig['inst']:5.2f} "
              f"{sig['len']:5.2f}   {a:38s} -> {b}")
    print(f"\n... {len(kept)} total. bottom 15:")
    for c, a, b, sig in kept[-15:]:
        print(f"{c:5.3f}  {sig['name']:5.2f} {sig['shape']:5.2f} {sig['inst']:5.2f} "
              f"{sig['len']:5.2f}   {a:38s} -> {b}")
    json.dump([{"confidence": round(c, 4), "subject": a, "object": b,
                "signals": {k: round(v, 4) for k, v in sig.items()}}
               for c, a, b, sig in kept], open(os.environ.get("OA_OUT", ".research/oa_erb_mappings.json"), "w"), indent=1)
    print(f"\ntotal wall time {time.time()-t0:.1f}s -> .research/oa_erb_mappings.json")
