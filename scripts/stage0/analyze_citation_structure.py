"""What actually distinguishes the ~73 gold citations from the ~1,300 in a product?

Two failed narrowings (artifact kind, release date window) taught us not to guess.
So measure the shape of the gold set directly before designing a third.

Slack ids are `YYYYMMDD-<seq>-<hash5>`, so date and ordinal are recoverable from the
id alone. Hypothesis to test: citations are CONTIGUOUS RUNS of consecutive slack
ordinals on one date — i.e. conversations — not a scattered subset.

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import os
import re
from collections import Counter, defaultdict

SLACK_ID = re.compile(r"^(\d{8})-(\d+)-([0-9a-f]+)$")


def parse(aid):
    m = SLACK_ID.match(aid)
    return (m.group(1), int(m.group(2))) if m else None


runs_hist = Counter()
frac_slack = []
n_runs_per_q = []
contig_from_start = 0
groups_total = 0
channel_purity = []
kind_mix = Counter()
q_total = 0

for path in sorted(glob.glob("data/products/*.json")):
    d = json.load(open(path))
    chan_of = {}
    for s in d["slack"]:
        chan_of[s["id"]] = s["Channel"]["name"]
    all_slack = sorted((parse(s["id"]), s["id"]) for s in d["slack"] if parse(s["id"]))
    by_date = defaultdict(list)
    for (dt, seq), aid in all_slack:
        by_date[dt].append((seq, aid))
    for dt in by_date:
        by_date[dt].sort()

    for q in d["answerable_questions"]:
        cites = q["citations"]
        if not cites:
            continue
        q_total += 1
        slack_cites = [c for c in cites if parse(c)]
        frac_slack.append(len(slack_cites) / len(cites))
        for c in cites:
            kind_mix["slack" if parse(c) else "other"] += 1

        # group consecutive ordinals within a date
        per_date = defaultdict(list)
        for c in slack_cites:
            dt, seq = parse(c)
            per_date[dt].append(seq)
        runs = 0
        for dt, seqs in per_date.items():
            seqs.sort()
            groups = []
            cur = [seqs[0]]
            for s in seqs[1:]:
                if s == cur[-1] + 1:
                    cur.append(s)
                else:
                    groups.append(cur)
                    cur = [s]
            groups.append(cur)
            runs += len(groups)
            for g in groups:
                groups_total += 1
                runs_hist[len(g)] += 1
                if g[0] == 0:
                    contig_from_start += 1
        n_runs_per_q.append(runs)

        chans = Counter(chan_of[c] for c in slack_cites if c in chan_of)
        if chans:
            channel_purity.append(max(chans.values()) / sum(chans.values()))

print(f"answerable questions with citations: {q_total}")
print(f"citation kind mix: {dict(kind_mix)}")
print(f"mean fraction of a question's citations that are slack: "
      f"{sum(frac_slack)/len(frac_slack):.3f}")
print()
n = sorted(n_runs_per_q)
print(f"contiguous slack RUNS per question: min={n[0]} median={n[len(n)//2]} max={n[-1]}")
print(f"total runs across all questions: {groups_total}")
print(f"runs that start at ordinal 0 (conversation start): {contig_from_start}/{groups_total} "
      f"({contig_from_start/groups_total*100:.1f}%)")
print()
print("run-length histogram (top 12):")
for ln, c in runs_hist.most_common(12):
    print(f"   length {ln:<4} x{c}")
print()
p = sorted(channel_purity)
print(f"channel purity of slack citations (max-channel share): "
      f"median={p[len(p)//2]:.3f} mean={sum(p)/len(p):.3f}")
print(f"questions whose slack citations are ALL in ONE channel: "
      f"{sum(1 for x in channel_purity if x == 1.0)}/{len(channel_purity)} "
      f"({sum(1 for x in channel_purity if x == 1.0)/len(channel_purity)*100:.1f}%)")
