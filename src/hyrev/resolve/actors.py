"""Actor extraction — turning one HERB record into the people it references.

This module never looks at a person's name, and that is the whole design.
524 of 530 HERB employees share their name with someone else; "Hannah Taylor" is
ten different people (`plan/context/entity-resolution-sota.md` §4.1). Any lexical
matcher over names over-merges catastrophically. Every genuine person reference in
the corpus is already an explicit `eid_<8hex>` string, so extraction is a regex plus
a dict lookup, and resolution — in the clustering sense — does not arise.

Six channels carry actors:

    slack.Message.User.userId              -> AUTHORED
    slack.Message.User.text  (eid regex)   -> MENTIONED_IN
    documents.author                       -> AUTHORED
    meeting_transcripts.participants[]     -> PARTICIPATED_IN
    prs.user.login                         -> AUTHORED
    prs.reviews[].user.login               -> REVIEWED

The mention regex is deliberately **unanchored**. `@eid_x` is the common form
(12,949 occurrences) but `@'eid_x'` (20) and bare `eid_x` (20) also occur, and the
bare ones are load-bearing: see `report()` below for the measured cost of anchoring.

Run `python -m hyrev.resolve.actors` for the coverage audit (Phase 2 acceptance).
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re

BASE = ".research/repos/HERB/data"

# Unanchored on purpose. Anchoring on '@' drops the 20 bare mentions.
EID = re.compile(r"eid_[0-9a-f]{8}")
WELL_FORMED = re.compile(r"^eid_[0-9a-f]{8}$")

# Relation names, as they are written to the graph.
AUTHORED = "AUTHORED"
MENTIONED_IN = "MENTIONED_IN"
PARTICIPATED_IN = "PARTICIPATED_IN"
REVIEWED = "REVIEWED"

# Slack's own bot. Not an employee, so it never becomes a Person node.
BOT = "slack_admin_bot"


def load_employees(base: str = BASE) -> dict[str, dict]:
    return json.load(open(f"{base}/metadata/employee.json"))


def product_files(base: str = BASE) -> list[str]:
    return sorted(glob.glob(f"{base}/products/*.json"))


def product_name(path: str) -> str:
    return os.path.basename(path)[:-len(".json")]


def repair_eid(raw: str, employees: dict[str, dict]) -> str:
    """Canonicalise an eid read from a structured field. Raises if unresolvable.

    23 of the corpus's structured person references are malformed — 22 Slack `userId`s
    and 1 PR reviewer login. Two defects: 4 are wrapped in literal single quotes, and 19
    have a hex character dropped. A 7-hex prefix is unique inside a 530-key space, so
    both resolve deterministically — no scoring, no threshold, no tie to break. Anything
    that does not land on exactly one employee is a fault, not a fallback.
    """
    if raw in employees:
        return raw
    stripped = raw.strip("'\"")
    if stripped in employees:
        return stripped
    body = stripped[4:] if stripped.startswith("eid_") else stripped
    cands = {e for e in employees if e.startswith(stripped)}
    cands |= {e for e in employees
              if any(e[4:][:i] + e[4:][i + 1:] == body for i in range(8))}
    if len(cands) != 1:
        raise ValueError(
            f"slack userId {raw!r} resolves to {len(cands)} employees ({sorted(cands)}), "
            f"expected exactly 1"
        )
    return cands.pop()


def refs(kind: str, rec: dict, employees: dict[str, dict]) -> list[tuple[str, str]]:
    """(relation, eid) pairs for one artifact record, deduplicated, order-stable.

    An eid-shaped string that is not a real employee is dropped — the corpus contains
    two such placeholders (`eid_12345678`, `eid_87654321`) inside Slack prose, and
    admitting them would invent Person nodes.
    """
    out: list[tuple[str, str]] = []
    fix = lambda raw: repair_eid(raw, employees)          # noqa: E731 - one-line alias
    if kind == "slack":
        user = rec["Message"]["User"]
        if user["userId"] != BOT:
            out.append((AUTHORED, fix(user["userId"])))
        for eid in EID.findall(user["text"]):
            if eid in employees:
                out.append((MENTIONED_IN, eid))
    elif kind == "document":
        out.append((AUTHORED, fix(rec["author"])))
    elif kind == "transcript":
        out.extend((PARTICIPATED_IN, fix(e)) for e in rec["participants"])
    elif kind == "pr":
        # An `eid_*` login means a salesforce/* PR; `EMP_*` logins are upstream GitHub
        # noise with no mapping to an employee and are deliberately left as nothing.
        login = rec["user"]["login"]
        if login.startswith("eid_"):
            out.append((AUTHORED, fix(login)))
        for review in rec["reviews"]:
            rlogin = review["user"]["login"]
            if rlogin.startswith("eid_"):
                out.append((REVIEWED, fix(rlogin)))
    elif kind not in ("url", "chat"):
        raise ValueError(f"unknown artifact kind {kind!r}")

    for rel, eid in out:
        if eid not in employees:
            raise ValueError(f"{rel} references {eid!r}, which is not in employee.json")
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- audit


def _mention_syntax(text: str) -> collections.Counter:
    """Classify each eid occurrence by the punctuation immediately before it."""
    out = collections.Counter()
    for m in EID.finditer(text):
        pre = text[max(0, m.start() - 2):m.start()]
        out["quoted_at" if pre.endswith("@'") else "at" if pre.endswith("@") else "bare"] += 1
    return out


def report(base: str = BASE) -> dict:
    """Coverage audit. Zero LLM calls, zero network, whole corpus."""
    employees = load_employees(base)
    by_channel: dict[str, set[str]] = collections.defaultdict(set)
    by_channel_scoped: dict[str, set[tuple[str, str]]] = collections.defaultdict(set)
    counts = collections.Counter()
    syntax = collections.Counter()
    bogus = collections.Counter()
    gt_elements: list[str] = []
    gt_by_product: dict[str, set[str]] = collections.defaultdict(set)
    anchored_scoped: set[tuple[str, str]] = set()

    for path in product_files(base):
        prod = product_name(path)
        data = json.load(open(path))
        for kind, key in (("slack", "slack"), ("document", "documents"),
                          ("transcript", "meeting_transcripts"), ("chat", "meeting_chats"),
                          ("url", "urls"), ("pr", "prs")):
            for rec in data[key]:
                for rel, eid in refs(kind, rec, employees):
                    channel = f"{kind}:{rel}"
                    by_channel[channel].add(eid)
                    by_channel_scoped[channel].add((prod, eid))
                    counts[channel] += 1
        for rec in data["slack"]:
            text = rec["Message"]["User"]["text"]
            syntax.update(_mention_syntax(text))
            for eid in EID.findall(text):
                if eid not in employees:
                    bogus[eid] += 1
            # what an '@'-anchored regex would have seen, for the comparison below
            for m in re.finditer(r"@'?(eid_[0-9a-f]{8})'?", text):
                if m.group(1) in employees:
                    anchored_scoped.add((prod, m.group(1)))
        for q in data["answerable_questions"]:
            if q["type"] != "person":
                continue
            for g in q["ground_truth"] or []:
                if WELL_FORMED.match(str(g).strip()):
                    gt_elements.append(str(g).strip())
                    gt_by_product[prod].add(str(g).strip())

    gt_distinct = set(gt_elements)
    union: set[str] = set()
    for s in by_channel.values():
        union |= s
    # product-scoped reachability: the answer to a question about product P must be
    # reachable inside P, not merely somewhere in the corpus.
    scoped_union: set[tuple[str, str]] = set()
    for s in by_channel_scoped.values():
        scoped_union |= s
    gt_scoped = {(p, e) for p, es in gt_by_product.items() for e in es}
    without_mentions: set[tuple[str, str]] = set()
    for ch, s in by_channel_scoped.items():
        if not ch.endswith(MENTIONED_IN):
            without_mentions |= s

    return {
        "employees": len(employees),
        "by_channel": {k: len(v) for k, v in sorted(by_channel.items())},
        "edges_by_channel": dict(sorted(counts.items())),
        "actors_union": len(union),
        "mention_syntax": dict(syntax),
        "bogus_mention_eids": dict(bogus),
        "gt_elements": len(gt_elements),
        "gt_distinct": len(gt_distinct),
        "gt_elements_reachable": sum(1 for g in gt_elements if g in union),
        "gt_distinct_reachable": len(gt_distinct & union),
        "gt_scoped": len(gt_scoped),
        "gt_scoped_reachable": len(gt_scoped & scoped_union),
        "gt_scoped_without_mentions": len(gt_scoped & without_mentions),
        "gt_scoped_anchored_only": len(gt_scoped & (without_mentions | anchored_scoped)),
    }


def main() -> None:
    r = report()
    line = "=" * 78
    print(line)
    print("PHASE 2 · ACTOR EXTRACTION COVERAGE — zero LLM calls, whole corpus")
    print(line)
    print(f"employees in metadata            {r['employees']}")
    print(f"distinct eids reached by extraction {r['actors_union']}")
    print()
    print("per channel (distinct eids / edges):")
    for ch, n in r["by_channel"].items():
        print(f"  {ch:34s} {n:5d} eids   {r['edges_by_channel'][ch]:7d} edges")
    print()
    print(f"slack mention syntax             {r['mention_syntax']}")
    print(f"eid-shaped strings that are NOT employees (dropped): {r['bogus_mention_eids']}")
    print()
    print(line)
    print("GROUND-TRUTH REACHABILITY (260 `person` questions)")
    print(line)
    ge, gd = r["gt_elements"], r["gt_distinct"]
    print(f"  ground-truth eid elements (with multiplicity) {r['gt_elements_reachable']}/{ge}"
          f" = {100.0 * r['gt_elements_reachable'] / ge:.1f}%")
    print(f"  ground-truth eids, distinct                   {r['gt_distinct_reachable']}/{gd}"
          f" = {100.0 * r['gt_distinct_reachable'] / gd:.1f}%")
    gs = r["gt_scoped"]
    print()
    print("  scoped to the asking product — (product, eid) pairs, which is what a")
    print("  product-bounded traversal can actually reach:")
    print(f"    all six channels                 {r['gt_scoped_reachable']}/{gs}"
          f" = {100.0 * r['gt_scoped_reachable'] / gs:.1f}%")
    print(f"    without MENTIONED_IN at all      {r['gt_scoped_without_mentions']}/{gs}"
          f" = {100.0 * r['gt_scoped_without_mentions'] / gs:.1f}%")
    print(f"    with an '@'-ANCHORED regex only  {r['gt_scoped_anchored_only']}/{gs}"
          f" = {100.0 * r['gt_scoped_anchored_only'] / gs:.1f}%")
    print(f"    -> the unanchored regex is worth "
          f"{r['gt_scoped_reachable'] - r['gt_scoped_anchored_only']} product-scoped eids")
    print()
    assert r["gt_elements_reachable"] == ge, "ground-truth eid elements not fully reachable"
    assert r["gt_distinct_reachable"] == gd, "distinct ground-truth eids not fully reachable"
    assert r["gt_scoped_reachable"] == gs, "product-scoped ground truth not fully reachable"
    print("ASSERTIONS PASSED: every ground-truth person eid is reachable, globally and")
    print("within its own product. LLM calls: 0.")


if __name__ == "__main__":
    main()
