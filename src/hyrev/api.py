"""FastAPI surface: ask a question, watch the graph answer it.

The trace is a product feature, not a log. Every response carries the real Cypher
that ran, the scope slots that were resolved, and the evidence ids — including when
we abstain, because an abstention with a visible empty traversal is the most
convincing thing this system does.
"""
from __future__ import annotations

import os
import re
import time

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from hyrev import db
from hyrev.query import route as route_mod
from hyrev.query import traverse
from hyrev.query import content as content_mod
from hyrev.query.abstain import COMPETITOR_Q, competitor_demo_evidence
from hyrev.query.answer import ProductIndex, load_employees
from hyrev.query.scope import Gazetteer

app = FastAPI(title="hyrev", description="Enterprise ontology QA on HydraDB")
_gaz: Gazetteer | None = None

STATIC = os.path.join(os.path.dirname(__file__), "static")


_EMP = None


def _employees():
    global _EMP
    if _EMP is None:
        _EMP = load_employees()
    return _EMP


def classify(question: str) -> str:
    """Question type from the wording. Deterministic, no model.

    Only used to pick a routing strategy — it never decides answerability, which
    is structural. A wrong guess costs precision, never a false refusal.
    """
    q = question.lower()
    if re.search(r"\bpr\b|pull request", q):
        return "pr"
    if "employee id" in q or "who " in q:
        return "person"
    if re.search(r"\burl|link|demo\b", q):
        return "url"
    if re.search(r"\bcompan(y|ies)\b", q):
        return "company"
    return "content"


def gaz() -> Gazetteer:
    global _gaz
    if _gaz is None:
        _gaz = Gazetteer()
    return _gaz


class Ask(BaseModel):
    question: str
    answer: bool = True          # set false to skip local generation and return fast


@app.get("/health")
def health():
    return {"hydradb_ready": db.readyz(),
            "artifacts": db.scalar("MATCH (n:Artifact) RETURN count(*) AS c")}


@app.get("/")
def index():
    path = os.path.join(STATIC, "index.html")
    if os.path.exists(path):
        return FileResponse(path)
    return JSONResponse({"error": "UI not built"}, status_code=404)


@app.post("/ask")
def ask(body: Ask):
    t0 = time.time()
    steps = []

    scope = gaz().resolve(body.question)
    steps.append({"stage": "scope",
                  "detail": "gazetteer match over closed vocabularies — no model",
                  "result": scope.as_dict()})

    if not scope.product:
        return {"question": body.question, "abstained": True,
                "reason": "no product in scope — question names no known product",
                "steps": steps, "evidence": [], "ms": (time.time() - t0) * 1000}

    r = traverse.product_scope(scope.product)
    steps.append({"stage": "traverse",
                  "detail": f"algo.MSpaths from Product '{scope.product}'",
                  "cypher": r.cypher,
                  "result": {"artifacts": len(r.artifacts), "ms": round(r.ms)}})

    # Same router the evaluation uses. If the demo answered from a different
    # evidence set than the measured numbers, the video would be showing
    # something the README does not describe.
    qtype = classify(body.question)
    routed, applied = route_mod.route(scope.product, qtype, body.question,
                                      scope.roles, _employees(), r.artifacts)
    steps.append({"stage": "route",
                  "detail": f"question type '{qtype}' -> {applied}",
                  "result": {"from": len(r.artifacts), "to": len(routed)}})
    evidence = sorted(routed)
    typed_note = applied

    # Typed projection. R(q) must be a typed EDGE, not "any artifact matching a
    # word" — the precision of structural abstention is exactly the precision of
    # the edge typing. The competitor-demo family is the verified case:
    # TP=10 FP=0 TN=20 FN=0 over all 30 products.
    if COMPETITOR_Q.search(body.question):
        idx = ProductIndex.get(scope.product)
        typed = sorted(competitor_demo_evidence(list(idx.urls.values())))
        steps.append({
            "stage": "type",
            "detail": "R(q) = EXTERNAL_DEMO — Url.host != 'sf-internal.slack.com' AND '/demo' in path",
            "result": {"typed_evidence": len(typed), "from": len(evidence)}})
        evidence = typed
        typed_note = "Url nodes typed EXTERNAL_DEMO"

    # Structural abstention: empty TYPED evidence, never a confidence threshold.
    if not evidence:
        steps.append({"stage": "abstain",
                      "detail": "typed evidence set is empty — no path to evidence",
                      "result": {}})
        return {"question": body.question, "abstained": True,
                "reason": f"no typed path from {scope.product} to any evidence "
                          f"({typed_note})",
                "steps": steps, "evidence": [], "ms": (time.time() - t0) * 1000}

    # Prose answer for `content` questions only. The other four families have
    # exact-set ground truth and are answered by projection for $0; content is the
    # one family that genuinely needs generation. The model is LOCAL (ollama), so
    # this still costs nothing — but it takes ~15 s, so it is opt-out via ?answer=0
    # and never blocks the evidence and trace, which return regardless.
    answer_text = None
    if qtype == "content" and body.answer and content_mod.available():
        try:
            answer_text, _ = content_mod.answer(scope.product, body.question,
                                                scope.roles, _employees())
            steps.append({"stage": "generate",
                          "detail": f"local {content_mod.MODEL} over the routed evidence — $0",
                          "result": {"chars": len(answer_text or "")}})
        except Exception as e:
            steps.append({"stage": "generate",
                          "detail": f"local generation unavailable: {e}",
                          "result": {}})

    return {"question": body.question, "abstained": False,
            "scope": scope.as_dict(),
            "answer": answer_text,
            "evidence": evidence[:200],
            "evidence_total": len(evidence),
            "steps": steps,
            "ms": (time.time() - t0) * 1000}


@app.get("/ontology/stats")
def stats():
    out = {}
    for label in ["Person", "Product", "Artifact", "Channel", "Release", "Customer", "Role"]:
        out[label] = db.scalar(f"MATCH (n:{label}) RETURN count(*) AS c")
    return out
