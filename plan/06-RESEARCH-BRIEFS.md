# Research Briefs

> **⚠️ HISTORICAL RECORD — Stage 1 is complete (17 Aug 2026). Do not re-run these.**
> Briefs **A, B, C and D are done**; their answers are in `plan/context/` and supersede
> everything below. **Brief E was cut** before it ran — Stage 0.2 measured that HERB's document
> generations extend rather than contradict, and that no question is scored on resolving a
> conflict (`03-ARCHITECTURE.md` §7).
>
> Two premises stated below are now known to be wrong and are kept only so the briefs read as
> they were issued: disk is **~362 GiB**, not ~12 GB, and the system Python is **3.9.6**, not
> 3.14.4. Corrected in `02-SETUP-AND-SOURCES.md` §3.

Five research tasks that must be completed before or alongside implementation. Each produces one file in `plan/context/`.

**How to run these:** launch one agent per brief, copying the brief verbatim as the prompt.

> ⚠️ **Hard cap: 5 concurrent agents, and sub-agents are forbidden.** Each agent does its own work — no delegating, no fanning out. A previous run launched 6 agents which each spawned 2–3 helpers, hit 15 concurrent, and the session was rate-limited to death with zero output. Put this line in every agent's prompt:
>
> `Do NOT spawn sub-agents. Do this work yourself.`

Every brief requires the agent to read actual papers and actual source code, cite file paths and line numbers, and label inference as inference. A brief that returns a plausible-sounding summary with no citations has failed.

| Brief | Output | Priority |
|---|---|---|
| A | `context/hydradb-capabilities.md` | **Highest** — blocks Phase 0–3 |
| B | `context/entity-resolution-sota.md` | High — Phase 2 |
| C | `context/ontology-alignment-sota.md` | High — Phase 5, our differentiator |
| D | `context/answer-harness-sota.md` | Medium — Phase 4, 7 |
| E | `context/truth-discovery-sota.md` | Conditional — Phase 6 only |

Shared constraints to paste into every brief:

```
CONSTRAINTS (apply to every recommendation):
- Hardware: Apple M3, 16 GB RAM, ~12 GB free disk, MPS only. Check `df -h` before cloning.
- Budget: ~$10-15 API credit TOTAL, reserved for final answer generation.
  Bulk LLM calls are financially impossible. Local models (ollama,
  sentence-transformers) are free and allowed.
- Graph DB is HydraDB: narrow OpenCypher subset, integer node ids, NO vector
  index, NO full-text search, strong bounded multi-hop path procedures
  (algo.SPpaths / algo.SSpaths / algo.MSpaths).
- Datasets cloned at .research/repos/HERB and .research/repos/EnterpriseRAG-Bench.
- READ plan/context/herb-data-analysis.md before recommending anything.
- Must be reproducible by hackathon judges on their own machines.
```

---

## Brief A — HydraDB capabilities *(highest priority)*

