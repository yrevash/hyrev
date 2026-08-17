# Hack Hydra — Track 1 — Plan

Self-contained. If you are an agent or engineer picking this up cold with no prior conversation, everything you need is here. Read in order.

> **These docs were revised on 17 Aug 2026 (Stage 2) to match the research in `context/`.**
> Where research contradicted the pre-research plan, the doc carries a **[revised]** note saying
> what changed and why — do not be confused by the reversal, read the note. Anything the research
> did not settle is marked **unvalidated** rather than stated as fact.

| Doc | What it is |
|---|---|
| [`AGENT-BRIEF.md`](AGENT-BRIEF.md) | **Read first.** Engineering standards. How to work, what "done" means, what gets rejected. |
| [`00-HACKATHON-CONTEXT.md`](00-HACKATHON-CONTEXT.md) | The competition: tracks, rules, judging, prizes, submission requirements, disqualifiers, all links. |
| [`01-THESIS.md`](01-THESIS.md) | Why this approach wins, with measured evidence. The argument we make to judges. |
| [`02-SETUP-AND-SOURCES.md`](02-SETUP-AND-SOURCES.md) | Every repo to clone, every paper to read, and the exact recipe to run HydraDB. |
| [`03-ARCHITECTURE.md`](03-ARCHITECTURE.md) | System design, the complete ontology/graph schema, query pipeline, trace model. |
| [`04-TECH-STACK.md`](04-TECH-STACK.md) | Every technology choice with rationale, the ban list, and HydraDB's Cypher restrictions. |
| [`05-PHASES.md`](05-PHASES.md) | Phased implementation. Each phase has acceptance criteria you must run and prove. |
| [`06-RESEARCH-BRIEFS.md`](06-RESEARCH-BRIEFS.md) | The Stage 1 research tasks, as they were handed to agents. Historical record — the answers are in `context/`. |

## Context files

Reference material. Ground truth about the data and the tools. **These outrank the plan docs
where they disagree** — they are measured; the plan docs are argument.

| File | Status |
|---|---|
| [`context/herb-data-analysis.md`](context/herb-data-analysis.md) | ✅ **Complete**, incl. §8 (Stage 0). First-hand analysis of HERB. **Read before writing any ingestion code.** |
| [`context/hydradb-capabilities.md`](context/hydradb-capabilities.md) | ✅ **Complete** — Brief A, measured against a live node. **Read §8 (footguns) before writing a query.** |
| [`context/entity-resolution-sota.md`](context/entity-resolution-sota.md) | ✅ **Complete** — Brief B. Verdict: HERB has no ER problem. |
| [`context/ontology-alignment-sota.md`](context/ontology-alignment-sota.md) | ✅ **Complete** — Brief C. Verdict: demo on ERB, lead with instance signals. |
| [`context/answer-harness-sota.md`](context/answer-harness-sota.md) | ✅ **Complete** — Brief D. Verdict: abstention is set-emptiness on a typed edge. |
| ~~`context/truth-discovery-sota.md`~~ | ❌ **Brief E cut** — Stage 0.2 found no contradictions and no question scored on resolving one. See `03-ARCHITECTURE.md` §7. |

## The thesis in one line

> HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall (median **52** citations per question; best agentic RAG scores **32.96**). A graph walks to the complete evidence set; vector search cannot rank its way there.

⚠️ **32.96 is an *answer* score. HERB never scores retrieval** — `citations` is never compared
against anything in its codebase. Our recall metric is one we define, and BM25 is the only
baseline that exists. `01-THESIS.md` §1.1.

## Order of work

1. ✅ Stage 0 (cheap checks) and Stage 1 (Briefs A–D) are **done**. Read `context/` first.
2. **Phase 0–1** — HydraDB up **with MinIO and `graph-indexer`**, HERB ingested.
3. **Phase 2** — identity extraction (field reads) + the masked-label ablation.
4. **Phase 3** — retrieval. ⚠️ **Hard go/no-go gate: recall ≥ 0.85 and above BM25.** If it fails, the thesis is wrong — stop and escalate.
5. Phases 4, 5, 7 in parallel once 3 passes. **Phase 6 is deleted.**
6. **Phase 8** — submission. Start early.

## Hard facts that constrain everything

- **Deadline: 20 Aug 2026, 11:59 PM PT.** Public repo, OSS licence, no commits before 12 Aug 2026.
- **Budget: ~$10–15 total API spend.** A full 1,514-question run measures at **$1.73**; the absolute worst case is **$12.33**. 577 of 815 answerable questions run with zero LLM calls.
- **Hardware: Apple M3, 16 GB RAM, ~362 GiB free disk.** Disk is *not* a constraint; the earlier "~12 GB" figure was stale and was driving bad decisions.
- **Python is 3.9.6 system-wide with no `neo4j`.** Use `uv venv --python 3.12`.
- **HydraDB must do real work.** If the system still works with HydraDB swapped for Postgres, we have failed the brief.
- **Judges must be able to run this** from a clean clone, on their own machines, with no personal subscription.

## The six things that must stay true

1. Zero LLM calls in ingest, identity extraction, alignment scoring, traversal, or abstention.
2. Retrieval runs inside HydraDB via `algo.MSpaths`, not a Python loop over `MATCH`. `sourceValues` / `targetValues` / `relTypes` are **interpolated literals** — they cannot be parameters.
3. Every answer carries its evidence and a complete trace, and **answer-visible ⟺ logged**.
4. Abstention is structural: `E_typed(q) = ∅` on a **typed edge**, evaluated on the widest correct bound. Never a threshold, never a slot-resolution failure, never a keyword.
5. Identity is never resolved by name similarity — **and never needs to be.** Every person reference in HERB is already an `eid_*`.
6. The actor bound is `MEMBER_OF ∪ AUTHORED⁻¹ ∪ MENTIONED_IN⁻¹ ∪ PARTICIPATED_IN⁻¹`, never `MEMBER_OF` alone. 19.2% of `person` questions depend on it.
