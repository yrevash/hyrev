# START HERE

**This is the entry point. If you are an agent, read this file first, then go where it sends you.**

Project: a Hack Hydra Track 1 submission — turn noisy enterprise data into a queryable ontology in HydraDB and answer questions over it. Deadline **20 Aug 2026, 11:59 PM PT**.

---

## ⚠️ Agent budget — read this before spawning anything

**Hard cap: 5 concurrent agents. Never more.**

**Sub-agents are forbidden.** If you are an agent launched from this file, you do the work yourself. Do not delegate, do not fan out, do not spawn helpers. A previous run launched 6 agents which each spawned 2–3 of their own, hit 15 concurrent, and the entire session was rate-limited to death with zero output produced.

If a task feels too big for one agent, it is scoped wrong — say so and stop, rather than splitting it yourself.

---

## Step 1 — Always read these three, in order

1. **`plan/AGENT-BRIEF.md`** — engineering standards. Non-negotiable. Verify everything, no patch work, escalate when the spec is wrong.
2. **`RESEARCH.md`** — the research agenda: the open questions, and **which parts of the plan are unvalidated hypothesis**. The plan is not settled; research comes first.
3. **`plan/README.md`** — the index and reading order.

## Step 2 — Find your mode

### Mode A · Research
Start from **`RESEARCH.md`** — it explains *why* each question matters and what decision it changes. Then take your brief from **`plan/06-RESEARCH-BRIEFS.md`**.

- Read your brief there **verbatim** — A, B, C, D, or E.
- Your job is to return a **recommendation**, not a survey. And to say plainly when the plan is wrong — that is the most valuable thing you can return.
- Read **`plan/context/herb-data-analysis.md`** before recommending anything. It contains measured findings that overturn the obvious approach.
- Write your output to the exact path named in your brief, under `plan/context/`.
- Read real papers and real source code. Cite file paths and line numbers. Label inference as inference.
- A plausible summary with no citations is a **failed** brief.

### Mode B · Implementation
You were given a phase from **`plan/05-PHASES.md`**.

Before writing code, read:
- `plan/03-ARCHITECTURE.md` — the ontology, query pipeline, trace model
- `plan/04-TECH-STACK.md` — tool choices, the ban list, HydraDB's Cypher restrictions
- `plan/context/herb-data-analysis.md` — the data, measured
- `plan/context/hydradb-capabilities.md` — **if it exists.** If it doesn't, Brief A hasn't run yet, and Phases 0–3 are blocked. Say so and stop.

Then work your phase and **run its acceptance criteria**. Paste the real output.

### Mode C · Not sure
Read `plan/README.md` §"Order of work" and ask which phase or brief you're on. Do not guess and start building.

---

## Step 3 — The rules that override everything

1. **Zero LLM calls** in ingest, entity resolution, alignment, traversal, or abstention. Total project API budget is **$10–15**. If your design needs a model in those stages, it's the wrong design — escalate, don't spend.
2. **Retrieval runs inside HydraDB** via `algo.MSpaths`. If it becomes a Python loop over `MATCH` results, the graph-native claim is dead.
3. **Every answer carries evidence and a full trace.** The trace is a product feature, not a log.
4. **Abstention is structural** — no path to evidence means abstain. Never a confidence threshold on a model score.
5. **Identity is never resolved by name similarity.** 530 employees share 98 names; "Hannah Taylor" is 10 different people. String matching provably over-merges here.

## Step 4 — Definition of done

- Acceptance criteria ran, and you pasted the actual output
- No silent failures, no stubs left unflagged
- You stated explicitly what you did *not* do and what is still weak
- You reported the biggest risk in what you built

Never report a phase as done that isn't. It costs the team hours and it is the most damaging thing you can do here.

---

## Current state

| | |
|---|---|
| Repo | https://github.com/yrevash/hyrev |
| Plan | ✅ complete — `plan/` |
| HERB analysis | ✅ complete — `plan/context/herb-data-analysis.md` |
| Research briefs A–E | ⏳ **written, not yet run** — outputs go to `plan/context/` |
| Code | ⏳ nothing written yet. Phase 0 is next. |

**Recommended first move:** run **Brief A** (HydraDB capabilities) alone. It blocks Phases 0–3. Then Briefs B and C in parallel with Phase 0–1 implementation.

## The thesis, in one line

> HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall — median **52** citations per question, and the best agentic RAG scores **32.96**. A graph walks to the complete evidence set; vector search cannot rank its way there.

Full argument and evidence: `plan/01-THESIS.md`.