> Produce an authoritative engineering reference on HydraDB, cloned at `.research/repos/hydradb` (Rust, ~89k LOC, object-store-native graph database).
>
> We are building an enterprise knowledge-graph QA system on it. HydraDB must do real graph work — entity clustering, weighted trust propagation, multi-hop retrieval, and structural abstention all need to run as graph operations. We need to know exactly what the engine can and cannot do before designing against it.
>
> READ THE ACTUAL SOURCE. Cite `file:line` for every claim. Do not rely on general graph-database knowledge. Start from `README.md`, `architecture.md`, `AGENTS.md`, `cypher-compat.md`, then go into `src/`.
>
> Document exhaustively:
>
> **1. Cypher subset.** From `src/query/opencypher.rs` and `src/query/algebra.rs`. What parses, what is rejected, and the exact rejection messages. `cypher-compat.md` claims: no `IN`/`CONTAINS`/`ENDS WITH`/`IS NULL`; `WITH` pass-through only; one relationship type per pattern; directed only; bounded variable-length only; no `min`/`max`. **Verify each against the parser** and find anything the doc missed. Document supported property value types, string comparison semantics, whether `STARTS WITH` accepts parameters, and exactly what `ORDER BY` accepts.
>
> **2. Node identity and limits.** Confirm node ids are non-negative integers and give the exact width/range. How are labels stored and queried, how many per node? Are properties schemaless? Find `GraphLimits` in `src/core/` and tabulate every limit with its default: max property size, max properties per node, max labels.
>
> **3. Path procedures — the most important section.** Read `src/query/path_procedure.rs` completely. For `algo.SPpaths`, `algo.SSpaths`, `algo.MSpaths`: every config key with type, default, semantics; what `sourceValues`/`targetValues` accept and their **maximum cardinality**; `pairwise`; valid `relDirection` values; exactly how weights and costs are computed and which properties they read; `maxCost`; `fairRelationshipVariants`; `pathCount` vs `resultLimit`; what the returned `path` object contains and how it serialises over Bolt and HTTP. Where does it use SuiteSparse GraphBLAS vs the Rust sparse kernel, and what is the cost model?
>
> **4. Ingest throughput.** Fastest path to load ~1M nodes and edges. Read `examples/falkor_import.rs`, `src/shard/`, and any bulk-import path. Document exact accepted `UNWIND` batch forms, `max_bulk_import_edges` and related limits, the in-process `GraphShard` API vs the client service API and which supports what. Report any measured throughput in the repo (`docs/`, `examples/query_bench.rs`, `examples/multigraph_bench.rs`). Estimate loading ~500k nodes + ~2M edges on an M3 with 16 GB RAM.
>
> **5. Client access.** Full HTTP API from `src/client/http/`: every endpoint, request/response JSON schema, headers, auth, NDJSON streaming format, consistency modes, error shapes. Then Bolt: version, which Neo4j driver features work, transactions, parameter passing. Is there an official Python client or do we use the `neo4j` driver? Give a working Python snippet for a read and a batched write.
>
> **6. Indexes.** What property indexes exist, automatic or declared, how the planner picks them (`src/engine/`, `src/shard/`). What a CSC generation is, when it is built, whether we need `graph-indexer`, and query behaviour before an index exists.
>
> **7. Operations on Apple Silicon.** Exact working local-run recipe via Docker with every env var, ports, verification, and known failure modes (`RUST_MIN_STACK`, plaintext, UID/GID on bind mounts). **Only ~12 GB disk is free — flag anything with a large footprint.**
>
> **8. Footguns.** Blunt list of everything that breaks a naive application: things that look supported but are not, silent behaviours, per-request deadlines, result caps, backpressure, quotas, cache budgets.
>
> **9. Feasibility verdict** — answer each yes / no / with-workaround:
> - Iterative numeric propagation over a claim-source graph (truth discovery) — in-database, or must we pull edges into numpy?
> - Connected components / transitive closure for entity clustering
> - "Does any path exist between these nodes within k hops" as a fast abstention check
> - Ranking retrieved nodes by weighted path score
>
> Write to `plan/context/hydradb-capabilities.md`. Dense reference. Tables for config keys and limits. Real Cypher and real Python we will copy directly into the implementation. Every claim cited `file:line`. Where the source is genuinely ambiguous, say so rather than guessing.
>
> Final message: 10 lines max — decision-relevant capabilities and especially the answers to section 9.

---

## Brief B — Entity resolution SOTA

> Research the true state of the art in ENTITY RESOLUTION / ENTITY MATCHING and produce an implementation-ready context file.
>
> **Read `plan/context/herb-data-analysis.md` §4 first.** It contains a measured finding that overturns the naive approach: HERB has 530 employees sharing only 98 names — "Hannah Taylor" is 10 different people, and 98.9% of employees share a name with someone else. **Name-similarity matching will catastrophically over-merge.** Your recommendation must account for this.
>
> Find and READ the actual papers and code. Clone worthwhile repos with `git clone --depth 1` into `.research/repos/` (check `df -h` first; skip anything over ~200 MB).
>
> 1. **The modern framework**: filtering/blocking → verification/matching → clustering. See SMBench (2026) for how SOTA is currently benchmarked.
> 2. **Blocking**: DeepBlocker (VLDB 2021), Sparkly, UCL-Blocker (2026), "Pre-Trained Embeddings for Entity Resolution" (VLDB). Best recall/cost tradeoff using only local embeddings?
> 3. **Matching**: Ditto, HierGAT, Sudowoodo, Unicorn, JellyFish, and especially **AnyMatch — "Efficient Zero-Shot Entity Matching with a Small Language Model" (arXiv 2409.04073)**, the most budget-relevant. Read it properly: model size, training, reported F1 vs GPT-4 baselines, inference cost.
> 4. **Probabilistic linkage**: how Splink's Fellegi-Sunter approach compares to neural matchers, and whether a hybrid (Splink for the confident band, small LM for the uncertain band) has published support.
> 5. **Clustering**: pairwise scores → entities. Connected components vs correlation clustering. The transitive over-merging failure mode and how SOTA prevents it — **this is our central risk given the name collisions**.
> 6. **Collective / graph-based ER** — resolving identity using relational context rather than attribute similarity. This is what HERB actually requires. Find the literature (collective entity resolution, relational clustering, graph-based coreference) and assess it properly.
> 7. **Entity linking from free text** — mentions in prose → canonical entities: BLINK, GENRE, ReFinED, and cross-document coreference. Document what applies.
>
> Deliverable: `plan/context/entity-resolution-sota.md` — a ranked survey with reported numbers cited to papers; a clear statement of what is genuinely SOTA in 2026 vs merely popular; **a concrete recommended pipeline for our constraints**, stage by stage, naming exact libraries/models with sizes and expected M3 runtime; runnable Python for each stage; an honest section on expected accuracy and failure modes; and how to evidence quality to a judge without ground-truth labels.
>
> Final message: 10 lines max — the recommended pipeline and the single highest-risk assumption in it.

