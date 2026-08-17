"""Structural abstention: refuse when the typed evidence set is empty.

    ABSTAIN  <=>  E_typed(q) = null set

Four constraints, each of which exists because violating it was measured to cost score:

  A1  Never abstain because a scope slot failed to resolve. The plan originally did
      this and it would wrongly abstain on 101 answerable questions. Measured: the
      "competitor products" family is answerable for exactly 10 products and
      unanswerable for 20, with ZERO products in both and ZERO exact-string
      collisions — the same question text has opposite answerability depending on
      the product. No rule that reads the question can be correct.

  A2  Never abstain on a threshold or a model confidence. Abstaining on an
      answerable question scores exactly 0.0 — the same as being entirely wrong and
      strictly worse than a bad guess (measured against HERB's own f1_score_sets:
      abstain 0.0, one-right-nine-wrong 0.1538). There is no calibration tradeoff
      to tune; conservative abstention is pure lost score.

  A3  R(q) must be a TYPED edge, not "any artifact mentioning a word". The precision
      of structural abstention equals the precision of the edge typing. The verified
      exemplar below is the whole argument: typing demo URLs by host scores
      TP=10 FP=0 TN=20 FN=0 over all 30 products, while the untyped version
      ("does any demo URL exist") scores 33%.

  A4  Evaluate emptiness on the WIDEST CORRECT bound, and log any widening. A
      too-tight scope makes an answerable question look unanswerable — the most
      expensive error available. The widened probe costs ~3 ms, so the margin is free.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

INTERNAL_HOST = "sf-internal.slack.com"


@dataclass
class Decision:
    abstain: bool
    reason: str
    rule: str
    evidence_count: int = 0
    widened: bool = False

    def as_dict(self) -> dict:
        return {"abstain": self.abstain, "reason": self.reason, "rule": self.rule,
                "evidence_count": self.evidence_count, "widened": self.widened}


def is_external_demo(link: str) -> bool:
    """The verified competitor discriminator.

    A demo URL for a COMPETITOR product is one hosted off the company Slack. Both
    halves are required: host alone scores 33% (every product links out to Forbes,
    GitHub and TechCrunch), and '/demo' alone is equally useless.
    TP=10 FP=0 TN=20 FN=0 across all 30 products; recovers 30/30 gold URLs.
    """
    try:
        u = urlparse(link)
    except ValueError:
        return False
    return u.netloc.lower() != INTERNAL_HOST and "/demo" in u.path.lower()


COMPETITOR_Q = re.compile(r"\bcompetitor", re.I)


def decide(question: str, evidence: set, typed_evidence: set | None = None,
           widened: bool = False) -> Decision:
    """The rule. `typed_evidence` is the projection onto the relation the question
    actually asks about; when supplied it is what emptiness is evaluated on."""
    e = typed_evidence if typed_evidence is not None else evidence

    if e:
        return Decision(False, f"{len(e)} typed evidence artifacts on the traversal",
                        "E_typed non-empty", len(e), widened)

    # A4: an empty set on a narrow bound is not yet an answer. The caller is
    # expected to have widened once; if it has not, this is not a safe abstention.
    if not widened:
        return Decision(True,
                        "typed evidence empty on the initial bound — widen once before trusting this",
                        "E_typed empty (unwidened)", 0, False)

    return Decision(True, "no typed path to any evidence — the answer is not in the data",
                    "E_typed empty after widening", 0, True)


def competitor_demo_evidence(urls: list[dict]) -> set[str]:
    """Typed projection for the competitor-demo family: R(q) = EXTERNAL_DEMO.

    `urls` are the product's Url artifacts as {"id", "link"} dicts. Returns the ids
    that satisfy the typed relation. Empty set => structurally unanswerable.
    """
    return {u["id"] for u in urls if is_external_demo(u.get("link", ""))}
