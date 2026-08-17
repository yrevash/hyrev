#!/usr/bin/env python3
"""Is open-ontologies' 'stable matching' actually Gale-Shapley, and does optimality help?

Compares, on the same OAEI-Anatomy candidate set:
  1. greedy      -- what align.rs:605-631 actually does
  2. gale_shapley-- real deferred acceptance, preferences induced by the score matrix
  3. hungarian   -- max-weight bipartite matching (scipy), the optimal assignment
  4. mutual_best -- reciprocal argmax (what the PAPER's prose describes)
"""
import time
from collections import defaultdict
import numpy as np
from scipy.optimize import linear_sum_assignment
from oa_repro_anatomy import parse_onto, parse_reference, score_all, greedy_1to1, prf, DATA


def gale_shapley(cands):
    """Deferred acceptance. Sources propose; preferences on both sides are the
    score, ties broken by IRI so preferences are strict."""
    by_src = defaultdict(list)
    for conf, s, t, _ in cands:
        by_src[s].append((conf, t))
    for s in by_src:
        by_src[s].sort(key=lambda x: (-x[0], x[1]))
    score = {(s, t): c for c, s, t, _ in cands}
    nxt = {s: 0 for s in by_src}
    free = list(by_src)
    held = {}                                   # target -> source
    while free:
        s = free.pop()
        while nxt[s] < len(by_src[s]):
            conf, t = by_src[s][nxt[s]]
            nxt[s] += 1
            cur = held.get(t)
            if cur is None:
                held[t] = s
                break
            # target prefers whichever source scores higher (ties by IRI)
            if (-conf, s) < (-score[(cur, t)], cur):
                held[t] = s
                free.append(cur)
                break
        # else: source exhausted its list, stays unmatched
    return [(score[(s, t)], s, t, None) for t, s in held.items()]


def hungarian(cands):
    srcs = sorted({c[1] for c in cands}); tgts = sorted({c[2] for c in cands})
    si = {s: i for i, s in enumerate(srcs)}; ti = {t: i for i, t in enumerate(tgts)}
    M = np.zeros((len(srcs), len(tgts)), dtype=np.float32)
    for conf, s, t, _ in cands:
        M[si[s], ti[t]] = conf
    r, c = linear_sum_assignment(M, maximize=True)
    return [(float(M[i, j]), srcs[i], tgts[j], None) for i, j in zip(r, c) if M[i, j] > 0]


def mutual_best(cands):
    bs, bt = {}, {}
    for conf, s, t, _ in cands:
        if s not in bs or (-conf, t) < (-bs[s][0], bs[s][1]):
            bs[s] = (conf, t)
        if t not in bt or (-conf, s) < (-bt[t][0], bt[t][1]):
            bt[t] = (conf, s)
    return [(c, s, t, None) for s, (c, t) in bs.items() if bt[t][1] == s]


if __name__ == "__main__":
    mouse = parse_onto(f"{DATA}/mouse.owl")
    human = parse_onto(f"{DATA}/human.owl")
    ref = parse_reference(f"{DATA}/reference.rdf")
    cands = score_all(mouse, human)
    print(f"candidate pairs (label_sim >= 0.75): {len(cands)}\n")

    algos = {"greedy": greedy_1to1, "gale_shapley": gale_shapley,
             "hungarian": hungarian, "mutual_best": mutual_best}
    sets = {}
    for name, fn in algos.items():
        t0 = time.time()
        out = fn(cands)
        el = time.time() - t0
        sets[name] = {(s, t) for _, s, t, _ in out}
        best = (0, 0, 0, 0, 0)
        for thr in [x / 100 for x in range(70, 86)]:
            pred = {(s, t) for c, s, t, _ in out if c >= thr}
            _, _, _, p, r, f = prf(pred, ref)
            if f > best[0]:
                best = (f, thr, p, r, len(pred))
        print(f"{name:14s} matched={len(out):5d}  {el*1000:7.1f} ms   "
              f"best F1={best[0]:.4f} @thr {best[1]:.2f} (P={best[2]:.3f} R={best[3]:.3f} n={best[4]})")

    print()
    g = sets["greedy"]
    for name in ("gale_shapley", "hungarian", "mutual_best"):
        o = sets[name]
        print(f"greedy vs {name:13s}: identical={g == o}  |sym-diff|={len(g ^ o)}  "
              f"(greedy {len(g)}, {name} {len(o)})")
