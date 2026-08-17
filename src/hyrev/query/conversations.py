"""Conversation layer — the second scope reduction.

Measured (scripts/stage0/analyze_conversation_unit.py): a question cites a median
of **5 conversations out of ~132** per product, and **70.6% of touched
conversations are cited in full** (median purity 1.000, mean 0.921). So the unit of
evidence is the conversation, not the message, and the second reduction is a
selection over ~132 candidates rather than ~1,300.

A conversation is (channel, date). Slack ids are `YYYYMMDD-<seq>-<hash>`, so both
are recoverable from the id, and 74.4% of cited runs start at ordinal 0 — i.e. at
the conversation's beginning.

Also here: the `MENTIONS_PR` relation. Slack messages reference PRs by number
("PR#7", "PR# 13") and by pull URL, and for the question checked the cited messages
mentioned exactly the gold PR numbers. That edge is how a `pr` question gets from
discussion to the specific PRs, which is why `pr` questions cite 5,247 Slack
messages against only 419 PRs.
"""
from __future__ import annotations

import re
from collections import defaultdict

SLACK_ID = re.compile(r"^(\d{8})-(\d+)-")
PR_NUM = re.compile(r"PR\s*#?\s*(\d+)", re.I)
PULL_URL = re.compile(r"/pull/(\d+)")
DOCLINK = re.compile(r"/archives/docs/([A-Za-z0-9_\-]+)")
WORD = re.compile(r"[a-z][a-z0-9]{2,}")

STOP = set("""the and for with that this from what are was were you your our their they them
find employee ids id list all any which who whom whose how many number provide can could
please give show tell about into over under also more most than then there here have has
had been being does did doing will would should shall may might must not but links link
prs pull requests request need needs name names".""".split())


def content_words(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if w not in STOP}


def pr_mentions(text: str) -> set[str]:
    return set(PR_NUM.findall(text or "")) | set(PULL_URL.findall(text or ""))


class Conversations:
    """Per-product conversation index, built once from the HERB product record."""

    _cache: dict[str, "Conversations"] = {}

    def __init__(self, product_json: dict):
        self.by_key: dict[tuple, dict] = {}
        for s in product_json.get("slack", []):
            m = SLACK_ID.match(s["id"])
            if not m:
                continue
            key = (s["Channel"]["name"], m.group(1))
            c = self.by_key.setdefault(key, {
                "ids": set(), "text": [], "speakers": set(),
                "docs": set(), "prs": set(), "channel": s["Channel"]["name"],
                "date": m.group(1)})
            u = s["Message"]["User"]
            txt = u.get("text") or ""
            c["ids"].add(s["id"])
            c["text"].append(txt)
            if str(u.get("userId", "")).startswith("eid_"):
                c["speakers"].add(u["userId"])
            c["docs"] |= set(DOCLINK.findall(txt))
            c["prs"] |= pr_mentions(txt)
        for c in self.by_key.values():
            c["words"] = content_words(" ".join(c["text"]))

    @classmethod
    def get(cls, product: str) -> "Conversations":
        if product not in cls._cache:
            import json
            import os
            herb = os.environ.get("HERB_DIR", ".research/repos/HERB")
            cls._cache[product] = cls(json.load(open(f"{herb}/data/products/{product}.json")))
        return cls._cache[product]

    def score(self, qwords: set[str], qroles: set[str], qdocs: set[str],
              employees: dict) -> list[tuple[float, tuple, dict]]:
        out = []
        for key, c in self.by_key.items():
            s = 0.0
            if qdocs and (c["docs"] & qdocs):
                s += 10.0                       # the conversation links that document
            if qroles:
                here = {str((employees.get(e) or {}).get("role", "")) for e in c["speakers"]}
                if here & qroles:
                    s += 3.0
            if qwords:
                s += 4.0 * len(qwords & c["words"]) / len(qwords)
            out.append((s, key, c))
        out.sort(key=lambda x: -x[0])
        return out

    def top_ids(self, ranked, top_n: int) -> set[str]:
        picked: set[str] = set()
        for _, _, c in ranked[:top_n]:
            picked |= c["ids"]
        return picked

    def top_prs(self, ranked, top_n: int) -> set[str]:
        nums: set[str] = set()
        for _, _, c in ranked[:top_n]:
            nums |= c["prs"]
        return nums