---

## Brief C — Ontology alignment SOTA *(our differentiator)*

> Research the true state of the art in ONTOLOGY ALIGNMENT / SCHEMA MATCHING and produce an implementation-ready context file.
>
> **Why this matters most:** the hackathon brief names two hard problems — entity resolution and **ontology alignment**. Almost every competing team will do entity dedup and ignore alignment entirely. This is our differentiation, so this research must be excellent.
>
> Concretely: nine enterprise sources (Slack, Gmail, Linear, Google Drive, HubSpot, Fireflies, GitHub, Jira, Confluence) describe overlapping concepts with different schemas — a Jira "Epic", a Linear "Project", a Confluence "Initiative" and a HubSpot "Deal" may denote the same business concept. We must align them into one ontology automatically.
>
> Read the ACTUAL papers. Clone real implementations into `.research/repos/`.
>
> 1. **Highest-priority read — stable matching.** "Open Ontologies: Tool-Augmented Ontology Engineering with Stable Matching Alignment" (arXiv 2605.09184) reports that **stable 1-to-1 matching is the dominant factor**, lifting OAEI Anatomy F1 from 0.182 to 0.832 (P=0.963, R=0.733). Read it completely. Document the exact algorithm (Gale-Shapley variant?), how preferences are constructed, why it beats greedy/threshold matching, and its computational cost. **Establish whether the claim holds up and what the ablations actually show** — a result this large deserves scrutiny.
> 2. **Agent-OM** (arXiv 2312.00326) — Siamese retrieval + matching agents. Architecture and cost.
> 3. **LLMs as validators**: "Large Language Models as Oracles for Ontology Alignment" (ACL 2026, top-2 in OAEI 2025 bio-ml). Key question: can an LLM validate candidate mappings sparingly rather than generate them? That fits our budget.
> 4. **Hallucination risk**: OAEI-LLM (arXiv 2409.14038), OAEI-LLM-T (arXiv 2503.21813).
> 5. **Classical free baselines**: LogMap, AgreementMakerLight, string/structural matchers. OAEI scores and the honest gap to LLM methods.
> 6. **SSSOM** — the standard mapping format with justifications and provenance. Document the schema; emitting it is cheap credibility.
> 7. **OAEI** — tracks, metrics, and how we self-evaluate without gold mappings.
>
> **Critical adaptation question:** OAEI aligns formal OWL ontologies with class hierarchies. We align *implicit* schemas inferred from JSON records across SaaS products. Research schema matching specifically — instance-based matching, Cupid, COMA, modern learned matchers. Which literature actually applies, and how do we construct the "ontologies" to align in the first place?
>
> Deliverable: `plan/context/ontology-alignment-sota.md` — survey with OAEI numbers cited; verdict on 2026 SOTA; **a concrete recommended pipeline for our constraints** with exact algorithms and runtimes; runnable Python for the stable matching step; the SSSOM output schema; how to evaluate without gold mappings; honest failure modes.
>
> Final message: 10 lines max — the recommended pipeline and whether the stable-matching result holds up under scrutiny.

---

## Brief D — Answer harness and abstention

