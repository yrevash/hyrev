# Implementation Phases

Each phase has a goal, tasks, and **acceptance criteria you must run and paste the output of**. A phase is not done until its criteria pass. See `AGENT-BRIEF.md` for what "done" means.

Phases 0–3 are sequential. 4–6 can run in parallel once 3 passes. 7 can start after 3.

---

## Phase 0 — Foundation

**Goal:** HydraDB running and proven, project skeleton in place.

**Tasks**
1. Start HydraDB via the Docker recipe in `02-SETUP-AND-SOURCES.md`.
2. Round-trip a write and read over **both** HTTP and the Bolt Python driver.
3. `uv init`, project layout per `04-TECH-STACK.md`, `justfile` with `just up`, `just ingest`, `just eval`, `just dev`.
4. Add `LICENSE` (MIT or Apache-2.0) and the attribution block from `00-HACKATHON-CONTEXT.md` §6.
5. Write `src/hyrev/db.py`: a thin connection helper. Thin means a driver session and a `run(cypher, **params)`. Not an abstraction layer.

**Acceptance**
- [ ] `curl` write + read returns `{"type":"vertex_id","value":2}`
- [ ] Python: `neo4j` driver connects over Bolt, writes and reads the same node
- [ ] A batched `UNWIND $rows` write of 1,000 dummy nodes succeeds; report wall-clock
- [ ] `LICENSE` present and committed

**Report:** measured write throughput for the 1,000-node batch. This sets the ingest budget.

---

## Phase 1 — Ingest

**Goal:** all of HERB in HydraDB as the ontology in `03-ARCHITECTURE.md` §2. **Zero LLM calls.**

**Tasks**
1. `ingest/ids.py` — deterministic string→int map, sorted by `(label, natural_key)`, persisted to `data/id_map.json`. Sequential counter, **never a hash**.
2. `ingest/herb.py` — parse metadata + all 30 product files into entity and edge records.
   - `participants`, `user`, `reviews` are **stringified Python literals** → `ast.literal_eval`, not `json.loads`.
   - Slack: node per message; `ThreadReplies` become `REPLY_TO` edges; `@'eid_*'` in text becomes `MENTIONED_IN`.
   - Releases: derive per product from document id prefixes + dates; assign `generation` and `label` (`previous`/`current`/`latest`) by date order.
   - Channels: parse `kind` and `slug` from the name (`bug-iansmith-TrendForce` → kind `bug`, slug `iansmith`, product `TrendForce`).
3. `ingest/load.py` — batched `UNWIND` writes. Tune batch size against Phase 0's measurement.
4. **Verify the contradiction claim.** Diff the three generations of the same `(product, doctype)` document. Do their contents actually contradict, or merely extend? **Report honestly either way** — this decides whether Phase 6 runs on HERB or on ERB.

**Acceptance**
- [ ] Node counts match: 530 Person, 120 Customer, 30 Product, 38,600 Artifact
- [ ] `MATCH (n:Artifact) RETURN count(*)` returns 38,600
- [ ] Every artifact has ≥1 `ABOUT_PRODUCT` edge — zero orphans
- [ ] Spot-check 10 random artifacts against the source JSON, field by field
- [ ] Re-running ingest from scratch produces an identical `id_map.json` (determinism)
- [ ] **Zero LLM calls.** State this explicitly.
- [ ] Total ingest wall-clock reported

**Report:** node/edge counts by type; ingest time; the contradiction finding with evidence.

---

## Phase 2 — Entity resolution

**Goal:** structural ER, plus the ablation that proves string matching fails. See `03-ARCHITECTURE.md` §3.

**Tasks**
1. `resolve/channels.py` — channel slug → eid by intersecting name candidates with the product team roster. Where >1 survives, rank by activity. Where 0, **report, never guess**.
2. `resolve/transcripts.py` — attendee names in transcript text → eids using `participants` as the candidate set.
3. `resolve/versions.py` — `SUPERSEDES` chains per `(product, doctype)`.
4. `resolve/ablation.py` — **the demo.** Mask `participants` on all 321 transcripts, resolve names from text by (a) string matching alone and (b) structural intersection, and compare against the masked truth. This is a real ER evaluation with zero labelling cost.
5. Confirm across all **167** `pr` questions whether any require `EMP_*` → `eid_*` linking. Report. Do not guess a mapping.

