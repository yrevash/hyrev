"""The masked-attendee ablation: what identity costs when you resolve it lexically.

Every one of the 321 meeting transcripts opens with a plain-text attendee list —
`Attendees\\nIan Smith, Julia Taylor, ...` — and carries the matching `participants`
list of `eid_*` strings. We **mask `participants`**, recover the attendees from the text
two ways, and unmask to score. The labels are exact and free: no annotation, no judge,
no LLM call, no API spend.

    0  name string matching alone       — the lexical baseline everyone reaches for
    1  name AND product-team membership — the same names, intersected with a graph edge
    2  positional alignment             — the oracle, and what the pipeline actually ships

Why stage 0 must lose: 530 HERB employees share only 98 distinct names, 524 of them
(98.9%) collide with someone else, and 83% of meetings contain the same name twice
referring to two different people in the same room. A lexical matcher cannot be
"tuned" out of that; it is an information problem, not a threshold problem
(`plan/context/entity-resolution-sota.md` §4.1).

**Read stage 2 before quoting stage 1.** The attendee block is positionally aligned with
`participants` in 321/321 transcripts, so the shipped pipeline gets identity here by
`zip()`, exactly, for free. This ablation is therefore a *demonstration that lexical
identity fails on HERB*, not evidence that our pipeline needs a resolver. Presenting it
as a shipped stage would be overclaiming.

Stage 1's team membership is read out of HydraDB over `MEMBER_OF`, not out of the JSON,
so the structural signal genuinely comes from the graph.

Usage: python -m hyrev.resolve.ablation
"""
from __future__ import annotations

import collections
import json
import os
import re
import statistics
import time

from hyrev.ingest.load import stream
from hyrev.resolve import actors

ATTENDEE_BLOCK = re.compile(r"\s*Attendees\s*\n(.*?)\n\s*Transcript\s*\n", re.S)


def attendee_names(transcript: str) -> list[str]:
    m = ATTENDEE_BLOCK.match(transcript)
    if m is None:
        raise ValueError("transcript has no parsable Attendees block")
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


def load_graph_context() -> tuple[dict[str, set[str]], dict[str, set[str]], float]:
    """(name -> eids, product -> team eids) read from HydraDB. Returns query seconds."""
    t = time.perf_counter()
    people = stream("MATCH (p:Person) RETURN p.key AS k, p.name AS n")
    teams = stream("MATCH (p:Person)-[:MEMBER_OF]->(pr:Product) RETURN p.key AS k, pr.key AS r")
    dt = time.perf_counter() - t

    name_to_eids: dict[str, set[str]] = collections.defaultdict(set)
    for eid, name in people:
        name_to_eids[name].add(eid)
    team_of: dict[str, set[str]] = collections.defaultdict(set)
    for eid, prod in teams:
        team_of[prod].add(eid)
    if len(people) != 530:
        raise AssertionError(f"expected 530 Person nodes in the graph, read {len(people)}")
    return dict(name_to_eids), dict(team_of), dt


class Stage:
    """One ablation stage, scored two ways over the same masked truth."""

    def __init__(self, label: str):
        self.label = label
        self.slots = 0                 # name slots scored
        self.expected_hits = 0.0       # sum of 1/|candidates| when the truth is in there
        self.unique = 0                # slots left with exactly one candidate
        self.zero = 0                  # slots the method cannot cover at all
        self.cand_sizes: list[int] = []
        self.p: list[float] = []
        self.r: list[float] = []
        self.f: list[float] = []

    def slot(self, candidates: set[str], truth: str) -> None:
        self.slots += 1
        self.cand_sizes.append(len(candidates))
        if not candidates:
            self.zero += 1
            return
        if len(candidates) == 1:
            self.unique += 1
        # Expected accuracy under a uniform random tiebreak. Scoring a 1-of-N choice this
        # way is what stops a lucky arbitrary pick (say, "lowest eid") from flattering the
        # weak stage — nothing here is allowed to win by coin toss.
        if truth in candidates:
            self.expected_hits += 1.0 / len(candidates)

    def meeting(self, predicted: set[str], truth: set[str]) -> None:
        tp = len(predicted & truth)
        p = tp / len(predicted) if predicted else 0.0
        r = tp / len(truth) if truth else 0.0
        self.p.append(p)
        self.r.append(r)
        self.f.append(2 * p * r / (p + r) if p + r else 0.0)

    def row(self) -> str:
        acc = 100.0 * self.expected_hits / self.slots
        return (f"  {self.label:38s} {self.slots:6d} {acc:8.1f}% "
                f"{100.0 * self.unique / self.slots:7.1f}% {statistics.mean(self.cand_sizes):7.2f} "
                f"{statistics.mean(self.p):7.3f} {statistics.mean(self.r):7.3f} "
                f"{statistics.mean(self.f):7.3f}")


