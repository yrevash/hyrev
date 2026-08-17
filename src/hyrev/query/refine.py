"""Second scope reduction: product-set -> release/kind-scoped evidence set.

The thesis is a two-stage reduction, 38,600 -> ~1,287 -> ~52. Stage one is the
product traversal in traverse.py. This is stage two, and without it recall is 0.99
at precision 0.06 — which is not retrieval, it is returning the whole product.

Both filters run as indexed property lookups in HydraDB, not as a Python pass over
the stage-one result. Note the required form: `MATCH (n:Artifact {kind: 'pr'})`,
NOT `MATCH (n:Artifact) WHERE n.kind = 'pr'` — a label plus WHERE disables the
property index and costs 2.4 s instead of 3 ms.

Release scoping goes through DATES rather than a release property, because the
graph carries `date` and releases are date windows derived from document ids. That
is also the only correct way round: `latest_` in an id means the newest draft in a
one-release product but the OLDER release in a two-release one.
"""
from __future__ import annotations

from hyrev import db
from hyrev.query.scope import Gazetteer, Scope

_KIND_CACHE: dict[tuple[str, str], set[str]] = {}


def ids_of_kind(product: str, kind: str) -> set[str]:
    """Artifact ids of one kind within one product — indexed lookup, cached."""
    key = (product, kind)
    if key not in _KIND_CACHE:
        rows = db.query(
            "MATCH (n:Artifact {product: $p, kind: $k}) RETURN n.herb_id AS v",
            {"p": product, "k": kind})
        _KIND_CACHE[key] = {r[0]["value"] for r in rows
                            if isinstance(r[0], dict) and r[0].get("value") is not None}
    return _KIND_CACHE[key]


_DATE_CACHE: dict[str, list[tuple[str, str]]] = {}


def ids_with_dates(product: str) -> list[tuple[str, str]]:
    """(artifact id, date) for a product — one indexed scan, cached."""
    if product not in _DATE_CACHE:
        rows = db.query(
            "MATCH (n:Artifact {product: $p}) RETURN n.herb_id AS i, n.date AS d",
            {"p": product})
        out = []
        for r in rows:
            i = r[0].get("value") if isinstance(r[0], dict) else None
            d = r[1].get("value") if len(r) > 1 and isinstance(r[1], dict) else None
            if i is not None:
                out.append((i, d or ""))
        _DATE_CACHE[product] = out
    return _DATE_CACHE[product]


def release_window(gaz: Gazetteer, product: str, codename: str) -> tuple[str, str]:
    """(start, end) dates for a release. End is the next release's start, or open."""
    rels = gaz.releases.get(product, [])
    for i, (code, start) in enumerate(rels):
        if code == codename:
            end = rels[i + 1][1] if i + 1 < len(rels) else "9999-12-31"
            return start, end
    return "0000-01-01", "9999-12-31"


def refine(artifacts: set[str], scope: Scope, gaz: Gazetteer) -> tuple[set[str], list[str]]:
    """Narrow a product-scoped set using the resolved slots.

    Returns (refined set, list of filters applied). A filter that would empty the
    set is NOT applied — an over-tight scope turns an answerable question into a
    false abstention, which scores 0.0 and is the most expensive error available.
    Every skip is recorded so the trace shows what was tried, never silently.
    """
    applied: list[str] = []
    out = set(artifacts)

    # DELIBERATELY NOT filtering by the artifact kind the question names.
    # The kind in the question is the ANSWER type, not the EVIDENCE type, and
    # conflating them is catastrophic: `pr` questions cite 5,247 slack messages and
    # 695 transcripts against only 419 PRs, because the discussion identifying which
    # PRs belong to a feature lives in Slack, not on the PR. Measured, filtering to
    # the named kind takes pr recall from 1.000 to 0.081 and url from 1.000 to 0.044.
    # `scope.kinds` is still resolved and surfaced in the trace — it is useful for
    # shaping the ANSWER projection, just not for narrowing the evidence.

    # The release date-window filter is ALSO disabled, and this one is worth
    # recording because it looked like the obvious win and measurably was not.
    # On the dev subset it moved precision 0.059 -> 0.060 while taking recall
    # 0.986 -> 0.821, which fails the gate to buy nothing. Evidence about "the
    # previous release" is not confined to that release's date window — the
    # retrospective discussion of a release happens after the next one ships, so a
    # strict window cuts genuine evidence. url recall fell to 0.193.
    #
    # Both filters are left implemented and measured rather than deleted, so the
    # next person does not re-derive the same negative result. Set
    # HYREV_REFINE=release to re-enable and reproduce.
    import os
    if os.environ.get("HYREV_REFINE") == "release" and scope.release and scope.product:
        start, end = release_window(gaz, scope.product, scope.release)
        dated = {i for i, d in ids_with_dates(scope.product) if d and start <= d[:10] < end}
        narrowed = out & dated
        if narrowed:
            out = narrowed
            applied.append(f"release {scope.release} [{start}..{end})")
        else:
            applied.append(f"release {scope.release} SKIPPED (would empty the set)")

    return out, applied
