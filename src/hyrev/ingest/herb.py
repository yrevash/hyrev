"""Parse the HERB corpus into typed node and edge records.

One pass over `data/metadata/*.json` and `data/products/*.json` produces everything
`load.py` writes. Nothing here talks to the database and nothing calls a model — HERB's
identity signal is explicit `eid_*` strings, so extraction is regex and dict lookups
(`plan/context/entity-resolution-sota.md` §4).

Three things the file layout will trip you on, all measured:

* **Fields are native JSON.** `participants` is a `list` 321/321, `prs.user` a `dict`
  3562/3562, `prs.reviews` a `list` 3562/3562. `ast.literal_eval` is not needed anywhere
  and an older plan doc that said otherwise was wrong.
* **HERB artifact ids are not unique.** 38,600 records carry 38,540 distinct ids: 30 URL
  records are duplicated inside one product and 30 more ids are reused across products
  (`www_tensorflow_org` appears in 6). One node per *record* is the right call — a
  citation in a ForecastForce question means ForecastForce's copy — so the graph key is
  product-scoped (`ukey`) while `key` stays the raw HERB id that citations use.
* **`ThreadReplies` is empty in 0/33,632 records**, so there is no reply edge to build.

Run `python -m hyrev.ingest.herb` for a parse-only summary (no database needed).
"""
from __future__ import annotations

import collections
import json
import re
from dataclasses import dataclass, field

from hyrev.resolve import actors

BASE = actors.BASE

# The five document types, and the id slug each one ends with. A release codename is
# whatever is left of a document id once the generation prefix/suffix and this slug are
# stripped: `latest_daix_market_research_report` -> `daix`.
DOC_SLUG = {
    "Market Research Report": "market_research_report",
    "Product Vision Document": "product_vision_document",
    "Product Requirements Document": "product_requirements_document",
    "Technical Specifications Document": "technical_specifications_document",
    "System Design Document": "system_design_document",
}
GEN_PREFIX = re.compile(r"^(final|latest|new)_")

# `<Codename>_planning_<n>` transcripts and `..._chat` meeting chats name their release
# outright; `product_dev_<token>_<n>` transcripts name either a codename or the product.
TRANSCRIPT_ID = re.compile(r"^(?:product_dev_(?P<dev>.+)|(?P<plan>.+)_planning)_(\d+)$")
CHAT_ID = re.compile(r"^(?P<plan>.+)_planning_(\d+)_chat$")
SALESFORCE_PR = re.compile(r"^https://github\.com/salesforce/([^/]+)/")
GITHUB_ORG = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/")

# artifact array name -> the `kind` property value we store
KINDS = {
    "slack": "slack",
    "documents": "document",
    "meeting_transcripts": "transcript",
    "meeting_chats": "chat",
    "urls": "url",
    "prs": "pr",
}