def run(base: str = actors.BASE) -> None:
    name_to_eids, team_of, graph_seconds = load_graph_context()
    employees = actors.load_employees(base)
    eid_to_name = {e: v["name"] for e, v in employees.items()}

    stages = {"lexical": Stage("0  name string matching alone"),
              "structural": Stage("1  name AND MEMBER_OF product team"),
              "oracle": Stage("2  positional alignment (what we ship)")}
    meetings = 0
    aligned = 0
    dup_meetings = 0
    dup_slots = 0
    off_team = 0

    t = time.perf_counter()
    for path in actors.product_files(base):
        prod = actors.product_name(path)
        team = team_of[prod]
        for rec in json.load(open(path))["meeting_transcripts"]:
            names = attendee_names(rec["transcript"])
            truth = list(rec["participants"])          # <-- masked from here on
            if len(names) != len(truth):
                raise AssertionError(f"{rec['id']}: {len(names)} names vs {len(truth)} participants")
            meetings += 1
            truth_set = set(truth)
            off_team += len(truth_set - team)
            counts = collections.Counter(names)
            repeats = sum(v - 1 for v in counts.values() if v > 1)
            dup_slots += repeats
            dup_meetings += 1 if repeats else 0
            aligned += all(eid_to_name.get(e) == n for n, e in zip(names, truth))

            lex_pred, str_pred = set(), set()
            for i, name in enumerate(names):
                lex = set(name_to_eids.get(name, set()))
                stg = lex & team
                stages["lexical"].slot(lex, truth[i])
                stages["structural"].slot(stg, truth[i])
                stages["oracle"].slot({truth[i]}, truth[i])
                lex_pred |= lex
                str_pred |= stg
            stages["lexical"].meeting(lex_pred, truth_set)
            stages["structural"].meeting(str_pred, truth_set)
            stages["oracle"].meeting(truth_set, truth_set)
    wall = time.perf_counter() - t

    line = "=" * 100
    print(line)
    print("PHASE 2 ACCEPTANCE · MASKED-ATTENDEE ABLATION")
    print(f"{meetings} transcripts, {stages['lexical'].slots} attendee name slots, "
          f"`participants` masked. 0 LLM calls, $0.")
    print(line)
    print("  the task as posed to each stage:")
    print("    given only the plain-text attendee names, recover the eid of every attendee.")
    print()
    print(f"  {'stage':38s} {'slots':>6s} {'exp.acc':>9s} {'unique':>8s} {'cands':>7s} "
          f"{'set-P':>7s} {'set-R':>7s} {'set-F1':>7s}")
    for s in stages.values():
        print(s.row())
    print()
    print("  exp.acc = expected accuracy under a uniform random tiebreak among the")
    print("            candidates a stage leaves (no stage can win by a lucky pick).")
    print("  unique  = share of name slots the stage narrows to exactly one candidate.")
    print("  cands   = mean candidates per name slot.")
    print("  set-*   = per-meeting precision/recall/F1 of the recovered attendee SET")
    print("            against the masked truth, macro-averaged. Uses no positional")
    print("            assumption at all, unlike exp.acc.")
    print()
    print(line)
    print("WHY STAGE 0 LOSES — the structure of the name space")
    print(line)
    dn = len({v['name'] for v in employees.values()})
    shared = sum(1 for e, v in employees.items()
                 if len(name_to_eids[v["name"]]) > 1)
    print(f"  employees                                  {len(employees)}")
    print(f"  distinct names                             {dn}")
    print(f"  employees sharing a name with someone else {shared} "
          f"({100.0 * shared / len(employees):.1f}%)")
    print(f"  meetings containing the SAME NAME twice    {dup_meetings}/{meetings} "
          f"({100.0 * dup_meetings / meetings:.1f}%), {dup_slots} such slots")
    print(f"  attendee name slots matching no employee   {stages['lexical'].zero}")
    print(f"  name slots stage 1 emptied (team excluded)  {stages['structural'].zero}")
    print(f"  true participants NOT on the product team  {off_team} "
          f"(this is what would cap stage 1's recall)")
    print()
    print(f"  attendee block positionally aligned with `participants`: {aligned}/{meetings}")
    print("  -> stage 2 is exact and free, which is precisely why this is a DEMONSTRATION")
    print("     that lexical identity fails, not a pipeline stage we depend on.")
    print()
    print(f"  HydraDB time (2 queries: Person, MEMBER_OF)  {1000 * graph_seconds:.1f} ms")
    print(f"  scoring wall clock                            {1000 * wall:.1f} ms")
    print(f"  LLM calls 0   labelling cost $0   API spend $0")

    lex_acc = 100.0 * stages["lexical"].expected_hits / stages["lexical"].slots
    str_acc = 100.0 * stages["structural"].expected_hits / stages["structural"].slots
    if lex_acc > 50.0:
        raise SystemExit(
            f"STOP: string-only accuracy is {lex_acc:.1f}%, not poor. The name-collision "
            f"analysis that the whole ER story rests on would then be wrong. Do not ship "
            f"this table; re-derive the collision statistics first.")
    print(f"\n  string-only is visibly poor ({lex_acc:.1f}%) and the graph edge more than "
          f"{str_acc / lex_acc:.1f}x it ({str_acc:.1f}%).")

    # Written to results/ because DEMO.md's own rule is "do not show a number that
    # is not in results/" — and these three were quoted in SUBMISSION.md while
    # living nowhere but stdout. `oracle` is flagged in the file itself: stage 3
    # is handed the answer, so it is a ceiling, not a shipped capability.
    out = {
        "lexical_pct": round(lex_acc, 1),
        "structural_pct": round(str_acc, 1),
        "structural_over_lexical": round(str_acc / lex_acc, 1),
        "oracle_pct": round(100.0 * stages["oracle"].expected_hits / stages["oracle"].slots, 1),
        "oracle_is_a_ceiling": True,
        "oracle_note": "stage 3 is given the gold answer; it measures the ceiling, not the system",
        "slots": stages["lexical"].slots,
        "hydradb_ms": round(1000 * graph_seconds, 1),
        "llm_calls": 0,
    }
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "results", "er_ablation.json")
    path = os.path.abspath(path)
    with open(path, "w") as fh:
        json.dump(out, fh, indent=2, sort_keys=True)
    print(f"\n  -> {os.path.relpath(path)}")


if __name__ == "__main__":
    run()