**Acceptance**
- [ ] Every channel slug resolves to exactly one eid, or is explicitly reported unresolved with a reason
- [ ] Ablation results table: accuracy for string-only vs structural, with n
- [ ] **String-only accuracy must be visibly poor.** If it isn't, the analysis in `context/herb-data-analysis.md` §4 is wrong — stop and report.
- [ ] `SUPERSEDES` chains exist for every `(product, doctype)` with >1 generation
- [ ] Zero LLM calls
- [ ] Verdict on `EMP_*` linking, with the count of affected questions

**Report:** the ablation table. This is going in the demo video.

---

## Phase 3 — Retrieval ⚠️ THE CRITICAL PHASE

**Goal:** beat the published bottleneck. Everything else depends on this.

**Tasks**
1. `query/scope.py` — question → slots by gazetteer matching over closed vocabularies (`03-ARCHITECTURE.md` §4.1). Deterministic, no model, no embeddings.
2. `query/traverse.py` — `algo.MSpaths` from seeds. Tune `relTypes`, `maxLen`, `pathCount`, `resultLimit`.
3. `eval/retrieval.py` — recall / precision / F1 against `citations`. Pure set comparison, $0.
4. Build a **BM25 baseline** for comparison. We must be able to say "graph traversal beats lexical retrieval by X".
5. Iterate on a **fixed 200-question dev subset**. Record the subset ids. Never tune on the full set and report the same number.

**Acceptance**
- [ ] Retrieval recall reported on the dev subset, with n and the subset definition
- [ ] BM25 baseline reported on the identical subset
- [ ] **Gate: recall ≥ 0.85 on the dev subset, and clearly above BM25.** Median citation count is 52 — recall is the whole game.
- [ ] Per-question-type breakdown (person / content / company / pr / url)
- [ ] p50 and p95 traversal latency
- [ ] The actual Cypher, captured in traces

### 🚦 GO / NO-GO GATE

**If recall cannot be pushed above ~0.85 and above BM25, the thesis is wrong.** Stop. Report the numbers and escalate to the humans. Do not proceed to build a frontend over retrieval that doesn't work.

If recall is suspiciously near 1.0, check that traversal isn't simply returning every artifact in the product. Report precision alongside recall, always.

---

## Phase 4 — Answers and abstention

**Goal:** answers for all five question types; structural abstention on the 699.

**Tasks**
1. `query/answer.py` — graph answers for person/pr/url/company (**577 questions, no LLM**); one LLM call per `content` question (238).
2. `query/abstain.py` — the three-condition rule from `03-ARCHITECTURE.md` §4.6. Emit the reason, not just the refusal.
3. `eval/answers.py` — exact-set match, $0.
4. `eval/abstention.py` — classification on the 699, $0.
5. `eval/content.py` — LLM judge for the 238. **Read HERB's `code/evaluate.py` first** so our numbers are comparable to the paper's.
6. `query/trace.py` — trace records per `03-ARCHITECTURE.md` §5.

**Acceptance**
- [ ] Exact-set accuracy on person/pr/url/company, per type, with n
- [ ] Abstention: precision, recall, and false-answer rate on the 699
- [ ] Confirmed: 577 questions ran with `llm_calls == 0`
- [ ] Total spend reported in dollars, from the traces
- [ ] Every answer carries evidence ids and a complete trace

**Report:** the results table we will put in the README, versus the paper's 32.96.

---

## Phase 5 — Ontology alignment

**Goal:** the half of the brief everyone else skips. See `03-ARCHITECTURE.md` §6.

