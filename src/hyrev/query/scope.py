"""Question -> scope slots by gazetteer matching over closed vocabularies.

Deterministic. No model, no embeddings, no LLM. Every vocabulary here is CLOSED —
it is enumerated from the data itself, not guessed — which is what makes this step
free, auditable, and traceable. If a slot does not match, that is reported as a
miss, never silently defaulted.

One thing this file deliberately does NOT do: decide answerability. Measured, the
identical question text is answerable for one product and unanswerable for another
(competitor questions: answerable for exactly 10 products, unanswerable for 20,
zero products in both, zero exact-string collisions). So no rule reading the
question can determine answerability — that is decided structurally, downstream,
by whether the typed evidence set is empty. See plan/context/answer-harness-sota.md.
"""
from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")

DOCTYPES = {
    "market research report": "Market Research Report",
    "product vision document": "Product Vision Document",
    "product requirements document": "Product Requirements Document",
    "technical specifications document": "Technical Specifications Document",
    "system design document": "System Design Document",
}

KINDS = {
    "pr": "pr", "prs": "pr", "pull request": "pr", "pull requests": "pr",
    "url": "url", "urls": "url", "link": "url", "links": "url", "demo": "url",
    "slack": "slack", "message": "slack", "messages": "slack", "channel": "slack",
    "meeting": "transcript", "transcript": "transcript", "transcripts": "transcript",
    "document": "document", "documents": "document", "doc": "document",
}

STATUS = ["merged", "reverted", "unresolved", "resolved", "open", "closed",
          "approved", "need to be merged", "pending"]

GEN_PREFIX = re.compile(r"^(final|latest|new)_")
GEN_SUFFIX = re.compile(r"_final$")
DOCTYPE_SUFFIX = re.compile(
    r"_(market_research_report|product_vision_document|product_requirements_document|"
    r"technical_specifications_document|system_design_document)$")


@dataclass
class Scope:
    product: str | None = None
    release: str | None = None          # resolved codename
    release_hint: str | None = None     # 'previous' | 'latest' | None
    doctype: str | None = None
    kinds: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    statuses: list[str] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v}


class Gazetteer:
    """Closed vocabularies, enumerated from HERB itself."""

    def __init__(self, herb: str = HERB):
        self.products: list[str] = []
        self.releases: dict[str, list[tuple[str, str]]] = {}   # product -> [(codename, first_date)]
        self.roles: set[str] = set()

        for path in sorted(glob.glob(f"{herb}/data/products/*.json")):
            product = os.path.basename(path)[:-5]
            self.products.append(product)
            d = json.load(open(path))
            first: dict[str, str] = {}
            for doc in d["documents"]:
                code = DOCTYPE_SUFFIX.sub("", GEN_SUFFIX.sub("", GEN_PREFIX.sub("", doc["id"])))
                dt = doc["date"][:10]
                if code not in first or dt < first[code]:
                    first[code] = dt
            # release order is DATE order, never the id prefix: `latest_` means the
            # newest draft in one-release products but the OLDER release in TrendForce.
            self.releases[product] = sorted(first.items(), key=lambda kv: kv[1])

        emp = json.load(open(f"{herb}/data/metadata/employee.json"))
        for e in (emp.values() if isinstance(emp, dict) else emp):
            if isinstance(e, dict) and e.get("role"):
                self.roles.add(e["role"])

        # longest-first so "Marketing Research Analyst" wins over "Analyst"
        self._roles_sorted = sorted(self.roles, key=len, reverse=True)
        self._products_sorted = sorted(self.products, key=len, reverse=True)

    def resolve(self, question: str) -> Scope:
        q = question.lower()
        s = Scope()

        for p in self._products_sorted:
            if p.lower() in q:
                s.product = p
                break
        if not s.product:
            s.misses.append("product")

        for r in self._roles_sorted:
            if r.lower() in q:
                s.roles.append(r)

        for phrase, canon in DOCTYPES.items():
            if phrase in q:
                s.doctype = canon
                break

        for phrase, canon in KINDS.items():
            if re.search(rf"\b{re.escape(phrase)}\b", q) and canon not in s.kinds:
                s.kinds.append(canon)

        for st in STATUS:
            if st in q:
                s.statuses.append(st)

        # release hint -> concrete codename, by date order
        if re.search(r"\b(previous|prior|last|earlier|old)\b.{0,20}\b(release|version)\b", q):
            s.release_hint = "previous"
        elif re.search(r"\b(latest|current|newest|new)\b.{0,20}\b(release|version)\b", q):
            s.release_hint = "latest"

        if s.product and s.release_hint:
            rels = self.releases.get(s.product, [])
            if len(rels) >= 2:
                s.release = rels[0][0] if s.release_hint == "previous" else rels[-1][0]
            elif len(rels) == 1:
                # single-release product: "previous release" cannot mean another
                # codename. Report the ambiguity rather than inventing a mapping.
                s.release = rels[0][0]
                s.misses.append(f"release_hint={s.release_hint}_on_single_release_product")
        return s


if __name__ == "__main__":
    from hyrev.eval.questions import load_all

    g = Gazetteer()
    print(f"gazetteer: {len(g.products)} products, {len(g.roles)} roles, "
          f"{sum(len(v) for v in g.releases.values())} releases")
    qs = load_all()
    hit = sum(1 for q in qs if g.resolve(q.question).product)
    print(f"product slot resolved: {hit}/{len(qs)} questions ({hit/len(qs)*100:.1f}%)")
    for q in qs[:3]:
        print(f"  {q.qtype:<12} {q.question[:70]}")
        print(f"      -> {g.resolve(q.question).as_dict()}")
