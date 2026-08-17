#!/usr/bin/env python3
"""Brief D — every measurement in plan/context/answer-harness-sota.md §0.

Run from .research/repos/HERB:
    python3 ../../../scripts/stage1/check_briefD_abstention.py

Computes over the FULL 1,514 questions, no sampling, no API calls:
  0.1  lexical/template abstention ceiling and its cost on the answerable set
  0.2  the EXTERNAL_DEMO typed-edge rule (100% over 30 products)
  0.3  the MEMBER_OF recall hole (50 person questions), mention syntax, ThreadReplies
  0.4  f1_score_sets replication: abstain == 0
"""
import collections
import glob
import json
import re
import string
from urllib.parse import urlparse

INTERNAL_HOST = "sf-internal.slack.com"
FILES = sorted(glob.glob("data/products/*.json"))
if not FILES:
    raise SystemExit("no data/products/*.json — run this from .research/repos/HERB")
PRODUCTS = [p.split("/")[-1][:-5] for p in FILES]


def load():
    for path in FILES:
        yield path.split("/")[-1][:-5], json.load(open(path))


def norm_template(q):
    """Strip the product name so templates collapse across products."""
    for p in sorted(PRODUCTS, key=len, reverse=True):
        q = q.replace(p, "<P>")
    return re.sub(r"\s+", " ", q).strip()


# --- 0.1  lexical abstention ceiling -----------------------------------------
def check_lexical_ceiling():
    A, U = collections.defaultdict(set), collections.defaultdict(set)
    comp_a, comp_u = collections.Counter(), collections.Counter()
    for prod, d in load():
        for q in d.get("answerable_questions", []):
            A[norm_template(q["question"])].add(prod)
            if "competitor" in q["question"].lower():
                comp_a[prod] += 1
        for q in d.get("unanswerable_questions", []):
            U[norm_template(q)].add(prod)
            if "competitor" in q.lower():
                comp_u[prod] += 1
    shared = set(A) & set(U)
    n_u = sum(len(U[t]) for t in shared)
    n_a = sum(len(A[t]) for t in shared)
    print("=== 0.1  lexical / template abstention ===")
    print(f"  templates: answerable={len(A)} unanswerable={len(U)} shared={len(shared)}")
    print(f"  under a shared template: {n_u} unanswerable / {n_a} answerable")
    print(f"  -> ceiling on the 699: {(699 - n_u) / 699:.1%} recall")
    print(f"  -> wrongly abstains on {n_a} ANSWERABLE questions (each scores 0.0)")
    print(f"  competitor: answerable in {len(comp_a)} products ({sum(comp_a.values())} q), "
          f"unanswerable in {len(comp_u)} products ({sum(comp_u.values())} q), "
          f"both = {len(set(comp_a) & set(comp_u))}")
    assert len(set(comp_a) & set(comp_u)) == 0, "competitor split is not per-product"


# --- 0.2  the EXTERNAL_DEMO typed edge ---------------------------------------
def check_external_demo():
    tp = fp = tn = fn = 0
    for prod, d in load():
        ext = [u for u in d["urls"]
               if "/demo" in u["link"].lower()
               and urlparse(u["link"]).netloc != INTERNAL_HOST]
        ans = [q for q in d.get("answerable_questions", [])
               if "competitor" in q["question"].lower()]
        truth, pred = bool(ans), bool(ext)
        tp += pred and truth
        fp += pred and not truth
        tn += (not pred) and (not truth)
        fn += (not pred) and truth
        for q in ans:                                   # gold recall under the rule
            if q["type"] == "url":
                missing = set(q["ground_truth"]) - {u["link"] for u in ext}
                assert not missing, f"{prod}: rule misses gold {missing}"
    print("\n=== 0.2  EXTERNAL_DEMO typed edge (netloc != internal AND path ~ /demo) ===")
    print(f"  TP={tp} FP={fp} TN={tn} FN={fn}  accuracy={(tp + tn) / 30:.0%} over 30 products")
    print("  every gold URL answer is recovered by the rule (asserted, 0 failures)")
    assert (tp, fp, tn, fn) == (10, 0, 20, 0), "EXTERNAL_DEMO rule regressed"


