# Implementation Phases

Each phase has a goal, tasks, and **acceptance criteria you must run and paste the output of**.
A phase is not done until its criteria pass. See `AGENT-BRIEF.md` for what "done" means.

Phases 0–3 are sequential. 4, 5 and 7 can run in parallel once 3 passes.

> **Status: revised 17 Aug 2026, Stage 2.** Every acceptance threshold has been re-checked
> against what Brief A measured on a live node, so the numbers below are *expectations with a
> provenance*, not guesses. **Phase 6 is deleted** (§ at the end records why). Changed items are
> marked **[revised]**.

---

## Phase 0 — Foundation

**Goal:** HydraDB running **with MinIO and the indexer**, proven by a round-trip, project
skeleton in place.

**Tasks**
1. Start MinIO + HydraDB via the recipe in `02-SETUP-AND-SOURCES.md` §3. **Not
   `CLOUD_PROVIDER=local`** — it permanently breaks writes to any cell the indexer has touched.
2. Round-trip a write and read over **both** HTTP and the Bolt Python driver. Bolt has **no
   explicit transactions** — `session.run(...)` auto-commit only.
3. `uv venv --python 3.12`, project layout per `04-TECH-STACK.md`, `justfile` with `just up`,
   `just ingest`, `just index`, `just eval`, `just dev`.
4. Add `LICENSE` (MIT or Apache-2.0) and the attribution block from `00-HACKATHON-CONTEXT.md` §6.
5. Write `src/hyrev/db.py`: a thin connection helper — a session and `run(cypher, **params)`,
   plus the NDJSON reader from `hydradb-capabilities.md` §5.3. Not an abstraction layer.

