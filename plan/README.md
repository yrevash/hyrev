# Hack Hydra — Track 1 — Plan

Self-contained. If you are an agent or engineer picking this up cold with no prior conversation, everything you need is here. Read in order.

| Doc | What it is |
|---|---|
| [`AGENT-BRIEF.md`](AGENT-BRIEF.md) | **Read first.** Engineering standards. How to work, what "done" means, what gets rejected. |
| [`00-HACKATHON-CONTEXT.md`](00-HACKATHON-CONTEXT.md) | The competition: tracks, rules, judging, prizes, submission requirements, disqualifiers, all links. |
| [`01-THESIS.md`](01-THESIS.md) | Why this approach wins, with measured evidence. The argument we make to judges. |
| [`02-SETUP-AND-SOURCES.md`](02-SETUP-AND-SOURCES.md) | Every repo to clone, every paper to read, and the exact recipe to run HydraDB. |
| [`03-ARCHITECTURE.md`](03-ARCHITECTURE.md) | System design, the complete ontology/graph schema, query pipeline, trace model. |
| [`04-TECH-STACK.md`](04-TECH-STACK.md) | Every technology choice with rationale, the ban list, and HydraDB's Cypher restrictions. |
| [`05-PHASES.md`](05-PHASES.md) | Phased implementation. Each phase has acceptance criteria you must run and prove. |
| [`06-RESEARCH-BRIEFS.md`](06-RESEARCH-BRIEFS.md) | Five research tasks, ready to hand to agents verbatim. |

## Context files

Reference material. Ground truth about the data and the tools.

| File | Status |
|---|---|
| [`context/herb-data-analysis.md`](context/herb-data-analysis.md) | ✅ **Complete.** First-hand analysis of HERB, every number verified by direct computation. **Read before writing any ingestion or ER code.** |
| `context/hydradb-capabilities.md` | ⏳ Brief A. Interim facts in `04-TECH-STACK.md` §4. |
| `context/entity-resolution-sota.md` | ⏳ Brief B |
| `context/ontology-alignment-sota.md` | ⏳ Brief C |
| `context/answer-harness-sota.md` | ⏳ Brief D |
| `context/truth-discovery-sota.md` | ⏳ Brief E (conditional) |

## The thesis in one line

> HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall (median **52** citations per question; best agentic RAG scores **32.96**). A graph walks to the complete evidence set; vector search cannot rank its way there.

## Order of work

1. Run **Brief A** (HydraDB capabilities) — it blocks everything.
2. **Phase 0–1** — get HydraDB up and HERB ingested. Meanwhile run Briefs B and C.
3. **Phase 2** — structural entity resolution + the ablation.
4. **Phase 3** — retrieval. ⚠️ **Hard go/no-go gate: recall ≥ 0.85 and above BM25.** If it fails, the thesis is wrong — stop and escalate.
5. Phases 4–7 in parallel once 3 passes.
6. **Phase 8** — submission. Start early.

## Hard facts that constrain everything

- **Deadline: 20 Aug 2026, 11:59 PM PT.** Public repo, OSS licence, no commits before 12 Aug 2026.
- **Budget: ~$10–15 total API spend.** No bulk LLM extraction. Ever. 577 of 815 answerable questions must run with zero LLM calls.
- **Hardware: Apple M3, 16 GB RAM, ~12 GB free disk.** Check `df -h` before cloning anything.
- **HydraDB must do real work.** If the system still works with HydraDB swapped for Postgres, we have failed the brief.
- **Judges must be able to run this** from a clean clone, on their own machines, with no personal subscription.

## The five things that must stay true

1. Zero LLM calls in ingest, ER, alignment, traversal, or abstention.
2. Retrieval runs inside HydraDB via `algo.MSpaths`, not a Python loop over `MATCH`.
3. Every answer carries its evidence and a complete trace.
4. Abstention is structural — never a confidence threshold on a model score.
5. Identity is never resolved by name similarity. The data makes that provably wrong.