# --- 0.3  the MEMBER_OF recall hole ------------------------------------------
def check_member_of_hole():
    emp = json.load(open("data/metadata/employee.json"))
    tot = off_q = 0
    roles = collections.Counter()
    reach = collections.Counter()
    off_eids = set()
    at_q = at_plain = bare = 0
    tr_nonempty = tr_total = 0
    for prod, d in load():
        team = set(d.get("team", []))
        at_ment, bare_ment, parti, auth = set(), set(), set(), set()
        for s in d["slack"]:
            tr_total += 1
            if s.get("ThreadReplies"):
                tr_nonempty += 1
            t = s["Message"]["User"]["text"]
            at_q += len(re.findall(r"@'eid_[0-9a-f]+'", t))
            at_plain += len(re.findall(r"@eid_[0-9a-f]+", t))
            at_ment |= set(re.findall(r"@'?(eid_[0-9a-f]+)'?", t))
            for m in re.finditer(r"(?<![@'\w])(eid_[0-9a-f]+)", t):
                bare += 1
                bare_ment.add(m.group(1))
            auth.add(s["Message"]["User"]["userId"])
        for tr in d["meeting_transcripts"]:
            parti |= set(tr["participants"])
        for doc in d["documents"]:
            auth.add(doc["author"])
        for q in d.get("answerable_questions", []):
            if q["type"] != "person":
                continue
            tot += 1
            off = [e for e in q["ground_truth"] if e not in team]
            if not off:
                continue
            off_q += 1
            off_eids |= set(off)
            for e in off:
                roles[emp[e]["role"] if e in emp else "?"] += 1
                hit = [n for n, s in (("@mention", at_ment), ("bare-mention", bare_ment),
                                      ("transcript", parti), ("author", auth)) if e in s]
                reach["+".join(hit) if hit else "UNREACHABLE"] += 1
    print("\n=== 0.3  MEMBER_OF-bounded traversal recall hole ===")
    print(f"  person questions: {tot}; with >=1 gt eid OFF the team: {off_q} ({off_q / tot:.1%})")
    print(f"  distinct off-team gt eids: {len(off_eids)}; roles: {dict(roles)}")
    print(f"  reachability inside the product: {dict(reach)}")
    print(f"  mention syntax: @eid_x={at_plain}  @'eid_x'={at_q}  bare eid_x={bare}")
    print(f"  ThreadReplies non-empty: {tr_nonempty} / {tr_total}")
    assert reach["UNREACHABLE"] == 0, "some gt eid is unreachable — design assumption broken"
    assert tr_nonempty == 0, "ThreadReplies is no longer empty — REPLY_TO may be buildable"


# --- 0.4  abstain scores zero ------------------------------------------------
def check_abstain_scores_zero():
    def normalize(a):                                   # evaluate.py:143-153
        a = a.lower()
        a = "".join(c for c in a if c not in set(string.punctuation))
        a = re.sub(r"\b(a|an|the)\b", " ", a)
        return " ".join(a.split())

    def f1(y_true, y_pred):                             # evaluate.py:170-181
        t = {normalize(e) for e in y_true}
        p = {normalize(e) for e in y_pred}
        tp = len(t & p)
        pr = tp / (tp + len(p - t)) if p else 0.0
        rc = tp / (tp + len(t - p)) if t else 0.0
        return 2 * pr * rc / (pr + rc) if pr + rc else 0.0

    gt = ["eid_a", "eid_b", "eid_c"]
    cases = {
        "abstain (empty)": [],
        "3 wrong": ["eid_x", "eid_y", "eid_z"],
        "1 right 9 wrong": ["eid_a"] + [f"eid_w{i}" for i in range(9)],
        "3 right + 20 junk": gt + [f"eid_j{i}" for i in range(20)],
        "exact": gt,
        "shotgun: all 530": [f"eid_{i:03d}" for i in range(527)] + gt,
    }
    print("\n=== 0.4  f1_score_sets (gt = 3 ids) ===")
    for k, v in cases.items():
        print(f"  {k:22s} F1={f1(v, gt):.4f}")
    assert f1([], gt) == 0.0, "abstention no longer scores 0 on the answerable set"
    assert f1(cases["shotgun: all 530"], gt) < 0.02, "shotgun is not penalised"


if __name__ == "__main__":
    check_lexical_ceiling()
    check_external_demo()
    check_member_of_hole()
    check_abstain_scores_zero()
    print("\nAll Brief D assertions hold.")
