"""Graph retrieval: scope -> seeds -> bounded traversal -> evidence set.

Retrieval runs INSIDE HydraDB via algo.MSpaths. If this ever degenerates into a
Python loop over MATCH results, the graph-native claim is dead — so the traversal
is one call and the client only unpacks what comes back.

Two corrections from measurement, both of which broke the original design:

  1. `sourceValues` / `targetValues` / `relTypes` CANNOT be query parameters
     ("composite parameter $x is only supported as an UNWIND input"). They must be
     inline literal string lists, so they are interpolated. Values must be Strings,
     never ints. Scalars (maxLen, pathCount, resultLimit, ...) DO take $params.
     Interpolated values are quote-escaped below; ids are our own, not user text.

  2. `pathCount: 1` returns ONE path, not an evidence set. `pathCount: 0` means
     "minimum-hop paths only", which is what we want for scope collection — and it
     means raising maxLen adds zero artifacts while costing time.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from hyrev import db

# The actor bound is NOT team membership. Measured: 50 of 260 person questions
# (19.2%), 96 distinct eids across five roles, have ground-truth people who are NOT
# on the product team — they appear only as authors or as bare eid_ mentions in
# Slack text. Bounding by MEMBER_OF alone silently loses them, and worse, makes an
# answerable question look unanswerable.
ACTOR_RELS = ["MEMBER_OF", "AUTHORED", "MENTIONED_IN", "PARTICIPATED_IN", "REVIEWED"]
ARTIFACT_RELS = ["ABOUT_PRODUCT", "IN_CHANNEL", "OF_RELEASE", "AUTHORED",
                 "MENTIONED_IN", "PARTICIPATED_IN", "REVIEWED", "SUPERSEDES"]


def _lit(values) -> str:
    """Inline literal string list. Values are our own keys, but escape anyway."""
    return ",".join("'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'" for v in values)


@dataclass
class Retrieval:
    artifacts: set[str] = field(default_factory=set)
    people: set[str] = field(default_factory=set)
    cypher: str = ""
    ms: float = 0.0
    widened: bool = False

    def __str__(self) -> str:
        return (f"{len(self.artifacts)} artifacts, {len(self.people)} people "
                f"in {self.ms:.0f} ms{' (widened)' if self.widened else ''}")


def _prop(node: dict, *names):
    """Read a property off a path node.

    Values arrive wrapped by type — {"String": "eid_x"}, {"Integer": 3} — so the
    raw dict is never the value. Tries each name in order and returns the first
    present, which lets one unpacker serve labels that key on different properties.
    """
    props = node.get("properties") or {}
    for name in names:
        v = props.get(name)
        if v is None:
            continue
        if isinstance(v, dict):
            for typed in ("String", "Integer", "Float", "Boolean"):
                if typed in v:
                    return v[typed]
            continue
        return v
    return None


def _unpack(rows) -> tuple[set[str], set[str]]:
    """Pull artifact ids and person eids off the returned path objects.

    Artifacts join on `key` — the bare HERB artifact id, which is what the
    `citations` ground truth quotes. Do NOT join on `ukey`: that is the namespaced
    product/kind/id used for node identity and it will not match citations, scoring
    recall 0.0 silently. `key` is deliberately NOT unique — HERB reuses 60 artifact
    ids across products — which is exactly why `ukey` exists for identity.
    """
    arts, people = set(), set()
    for r in rows:
        cell = r[0]
        nodes = cell.get("value", {}).get("nodes", []) if isinstance(cell, dict) else []
        for n in nodes:
            labels = n.get("labels", [])
            if "Artifact" in labels:
                k = _prop(n, "key", "herb_id")
                if k is not None:
                    arts.add(str(k))
            elif "Person" in labels:
                k = _prop(n, "eid", "key")
                if k is not None:
                    people.add(str(k))
    return arts, people


def product_scope(product: str, rel_types=None, max_len: int = 1,
                  result_limit: int = 100000) -> Retrieval:
    """Every artifact attached to a product. The 38,600 -> ~1,287 reduction."""
    # Both ENDS are scoped by product. Selecting targets by `kind` instead looks
    # equivalent but is not: `kind` matches all 38,600 artifacts, so the frontier
    # explodes and the server rejects the query outright —
    #   429 native_path_edges rejected: actual 1000001 exceeds limit 1000000
    # Scoping the target by product keeps the target set at ~1,287.
    rels = rel_types or ["ABOUT_PRODUCT"]
    cypher = (
        f"CALL algo.MSpaths({{sourceLabel:'Product', sourceProperty:'key', "
        f"sourceValues:[{_lit([product])}], "
        f"targetLabel:'Artifact', targetProperty:'product', "
        f"targetValues:[{_lit([product])}], "
        f"relTypes:[{_lit(rels)}], relDirection:'both', "
        f"maxLen:{max_len}, pathCount:0, resultLimit:{result_limit}}}) "
        f"YIELD path RETURN path"
    )
    t = time.time()
    rows = db.query(cypher)
    ms = (time.time() - t) * 1000
    arts, people = _unpack(rows)
    return Retrieval(artifacts=arts, people=people, cypher=cypher, ms=ms)


def paths_between(source_label: str, source_prop: str, source_values,
                  target_label: str, target_prop: str, target_values,
                  rel_types, max_len: int = 2, path_count: int = 0,
                  result_limit: int = 100000) -> Retrieval:
    """Batched many-to-many reachability. Also the abstention primitive.

    Negatives cost the same as positives here — the frontier is exhausted either
    way — so an empty result is a cheap, definitive 'no evidence', not a timeout.
    """
    cypher = (
        f"CALL algo.MSpaths({{sourceLabel:'{source_label}', sourceProperty:'{source_prop}', "
        f"sourceValues:[{_lit(source_values)}], "
        f"targetLabel:'{target_label}', targetProperty:'{target_prop}', "
        f"targetValues:[{_lit(target_values)}], "
        f"relTypes:[{_lit(rel_types)}], relDirection:'both', "
        f"maxLen:{max_len}, pathCount:{path_count}, resultLimit:{result_limit}}}) "
        f"YIELD path RETURN path"
    )
    t = time.time()
    rows = db.query(cypher)
    ms = (time.time() - t) * 1000
    arts, people = _unpack(rows)
    return Retrieval(artifacts=arts, people=people, cypher=cypher, ms=ms)


def has_path(source_label: str, source_prop: str, source_values,
             target_label: str, target_prop: str, target_values,
             rel_types, max_len: int = 3) -> bool:
    """Structural abstention primitive: does ANY typed path exist within k hops?"""
    r = paths_between(source_label, source_prop, source_values,
                      target_label, target_prop, target_values,
                      rel_types, max_len=max_len, path_count=1, result_limit=1)
    return bool(r.artifacts or r.people)
