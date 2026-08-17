"""Is the retrieval unit a whole CONVERSATION rather than a message?

If gold citations are exactly the union of complete (channel, date) conversations,
then retrieval stops being "pick 73 of 1,300 messages" and becomes "pick 6 of ~120
conversations" — a far smaller selection problem, and one a graph can express.

Tests, per question:
  purity      what fraction of each touched conversation is cited
  completeness are ALL messages of a touched conversation cited
  compression  how many conversations vs how many messages

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import os
import re
from collections import Counter, defaultdict

SLACK_ID = re.compile(r"^(\d{8})-(\d+)-([0-9a-f]+)$")

full_conv = partial_conv = 0
purities = []
n_convs, n_msgs, n_total_convs = [], [], []
frac_cited_convs = []

for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    conv_of, conv_members = {}, defaultdict(set)
    for s in d["slack"]:
        m = SLACK_ID.match(s["id"])
        if not m:
            continue
        key = (s["Channel"]["name"], m.group(1))      # (channel, date)
        conv_of[s["id"]] = key
        conv_members[key].add(s["id"])

    for q in d["answerable_questions"]:
        cites = set(q["citations"])
        if not cites:
            continue
        touched = defaultdict(set)
        for c in cites:
            if c in conv_of:
                touched[conv_of[c]].add(c)
        if not touched:
            continue
        for key, got in touched.items():
            whole = conv_members[key]
            p = len(got) / len(whole)
            purities.append(p)
            if got == whole:
                full_conv += 1
            else:
                partial_conv += 1
        n_convs.append(len(touched))
        n_msgs.append(sum(len(v) for v in touched.values()))
        n_total_convs.append(len(conv_members))
        frac_cited_convs.append(len(touched) / len(conv_members))

tot = full_conv + partial_conv
print(f"conversations touched by a question, across the benchmark: {tot}")
print(f"  FULLY cited (every message in the conversation): {full_conv} "
      f"({full_conv/tot*100:.1f}%)")
print(f"  partially cited:                                 {partial_conv} "
      f"({partial_conv/tot*100:.1f}%)")
pu = sorted(purities)
print(f"  purity (cited share of a touched conversation): "
      f"median={pu[len(pu)//2]:.3f} mean={sum(pu)/len(pu):.3f}")
print()
c = sorted(n_convs)
m = sorted(n_msgs)
t = sorted(n_total_convs)
f = sorted(frac_cited_convs)
print(f"per question — conversations cited: median={c[len(c)//2]} max={c[-1]}")
print(f"per question — slack messages cited: median={m[len(m)//2]} max={m[-1]}")
print(f"conversations available per product: median={t[len(t)//2]}")
print(f"fraction of a product's conversations that a question cites: "
      f"median={f[len(f)//2]:.3f}")
print()
print("=> if purity is high, the unit is the CONVERSATION and the search space")
print("   shrinks from ~1,300 messages to ~{} conversations per product."
      .format(t[len(t)//2]))