def slugify(text: str) -> str:
    """Lowercase, non-alphanumerics to `_`. Used for Role keys only."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def parse_codename(doc_id: str, doctype: str) -> tuple[str, str]:
    """`(codename, generation)` for a document id. Raises on an unrecognised shape.

    Generation is the *label* on the draft (`base`/`final`/`latest`/`new`), never an
    ordering: `latest_` is the newest draft in a one-release product but the OLDER
    release in TrendForce, where `new_daix_*` supersedes `latest_daix_*`
    (`plan/context/herb-data-analysis.md` §8.5). Order by date, always.
    """
    rest = doc_id
    m = GEN_PREFIX.match(rest)
    generation = "base"
    if m:
        generation = m.group(1)
        rest = rest[m.end():]
    if rest.endswith("_final"):
        rest, generation = rest[:-len("_final")], "final"
    slug = DOC_SLUG.get(doctype)
    if slug is None:
        raise ValueError(f"unknown document type {doctype!r} on {doc_id!r}")
    if not rest.endswith("_" + slug):
        raise ValueError(f"document id {doc_id!r} does not end with slug {slug!r}")
    return rest[:-(len(slug) + 1)], generation


@dataclass
class Corpus:
    """Node property rows and edge endpoint pairs, keyed by label / relation type."""

    nodes: dict[str, dict[str, dict]] = field(default_factory=dict)
    edges: dict[str, list[tuple[tuple[str, str], tuple[str, str]]]] = field(default_factory=dict)
    stats: collections.Counter = field(default_factory=collections.Counter)
    # (product, kind, herb_id) -> graph key, so later phases can find a record's node
    artifact_key: dict[tuple[str, str, str], str] = field(default_factory=dict)

    def node(self, label: str, mapkey: str, **props) -> tuple[str, str]:
        """Register a node under `mapkey` (its id-map handle).

        Every node also gets a `key` *property*, defaulting to `mapkey`: it is the one
        property name every label shares, so a caller never has to know which attribute
        a label uses, and `algo.MSpaths` takes a single `sourceProperty` string per call.
        Two labels override it because their natural query handle is not unique enough
        to be an id-map key — `Artifact.key` is the HERB id that citations quote, and
        `Role.key` is the role name that questions quote verbatim.
        """
        record = {"key": mapkey, **props}
        bucket = self.nodes.setdefault(label, {})
        existing = bucket.get(mapkey)
        if existing is None:
            bucket[mapkey] = record
        elif existing != record:
            raise ValueError(f"conflicting properties for {label}:{mapkey!r}")
        return (label, mapkey)

    def edge(self, rel: str, src: tuple[str, str], dst: tuple[str, str]) -> None:
        self.edges.setdefault(rel, []).append((src, dst))

    def keys(self):
        for label, bucket in self.nodes.items():
            for key in bucket:
                yield (label, key)

    def dedupe(self) -> None:
        """Collapse repeated endpoint pairs, order-stably.

        HydraDB's `CREATE` makes a *parallel* relationship for a repeat rather than
        ignoring it, and every parallel relationship is separate path evidence
        (`hydradb-capabilities.md` §8.9). Duplicates must die here, not there.
        """
        for rel, pairs in self.edges.items():
            before = len(pairs)
            self.edges[rel] = list(dict.fromkeys(pairs))
            self.stats[f"dropped_duplicate_{rel}"] += before - len(self.edges[rel])


def build(base: str = BASE) -> Corpus:
    """Parse the whole corpus. Deterministic: same bytes in, same records out."""
    c = Corpus()
    employees = actors.load_employees(base)
    customers = {r["id"]: r for r in json.load(open(f"{base}/metadata/customers_data.json"))}

    for eid, emp in sorted(employees.items()):
        person = c.node("Person", eid, eid=eid, name=emp["name"], role=emp["role"],
                        location=emp["location"], org=emp["org"])
        role = c.node("Role", slugify(emp["role"]), key=emp["role"], name=emp["role"],
                      slug=slugify(emp["role"]))
        c.edge("HAS_ROLE", person, role)

    for cid, cust in sorted(customers.items()):
        c.node("Customer", cid, name=cust["name"], role=cust["role"], company=cust["company"])

    for path in actors.product_files(base):
        prod = actors.product_name(path)
        data = json.load(open(path))
        product = c.node("Product", prod, name=prod)

        for eid in data["team"]:
            c.edge("MEMBER_OF", ("Person", eid), product)
        for cid in data["customers"]:
            if cid not in customers:
                raise ValueError(f"{prod} lists customer {cid!r} absent from customers_data.json")
            c.edge("CUSTOMER_OF", ("Customer", cid), product)

        # Releases come only from document ids — the one place a codename is stated
        # unambiguously. Everything else is matched back against this set.
        codenames: dict[str, str] = {}
        for doc in data["documents"]:
            codename, _ = parse_codename(doc["id"], doc["type"])
            codenames[codename.lower()] = codename
        for codename in sorted(set(codenames.values())):
            release = c.node("Release", codename, codename=codename, product=prod)
            c.edge("RELEASE_OF", release, product)

        seen_ids: collections.Counter = collections.Counter()
        for array, kind in KINDS.items():
            for rec in data[array]:
                _add_artifact(c, prod, kind, rec, employees, codenames, seen_ids)

    c.dedupe()
    _check(c)
    return c


def _artifact_node(c: Corpus, prod: str, kind: str, herb_id: str,
                   seen_ids: collections.Counter, **props) -> tuple[str, str]:
    """One node per corpus record. See the module docstring on duplicate HERB ids."""
    ukey = f"{prod}/{kind}/{herb_id}"
    seen_ids[ukey] += 1
    if seen_ids[ukey] > 1:                       # 30 URL records repeat inside a product
        ukey = f"{ukey}#{seen_ids[ukey]}"
        c.stats["duplicate_record_id"] += 1
    c.artifact_key[(prod, kind, herb_id)] = ukey
    # `key` is the raw HERB id because that is what the benchmark's `citations` quote;
    # `ukey` is the product-scoped handle, unique across all 38,600 records.
    return c.node("Artifact", ukey, key=herb_id, ukey=ukey, kind=kind, product=prod, **props)


def _add_artifact(c: Corpus, prod: str, kind: str, rec: dict, employees: dict,
                  codenames: dict[str, str], seen_ids: collections.Counter) -> None:
    product = ("Product", prod)

    if kind == "slack":
        user = rec["Message"]["User"]
        chan = rec["Channel"]
        # `Message.User.utterranceID` is spelled with a double r and HERB's own
        # oracle_eval.py reads `utteranceID`; the top-level `id` carries the same value.
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids,
                             date=user["timestamp"], link="", doctype="", state="")
        kind_name, _, tail = chan["name"].partition("-")
        slug = tail.rsplit("-", 1)[0] if "-" in tail else ""
        channel = c.node("Channel", f"{prod}:{chan['channelID']}", name=chan["name"],
                         kind=kind_name, slug=slug, product=prod,
                         channel_id=chan["channelID"])
        c.edge("IN_CHANNEL", art, channel)
        if rec["ThreadReplies"]:
            raise ValueError(f"{rec['id']}: ThreadReplies is non-empty; no edge type exists")

    elif kind == "document":
        codename, generation = parse_codename(rec["id"], rec["type"])
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids, date=rec["date"],
                             link=rec["document_link"], doctype=rec["type"], state=generation)
        c.edge("OF_RELEASE", art, ("Release", codenames[codename.lower()]))

    elif kind == "transcript":
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids, date=rec["date"],
                             link="", doctype=rec["document_type"], state="")
        m = TRANSCRIPT_ID.match(rec["id"])
        if m is None:
            raise ValueError(f"unrecognised transcript id {rec['id']!r}")
        token = (m.group("plan") or m.group("dev")).lower()
        if token in codenames:                    # `product_dev_<Product>_n` names no release
            c.edge("OF_RELEASE", art, ("Release", codenames[token]))
        else:
            c.stats["transcript_without_release"] += 1

    elif kind == "chat":
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids, date="", link="",
                             doctype="", state="")
        m = CHAT_ID.match(rec["id"])
        if m is None:
            raise ValueError(f"unrecognised meeting_chat id {rec['id']!r}")
        c.edge("OF_RELEASE", art, ("Release", codenames[m.group("plan").lower()]))

    elif kind == "url":
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids, date="", link=rec["link"],
                             doctype="", state="")

    elif kind == "pr":
        org = GITHUB_ORG.match(rec["link"])
        art = _artifact_node(c, prod, kind, rec["id"], seen_ids, date=rec["created_at"],
                             link=rec["link"], doctype=org.group(1) if org else "",
                             state=rec["state"])
        m = SALESFORCE_PR.match(rec["link"])
        if m:
            # `salesforce/<product|codename>` is an exact, free release scope. All 370
            # ground-truth PR links live under salesforce/* (herb-data-analysis §8.3).
            if m.group(1).lower() in codenames:
                c.edge("OF_RELEASE", art, ("Release", codenames[m.group(1).lower()]))
            else:
                c.stats["salesforce_pr_named_for_product"] += 1
        else:
            c.stats["upstream_pr"] += 1
    else:
        raise ValueError(f"unknown kind {kind!r}")

    c.edge("ABOUT_PRODUCT", art, product)
    for rel, eid in actors.refs(kind, rec, employees):
        c.edge(rel, ("Person", eid), art)


def _check(c: Corpus) -> None:
    """Loud invariants. Every one of these was a real possible mistake."""
    n_art = len(c.nodes["Artifact"])
    if n_art != 38_600:
        raise AssertionError(f"expected 38,600 artifacts, parsed {n_art}")
    if len(c.nodes["Person"]) != 530:
        raise AssertionError(f"expected 530 people, parsed {len(c.nodes['Person'])}")
    about = {s for s, _ in c.edges["ABOUT_PRODUCT"]}
    orphans = set(("Artifact", k) for k in c.nodes["Artifact"]) - about
    if orphans:
        raise AssertionError(f"{len(orphans)} artifacts have no ABOUT_PRODUCT edge")
    for rel, pairs in c.edges.items():
        for src, dst in pairs:
            for label, key in (src, dst):
                if key not in c.nodes.get(label, {}):
                    raise AssertionError(f"{rel} endpoint {label}:{key!r} has no node")


def main() -> None:
    import time
    t0 = time.perf_counter()
    c = build()
    dt = time.perf_counter() - t0
    print(f"parsed in {dt:.2f}s   (0 LLM calls, 0 network calls)")
    print("nodes:")
    for label, bucket in sorted(c.nodes.items()):
        print(f"  {label:10s} {len(bucket):7d}")
    print(f"  {'TOTAL':10s} {sum(len(b) for b in c.nodes.values()):7d}")
    print("edges:")
    for rel, pairs in sorted(c.edges.items()):
        print(f"  {rel:16s} {len(pairs):7d}")
    print(f"  {'TOTAL':16s} {sum(len(p) for p in c.edges.values()):7d}")
    print("notes:", dict(c.stats))


if __name__ == "__main__":
    main()
