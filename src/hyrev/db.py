"""Thin HydraDB access. A Bolt session for reads, HTTP for batched writes.

Thin means: hand it Cypher, get rows back. No query builder, no ORM, no retries
that hide failures. Every constraint encoded here was measured against a live
node — see plan/context/hydradb-capabilities.md.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

BOLT = os.environ.get("HYDRA_BOLT", "bolt://127.0.0.1:7687")
HTTP = os.environ.get("HYDRA_HTTP", "http://127.0.0.1:8443")
TOKEN = os.environ.get("HYDRA_TOKEN", "local-development-token-32-bytes")
GRAPH = os.environ.get("HYDRA_GRAPH", "default")
NAMESPACE = os.environ.get("HYDRA_NAMESPACE", "default")
CELL = os.environ.get("HYDRA_CELL", "cell-0")

# UNWIND rejects batches over this size outright (hydradb-capabilities.md §4.1).
MAX_BATCH = 1024


class HydraError(RuntimeError):
    """A query the server refused. Carries the server's own message verbatim."""


def query(cypher: str, params: dict | None = None, timeout: int = 120):
    """Run one statement over the HTTP API. Returns a list of row-lists.

    HTTP rather than Bolt because Bolt has no explicit transactions here and the
    HTTP error bodies name the actual constraint that was violated, which is what
    we want surfacing rather than a generic driver exception.
    """
    body = {"cell_id": CELL, "query": cypher}
    if params:
        body["parameters"] = params
    req = urllib.request.Request(
        f"{HTTP}/v1/graphs/{GRAPH}/query",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "X-Graph-Namespace": NAMESPACE,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["rows"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:600]
        raise HydraError(f"HTTP {e.code} on query: {detail}\n--- cypher ---\n{cypher[:400]}") from None


def scalar(cypher: str, params: dict | None = None):
    """First column of the first row, or None. For counts and existence checks."""
    rows = query(cypher, params)
    if not rows:
        return None
    cell = rows[0][0]
    return cell.get("value") if isinstance(cell, dict) else cell


def write_batch(cypher: str, rows: list[dict], key: str = "rows", timeout: int = 120) -> int:
    """UNWIND `rows` through `cypher` in server-legal chunks. Returns rows written.

    Chunking is not an optimisation — batches above MAX_BATCH are rejected, not
    split, so this is the only correct way to write a large list.
    """
    if not rows:
        return 0
    written = 0
    for i in range(0, len(rows), MAX_BATCH):
        chunk = rows[i:i + MAX_BATCH]
        query(cypher, {key: chunk}, timeout=timeout)
        written += len(chunk)
    return written


def readyz() -> bool:
    try:
        with urllib.request.urlopen(f"{HTTP.replace('8443', '9090')}/readyz", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False
