# START HERE

**Entry point. If you are an agent, read this file first, then follow the stage you're in.**

Project: a Hack Hydra Track 1 submission — turn noisy enterprise data into a queryable ontology in HydraDB and answer questions over it. Deadline **20 Aug 2026, 11:59 PM PT**.

---

## ⚠️ Before you spawn anything

**Hard cap: 5 concurrent agents. Sub-agents are forbidden.**

If you were launched from this file, you do the work yourself. No delegating, no fanning out, no helpers. A previous run launched 6 agents that each spawned 2–3 of their own, hit 15 concurrent, and the whole session was rate-limited to death having produced **nothing**.

Put this line in every agent prompt: `Do NOT spawn sub-agents. Do this work yourself.`

If a task feels too big for one agent, it is scoped wrong. Say so and stop.

---

## Always read first

1. **`plan/AGENT-BRIEF.md`** — engineering standards. Non-negotiable.
2. **`RESEARCH.md`** — the open questions, and which parts of the plan are unvalidated hypothesis.

---

# The sequence

Five stages, in order. **Do not skip ahead.** Each stage's output is the next stage's input.

```
STAGE 0  cheap checks        no agents, ~half a day
STAGE 1  research            5 agents max
STAGE 2  write the FINAL plan   1 agent
STAGE 3  implement           1–3 agents, phase by phase
STAGE 4  submit              1 agent
```

---

## STAGE 0 · Cheap checks — do these yourself, no agents

The three cheapest pieces of information in the project. Each is under a day and each can invalidate work we'd otherwise pay for.

| # | Task | Why it's first |
|---|---|---|
| **0.1** | Read `.research/repos/HERB/code/evaluate.py`. Determine exactly how answers are scored per question type — exact match, F1, or LLM judge — and whether wrong answers are penalised more than abstentions. | Every number we claim depends on the metric being right. ~30 min. |
| **0.2** | Diff the three document generations per product (`dprox_*_final` → `latest_daix_*` → `new_daix_*`). **Do their contents actually contradict, or merely extend?** | Decides whether conflict resolution is a real feature or must be cut. Gates Brief E entirely. |
| **0.3** | Check all **167** `pr` questions for whether any require `EMP_*` → `eid_*` identity linking. We sampled 2 of 167. | If they do, that's an unplanned workstream. Cheap now, expensive to find in Phase 4. |

**Output:** append findings to `plan/context/herb-data-analysis.md` §8 as answers, with the commands you ran.

**Gate:** do not start Stage 1 until all three are answered. If 0.2 finds no contradictions, **skip Brief E** in Stage 1.

---

## STAGE 1 · Research — max 5 agents, one brief each

Read **`RESEARCH.md`** for why each question matters and what decision it changes. Then take briefs verbatim from **`plan/06-RESEARCH-BRIEFS.md`**.

**Order:**

| Step | Brief | Question | Note |
|---|---|---|---|
| 1 | **A** — HydraDB capabilities | Q1 | **Run alone, first.** Blocks all implementation. |
| 2 | **B** + **C** in parallel | Q2, Q3 | Entity resolution + ontology alignment — the two hard parts |
| 3 | **D** | Q4 | Answer harness and abstention |
| 4 | **E** | Q5 | **Only if Stage 0.2 found real contradictions** |

**Every brief must return:**
- Real papers read and real source code inspected — not abstracts and READMEs
- Every claim cited: `file:line` for code, a link for papers
- Inference explicitly labelled as inference
- **A recommendation, not a survey.** We need to decide, not to be informed.
- **A verdict on whether the plan is wrong.** That is the most valuable thing a brief can return.

**Output:** each brief writes its own file into `plan/context/` — the exact path is named in the brief.

**Gate:** Stage 2 needs A, B, C, D complete (E only if applicable).

---

## STAGE 2 · Write the final plan — 1 agent

The docs in `plan/` were written **before** the research. They are a coherent hypothesis, not a decision. Now reconcile them with what was actually found.

**Task:** read all of `plan/context/`, then revise:

| Doc | What to revise |
|---|---|
| `plan/01-THESIS.md` | Does the thesis survive Brief A? If HydraDB can't express our traversals, rewrite the thesis — don't patch the code later. |
| `plan/03-ARCHITECTURE.md` §3 | Replace the entity-resolution design with the real method from Brief B. What's there now is our own reasoning, not the literature's. |
| `plan/03-ARCHITECTURE.md` §6 | Fill in the actual alignment algorithm from Brief C. |
| `plan/03-ARCHITECTURE.md` §7 | Keep, revise, or **delete** based on Stage 0.2 and Brief E. |
| `plan/03-ARCHITECTURE.md` §4–5 | Update the query pipeline and trace model from Brief D. |
| `plan/04-TECH-STACK.md` | Add anything the research says we need. Remove anything it says we don't. |
| `plan/05-PHASES.md` | Cut Phase 6 if there are no contradictions. Add a phase if Stage 0.3 found PR linking is needed. Re-check every acceptance threshold against what Brief A says is achievable. |