**Acceptance**
- [ ] `curl` write + read returns `{"type":"vertex_id","value":2}`
- [ ] Python: `neo4j` driver (6.2.0) connects over Bolt, writes and reads the same node
- [ ] **[revised]** A batched `UNWIND $rows` write of **1,024** rows succeeds (1,024 is the
      server's hard cap — 2,000 is rejected with `client_query_batch_items … exceeds limit 1024`).
      Report wall-clock. **Expect ~20 ms/batch, ~50,000 rows/s single-writer**; if you are an
      order of magnitude below that, stop and find out why before ingesting.
- [ ] The two-pass label upsert works: `SET n:Person, n.eid = …` then `SET n:Node`.
      (A single `SET n:Node, n:Person, …` returns **400** — exactly one SET label.)
- [ ] `docker logs hydradb-indexer | grep -c 'index cycle failed'` → **0**
- [ ] `LICENSE` present and committed

**Report:** measured write throughput. This sets the ingest budget.

---

## Phase 1 — Ingest

**Goal:** all of HERB in HydraDB as the ontology in `03-ARCHITECTURE.md` §2, then indexed.
**Zero LLM calls.**

**Tasks**
1. `ingest/ids.py` — deterministic string→int map, sorted by `(label, natural_key)`, persisted
   to `data/id_map.json`. Sequential counter, **never a hash**.
2. `ingest/herb.py` — parse metadata + all 30 product files into entity and edge records.
   - **[revised] `participants`, `user`, `reviews` are native JSON.** Measured: `list` 321/321,
     `dict` 3562/3562, `list` 3562/3562. **`json.loads` is sufficient. No `ast.literal_eval`
     anywhere.**
   - **[revised] No `REPLY_TO`.** `ThreadReplies` is empty in 0/33,632 records. Build
     **`IN_THREAD`** instead: group Slack by `(channelID, date)` from the message id, order by
     `seq`.
   - **[revised] `MENTIONED_IN` uses the unanchored regex** `eid_[0-9a-f]{8}`, never
     `@`-anchored, and **never a name**.
   - `DISCUSSES`: a Slack message whose text contains `/archives/docs/<slug>` where
     `slug == documents[].id` (exact in 93/93 checked). `COMMENTED_ON`: the author of each
     message in that thread → the Document.
   - Releases: derive per product from document id prefixes + dates; assign `generation` and
     `label` **by date order, never by prefix** (`latest_daix_*` is *older* than `new_daix_*`).
   - Channels: parse `kind` and `slug` from the name (`bug-iansmith-TrendForce`).
   - Precompute the properties HydraDB cannot match at query time: `Url.netloc`, `Url.path`,
     `Url.is_external_demo`, `PR.repo_org`, `PR.is_salesforce`, `Slack.doc_slug`.
3. `ingest/load.py` — batched `UNWIND` writes, batch 1024, two passes per node type, `MERGE`
   (never `CREATE`) for edges so a re-run does not create parallel relationships.
4. Run `graph-indexer` and confirm generations were published **before** measuring any query.
5. **[revised] Close the `COMMENTED_ON` boundary question.** Stage 2 measured that all 186 cited
   groups are contiguous runs starting at the group's first message, but the run **ends before
   the group ends in 132/186**, and **93 of 186 cited groups contain no doc-link seed**. Find the
   real rule, or report the recall the simple rule achieves. Do not guess.

> **[revised] Deleted from this phase:** "verify the contradiction claim". Stage 0.2 already
> answered it over the full corpus — generations extend and supersede, and no question is scored
> on resolving a conflict (`03-ARCHITECTURE.md` §7).

**Acceptance**
- [ ] Node counts match: **530** Person, **10** Role, **120** Customer, **30** Product,
      **302** Channel, **38,600** Artifact
- [ ] `MATCH (n:Artifact) RETURN count(*)` returns 38,600
- [ ] Every artifact has ≥1 `ABOUT_PRODUCT` edge — zero orphans
- [ ] **Assert `len(bare_eid_mentions) == 20`.** This is the tripwire that stops anyone
      narrowing the mention regex later; anchoring on `@` loses 20 answer eids across 10
      questions, **silently**
- [ ] Zero `REPLY_TO` edges exist, and the type appears in no `relTypes` list
- [ ] `DISCUSSES` slug resolves to a real `documents[].id` in **100%** of the 299 doc-link
      messages, or every failure is listed
- [ ] Spot-check 10 random artifacts against the source JSON, field by field
- [ ] Re-running ingest from scratch produces an identical `id_map.json` (determinism)
- [ ] `graph-indexer`: ≥1 `index generation published` per edge type, **0** `index cycle failed`
- [ ] **Zero LLM calls.** State this explicitly.
- [ ] **[revised]** Total ingest wall-clock reported. **Expect ≈24 s** for a graph of this shape
      (Brief A loaded 39,485 nodes + 166,667 edges in 2 s + 22 s). If it takes minutes,
      something is wrong — probably batch size or a per-row round trip.

**Report:** node/edge counts by type; ingest time; indexer generation count; the `COMMENTED_ON`
rule you found and its recall against the 1,206 known citations.

---

## Phase 2 — Identity extraction **[revised: was "Entity resolution"]**

**Goal:** every actor edge in the graph, by field read. Plus the masked-label ablation as a
**robustness demonstration and regression test** — not a pipeline stage. See
`03-ARCHITECTURE.md` §3.

> **[revised] Why the name changed.** Brief B measured that HERB contains no entity-matching and
> no entity-linking problem: 0 of 1,514 questions name a person, and **1053/1053** ground-truth
> person eids sit in a structured actor field of a cited artifact. **Build no matcher, no
> blocker, no linkage model, no clustering step.** The old Phase 2 spent its budget on the wrong
> problem. The real risk is precision in the *filter* (Phase 3/4), where mean 16.0 reachable
> candidates must be cut to mean 4.0 correct.

**Tasks**
1. `resolve/actors.py` — the six structured channels (slack `userId`, `eid_` literals in slack
   text, document `author`, transcript `participants[]`, PR `user.login`, PR
   `reviews[].user.login`). Runtime ≈1.0 s over all 38,600 artifacts.
2. `repair_userid` — the 22 malformed slack `userId`s (4 quote-wrapped, 18 missing a hex char).
   **Raise unless exactly one candidate survives. Never guess.**
3. `resolve/channels.py` — `OWNS_CHANNEL` from the `@eid_… created this channel` notice.
4. `resolve/versions.py` — `SUPERSEDES` chains per `(product, doctype)`, ordered by **date**.
5. `resolve/ablation.py` — mask the creator notice on the 232 name-bearing channels and score
   name-only / +team / +role / +activity / oracle **inside HydraDB**.

> **[revised] Deleted from this phase:** the `EMP_*` → `eid_*` audit. Stage 0.3 checked **all
> 167** `pr` questions: every ground-truth element is a PR URL, `EMP_` appears in 0 question
> texts and 0 ground truths, and the mapping exists nowhere in the metadata. **Do not build it.**
> The PRs that matter (1,267 under `salesforce/*`) carry `eid_*` natively — that is where
> `AUTHORED` and `REVIEWED` come from, and it supplies **267 of the 1,053** person answers.

**Acceptance**
- [ ] **Coverage: 1053/1053 ground-truth person eids reachable from the cited artifacts through
      structured fields; 260/260 questions fully covered.** If you get 1033, your mention regex
      is `@`-anchored — that exact bug is worth 20 eids and 10 questions
- [ ] Channel owners: **302/302** resolved from the creator notice, or every exception listed
- [ ] Transcript attendees ↔ participants: **321/321** by positional `zip`, raising on any
      length mismatch
- [ ] All 22 malformed `userId`s resolved, each to exactly one candidate
- [ ] Ablation table with n, reproducing the shape of `19.3 → 74.9 → 96.6 → 97.8 → 100`, run
      through HydraDB, with the query time reported
- [ ] The counterfactual printed side by side: `MENTIONED_IN` from `eid_` literals vs from names
      (~62,000 edges we did not create)
- [ ] `SUPERSEDES` chains exist for every `(product, doctype)` with >1 generation
- [ ] Consistency checks: every `eid` written exists in `employee.json` (**0** violations
      expected); node/edge counts per relation match the source counts exactly
- [ ] Zero LLM calls

**Report:** the ablation table, labelled **"row 4 is what we ship; rows 0–3 exist to prove the
identity layer is not fragile"**, and the honest note that "channel creators are Engineering
Leads" is a measured regularity of this dataset, not a general technique.

---

## Phase 3 — Retrieval ⚠️ THE CRITICAL PHASE

**Goal:** beat the published bottleneck. Everything else depends on this.

**Tasks**
1. `query/scope.py` — question → slots **and `R(q)`** by gazetteer matching over closed
   vocabularies plus the template→relation map (`03-ARCHITECTURE.md` §4.7). Deterministic, no
   model, no embeddings. **Scope never abstains.**
2. `query/traverse.py` — `algo.MSpaths` from seeds. **Lists are interpolated, not
   parameterised**; `maxLen: 1, pathCount: 0` for the product-scope step; the actor closure, not
   `MEMBER_OF`, for the actor bound.
3. `eval/retrieval.py` — recall / precision / F1 against `citations`. Pure set comparison, $0.
   **Label it as our own metric** — HERB publishes no retrieval score.
4. Build a **BM25 baseline** on the identical corpus and questions. This is the only external
   baseline that exists, so it is not optional.
5. Iterate on a **fixed 200-question dev subset**. Record the subset ids in `results/`. Never
   tune on the full set and report the same number.

**Acceptance**
- [ ] Retrieval recall reported on the dev subset, with n and the subset definition
- [ ] BM25 baseline reported on the identical subset
- [ ] **Gate: recall ≥ 0.85 on the dev subset, and clearly above BM25.** Median citation count
      is 52 — recall is the whole game. *(Unchanged by the research. This is the project's
      go/no-go.)*
- [ ] Precision reported alongside recall, always
- [ ] Per-question-type breakdown (person / content / company / pr / url)
- [ ] **[revised]** p50 and p95 traversal latency. **Reference points from Brief A on an indexed
      HERB-shaped graph:** product scope `maxLen:1, pathCount:0` = **0.16 s / 1,287 artifacts**;
      50 people × 683 artifacts at `maxLen:2` = **0.11 s**; the 683 × 683 worst case = **0.17 s
      at depth 2, 1.6 s at depth 3**. If you are 10× slower, the indexer is not publishing or
      you added a `weightProp`
- [ ] The actual Cypher, captured verbatim in traces
- [ ] The three sub-populations reported separately, because each falsifies a different claim:
      the **293** `COMMENTED_ON` questions, the **50** off-team `person` questions, and the
      **30** competitor-URL products

**Watch for:**
- Recall near 1.0 is a bug, not a triumph — check you are not returning every artifact in the
  product (1,287 of them).
- Benchmarking a byte-identical repeated query at the same epoch returns from the native-path
  cache in ~40 ms whatever it really costs. **Use fresh value windows.**

### 🚦 GO / NO-GO GATE

**If recall cannot be pushed above ~0.85 and above BM25, the thesis is wrong.** Stop. Report the
numbers and escalate to the humans. Do not proceed to build a frontend over retrieval that
doesn't work.

---

## Phase 4 — Answers, abstention, and verification

**Goal:** answers for all five question types; **structural** abstention on the 699; a
groundedness flag on every generated sentence.

**Tasks**
1. `query/answer.py` — graph answers for person/pr/url/company (**577 questions, no LLM**); one
   LLM call per `content` question (238). Restrict PR answers to `is_salesforce` — a free 64%
   precision win.
2. **[revised] `query/abstain.py` — the rule is `ABSTAIN ⟺ E_typed(q) = ∅`**
   (`03-ARCHITECTURE.md` §4.6) with constraints A1–A4 and the one-step widening ladder. **The
   old three-condition rule is deleted, not tuned:** its condition (a) wrongly abstains on 101
   answerable questions, each scoring exactly 0.0, and no rule that reads the question text can
   work — competitor questions are answerable for 10 products and unanswerable for 20 with zero
   overlap.
3. `query/verify.py` — MiniCheck-Flan-T5-Large on MPS over every (sentence, evidence) pair for
   the 238 content answers. **$0.** Confirm it installs and runs before relying on it.
4. `eval/answers.py` — extraction-free F1, $0.
5. `eval/abstention.py` — classification on the 699, $0.
6. `eval/content.py` — the likert judge for the 238. Read HERB's `code/evaluate.py` first.
7. `query/trace.py` — trace records per `03-ARCHITECTURE.md` §5, with all five invariants
   asserted at emit time and a negative test per invariant.

**Acceptance**
- [ ] Extraction-free F1 on person/pr/url/company, per type, with n — **labelled as an upper
      bound** on what the official gpt-4o-extractor harness would return
- [ ] Abstention: precision, recall, and false-answer rate on the 699, **plus the false-abstain
      count on the 815** (the number the old rule got wrong — target **0**)
- [ ] The `EXTERNAL_DEMO` rule reproduces **TP=10 FP=0 TN=20 FN=0** over all 30 products and
      recovers 30/30 gold URLs
- [ ] The `COMMENTED_ON` probe partitions the 293 questions with **0** roles on both sides
- [ ] Confirmed: 577 questions ran with `llm_calls == 0`
- [ ] Total spend reported in dollars, **from the traces** — expect **≈$1.73** for a full
      1,514-question run
- [ ] Every answer carries evidence ids and a complete trace; the five invariants hold; the
      negative tests fail loudly
- [ ] Groundedness rate reported for the 238 content answers, with the model named

**Report:** the results table for the README, against the paper's 32.96 — with the caveat that
32.96 is an answer score and our retrieval number is our own metric.

---

## Phase 5 — Ontology alignment **[revised: retargeted to EnterpriseRAG-Bench]**

**Goal:** the half of the brief everyone else skips, demonstrated where it is actually hard.
See `03-ARCHITECTURE.md` §6.

> **[revised] Why the target moved.** HERB's alignment problem is **40 leaf fields** and the
> table in §6.2 was hand-written in minutes and is correct — an aligner that recovers it
> demonstrates nothing. ERB has **1,885 field names across nine real sources**, deliberately
> randomised by its own noise stage, with Slack's body text under **six** different names, and
> it ships a **free gold alignment** (`title_field_name` / `content_field_names`). HERB carries
> retrieval; ERB carries alignment.

**Tasks**
1. `align/induce.py` — profile every field of every source from a 1,500-document sample: name,
   dotted path, fill rate, value-shape distribution, mean length and word count, distinct-value
   ratio, top value tokens, three examples. **Document-count floor (≥5), never a fill-rate
   floor** — a 50% fill cutoff deletes every Slack body field. Print what was dropped.
2. `align/match.py` — **lead with the instance signal**, weight `0.5 instance + 0.5 name` at
   most. Two layers: source↔source with **greedy 1-to-1**, canonical concept **n:1 with no
   1-to-1 constraint**. **Never `scipy.optimize.linear_sum_assignment`.**
3. `align/sssom.py` — emit SSSOM TSV with `mapping_justification`, `mapping_cardinality`,
   `confidence`, and the set-level YAML header. Run the `sssom` validator once and paste it.
4. Evaluate against the **held-out** ERB gold (Tier 1), the HERB hand mapping (Tier 2), and the
   label-free consistency checks (Tier 3).
5. *Optional, if the free stages are measured and time remains:* adjudicate only the uncertain
   band with an LLM. **< $0.02 expected, < $0.10 ceiling.** Never emit `exactMatch`/
   `equivalentClass` from an LLM verdict; allowed verdicts are
   `exact | close | broader | narrower | unrelated`; cap the call count in code.

**Acceptance**
- [ ] **[revised]** Micro P/R/F1 on the **738** ERB fields seen in ≥5 documents (507
      gold-positive), with all three arms reported: **name-only, instance-only, fused.**
      Reference measurement to reproduce: **0.805 / 0.912 / 0.922**. If your instance arm does
      not beat your name arm, the signal design is wrong
- [ ] Per-source breakdown, with the denominators
- [ ] `title_field_name` and `content_field_names` **held out of the matcher**, and said so
      loudly
- [ ] The n:1 canonical layer keeps **all six** Slack body field names — forcing 1-to-1 there
      discards 45% of Slack's body text
- [ ] Ablation: greedy 1-to-1 vs threshold-only, **reported honestly** — the isolated gain is
      about **+0.02 F1**, and the real benefit is that the with-1-to-1 curve is flat where the
      threshold-only curve is a cliff
- [ ] Valid SSSOM output; `grep -v MappingReview` yields the zero-LLM result
- [ ] Tier 2: the aligner recovers the hand-written HERB mapping; disagreements explained
- [ ] Zero LLM calls in stages 1–4

**Honesty requirements:** state the **13.6% ceiling** (68 of 500 ERB questions span more than one
source) rather than letting a judge find it; state that **`content_field_names` is not "the prose
body"**; and if a judge has read arXiv 2605.09184, show the reproduction and the +0.0197
isolation — **being the team that checked is worth more than being the team that implemented.**

---

## Phase 6 — ~~Conflict resolution~~ **DELETED** **[revised]**

**Cut in Stage 2 on evidence and on schedule. The reason is recorded so nobody re-proposes it.**

Stage 0.2 measured all 250 consecutive document-generation pairs. REVISION pairs keep **0.759**
of the earlier document's sentences verbatim and retract nothing; NEW_RELEASE pairs share
**0.002** and have **zero** shared authors, so they are different documents about different
releases — a *scoping* problem, not a truth problem. A numeric-conflict scan left 2 real hits,
both supersession by recency over non-overlapping forecast windows. **And no question in the
1,514 is scored on resolving a conflict**; where a question spans generations, ground truth
unions them (0 of 90 exclude any generation's author).

**What survives**, folded into Phases 1 and 4 at a fraction of the cost: **temporal
supersession** — `SUPERSEDES` ordered by date, latest-wins for a scalar restated within one
release, a reverted PR is no longer merged, and validity intervals rather than falsehood.

**This was not cut because it is impossible.** EnterpriseRAG-Bench ships 20 scored
`conflicting_info` questions. If Phases 3–5 land early, that is where a conflict demo goes — a
demo decision, not an architecture decision.

---

## Phase 7 — Product

**Goal:** "product completeness and usability" is a scored criterion. A notebook loses.

**Tasks**
1. `api/main.py` — FastAPI: `POST /ask`, `GET /trace/{id}`, `GET /ontology/subgraph`.
2. `web/` — Next.js, the five panes from `03-ARCHITECTURE.md` §5:
   - **Ask** — question in, answer + evidence out
   - **Trace** — slots → seed → **the verbatim Cypher** → the walk → the answer, with the cost
     banner
   - **Ontology explorer** — Cytoscape.js, the actual traversal path
   - **The graph we did not build** — `MENTIONED_IN` from literals vs from names, side by side,
     with the ablation table
3. Make abstention *visible*: render the probe that came back empty, greyed, with
   `paths_found: 0` and the `statement` string. **Rendering the failed probe is the product.**

**Acceptance**
- [ ] Ask a question in the browser, get an answer with evidence
- [ ] The trace page shows the real Cypher that ran, byte-for-byte
- [ ] An unanswerable question renders the refusal with its missing relation — and the *same
      template on a product where it is answerable* returns the answer, side by side
- [ ] Nothing is rendered that the system did not actually execute
- [ ] Runs from a clean clone following only the README
- [ ] Loads and is legible on a projector

---

## Phase 8 — Submission

**Deadline: 20 Aug 2026, 11:59 PM PT.** Start early; do not leave it to the last hours.

**Tasks**
1. **README** — the judged artifact. Problem, approach, **how HydraDB is used and what breaks
   without it**, setup, results table, attribution, license.
2. **Demo video, ≤3 min** — the three moments from `01-THESIS.md`: the graph we did not build;
   the correct refusal *and* its answerable twin; the why-trace. Then the results table.
3. **Submission form** — https://forms.gle/WEwqEmmN7Bkp4HyJ6
4. Verify every disqualifier from `00-HACKATHON-CONTEXT.md` §5.

**Acceptance**
- [ ] Repo public, LICENSE present, no commits before 12 Aug 2026
- [ ] A stranger can run it from the README on a clean machine (**including MinIO and the
      indexer** — a bare node silently gives 8–15× worse latency)
- [ ] Video ≤3:00, publicly viewable with no access request
- [ ] Every dataset and library attributed
- [ ] All results in the README are reproducible from committed configs in `results/`
- [ ] Every number in the README states its denominator, and our retrieval metric is labelled as
      **our own definition**, not a published one

---

## Summary of gates

| Gate | Condition | If it fails |
|---|---|---|
| Phase 0 | MinIO + indexer up, 0 index cycle failures | Fix before ingesting — `local` breaks writes permanently |
| Phase 1 | 38,600 artifacts loaded, deterministic ids, 20 bare mentions asserted | Fix before proceeding — everything reads this graph |
| Phase 2 | 1053/1053 person eid coverage; ablation shows string-only visibly poor | 1033 means an `@`-anchored regex; anything else means the analysis is wrong — stop and re-examine |
| **Phase 3** | **Recall ≥ 0.85 and > BM25** | **Thesis is wrong. Stop. Escalate.** |
| Phase 4 | 577 questions with zero LLM calls; **0 false abstentions on the 815** | Cost model or abstention rule is broken; re-examine |
| Phase 5 | Instance arm beats name arm on the 738 ERB fields | The signal design is wrong — it is not a threshold problem |
| Phase 8 | Every disqualifier checked | Everything else is worthless |
