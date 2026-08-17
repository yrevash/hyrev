"""Prototype: can conversations be selected DETERMINISTICALLY, with no model?

Measured in analyze_conversation_unit.py: a question cites a median of 5
conversations out of ~132 per product, and 70.6% of touched conversations are
cited in full (median purity 1.000). So the second scope reduction is a
conversation-selection problem.

This prototypes selection in plain Python so we can iterate fast and measure an
upper bound before committing any of it to the graph. Signals, all free:

  doc-link seed  a message linking /archives/docs/<slug> where <slug> is a real
                 document id — ties a conversation to the document it discusses
  role           the question names a role and a person with that role spoke
  lexical        content-word overlap between question and conversation text
  release        the channel name carries the release codename

Run from .research/repos/HERB:  python3 <this file>
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

SLACK_ID = re.compile(r"^(\d{8})-(\d+)-([0-9a-f]+)$")
DOCLINK = re.compile(r"/archives/docs/([A-Za-z0-9_\-]+)")
WORD = re.compile(r"[a-z][a-z0-9]{2,}")
STOP = set("""the and for with that this from what are was were you your our their they them
find employee ids id list all any which who whom whose how many number provide can could
please give show tell about into over under also more most than then there here have has
had been being does did doing will would should shall may might must can not but""".split())

emp = json.load(open("data/metadata/employee.json"))
EMP = emp if isinstance(emp, dict) else {e["id"]: e for e in emp}
ROLES = sorted({str(v.get("role", "")) for v in EMP.values() if isinstance(v, dict)},
               key=len, reverse=True)


def content_words(text):
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


def build(product_json):
    """conversations: (channel, date) -> dict of members/text/speakers/doclinks"""
    convs = {}
    for s in product_json["slack"]:
        m = SLACK_ID.match(s["id"])
        if not m:
            continue
        key = (s["Channel"]["name"], m.group(1))
        c = convs.setdefault(key, {"ids": set(), "text": [], "speakers": set(),
                                   "docs": set(), "channel": s["Channel"]["name"]})
        c["ids"].add(s["id"])
        u = s["Message"]["User"]
        c["text"].append(u.get("text") or "")
        if str(u.get("userId", "")).startswith("eid_"):
            c["speakers"].add(u["userId"])
        for slug in DOCLINK.findall(u.get("text") or ""):
            c["docs"].add(slug)
    for c in convs.values():
        c["blob"] = " ".join(c["text"]).lower()
        c["words"] = content_words(c["blob"])
    return convs


def score(conv, qwords, qroles, qdocs):
    s = 0.0
    if qdocs and (conv["docs"] & qdocs):
        s += 10.0                                   # explicit document tie
    if qroles:
        roles_here = {str(EMP.get(e, {}).get("role", "")) for e in conv["speakers"]}
        if roles_here & qroles:
            s += 3.0
    if qwords:
        s += 4.0 * len(qwords & conv["words"]) / len(qwords)
    return s


def main(top_n=8):
    tot_r, tot_p, n = 0.0, 0.0, 0
    by_type = defaultdict(lambda: [0.0, 0.0, 0])

    for path in sorted(glob.glob("data/products/*.json")):
        d = json.load(open(path))
        convs = build(d)
        doc_ids = {x["id"] for x in d["documents"]}
        non_slack = {}
        for k in ("documents", "meeting_transcripts", "meeting_chats", "urls", "prs"):
            for x in d.get(k, []):
                non_slack[x["id"]] = x

        for q in d["answerable_questions"]:
            gold = set(q["citations"])
            if not gold:
                continue
            qtext = q["question"]
            qwords = content_words(qtext)
            qroles = {r for r in ROLES if r and r.lower() in qtext.lower()}
            # The question never contains the document SLUG — it names the
            # doctype ("the Market Research Report"). Resolve doctype -> the
            # product's documents of that type -> their ids, and let the
            # conversation's /archives/docs/<slug> links tie to those.
            qdocs = set()
            for x in d["documents"]:
                if x["type"].lower() in qtext.lower():
                    qdocs.add(x["id"])

            ranked = sorted(convs.items(), key=lambda kv: -score(kv[1], qwords, qroles, qdocs))
            picked = set()
            for key, c in ranked[:top_n]:
                picked |= c["ids"]
            # Do NOT dump every non-slack artifact in: ~120 PRs per product
            # alone caps precision near 0.1. Include only what the question's
            # own type can possibly need.
            if qdocs:
                picked |= qdocs
            if q["type"] == "pr":
                picked |= {x["id"] for x in d["prs"]
                           if "/salesforce/" in x.get("link", "")}
            if q["type"] == "url":
                picked |= {x["id"] for x in d["urls"]}

            hit = len(picked & gold)
            r = hit / len(gold)
            p = hit / len(picked) if picked else 0.0
            tot_r += r
            tot_p += p
            n += 1
            b = by_type[q["type"]]
            b[0] += r
            b[1] += p
            b[2] += 1

    print(f"top_n={top_n}  n={n}  recall={tot_r/n:.3f}  precision={tot_p/n:.3f}")
    for t, (r, p, c) in sorted(by_type.items()):
        print(f"    {t:<9} n={c:<4} recall={r/c:.3f} precision={p/c:.3f}")


if __name__ == "__main__":
    for n in (int(sys.argv[1]),) if len(sys.argv) > 1 else (4, 8, 12, 20, 30):
        main(n)
        print()
