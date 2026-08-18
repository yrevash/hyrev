"""`content` answers — the one family that genuinely needs a language model.

The other 577 questions have exact-set ground truth and are answered by projection
over the graph for $0. `content` (238) is prose, so it needs generation.

We run a LOCAL model through ollama (`qwen2.5:7b`), which costs **$0** and keeps the
project's zero-spend property intact. Two honesty constraints follow from that and
are enforced by how results are reported:

  1. The generation model is not the paper's gpt-4o, so these answers are not
     comparable to the published 32.96.
  2. Scoring uses the SAME local model as judge. A model grading its own output is
     weak evidence — it is reported as `indicative_only` and is deliberately kept
     out of the headline results table.

Evidence selection matters more here than anywhere else: a 7B context cannot hold
1,300 artifacts, so content routes through the conversation ranker and takes the top
few, which is the same second-stage reduction used elsewhere.
"""
from __future__ import annotations

import json
import urllib.request

from hyrev.query.answer import ProductIndex
from hyrev.query.conversations import Conversations, content_words

OLLAMA = "http://127.0.0.1:11434/api/generate"
MODEL = "qwen2.5:7b"
TOP_CONV = 6
MAX_CHARS = 9000


def _gen(prompt: str, n_predict: int = 220, timeout: int = 300) -> str:
    req = urllib.request.Request(
        OLLAMA,
        data=json.dumps({"model": MODEL, "prompt": prompt, "stream": False,
                         "options": {"num_predict": n_predict, "temperature": 0}}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())["response"].strip()


def text_of(idx: ProductIndex, aid: str) -> str:
    r = (idx.slack.get(aid) or idx.docs.get(aid) or idx.transcripts.get(aid)
         or idx.chats.get(aid) or idx.urls.get(aid) or idx.prs.get(aid))
    if not r:
        return ""
    if "Message" in r:
        return r["Message"]["User"].get("text") or ""
    for k in ("content", "transcript", "text", "summary", "description"):
        if r.get(k):
            return str(r[k])
    return ""


def build_context(product: str, question: str, roles, employees) -> tuple[str, list[str]]:
    """Top conversations, newest-first within rank, capped to fit a 7B context."""
    idx = ProductIndex.get(product)
    convs = Conversations.get(product)
    qdocs = {i for i, x in idx.docs.items() if x["type"].lower() in question.lower()}
    ranked = convs.score(content_words(question), set(roles or []), qdocs, employees)

    used, parts, total = [], [], 0
    for i in qdocs:                                    # the named document first
        t = text_of(idx, i)[:2500]
        if t:
            parts.append(t)
            used.append(i)
            total += len(t)
    for _, _, c in ranked[:TOP_CONV]:
        for aid in sorted(c["ids"]):
            t = text_of(idx, aid)
            if not t:
                continue
            t = t[:400]
            if total + len(t) > MAX_CHARS:
                break
            parts.append(t)
            used.append(aid)
            total += len(t)
    return "\n---\n".join(parts), used


def answer(product: str, question: str, roles, employees) -> tuple[str, list[str]]:
    ctx, used = build_context(product, question, roles, employees)
    if not ctx:
        return "", []
    # An earlier prompt ended "if the context does not contain the answer, say so"
    # and the model refused on questions whose answer WAS present — it wanted an
    # explicit restatement of the question's wording. Abstention here is decided
    # structurally upstream (empty typed evidence), so the generator's job is
    # purely to extract, and the instruction says exactly that.
    prompt = ("Extract the answer from the context below. The context is internal "
              "company discussion, so the answer is usually described in different "
              "words than the question uses — match on meaning, not wording. Answer "
              "as a short list of specific items. Do not add anything not in the "
              "context.\n\n"
              f"Context:\n{ctx}\n\nQuestion: {question}\nAnswer:")
    return _gen(prompt), used


def judge(question: str, reference, candidate: str) -> int:
    """0-100 alignment score, mirroring HERB's likert judge prompt in shape.

    Same local model as the generator, so this is self-evaluation and is reported
    as indicative only. It is NOT the paper's gpt-4o judge.
    """
    ref = reference if isinstance(reference, str) else " ".join(map(str, reference))
    prompt = ("Rate how well the candidate answer matches the reference, 0-100. "
              "Judge accuracy, completeness and relevance. Reply with ONLY a number.\n\n"
              f"Question: {question}\nReference: {ref[:1500]}\n"
              f"Candidate: {candidate[:1500]}\nScore:")
    out = _gen(prompt, n_predict=8)
    digits = "".join(ch for ch in out if ch.isdigit())[:3]
    return max(0, min(100, int(digits))) if digits else 0


def available() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3)
        return True
    except Exception:
        return False