**Rules:**
- **Edit the existing docs. Do not create parallel "final" versions.** One source of truth.
- Where research contradicted the plan, say so explicitly in the doc — a short note, so the next reader knows the reasoning changed and why.
- Where research was inconclusive, mark the assumption as unvalidated rather than quietly promoting it to fact.

**Output:** revised `plan/`, plus a summary of every change and its justification.

**Gate:** implementation does not start until this is done. Building against a stale plan is how four days get wasted.

---

## STAGE 3 · Implement — phase by phase

Follow **`plan/05-PHASES.md`**, now revised. Phases 0–3 are sequential; 4–7 can parallelise once 3 passes.

Before writing any code, read:
- `plan/03-ARCHITECTURE.md` — ontology, query pipeline, trace model
- `plan/04-TECH-STACK.md` — tool choices, ban list, HydraDB's Cypher restrictions
- `plan/context/hydradb-capabilities.md` — from Brief A
- `plan/context/herb-data-analysis.md` — the data, measured

**Every phase ends by running its acceptance criteria and pasting the real output.** A phase reported as done that isn't is the most damaging thing you can do here.

### 🚦 The gate that matters — Phase 3

**Retrieval recall ≥ 0.85 on the dev subset, and clearly above BM25.**

If it fails, **stop and escalate to the humans.** Do not build a frontend over retrieval that doesn't work. The thesis is falsifiable by design, and this is where it gets tested.

If recall comes out near 1.0, that's a bug, not a triumph — check you aren't returning every artifact in the product. Always report precision alongside recall.

---

## STAGE 4 · Submit

`plan/05-PHASES.md` Phase 8. **Start this early — not in the last hours.**

Three mandatory pieces: public repo with an OSS licence, a ≤3-minute demo video, and the submission form. Verify every disqualifier in `plan/00-HACKATHON-CONTEXT.md` §5.

---

# Rules that override everything

1. **Zero LLM calls** in ingest, entity resolution, alignment, traversal, or abstention. Total project API budget is **$10–15**. If a design needs a model in those stages, it's the wrong design — escalate, don't spend.
2. **Retrieval runs inside HydraDB** via `algo.MSpaths`. If it becomes a Python loop over `MATCH` results, the graph-native claim is dead and so is the submission.
3. **Every answer carries evidence and a full trace.** The trace is a product feature, not a log.
4. **Abstention is structural** — no path to evidence means abstain. Never a confidence threshold on a model score.
5. **Identity is never resolved by name similarity.** 530 employees share 98 names; "Hannah Taylor" is 10 different people. String matching provably over-merges here.

# Definition of done

- Acceptance criteria ran, and you pasted the actual output
- No silent failures, no stubs left unflagged
- You stated explicitly what you did *not* do and what is still weak
- You named the biggest risk in what you built

---

# Current state

| | |
|---|---|
| Repo | https://github.com/yrevash/hyrev |
| Plan (hypothesis) | ✅ written — `plan/` |
| HERB analysis | ✅ complete — `plan/context/herb-data-analysis.md` |
| **Stage 0** | ✅ **complete, 17 Aug 2026** — all three answered in `herb-data-analysis.md` §8, scripts in `scripts/stage0/` |
| Stage 1 research | ⏳ **← you are here.** Run **A alone first**, then **B + C**, then **D**. **E is CUT** (0.2 found no contradictions). |
| Stage 2 final plan | ⏳ blocked on Stage 1 |
| Stage 3 code | ⏳ nothing written |

**Next action: Stage 1, Brief A (HydraDB capabilities), run alone.** Take it verbatim from
`plan/06-RESEARCH-BRIEFS.md`. One agent. Put `Do NOT spawn sub-agents. Do this work yourself.`
in its prompt.

**Carry these Stage 0 results into every brief — they change the briefs' premises:**

1. **Brief E is cut.** Document generations extend and supersede; they do not contradict, and no
   question is scored on resolving a conflict. Architecture §7 and Phase 6 get deleted in Stage 2.
2. **HERB publishes no retrieval metric at all** — `citations` is never scored anywhere in its
   code, and 32.96 is an *answer* score. Our recall number is our own definition, so the Phase 3
   "beat BM25" clause is the only baseline that exists. Brief D must not assume otherwise.
3. **Abstaining on an answerable question scores 0 — worse than a bad guess**, and the answerable
   and unanswerable sets are scored by different metrics in different files. Structural abstention
   must fire only on a genuinely empty evidence set. Brief D's abstention design depends on this.
4. **19.4% of the benchmark (293 questions) is answerable iff a `role → commented-on → document`
   edge exists.** Cleanest proof of the graph thesis in the dataset; Brief C and Stage 2 should
   treat it as a headline capability, not a footnote.
5. **No `EMP_*` → `eid_*` linking is needed** (all 167 `pr` questions checked). Brief B should not
   spend any of its budget there.
6. **`participants` / `user` / `reviews` are native JSON**, not stringified literals — the old
   claim in §5 was wrong and is corrected. No `ast.literal_eval` in the ingest path.

## The thesis, in one line

> HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall — median **52** citations per question, and the best agentic RAG scores **32.96**. A graph walks to the complete evidence set; vector search cannot rank its way there.

Full argument and evidence: `plan/01-THESIS.md`. What's still unproven: `RESEARCH.md`.
