#!/usr/bin/env python3
"""EnterpriseRAG-Bench field alignment, evaluated on the task its gold actually defines.

`content_field_names` per document lists the fields whose VALUES are exported into
the retrievable .txt. So the gold defines a binary alignment of every source field
onto one of two canonical slots:

    erb:ContentBearing   -- the value is prose/enumerable evidence, goes into the text
    erb:StructuralMeta   -- id, timestamp, enum, pointer; becomes a typed property/edge

That is exactly the distinction our graph needs to make on ingest, and it is
gold-labelled for free by the benchmark. `title_field_name` / `content_field_names`
are held out of the matcher.

Three matchers are compared, all local and $0:
  A  name lexicon only        (the "label similarity" family)
  B  value shape + length only (instance-based matching, Valentine's family)
  C  A + B fused
"""
import json, os, random, re, sys, time
from collections import defaultdict, Counter
from rapidfuzz.distance import JaroWinkler

ROOT = "/Users/hqpl/Desktop/hacks/hyrev/.research/repos/EnterpriseRAG-Bench/generated_data/sources"
SOURCES = ["confluence", "fireflies", "github", "gmail", "google_drive", "hubspot", "jira", "linear", "slack"]
HELD_OUT = {"title_field_name", "content_field_names"}
SKIP = HELD_OUT | {"dataset_doc_uuid", "original_location"}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2})?")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
ID_RE = re.compile(r"^[A-Z]{2,5}[-_]\d+|^[a-f0-9]{8,}$")

META_LEX = {"id", "uuid", "key", "ts", "timestamp", "date", "at", "created", "updated",
            "modified", "due", "count", "number", "num", "state", "status", "stage",
            "priority", "severity", "tier", "type", "region", "url", "link", "path",
            "version", "format", "checksum", "owner", "assignee", "reporter", "creator",
            "author", "email", "domain", "branch", "repo", "space", "team", "project",
            "cycle", "release", "channel", "estimate", "additions", "deletions"}
CONTENT_LEX = {"body", "content", "text", "description", "transcript", "message",
               "messages", "note", "notes", "comment", "comments", "thread", "summary",
               "detail", "details", "narrative", "conversation", "criteria", "plan",
               "steps", "items", "questions", "risks", "notes", "context", "reason",
               "requirements", "blockers", "topics", "activities", "timeline", "scope",
               "goals", "background", "findings", "resolution", "investigation"}


def split_name(n):
    n = re.sub(r"[.\[\]]+", " ", n).replace("_", " ").replace("-", " ")
    n = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", n)
    return [t for t in n.lower().split() if t]


def shape_of(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, dict):
        return "dict"
    if isinstance(v, list):
        return "list"
    s = str(v)
    if DATE_RE.match(s):
        return "datetime"
    if NUM_RE.match(s):
        return "number"
    if ID_RE.match(s):
        return "identifier"
    if len(s) > 400:
        return "longtext"
    if len(s) > 60:
        return "text"
    return "short"


def profile(source, n_sample, seed=0):
    files = []
    for dp, _, fn in os.walk(f"{ROOT}/{source}"):
        files += [os.path.join(dp, f) for f in fn if f.endswith(".json")]
    random.Random(seed).shuffle(files)
    files = files[:n_sample]
    stat = defaultdict(lambda: {"n": 0, "shape": Counter(), "len": [], "words": []})
    gold = Counter()
    ndoc = 0
    for p in files:
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        ndoc += 1
        cf = d.get("content_field_names")
        if isinstance(cf, list):
            for x in cf:
                if isinstance(x, str):
                    gold[x] += 1
        for k, v in d.items():
            if k in SKIP:
                continue
            st = stat[k]
            st["n"] += 1
            st["shape"][shape_of(v)] += 1
            flat = " ".join(map(str, v)) if isinstance(v, list) else str(v)
            st["len"].append(len(flat))
            st["words"].append(len(flat.split()))
    fields = {}
    for k, st in stat.items():
        fields[k] = {"n": st["n"], "shape": st["shape"].most_common(1)[0][0],
                     "avg_len": sum(st["len"]) / max(1, len(st["len"])),
                     "avg_words": sum(st["words"]) / max(1, len(st["words"])),
                     "tokens": set(split_name(k))}
    return ndoc, fields, gold


def lex_score(f):
    """A: name lexicon only. +1 content evidence, -1 metadata evidence."""
    tk = f["tokens"]
    c = len(tk & CONTENT_LEX)
    m = len(tk & META_LEX)
    if c or m:
        return (c - m) / (c + m)
    # unseen name: back off to fuzzy nearest lexicon entry
    bc = max((JaroWinkler.similarity(t, l) for t in tk for l in CONTENT_LEX), default=0)
    bm = max((JaroWinkler.similarity(t, l) for t in tk for l in META_LEX), default=0)
    return (bc - bm) * 2


def inst_score(f):
    """B: instance-based only -- prose looks like many words in a free-form shape."""
    s = 0.0
    if f["shape"] in ("longtext", "text", "list"):
        s += 0.6
    elif f["shape"] in ("datetime", "number", "bool", "identifier"):
        s -= 0.8
    if f["avg_words"] >= 12:
        s += 0.6
    elif f["avg_words"] <= 3:
        s -= 0.5
    return s


def prf(pred, gold):
    tp = len(pred & gold); fp = len(pred - gold); fn = len(gold - pred)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return tp, fp, fn, p, r, (2 * p * r / (p + r) if p + r else 0.0)


if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
    MIN_DOCS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    t0 = time.time()
    prof = {}
    for s in SOURCES:
        prof[s] = profile(s, N)
    n_eval = sum(len({k for k, v in prof[s][1].items() if v["n"] >= MIN_DOCS}) for s in SOURCES)
    print(f"sample {N} docs/source; fields seen in >= {MIN_DOCS} docs: {n_eval} across nine sources\n")

    for label, fn, thr in [("A name lexicon only ", lex_score, 0.0),
                           ("B instance-based only", inst_score, 0.0),
                           ("C fused (0.5A + 0.5B)",
                            lambda f: 0.5 * lex_score(f) + 0.5 * inst_score(f), 0.0)]:
        P, G = set(), set()
        rows = []
        for s in SOURCES:
            ndoc, fields, gold = prof[s]
            ev = {k for k, v in fields.items() if v["n"] >= MIN_DOCS}
            g = {k for k in gold if k in ev}
            p = {k for k in ev if fn(fields[k]) > thr}
            P |= {(s, x) for x in p}
            G |= {(s, x) for x in g}
            rows.append((s, len(ev), len(g)) + prf(p, g)[3:])
        tp, fp, fnn, pp, rr, ff = prf(P, G)
        print(f"--- matcher {label} ---")
        print(f"{'source':14s} {'flds':>5} {'gold':>5} {'P':>7} {'R':>7} {'F1':>7}")
        for s, ne, ng, p, r, f in rows:
            print(f"{s:14s} {ne:5d} {ng:5d} {p:7.3f} {r:7.3f} {f:7.3f}")
        print(f"{'MICRO':14s} {n_eval:5d} {len(G):5d} {pp:7.3f} {rr:7.3f} {ff:7.3f}   "
              f"(TP={tp} FP={fp} FN={fnn})\n")
    print(f"wall {time.time()-t0:.1f}s, $0")