**Tasks**
1. `align/stable.py` — Gale–Shapley stable 1-to-1 matching over field correspondences. Preferences from name similarity + type agreement + value-distribution overlap. Read [arXiv 2605.09184](https://arxiv.org/html/2605.09184) first.
2. Validate against the hand-written alignment table in `03-ARCHITECTURE.md` §6.
3. `align/sssom.py` — emit SSSOM with provenance and justification.
4. If time allows, run it on EnterpriseRAG-Bench's nine schemas — the stronger demo.

**Acceptance**
- [ ] Algorithmic alignment recovers the hand-written HERB mapping; disagreements explained
- [ ] Valid SSSOM output
- [ ] Ablation: stable matching vs greedy threshold matching, showing the difference
- [ ] Zero LLM calls

**Honesty requirement:** HERB's five doc types are not a hard alignment problem. Do not overclaim. Correct framing: "recovers the correct mapping on HERB, scales to ERB's nine sources."

---

## Phase 6 — Conflict resolution *(conditional)*

**Runs only if Phase 1 found real contradictions.** If it didn't, either demonstrate on EnterpriseRAG-Bench or cut the phase and say so. **Never manufacture contradictions to demo against.**

**Tasks**
1. `truth/discovery.py` — TruthFinder or JMLE over the claim↔source bipartite graph. numpy, iterative, free.
2. Weight by generation (`SUPERSEDES`), recency, and author authority walked from `REPORTS_TO`.
3. Model validity intervals. **A launch date moving is temporal change, not falsehood** — do not mark superseded facts wrong.
4. Handle correlated sources: near-duplicate generations are not independent votes.

**Acceptance**
- [ ] Convergence demonstrated (iteration count, delta curve)
- [ ] At least one real resolved contradiction, end to end, with full provenance
- [ ] Temporal change and falsehood are distinguished, with an example of each
- [ ] Zero LLM calls in the algorithm

---

## Phase 7 — Product

**Goal:** "product completeness and usability" is a scored criterion. A notebook loses.

**Tasks**
1. `api/main.py` — FastAPI: `POST /ask`, `GET /trace/{id}`, `GET /ontology/subgraph`.
2. `web/` — Next.js:
   - **Ask** — question in, answer + evidence out
   - **Trace** — the walk: scope → seed → traverse → filter → answer, with the real Cypher shown
   - **Ontology explorer** — Cytoscape.js, the actual traversal path
   - **ER ablation** — the 10 Hannah Taylors, side by side
3. Make abstention *visible*: when we refuse, render the empty traversal and the reason.

**Acceptance**
- [ ] Ask a question in the browser, get an answer with evidence
- [ ] The trace page shows the real Cypher that ran
- [ ] An unanswerable question renders the refusal with its reason
- [ ] Runs from a clean clone following only the README
- [ ] Loads and is legible on a projector

---

## Phase 8 — Submission

**Deadline: 20 Aug 2026, 11:59 PM PT.** Start this early; do not leave it to the last hours.

**Tasks**
1. **README** — the judged artifact. Problem, approach, **how HydraDB is used and what breaks without it**, setup, results table, attribution, license.
2. **Demo video, ≤3 min** — the three moments from `01-THESIS.md`: the 10 Hannah Taylors; the correct refusal; the why-trace. Then the results table.
3. **Submission form** — https://forms.gle/WEwqEmmN7Bkp4HyJ6
4. Verify every disqualifier from `00-HACKATHON-CONTEXT.md` §5.

**Acceptance**
- [ ] Repo public, LICENSE present, no commits before 12 Aug 2026
- [ ] A stranger can run it from the README on a clean machine
- [ ] Video ≤3:00, publicly viewable with no access request
- [ ] Every dataset and library attributed
- [ ] All results in the README are reproducible from committed configs in `results/`

---

## Summary of gates

| Gate | Condition | If it fails |
|---|---|---|
| Phase 1 | 38,600 artifacts loaded, deterministic ids | Fix before proceeding — everything reads this graph |
| Phase 2 | String-only ER visibly worse than structural | The data analysis is wrong; stop and re-examine |
| **Phase 3** | **Recall ≥ 0.85 and > BM25** | **Thesis is wrong. Stop. Escalate.** |
| Phase 4 | 577 questions with zero LLM calls | Cost model is broken; re-examine the answer path |
| Phase 8 | Every disqualifier checked | Everything else is worthless |
