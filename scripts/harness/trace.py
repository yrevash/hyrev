"""Append-only trace with the five invariants asserted at emit time."""
from __future__ import annotations
import json, time
from dataclasses import dataclass, field, asdict

SCHEMA_VERSION = 1
KNOWN_STAGES = {"scope", "seed", "traverse", "filter", "answer", "abstain", "verify"}


def _jsonable(v) -> bool:
    try:
        json.dumps(v); return True
    except TypeError:
        return False


@dataclass
class Trace:
    question_id: str
    question: str
    answer_type: str
    records: list = field(default_factory=list)
    answer: object = None
    abstained: bool = False
    abstain_reason: dict | None = None
    _t0: float = field(default_factory=time.perf_counter, repr=False)

    def emit(self, stage: str, *, source_seqs=None, ignorable: bool = False, **data) -> int:
        if stage not in KNOWN_STAGES and not ignorable:
            raise ValueError(f"unknown stage {stage!r} must set ignorable=True")
        seq = len(self.records)
        for s in (source_seqs or []):
            if not 0 <= s < seq:
                raise ValueError(f"source_seq {s} is not a back-reference from seq {seq}")
        rec = {"seq": seq, "stage": stage, "ms": round((time.perf_counter() - self._t0) * 1000, 1)}
        if source_seqs: rec["source_seqs"] = source_seqs
        if ignorable:   rec["ignorable"] = True
        rec.update(data)
        try:                                                # lossless-JSON gate
            json.dumps(rec)
        except TypeError as e:                              # fail loud, name the field
            bad = [k for k, v in data.items() if not _jsonable(v)]
            raise ValueError(f"{stage} record field(s) {bad} are not JSON-serialisable: {e}") from e
        self.records.append(rec)
        return seq

    def finish(self, answer=None, abstain_reason=None) -> dict:
        self.answer, self.abstained = answer, abstain_reason is not None
        self.abstain_reason = abstain_reason
        out = {"schema_version": SCHEMA_VERSION, **asdict(self)}
        out.pop("_t0", None)
        out["llm_calls"] = sum(r.get("llm_calls", 0) for r in self.records)
        out["cost_usd"] = round(sum(r.get("cost_usd", 0.0) for r in self.records), 6)
        out["total_ms"] = round(sum(r["ms"] for r in self.records), 1)
        assert_invariants(out)
        return out


def assert_invariants(t: dict) -> None:
    recs = t["records"]
    assert [r["seq"] for r in recs] == list(range(len(recs))), "I1: seq not contiguous"
    ans = recs[-1] if recs and recs[-1]["stage"] in ("answer", "abstain") else None
    if ans and ans["stage"] == "answer":
        ev = ans.get("evidence", {})
        assert set(map(str, t["answer"] or [])) <= set(map(str, ev)), \
            "I2: answer element with no evidence — answer-visible must be logged"
        reached = {a for r in recs if r["stage"] == "traverse" for a in r.get("artifact_ids", [])}
        if reached:
            cited = {a for v in ev.values() for a in v}
            assert cited <= reached, "I2: evidence cites an artifact no traverse returned"
    for r in recs:
        if r["stage"] == "traverse":
            assert isinstance(r.get("cypher"), str) and r["cypher"].strip(), \
                "I4: traverse record has no verbatim cypher"
    assert abs(t["cost_usd"] - sum(r.get("cost_usd", 0.0) for r in recs)) < 1e-9, \
        "I5: run cost does not equal the sum of record costs"
