"""Per-type evidence routing — the second scope reduction, applied where it pays.

One narrowing cannot serve every question family, and the measurements say so:

  family    narrowing                      recall      precision    end-to-end F1
  pr        top-10 conversations           -           -            0.100 -> 0.240
  person    top-8 conversations (lexical)  -           -            0.255 -> 0.275
  company   conversations mentioning CUST- 1.000->0.714 0.104->0.245 0.589 -> 0.589
  url       none                           -           -            unchanged

`company` is the clean case: 2.4x retrieval precision at **identical** answer F1, because
the customer ids it needs are all inside conversations that reference a customer. `pr` is
found by an explicit in-conversation reference (PR#7). `person` is answered by who spoke,
so only a light lexical narrowing helps. `url` is answered from a typed Url property and
narrowing can only hurt it.

Everything here operates on the artifact set the graph traversal returned — it is a
re-rank of graph output, not a replacement for it.
"""
from __future__ import annotations

import re

from hyrev.query.answer import ProductIndex
from hyrev.query.conversations import Conversations, content_words

CUST = re.compile(r"CUST-\d+")
PR_TOP_N = 10
PERSON_TOP_N = 8


def route(product: str, qtype: str, question: str, roles, employees,
          evidence: set[str]) -> tuple[set[str], str]:
    """Narrow `evidence` for this question type. Returns (evidence, what was applied)."""
    idx = ProductIndex.get(product)
    convs = Conversations.get(product)
    non_slack = (set(idx.docs) | set(idx.transcripts) | set(idx.chats)
                 | set(idx.urls) | set(idx.prs))

    if qtype == "company":
        keep = {i for k, c in convs.by_key.items()
                if CUST.search(" ".join(c["text"])) for i in c["ids"]}
        narrowed = (evidence & (keep | non_slack)) or evidence
        return narrowed, "conversations referencing a CUST- id"

    if qtype in ("person", "pr"):
        qdocs = {i for i, x in idx.docs.items() if x["type"].lower() in question.lower()}
        ranked = convs.score(content_words(question), set(roles or []), qdocs, employees)
        top = PR_TOP_N if qtype == "pr" else PERSON_TOP_N
        narrowed = (convs.top_ids(ranked, top) | non_slack) & evidence
        return (narrowed or evidence), f"top-{top} conversations"

    return evidence, "none (product scope)"


def prs_named_in(product: str, question: str, roles, employees) -> list[str]:
    """MENTIONS_PR: the salesforce PRs named by the top-ranked conversations."""
    idx = ProductIndex.get(product)
    convs = Conversations.get(product)
    qdocs = {i for i, x in idx.docs.items() if x["type"].lower() in question.lower()}
    ranked = convs.score(content_words(question), set(roles or []), qdocs, employees)
    bynum = {p["number"]: p for p in idx.prs.values()
             if "/salesforce/" in p.get("link", "")}
    return sorted({bynum[n]["link"] for n in convs.top_prs(ranked, PR_TOP_N) if n in bynum})
