# Research Agenda

**Read this before the plan. The plan in `plan/` is a hypothesis, not a decision.**

We wrote it from a first-hand analysis of the data plus a shallow web survey. It is coherent and evidence-backed where it cites measured numbers, but several load-bearing assumptions are **unvalidated**. This document says what we're trying to find out, why each answer matters, and what decision it changes.

**The sequence is: research → revise the plan → build.** Not the other way round.

---

## What we're building

A Hack Hydra Track 1 submission. Ingest noisy enterprise data (Salesforce HERB primarily, EnterpriseRAG-Bench secondarily), build a queryable ontology in HydraDB, and answer questions: simple lookups, multi-hop reasoning, conflict resolution, and correctly refusing when the answer isn't present.

Constraints that shape every answer: **~$10–15 total API budget**, Apple M3 / 16 GB RAM / ~12 GB free disk, two people, deadline 20 Aug 2026.

---

## The core hypothesis

> HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall — median **52** citations per question, best agentic RAG scores **32.96**. Graph traversal reaches the complete evidence set; vector search cannot rank its way there. Therefore: retrieval by ontology traversal, identity by structure, abstention by path absence, and an LLM only to phrase answers for one question type.

**What would falsify it:**
- Graph traversal can't beat BM25 on retrieval recall
- HydraDB's path procedures can't express the traversals we need, or are too slow
- The questions turn out to need semantic matching we can't do without embeddings
- Structural identity resolution doesn't actually work on this data

**Any of those means we stop and rethink, not patch.** The go/no-go gate is Phase 3 in `plan/05-PHASES.md`.

---

## Open questions

Ordered by how much they block. Each names the decision it unblocks and what a satisfying answer looks like.

### Q1 · Can HydraDB actually do this? ⛔ blocks everything

We designed against `cypher-compat.md` and the README. We have **not** read the engine source.

**Unknowns:**
- Do `algo.MSpaths` `sourceValues` / `targetValues` have a cardinality ceiling? We plan to pass lists of node values — if it caps at, say, 100, our retrieval design breaks.
- What does the returned `path` object actually contain, and how does it serialise over Bolt? We need the artifacts *on* the path, not just endpoints.
- Real ingest throughput for ~40k nodes + ~200k edges on an M3. If ingest takes six hours we've lost a day per iteration.
- Can iterative numeric propagation (truth discovery) run in-database, or must we pull edges into numpy?
- Is "does any path exist within k hops" cheap? Our abstention rule depends on it being fast.
- What are the per-request deadlines, result caps, and backpressure limits?

**Answered when:** we can write the exact Cypher for our retrieval step and know its cost, with `file:line` citations from `src/query/path_procedure.rs`.

**Brief A.** Run this first, alone.

---

### Q2 · How do you resolve identity when names carry no signal?

Measured: 530 employees, **98 distinct names**, 10 first names × 10 last names. "Hannah Taylor" is 10 different people. 98.9% of employees share a name.

This is the opposite of the textbook ER problem, and the opposite of what the hackathon brief describes. Standard record linkage — Splink on name fields, an LLM asked "same person?" — **will over-merge catastrophically**.

**Unknowns:**
- What does the *collective / graph-based* entity resolution literature actually recommend when attributes are uninformative and relational context is everything? We know this literature exists; we haven't read it.
- Is there a principled way to combine structural evidence (team, channel, thread co-occurrence) into a match score, or do we hand-roll it?
- The transitive over-merging failure mode: how do SOTA systems prevent connected-components from collapsing everything?
- Does AnyMatch (zero-shot EM, small LM) help at all here, or is it also attribute-based and therefore useless on this data?
- Is Splink worth using at all, given names are noise? If yes, on what fields?

**Answered when:** we have a defensible method with a name, a citation, and a reason it beats the obvious approach — plus a way to evidence it to a judge without labels.

**Brief B.**

---

### Q3 · What is the right ontology alignment method? ← our differentiator

The brief names two hard parts: entity resolution and **ontology alignment**. Almost everyone will skip the second. That's our opening.