> Research how to build a state-of-the-art, fully TRACEABLE answer harness, and produce an implementation-ready context file.
>
> We are answering questions over an enterprise knowledge graph. Questions range from simple lookup to multi-hop reasoning to conflict resolution to **correctly recognising when the answer is not in the data**. A judge must be able to watch the system reason — the trace is a product feature, not a log.
>
> 1. **DeepSeek Harness.** Released ~31 July 2026 alongside DeepSeek V4. Open source, built on a meta-framework called **Cordis**, organised around "spatiotemporal composability" — tools, skills, sessions, sub-agents and UI as swappable plugins, plus replayable sessions and traceability. **Find the actual repository, clone it, and read the code.** Document: the plugin interface, how sessions are represented and replayed, how traces are captured and rendered, the sub-agent delegation model, the reasoning-effort controls (Non-think / Think High / Think Max). Extract concrete patterns worth adopting. Be specific about what is genuinely good design versus marketing.
> 2. **Agentic RAG / multi-hop QA.** Query decomposition, iterative retrieve-then-reason (IRCoT, Self-Ask, ReAct), plan-and-execute, self-verification. Which measurably help on HotpotQA / MuSiQue / 2WikiMultihopQA? **Cite real numbers. Which are cargo cult?** Be blunt — we cannot afford agent loops that burn tokens for no measured gain.
> 3. **Abstention — critical.** 46% of HERB questions are unanswerable by design. Research selective prediction and calibration for LLM QA; retrieval-grounded abstention (deciding from *evidence*, not model confidence); conformal prediction for QA; how benchmarks score abstention and whether wrong answers are penalised more than abstentions. **Our thesis is that structural evidence absence — no path in the graph — is a stronger abstention signal than model confidence. Find whether published work supports or contradicts this.**
> 4. **Faithfulness and attribution.** Citation generation, groundedness scoring, cheap NLI-based entailment checks with small local models. What runs locally for free?
> 5. **Trace UX.** How do the best systems visualise reasoning, and what makes a trace convincing to a human evaluator? Concretely: what should we render for a graph-traversal answer?
>
> Deliverable: `plan/context/answer-harness-sota.md` — what to adopt from DeepSeek Harness with real code references; a recommended architecture with stages, interfaces, and the **trace record schema**; the recommended abstention mechanism with the decision rule written out precisely; a token/cost budget showing a ~1,500-question run fits in $10–15, with the arithmetic and named cheap models at current prices; runnable Python skeleton for the harness loop and trace emitter; and **an honest list of techniques we should NOT use because the evidence is weak**.
>
> Final message: 10 lines max — the architecture, the abstention rule, and whether the budget arithmetic actually works.

---

## Brief E — Truth discovery *(conditional)*

> **Run this only if Phase 1 confirms HERB contains real contradictions.** If it doesn't, this research is wasted — check first.
>
> Research the state of the art in TRUTH DISCOVERY / KNOWLEDGE FUSION and produce an implementation-ready context file. The hackathon states the data contains "statements that flatly contradict each other" and that a hard problem is "figuring out which of two contradictory statements to trust." We solve this with a real algorithm, not by asking a model. **The algorithm must be essentially free** — numerical/graph computation, not bulk LLM calls.
>
> 1. **TruthFinder** (Yin, Han, Yu, SIGKDD 2007) — document the exact iterative algorithm and its update equations.
> 2. **"A Survey on Truth Discovery"** (SIGKDD Explorations 2016) — build a taxonomy: iterative, optimisation-based (CRH), probabilistic graphical models (LTM, LCA), and their assumptions.
> 3. **JMLE / UTD** — "A Joint Maximum Likelihood Estimation Framework for Truth Discovery" (IEEE TKDE) — model, objective, update rules, convergence guarantees, with the actual mathematics.
> 4. **Hierarchy-aware** — arXiv 1904.10217 and "Truth discovery on multi-dimensional properties of data sources". HERB has an explicit org hierarchy in `salesforce_team.json`; document how to exploit it for source reliability.
> 5. **Implications between claims** — CIKM 2016, using logical relationships rather than pure voting.
> 6. **Recent (2025–26)** — GNN-based truth discovery. Assess honestly whether it beats classical methods enough to justify the complexity.
>
> **Answer these adaptation questions explicitly:**
> a) Classic truth discovery assumes many sources asserting values for the same (object, attribute). Our claims come from prose and may not canonicalise cleanly. What does the literature say about claim canonicalisation and value normalisation?
> b) **Temporal validity.** Enterprise facts change legitimately — a launch date genuinely moves. That is not the same as a source being wrong. How does the literature distinguish "stale but was true" from "false"? Look at bitemporal modelling and time-aware truth discovery.
> c) **Copying / correlated sources.** HERB has three near-duplicate generations of each document, so sources are not independent and naive voting breaks. Research source dependency and copy detection (Dong et al., "Truth Discovery and Copying Detection in a Dynamic World").
> d) How can source-reliability propagation be expressed as **weighted graph traversal**, so HydraDB's path procedures do real work?
>
> Deliverable: `plan/context/truth-discovery-sota.md` — taxonomy with assumptions and cited numbers; full mathematics for the 2–3 algorithms worth considering; **a concrete recommended algorithm for our data** covering time, copying and hierarchy; runnable numpy/scipy implementation; how to evaluate with and without ground truth; honest failure modes and the assumptions most likely violated by real enterprise data.
>
> Final message: 10 lines max — the recommended algorithm and how it handles temporal change vs falsehood.