**Unknowns:**
- The [stable matching paper](https://arxiv.org/html/2605.09184) claims 1-to-1 stable matching lifts OAEI Anatomy F1 from **0.182 → 0.832**, and that it dominates the choice of similarity function. **A result that large deserves scrutiny.** Does it hold up? What are the ablations? Is the baseline strawmanned?
- OAEI aligns formal OWL ontologies. We align *implicit* schemas inferred from JSON. Is the schema-matching literature (Cupid, COMA, instance-based matching) the right frame instead?
- Can an LLM be used as a sparing *validator* of candidate mappings rather than a generator? That would fit the budget.
- Is HERB's alignment problem (5 doc types, 6 artifact schemas) too easy to be impressive? Should we demonstrate on EnterpriseRAG-Bench's nine genuinely different sources instead?

**Answered when:** we know which algorithm to implement, whether the headline result is real, and which dataset to demo it on.

**Brief C.**

---

### Q4 · How do we build a traceable harness inside $10–15?

The trace is a product feature — judges must watch the system reason.

**Unknowns:**
- DeepSeek Harness (July 2026, Cordis framework, "spatiotemporal composability", replayable sessions). What's genuinely good design in there versus marketing? We've read press coverage, not code.
- Which multi-hop techniques (IRCoT, Self-Ask, ReAct) have **measured** gains, and which are cargo cult? We cannot afford agent loops that burn tokens for nothing.
- **Abstention:** is there published support for our claim that structural evidence-absence beats model confidence? Or does the literature contradict it?
- Does the budget arithmetic actually work — 238 content answers + judging, at current prices, under $15?
- What can we run locally for free to check groundedness (NLI with a small model)?

**Answered when:** we have a stage-by-stage architecture, a precise abstention rule, and cost arithmetic that survives contact with real per-token prices.

**Brief D.**

---

### Q5 · Do the contradictions actually exist? 🔍 check before researching

The brief promises "statements that flatly contradict each other." We found the *structure* that would hold them — three dated generations of each document per product, `dprox_*_final` → `latest_daix_*` → `new_daix_*`. **We have not read the contents to see whether they actually conflict or merely extend each other.**

This is a cheap check and it gates real work:
- **If they contradict** → conflict resolution is a headline feature. Run Brief E, build Phase 6.
- **If they don't** → demonstrate on EnterpriseRAG-Bench, or cut the feature and say so. **Do not manufacture contradictions to demo against.**

**Do this check first — it's an afternoon of reading diffs, and it decides whether Brief E is worth running at all.**

**Brief E**, conditional.

---

### Q6 · What does the benchmark actually score?

We know the shape of the ground truth. We have **not** read `HERB/code/evaluate.py`.

**Unknowns:**
- Exact match, F1, or LLM judge — per question type?
- Is there a penalty for answering an unanswerable question, or only credit for abstaining?
- What input format does the harness expect, so our numbers are comparable to the paper's 32.96?
- Same questions for EnterpriseRAG-Bench's harness and leaderboard.

**Answered when:** we can produce a number directly comparable to the published baseline and say exactly what it measures.

**No brief — this is 30 minutes of reading `code/evaluate.py`. Do it early.** Everything we claim depends on the metric being right.

---

### Q7 · Do `pr` questions need GitHub identity linking?

4,590 `EMP_*` GitHub logins with **no mapping to `eid_*` anywhere** in the metadata, and PR links point at `github.com/apache/kafka/...` — anonymised real PRs, probably a separate population from the 530 employees.

Sampled `pr` questions ask about PR *content*, not identity. **But we sampled two of 167.**

**Answered when:** all 167 `pr` questions have been checked. If any require `EMP_*` → `eid_*` linking, that's a significant unplanned workstream. Cheap to check, expensive to discover late.

---

## What to do when the research lands

**Do not just start building.** Revise the plan first:

1. **Re-read `plan/01-THESIS.md`** against Q1's findings. If HydraDB can't express our traversals, the thesis needs rewriting, not the code.
2. **Rewrite `plan/03-ARCHITECTURE.md` §3** with the real ER method from Q2. What's there now is our own reasoning, not the literature's.
3. **Fill in `plan/03-ARCHITECTURE.md` §6** with the chosen alignment algorithm from Q3.
4. **Revise `plan/05-PHASES.md`** — cut Phase 6 if Q5 says there are no contradictions; add a phase if Q7 says PR linking is needed.
5. **Update `plan/04-TECH-STACK.md`** with anything the research says we need and don't have.
6. **Then** start Phase 0.

Write the revisions as edits to the existing docs, not as new files. One source of truth.

---

## The briefs

Detailed prompts for Q1–Q5 are in **`plan/06-RESEARCH-BRIEFS.md`** — copy them verbatim.

> ⚠️ **Max 5 concurrent agents. Sub-agents forbidden.** A previous run launched 6 agents that each spawned 2–3 helpers, hit 15 concurrent, and the session was rate-limited to death with nothing produced. Include this line in every prompt: `Do NOT spawn sub-agents. Do this work yourself.`

**Suggested order:**

| Order | Task | Why |
|---|---|---|
| 1 | Q6 — read `evaluate.py` | 30 min, unblocks all measurement |
| 2 | Q5 — check for real contradictions | an afternoon, decides whether Brief E runs |
| 3 | Q7 — audit the 167 `pr` questions | cheap now, expensive later |
| 4 | **Brief A** (Q1) — alone | blocks Phases 0–3 |
| 5 | Briefs B + C (Q2, Q3) in parallel | the two hard parts |
| 6 | Brief D (Q4) | harness design |
| 7 | Brief E (Q5) — only if step 2 says yes | conditional |

Steps 1–3 need no agents at all. Do them yourself first — they're the cheapest information in the project.

## What good research looks like here

- Real papers read, not abstracts skimmed. Real source code, not READMEs.
- Every claim cited — `file:line` for code, a link for papers.
- Inference labelled as inference.
- A **recommendation**, not a survey. We need to decide, not to be informed.
- Honest about what the method costs and where it fails.
- **Says when the plan is wrong.** That's the most valuable thing research can return here.
