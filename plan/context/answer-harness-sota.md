# Answer Harness & Abstention — Engineering Reference

Brief D. Every number below is either **[measured]** (I ran it, command included),
**[source]** (read from code I cloned), or **[cited]** (from a paper I fetched and read,
with the table it came from). Inference is labelled **[inference]**.

Datasets: `.research/repos/HERB`. Harness: `.research/repos/deepseek-harness` @ `47f9438`
(cloned today, 80 MB, MIT). Prices checked 17 Aug 2026.

**Every §0 number reproduces in one command, and the script asserts each one:**

```bash
cd .research/repos/HERB
../../../.venv/bin/python ../../../scripts/stage1/check_briefD_abstention.py
# ... All Brief D assertions hold.        exit=0
```
```bash
.venv/bin/python scripts/harness/test_trace.py     # 3 happy + 7 negative tests, exit=0
```

---

## 0. Verdict — four things in the plan are wrong, one badly

### 0.1 `03-ARCHITECTURE.md` §4 Stage 6 rule (a) is wrong and will cost ~101 answerable questions

The plan says:

> **(a)** a required slot fails to resolve against its closed vocabulary → e.g. "competitor
> products": no Product node matches […] **Every unanswerable question sampled so far fails
> at (a) — they ask about competitor products, which do not exist in the ontology.**

**Measured, over the full 1,514 questions:**

| | |
|---|---|
| Answerable questions containing "competitor" | **50** — with real ground truth |
| Unanswerable questions containing "competitor" | 70 |
| Products where competitor questions are **answerable** | **10** |
| Products where they are **unanswerable** | 20 |
| Products in **both** | **0** |
| Exact question strings in both sets | **0** |

`AnomalyForce` → *"Find the demo URLs shared by team members for AnomalyForce's competitor
products?"* is **answerable**, gt = `['https://www.outlierwatch.com/demo',
'https://www.patternpulse.com/demo', 'https://www.insightguard.com/demo']`.
The *identical template* on `TrendForce` is unanswerable.

**The question text is identical. The answerability differs by product.** Any rule that reads
the question and decides is structurally incapable of getting this right. Generalised:

```
templates: 357 answerable, 149 unanswerable, 16 shared
questions under a shared template: 185 unanswerable / 101 answerable
→ a lexical/template abstention rule ceilings at 73.5% recall on the 699
  AND wrongly abstains on 101 answerable questions (12.4% of the answerable set)
```

Since **abstaining on an answerable question scores exactly 0** (§3.1), those 101 are pure
lost score. Rule (a) must be deleted, not tuned.

Verbatim output of `check_briefD_abstention.py` §0.1 **[measured]**:

```
templates: answerable=357 unanswerable=149 shared=16
under a shared template: 185 unanswerable / 101 answerable
-> ceiling on the 699: 73.5% recall
-> wrongly abstains on 101 ANSWERABLE questions (each scores 0.0)
competitor: answerable in 10 products (50 q), unanswerable in 20 products (70 q), both = 0
```

### 0.2 …and the structural rule that *does* work is exact — 30/30, zero errors

The unanswerability is not "no evidence exists". It is **"no evidence of the right *type*
exists"**. Look at the raw data:

```
AnomalyForce (competitor questions ANSWERABLE)
  https://www.insightguard.com/demo    | A demo showing how InsightGuard works.    <<GOLD
  https://www.outlierwatch.com/demo    | A demo showing how OutlierWatch works.    <<GOLD
  https://www.patternpulse.com/demo    | A demo showing how PatternPulse works.    <<GOLD
  https://sf-internal.slack.com/archives/AnomalyForce/demo_1 | A demo video of AnomalyForce.

TrendForce (competitor questions UNANSWERABLE)
  https://sf-internal.slack.com/archives/dProX/demo_1 … demo_4  | A demo video of dProX.
  https://sf-internal.slack.com/archives/dAIX/demo_1            | A demo video of dAIX.
  https://sf-internal.slack.com/archives/TrendForce/demo_2 … _5 | A demo video of TrendForce.
```

TrendForce has **nine** demo URLs. Every one is on the internal host. The discriminator is
the URL **host**, and it is exact:

```
RULE: a Url node whose netloc != 'sf-internal.slack.com' and whose path contains '/demo'
      is an EXTERNAL_DEMO (⇒ competitor evidence)

  TP=10  FP=0  TN=20  FN=0   accuracy = 100% over all 30 products
  and every one of the 30 gold URL answers is recovered by the rule (asserted, 0 failures)
```
**[measured]**

Contrast with the naive version I tried first — "does the product corpus contain *any* demo
URL" — which scores **33%** (TP=10, FP=20). And "any demo URL not containing the product
name": 14 of 20 unanswerable products still return non-empty.

> **The single most important design conclusion in this document:**
> **the precision of structural abstention equals the precision of your edge typing.**
> Where the ontology has a typed edge for the relation the question names, abstention is
> exact and free. Where it only has co-occurrence, "traversal returned zero" over-answers.
> This is why §8.4's `role -[:COMMENTED_ON]-> Document` case partitions perfectly
> (re-verified: 31 (product, doc) slots on both sides, **0** roles on both sides, 93 answerable
> / 200 unanswerable) and why the competitor case needs a derived `EXTERNAL_DEMO` edge.
> Budget ingest effort for edge typing, not for abstention logic.

### 0.3 The Brief-B escalation is real but **understated by 5×**

Brief B reported *"ten `person` questions … 20 eids … all QA Specialist"*. Measured over all
260 `person` questions:

| | |
|---|---|
| `person` questions with ≥1 gt eid **not on the product's `team` list** | **50** (19.2%) |
| distinct off-team gt eids | **96** |
| roles involved | **five**: Product Manager (34), Marketing Research Analyst (20), Technical Architect (20), Engineering Lead (20), QA Specialist (20) |
| question template | `Find employee IDs of <ROLE>s who worked on the previous release of <P>?` — 5 roles × 10 products |
| off-team eids **unreachable** inside the product | **0** |

How each off-team eid *is* reachable within its product:

| reachable via | count |
|---|---|
| `@mention` + `AUTHORED` | 53 |
| `AUTHORED` only | 41 |
| **bare `eid_x` mention only** | **12** |
| all three | 8 |

Two concrete consequences:

1. **`MEMBER_OF`-bounded traversal silently drops 50 answerable questions.** The actor set
   for a product must be
   `MEMBER_OF ∪ AUTHORED⁻¹ ∪ MENTIONED_IN⁻¹ ∪ PARTICIPATED_IN⁻¹` over that product's artifacts.
2. **The mention regex must not require `@`.** 12 gt eids appear *only* as a bare `eid_x`
   inside message text. Corpus-wide mention syntax **[measured]**:
   `@eid_x` = 12,964 · `@'eid_x'` = 20 · **bare `eid_x` = 20 (20 distinct)**.
   Use `(?<![@'\w])eid_[0-9a-f]+` in addition to the `@` form.
3. Also confirmed: **`ThreadReplies` is empty in 0/33,632 slack records** — the `REPLY_TO`
   edge in `03-ARCHITECTURE.md` §2 will produce **zero edges**. Delete it from the edge table
   and from the `relTypes` list in the Stage-3 query.

### 0.4 The scoring facts that set the whole design (re-verified from source)

I re-ran `evaluate.py`'s real `normalize` + `f1_score_sets` (gt = 3 ids) **[measured]**:

| our answer | F1 |
|---|---|
| **abstain / empty** | **0.0000** |
| 3 ids, all wrong | 0.0000 |
| 1 right, 9 wrong | 0.1538 |
| 3 right + 20 junk | 0.2308 |
| 1 right, 0 wrong | 0.5000 |
| exact | 1.0000 |
| **shotgun: all 530 employees** | **0.0113** |

Two things follow that the literature will not tell you:

- **There is no calibration tradeoff to tune on the answerable set.** No penalty term for a
  wrong answer exists anywhere in `evaluate.py`. Over-abstention is strictly dominated.
- **But the shotgun is not free either** — 0.0113, not 1.0. Precision matters; "return
  everything" is a 1% strategy. The scoring rewards *a correct, tight set*, and treats
  "silence" and "confidently wrong" identically.

---

## 1. DeepSeek Harness — the repository is real; here is what to steal

**The brief's premise was partly wrong and I am flagging it:** the release date is **13 Aug
2026**, not ~31 July. `git log -1` → `47f943859bef60e4160492346772ded9b24f765a 2026-08-13`.
Otherwise it checks out: `github.com/deepseek-ai/deepseek-harness`, MIT, ~2,319 `.ts` files /
497k lines, 56 package groups, built on vendored **Cordis**
(`github.com/cordiverse/cordis`), whose paper is *A Programming Paradigm for Spatiotemporal
Composability* (`github.com/cordiverse/paper`). `README.md:7`.

I read `docs/architecture.md`, `AGENTS.md`, `packages/core/session/src/types.ts` (437 lines),
`invariant.ts`, `packages/session/session-telemetry/src/index.ts`,
`packages/llm/llm-deepseek/src/serialize.ts`, and `docs/subsystems/subagent.md`.

### 1.1 Genuinely good design — adopt these five

**(a) "Model-visible ⟺ logged", enforced by a runtime invariant.** `AGENTS.md`:

> *Anything that reaches a model request must be reconstructable from the session log; a new
> model-visible input requires a session event.*

Our version: **answer-visible ⟺ logged.** No evidence artifact may enter an answer unless it
was appended to the trace first. This is one assertion in `emit()`, and it is what makes the
trace provably complete rather than decoratively complete.

**(b) `sourceEventSeqs` — provenance as integer back-references.**
`packages/core/session/src/types.ts:388,432`. Every surface event carries the seq numbers of
the earlier events it derived from. This is the single best idea in the repo for us: it makes
attribution a *graph over the trace itself*, checkable without re-running anything. Our
`answer` record cites the `seq` of the `traverse` record that produced each evidence id.

**(c) `ignorable?: true` — forward-compat that fails loud by default.**
`types.ts:404-422`: an unrecognised event type **without** this marker means the reader
*must refuse to reconstruct the session*, because an unknown required event may change how the
rest of the log is read. Defaulting to "required" means a forgotten marker over-refuses
(annoying) rather than silently resuming a gutted session (corrupt). That is exactly
`AGENT-BRIEF.md` rule 2 expressed as a data format. Adopt verbatim.

**(d) `request/header` — log the exact call before dispatch.** `types.ts:301-304`, with
`reason: 'initial' | 'resume' | 'change'`. A full snapshot of config + system prompt + tool
schemas is appended *inside the step, before the request goes out*, and only when it differs
from the last one (`request-header.ts:44 headerEquals`). Our analogue: append the **verbatim
Cypher and params** before executing, with the same `initial|resume|change` folding so a
1,500-question run does not write 1,500 identical query records.

**(e) Capability negotiation that fails loud.** `docs/subsystems/subagent.md`:

> *a request that needs a capability the chosen provider lacks is rejected with a typed error
> rather than accepted-then-ignored (the "fail loud, no silent degradation" rule)*

Also `usage` rides **on** the `assistant/message` event — "the model output and its accounting
travel together (there is no separate usage record)" (`types.ts:270-273`). Adopt: `cost_usd`
and `llm_calls` live on the record that spent them, never in a side ledger.

### 1.2 Reasoning-effort controls — the brief's names are wrong

Not "Non-think / Think High / Think Max". Actual, `packages/llm/llm-deepseek/src/serialize.ts:17`:

```ts
reasoningEffort?: 'off' | 'high' | 'max' | undefined
```
`'off'` maps to `thinking: 'disabled'` and is never sent as a wire effort
(`serialize.ts:48`); `'high'`/`'max'` map to `thinking: 'enabled'` + `reasoning_effort`
(`serialize.ts:50`). Mixing `thinking: disabled` with a non-`off` effort throws
(`index.ts:163-165`). **Nothing here is useful to us** — we make ≤238 LLM calls and there is
no effort dial worth exposing.

### 1.3 Marketing, or not applicable

- **"Spatiotemporal composability"** is a real paper and a real mechanic (registrations are
  disposable effects; unloading a plugin unwinds them). It is also a solution to a problem we
  do not have. We have one pipeline, not a plugin market.
- **453k lines / 219 packages** is a hosting product. Copying its structure into a four-day
  build would be pure cargo cult. Take the five patterns above; take none of the architecture.
- **Sub-agent delegation model**: well-designed (static capability descriptors checked before
  `start()`, `delegationDepth` persisted in the header so a recursion budget survives restart,
  `types.ts:85-91`). Irrelevant to us — §2 shows agent loops do not pay here.

**Verdict on item 1: the repo exists, it is high quality, and it is worth ~40 lines of
influence on our trace schema and zero lines of influence on our architecture.**

---

## 2. Agentic RAG / multi-hop QA — what the numbers actually say

### 2.1 The controlled ablation that settles it

**Shaikh, *Dissecting Agentic RAG: A Component Ablation for Multi-Hop QA with a Local 7B
Model*, arXiv:2606.21553, 19 Jun 2026.** 5,000 HotpotQA-distractor questions,
Qwen2.5-7B-Instruct, paired significance tests, 10k-resample bootstrap CIs. Table 2 **[cited]**:

| Variant | EM | F1 | Latency (ms) | ΔEM |
|---|---|---|---|---|
| Baseline (single-pass dense) | 43.1 | 54.0 | **546** | −10.1 |
| Agentic, full | 53.2 | 61.6 | 5,642 | *ref* |
| no-decomp | 51.9 | 60.1 | **2,546** | −1.4 |
| no-reranker | 51.5 | 59.4 | 5,648 | −1.7 |
| steps-1 | 46.1 | 53.9 | 5,426 | **−7.1** |
| steps-2 | 52.9 | 61.3 | 5,628 | −0.3 |
| steps-3 | 53.2 | 61.6 | 5,643 | ±0.0 |
| **hybrid-only (fixed RRF, no router)** | **55.0** | **63.5** | 5,688 | **+1.8** |

Read it carefully:

- **The whole agentic gain is +10.1 EM for 10.3× latency.** All of it comes from *running the
  loop at all* (steps-1 → steps-2 is +6.8 EM); **steps-2 → steps-5 is worth 0.3 EM.**
  "Two retrieval iterations capture 95% of the gain from five."
- **Adaptive routing is negative.** Deleting the router for fixed hybrid RRF *beats* the full
  pipeline by **+1.8 EM / +1.9 F1 (p<0.001)**. The heuristic fires on named entities, which
  appear in nearly every multi-hop sub-question, so it routes 72% to BM25 and loses the dense
  signal.
- **Query decomposition is worth 1.4 EM and doubles per-question latency** (2,546 → 5,642 ms,
  because it adds an LLM call). Reranking is worth 1.7 EM at negligible cost.
- The paper's own framing: *"in our setup the simpler and fixed choices were also the stronger
  ones."*

### 2.2 ReAct's own table does not support the ReAct hype

**Yao et al., ReAct, ICLR 2023, Table 1** (PaLM-540B, HotpotQA EM) **[cited]**:

| Standard | CoT | CoT-SC | Act | **ReAct** | CoT-SC→ReAct | ReAct→CoT-SC | Supervised SoTA |
|---|---|---|---|---|---|---|---|
| 28.7 | 29.4 | 33.4 | 25.7 | **27.4** | 34.2 | **35.1** | **67.5** |

**ReAct alone (27.4) is worse than plain CoT (29.4) and 6 points below CoT-SC (33.4).** Every
prompting method is ~32 points below supervised SoTA. And ReAct's own failure analysis
(Table 2) attributes **23% of its errors to "search return empty or does not contain useful
information"** and 47% to reasoning errors including *"repetitively generates the previous
thoughts and actions… fails to reason about what the proper next action is and jump out of the
loop."*

That 23% is our number. HERB's own baseline is a `ReActAgent(max_iterations=10)` over an
ensemble BM25+vector retriever at `similarity_top_k=20`
(`.research/repos/HERB/code/react.py:135-141`, `rag.py:27-33`) — and it scores **32.96**
against a **median of 52 required citations**. The bottleneck is retrieval reach, exactly as
the paper says. **We are replacing the retriever, so we do not need the loop.**

### 2.3 IRCoT and Self-Ask — real but not ours

- **IRCoT** (Trivedi et al., ACL 2023, `2023.acl-long.557`): *"substantially improves retrieval
  (up to 21 points) as well as downstream QA (up to 15 points)"* over one-step retrieval on
  HotpotQA / 2Wiki / MuSiQue / IIRC **[cited]**. Real, and the largest honest gain in the
  literature — **but it is a fix for a lexical retriever that cannot reach hop 2.** A graph
  traversal reaches hop 2 by construction. IRCoT's gain is the gain we get for free.
- **Self-Ask** (Press et al., Findings EMNLP 2023): improves over CoT *"by smaller margins on
  2WikiMultiHopQA and MuSiQue but by a large 11% (absolute) on Bamboogle"* **[cited]** —
  a 125-question hand-written set. Not a basis for architecture.

### 2.4 Self-correction is a measured regression

**Huang et al., *LLMs Cannot Self-Correct Reasoning Yet*, ICLR 2024.** Table 3, intrinsic
self-correction (no oracle labels) **[cited]**:

| Model | benchmark | 1 call | round 1 (3 calls) | round 2 (5 calls) |
|---|---|---|---|---|
| GPT-3.5 | GSM8K | **75.9** | 75.1 | 74.7 |
| GPT-3.5 | CommonSenseQA | **75.8** | 38.1 | 41.8 |
| GPT-4 | HotpotQA | **49.0** | 49.0 | **43.0** |
| GPT-4-Turbo | GSM8K | **91.5** | 88.0 | 90.0 |
| Llama-2-70B | GSM8K | **62.0** | 43.5 | 36.5 |

*"after self-correction, the accuracies of all models drop across all benchmarks."*
Table 7, multi-agent debate vs self-consistency **at matched cost**:

| method | # responses | GSM8K |
|---|---|---|
| Multi-Agent Debate (round 2) | 9 | 83.0 |
| **Self-Consistency** | 9 | **88.2** |

Debate is **5.2 points worse than majority voting for the same spend.**

**Directly relevant:** HERB's baseline calls a `finish_agent` LLM verifier after every ReAct
run (`metadata_search_functions.py:426-442`) and retries on "No". That is intrinsic
self-verification, it costs an extra gpt-4o call per question, and the literature says it does
not help. We will not build it.

---

## 3. Abstention — the core section

### 3.1 What HERB actually rewards (source, not inference)

`code/evaluate.py:256` switches on the **filename**: `"unans" in output_file` →
`evaluate_unanswerable`, else `evaluate_answerable`. The two sets are **never combined**.

- **Answerable** (`:184-220`): `content` → `answer_likert_score` (gpt-4o, 0–100); the other
  four types → gpt-4o *extractor* → `f1_score_sets`. `pr` is folded into `url` for reporting
  (`:209-210`).
- **Unanswerable** (`:223-242`): `answer is None` → counted unanswered with **no LLM call at
  all** (`:229-231`); otherwise an `unanswerability_eval` judge asks whether the answer conveys
  *any* usable information, and `s = not unanswerability_eval(...)`. Reports **% unanswered**.
- `turn_sample_lst2dataset:160` maps `answer is None` → the literal string `"I don't know."`
  on the answerable side, so an abstention there extracts to `[]` and scores 0.

**Therefore:** on the 699, abstention is the only thing that scores, and emitting `None`
costs zero API calls. On the 815, abstention scores exactly 0. **The optimal policy is
asymmetric and there is no threshold to tune.**

### 3.2 Does the literature support "structural evidence absence > model confidence"?

**Yes — strongly, and from two independent directions. With one honest caveat.**

**(a) Confidence is measurably the wrong signal for *answerability*.**
Wagner, *Two Axes of LLM Abstention: Answer Correctness and Question Answerability*,
arXiv:2607.08456v1, 9 Jul 2026 **[cited]**:

| signal for **answerability** | AUROC |
|---|---|
| output confidence | **0.54 – 0.67** |
| bag-of-words surface baseline (SelfAware) | 0.87 |
| hidden-state probe | **0.97 – 0.99** |
| — on CREPE (natural false presuppositions) — | |
| output readouts | 0.50 – 0.58 (chance) |
| hidden probes | 0.69 – 0.73 |

> *"A single threshold reads low support as rejection, an implicitly closed-world rule; the
> questions that should not be attempted at all form an open region that this rule cannot
> represent."*

Factorised abstention (both axes) reaches **0.75 coverage vs 0.31 for confidence-only** at
8B with certified risk bounds. **Honest caveat: the winning signal there is a hidden-state
probe — still model-internal, not retrieval-structural.** The paper proves *confidence is
wrong*; it does not by itself prove *graph paths are right*.

**(b) Graph structure beats LLM judges *and* sampling, with no LLM calls at detection time.**
Sawczyn, Bielak, Kajdanowicz, *KG-Guard: Graph-Based Hallucination Detection for KBQA*,
arXiv:2606.00328v1, 29 May 2026. Table 2, hallucination-detection F1 **[cited]**:

| Method | WebQSP | CWQ | PUGG | Avg rank |
|---|---|---|---|---|
| **KG-Guard (GraphTransformer)** | **82.0** | **87.4** | **84.3** | **1.0** |
| GPT-5-mini (graph + reasoning + triples) | 59.2 | 84.2 | 81.2 | 4.0 |
| SelfCheckGPT (N=10) | 48.7 | 72.2 | 73.8 | 6.3 |
| Llama-4-Scout judge (G+RS+RT) | 41.0 | 61.2 | 60.8 | 9.0 |
| Random | 49.6 | 58.3 | 58.8 | 9.0 |

*"All three Llama-4-Scout judge variants fall below the Random baseline on WebQSP."*
KG-Guard uses **~305× fewer parameters** and **zero LLM calls at detection time**. Feeding its
node-level flags back for one refinement round lifts downstream KBQA **F1 +13.0–14.5 pp and
EM +16.9–17.6 pp** (Table 3). The authors' own conclusion:

> *"KG-Guard, relying on graph topology rather than linguistic regularities, is robust to this
> distinction."* … *"establish explicit graph-based structural verification as a practical and
> efficient path toward more reliable LLM-based KBQA systems."*

**Honest caveat:** KG-Guard is a *trained GNN* needing hallucination labels, and it explicitly
**cannot handle abstentions** ("Such responses are not represented as nodes in the graph…
defining what counts as a hallucinated abstention is non-trivial"). It supports our thesis
about the *signal*; it is not a drop-in for our *rule*.

**(c) Reasoning makes abstention worse.** Kirichenko, Ibrahim, Chaudhuri, Bell,
*AbstentionBench*, arXiv:2506.09038, Jun 2025, 20 datasets / 35k samples **[cited]**:
reasoning fine-tuning **degrades abstention by ~24% on average**; scaling parameters has
*"almost no effect"*; *"increasing reasoning budget improves accuracy and hurts abstention."*
Frontier models remain poor at it. **A thinking budget will not buy us abstention.**

**(d) Where the literature's assumptions do not hold for us — say this plainly.**
Selective prediction (Kamath-style risk-coverage; Wen et al., *Know Your Limits*, TACL 2025
13:529–556) assumes a **reward for abstaining** and optimises a coverage/risk frontier. HERB
has no such reward on the answerable set: abstaining is worth 0, identical to being wrong.
**The entire risk-coverage apparatus is inapplicable here.** Do not import a threshold, a
temperature, or a calibration set from that literature. Our decision is a *set-emptiness test*
on a typed relation, not a point on a frontier.

### 3.3 Conformal prediction — why we are not using it

Split conformal gives distribution-free **marginal** coverage from an **exchangeable**
calibration set. Three reasons it does not apply:

1. **No score to calibrate.** Our signal is `|E| == 0`, a deterministic boolean, not a
   continuous nonconformity score.
2. **Exchangeability is violated by construction.** HERB scores the answerable and
   unanswerable sets in *separate files with different metrics*; the test distribution is not
   exchangeable with any single calibration draw.
3. **It optimises the wrong objective.** A coverage guarantee buys us nothing when abstention
   has zero payoff on 815 of 1,514 questions.
   The literature also concedes non-adaptivity: *"a single calibrated quantile is applied
   uniformly across all test prompts, regardless of their difficulty, ambiguity, or rarity."*
   (arXiv:2604.13991)

### 3.4 The recommended abstention rule, written out precisely

```
ABSTAIN(q) ⟺ E_typed(q) = ∅

where, for question q with resolved slots S = (product, release?, role?, doctype?,
company?, status?) and answer type τ ∈ {person, pr, url, company, content}:

  1.  R(q)  := the typed relation the question names, from the closed template map
              (§3.5). R is an EDGE TYPE in the ontology, never a keyword.
  2.  A(p)  := actor closure of product p
              = MEMBER_OF⁻¹(p) ∪ AUTHORED⁻¹(artifacts(p))
                              ∪ MENTIONED_IN⁻¹(artifacts(p))
                              ∪ PARTICIPATED_IN⁻¹(artifacts(p))
              — NEVER MEMBER_OF alone   (§0.3: costs 50 answerable questions)
  3.  E_raw(q)   := nodes reached from seed(S) along R(q), maxLen ≤ 3
  4.  E_typed(q) := σ_τ( π_release ( π_status ( E_raw(q) ) ) )
              — typed projection to the answer type τ, then the resolved predicates
  5.  ABSTAIN iff |E_typed(q)| == 0.
```

**Four hard constraints on this rule. Each exists because violating it is measurably expensive.**

| # | Constraint | Why (measured) |
|---|---|---|
| **A1** | **Never abstain on slot-resolution failure.** A slot that does not resolve is a *scope* event, logged, and the traversal still runs with the remaining slots. | §0.1 — the "competitor products" rule wrongly abstains on 101 answerable questions |
| **A2** | **Never abstain on a confidence, score, or count threshold.** The only admissible predicate is `== 0`. | §3.2(a): confidence AUROC 0.54–0.67 on answerability. There is no reward for a threshold (§3.2d) |
| **A3** | **`R(q)` must be a typed edge, not co-occurrence.** If the template's relation has no edge type, it is a *modelling* bug — fix the ontology, do not weaken the rule. | §0.2 — typed `EXTERNAL_DEMO` scores 100%; untyped co-occurrence scores 33% |
| **A4** | **Emptiness must be evaluated on the *widest correct* bound, and the bound must be logged.** Record `bound_widened_to` and `hops_used` in the trace. | The coordinator's failure mode: *"no path exists within the bound I chose"* ≠ *"no path exists"* |

**A4 in practice — the escalation ladder.** Before returning `∅`, the harness must widen once
and only in the actor dimension, because that is the dimension the plan gets wrong:

```
E1 := traverse(seed=product ∩ MEMBER_OF, R, maxLen=2)
if E1 ≠ ∅ : answer(E1)                              # fast path
E2 := traverse(seed=product ∩ A(product), R, maxLen=3)   # full actor closure, §0.3
if E2 ≠ ∅ : answer(E2), trace.bound_widened_to = "actor_closure"
else      : ABSTAIN(reason = structural_absence(R, seed, k=3))
```

Cost of the widened probe **[measured, Brief A §9.3]**: path-existence at k=3 with a CSC
generation is **3 ms**; true negatives cost the same as positives because the frontier is
exhausted either way; the batched 50-source × 683-target form runs in **0.11 s**. **The safety
margin is free.** There is no latency argument for the tight bound.

**The abstention record must state the missing edge, not the refusal:**

```jsonc
{"abstained": true,
 "reason_code": "structural_absence",
 "missing_relation": "COMMENTED_ON",
 "probe": {"from": {"label":"Role","value":"Technical Architect"},
           "to":   {"label":"Document","value":"prox_product_requirements_document"},
           "rel_types": ["COMMENTED_ON"], "max_len": 3, "bound": "actor_closure"},
 "cypher": "CALL algo.MSpaths({...}) YIELD path RETURN path",
 "paths_found": 0, "ms": 3,
 "statement": "No COMMENTED_ON edge exists from any Technical Architect to
               prox_product_requirements_document within 3 hops of TrendForce.
               Checked 4 role-holders against 1 document. This is a property of the
               graph, not a confidence judgement."}
```

### 3.5 The template→relation map (closed, 1,514 questions, zero LLM)

Derived from the measured template census. Cover these and you cover the benchmark:

| template family | n (a/u) | `R(q)` — required typed edge | answer type |
|---|---|---|---|
| `changes suggested by <ROLE> to improve the <DOC>` | 93 / 200 | `COMMENTED_ON` (Person→Document) | content |
| `demo URLs … <P>'s competitor products` | 10 / 20 | `EXTERNAL_DEMO` (Product→Url, host ≠ internal) | url |
| `unique features / weaknesses of <P>'s competitor products` | 20 / 20 | `EXTERNAL_DEMO` ∪ `MENTIONS_COMPETITOR` | content |
| `employee IDs … shared demos of <P>'s competitor products` | 10 / 20 | `AUTHORED`∘`EXTERNAL_DEMO` | person |
| `employee IDs of <ROLE>s who worked on the previous release` | 50 / — | `A(p)` ∩ `role=` ∩ `IN_RELEASE(prev)` | person |
| `bugs reported by <COMPANY> … that did not require any fixes` | — / ~110 | `REPORTED_BY`∧`¬FIXED_BY` | content |
| `engineers who authored maximum PRs / dismissed maximum bugs` | — / 40 | `AUTHORED`(PR) with `EMP_*`→`eid_*` — **edge does not exist** | person |
| `company with maximum reopened bugs` | — / 20 | `REOPENED` status — **not in data** | company |

The last three are the honest core of the unanswerable set: they name relations the corpus
does not contain (`EMP_*` never maps to `eid_*` — Brief B; there is no reopened-bug state).
**A3 is satisfiable for all of them**, which is why the rule works.

---

## 4. Faithfulness and attribution — what runs locally for $0

For 577 of 815 answerable questions we emit **exact ID sets from a graph query**. There is no
generation, therefore no groundedness question — a `MATCH` cannot hallucinate an `eid_`. The
faithfulness problem exists only for the **238 `content` questions**.

| Model | Size | Score | Local cost | Verdict |
|---|---|---|---|---|
| **MiniCheck-Flan-T5-L** | 0.8B | **75.0 avg BAcc on LLM-AggreFact** | CPU/MPS, free | **Use this** |
| gpt-4o-2024-05-13 | — | 75.9 | paid | 0.9 pts better, not free |
| Claude-3.5 Sonnet | — | 77.2 | paid | — |
| Bespoke-MiniCheck-7B | 7B | 77.4 (SOTA) | commercial licence | no |
| Vectara HHEM-2.1-Open | 110M | 67.1 avg acc / 62.7 F1 | <600 MB RAM, ~1.5 s per 2k-token input on CPU | fallback if MiniCheck won't install |

**[cited]** — leaderboard at `llm-aggrefact.github.io`; MiniCheck is Tang, Laban, Durrett,
EMNLP 2024 (`2024.emnlp-main.499`), *"GPT-4-level performance but for 400× lower cost"*.
HHEM numbers from the Vectara model card.

**Recommendation.** Run MiniCheck-Flan-T5-Large over every `(generated sentence, evidence
artifact)` pair for the 238 `content` answers, on MPS, for $0. Emit a per-sentence
`supported: bool` + `support_seq: int` into the trace. This buys us the strongest thing a
judge can see — **every sentence of every prose answer carries a clickable citation that a
local NLI model independently scored** — at zero marginal cost. It also gives an honest
self-reported groundedness rate to put in the README, which is a number no other team will have.

**Do not** use AlignScore (needs its own checkpoint zoo), SelfCheckGPT (N forward passes; loses
to KG-Guard by 33 F1 on WebQSP and is the most expensive baseline in that table), or an
LLM-as-judge for groundedness (the Llama-4-Scout judge lost to *Random* on WebQSP).

---

## 5. Trace UX — and the trace record schema

### 5.1 What the evidence says

- **Wang et al., *From Agent Traces to Trust*, arXiv:2606.04990, Jun 2026** — a trace is
  five things **[cited]**: *trace sources* (reasoning, retrieval, tool use, memory,
  environment, multi-agent); *evidence units*; *execution units*; **provenance relations**
  (`support, derive, depend-on, contradict, invalidate, trigger, update`); and *granularity*
  (run / step / tool-call / parameter / claim / token). It distinguishes **structured logs**
  (chronological), **execution graphs** (dependency), and **evidence graphs** (claim→support).
  Honest note: it is a conceptual survey — *"implementation (schema definition, visualization,
  interaction models) remains open research."* No schema to copy; the taxonomy is the value.
- **CHI 2026 EA, `10.1145/3772363.3798613`** — reasoning should be presented in **stepwise,
  auditable units**, each **tied to a specific supporting evidence span**. And the finding that
  should govern our whole demo: **an incorrect rationale reduces trust significantly more than
  showing no rationale at all.** **[cited]**

**The consequence for us is not "render more".** It is: *render only what is mechanically
true.* Our trace is machine-generated from executed queries, so every line of it is checkable
— which is precisely the regime where showing reasoning helps. The moment we render a
narrative the system did not actually follow, we are worse off than rendering nothing.

### 5.2 What to render for a graph-traversal answer — five panes

1. **Slots** — what the question resolved to, and **what it didn't**, with the misses shown.
   (Not abstention triggers — evidence of honest scoping.)
2. **The seed set** — node ids + labels + natural keys. Small, concrete, checkable.
3. **The query, verbatim** — the exact Cypher that ran, with params inlined as they were
   interpolated (`sourceValues` cannot be a parameter — Brief A §0.2). Judges wrote this
   engine; they will read this pane first.
4. **The walk** — the returned paths, drawn. Node → edge type → node. Highlight the artifacts
   that survived filtering vs those dropped, with the predicate that dropped them.
5. **The answer, each element hyperlinked to the path that produced it**, and each `content`
   sentence carrying its MiniCheck `supported` flag. Plus the cost banner: `llm_calls: 0 ·
   cost_usd: 0.0000 · 41 ms`.

For an **abstention**, panes 1–3 are identical and pane 4 renders **the probe that came back
empty** — the same walk, greyed, with `paths_found: 0` and the `statement` string from §3.4.
*Rendering the failed probe is the product.* A vector system has nothing to put in that pane.

### 5.3 The trace record schema

Append-only, monotonic `seq`, discriminated on `stage`, lossless JSON, renderable with **no
database access**. Fields marked ← are lifted from the DeepSeek Harness patterns in §1.1.

```jsonc
{
  "schema_version": 1,                    // ← bump only when the WRITER's output changes
  "question_id": "TrendForce#a17",
  "question": "Find employee IDs of QA specialists who worked on the previous release of TrendForce?",
  "answer_type": "person",
  "records": [
    { "seq": 0, "stage": "scope", "ms": 2,
      "slots":      {"product":"TrendForce","release":"previous","role":"QA Specialist"},
      "unresolved": [], "vocab_misses": [],
      "required_relation": "IN_RELEASE",   // R(q) from the closed template map, §3.5
      "ignorable": false },

    { "seq": 1, "stage": "seed", "ms": 1, "source_seqs": [0],
      "nodes": [{"id":4000027,"label":"Product","key":"TrendForce"},
                {"id":5000061,"label":"Release","key":"TrendForce:dprox","label_":"previous"}],
      "actor_closure": {"member_of": 17, "authored": 9, "mentioned_in": 4,
                        "participated_in": 6, "union": 23} },   // §0.3 — must be logged

    { "seq": 2, "stage": "traverse", "ms": 41, "source_seqs": [1],
      "cypher": "CALL algo.MSpaths({sourceLabel:'Person', sourceProperty:'key', sourceValues:['eid_f944b0ee',...], relTypes:['AUTHORED','MENTIONED_IN','PARTICIPATED_IN','IN_RELEASE'], relDirection:'both', maxLen:3, pathCount:0, resultLimit:100000}) YIELD path RETURN path",
      "params": {"maxLen":3,"pathCount":0},     // scalars only; lists are interpolated
      "bound": "member_of", "bound_widened_to": "actor_closure",  // A4
      "hops_used": 3, "paths_returned": 412, "artifacts": 57,
      "header_reason": "initial" },              // ← initial | resume | change

    { "seq": 3, "stage": "filter", "ms": 2, "source_seqs": [2],
      "predicates": {"release":"previous","role":"QA Specialist"},
      "kept": 2, "dropped": 55,
      "drop_reasons": {"release_mismatch": 51, "role_mismatch": 4} },

    { "seq": 4, "stage": "answer", "ms": 1, "source_seqs": [3],
      "mode": "graph", "llm_calls": 0, "cost_usd": 0.0,
      "result": ["eid_f944b0ee","eid_4f731d34"],
      "evidence": {"eid_f944b0ee": [10021144, 10021702],     // artifact node ids
                   "eid_4f731d34": [10021144]},
      "groundedness": null }                     // set only for content answers
  ],
  "answer": ["eid_f944b0ee","eid_4f731d34"],
  "abstained": false, "abstain_reason": null,
  "llm_calls": 0, "cost_usd": 0.0, "total_ms": 47
}
```

**Five invariants, each assertable in ~3 lines:**

1. **`seq` is contiguous from 0** and strictly increasing. (Harness `invariant.ts:59`.)
2. **Answer-visible ⟺ logged** — every id in `answer` must appear in the `evidence` map, and
   every artifact id in `evidence` must appear in the `traverse` record it cites.
3. **`source_seqs` are back-references only** — every value < the citing record's `seq`.
4. **`cypher` is the string that was executed**, byte-for-byte. Never a pretty-print.
5. **`cost_usd` on the run equals the sum over records.** We claim near-zero cost; we prove it.

An unrecognised `stage` **without** `"ignorable": true` must make a reader refuse the trace
rather than render a partial one (§1.1c).

---

## 6. Recommended architecture

```
                    question (1,514)
                          │
    ┌─────────────────────▼─────────────────────┐
    │ 1  SCOPE     gazetteer + closed template   │  0 LLM   ~2 ms
    │              map → slots + R(q)            │
    │              never abstains  (A1)          │
    ├────────────────────────────────────────────┤
    │ 2  SEED      slots → node ids via id_map;  │  0 LLM   ~1 ms
    │              build actor closure A(p)      │
    ├────────────────────────────────────────────┤
    │ 3  TRAVERSE  algo.MSpaths along R(q),      │  0 LLM   40 ms–1.6 s
    │              maxLen ≤ 3; widen once (A4)   │
    ├────────────────────────────────────────────┤
    │ 4  FILTER    release / role / status /     │  0 LLM   ~2 ms
    │              doctype predicates            │
    ├──────────────┬─────────────────────────────┤
    │ 5a ABSTAIN   │ 5b ANSWER                    │
    │  |E_typed|=0 │  person/pr/url/company → set │  0 LLM
    │  emit probe  │  content (238)  → 1 LLM call │  1 LLM  ~3 s
    ├──────────────┴─────────────────────────────┤
    │ 6  VERIFY    MiniCheck-Flan-T5-L, content  │  0 LLM (local)  ~1 s
    │              answers only                  │
    ├────────────────────────────────────────────┤
    │ 7  EMIT      append-only trace, 5 invariants│
    └────────────────────────────────────────────┘
```

**Interfaces** (four functions, no framework):

```python
def scope(question: str) -> Scope                      # slots + required_relation, pure
def seed(scope: Scope, idmap: IdMap) -> Seeds          # node ids + actor closure
def traverse(seeds: Seeds, rel: str, k: int) -> Evidence   # returns paths + artifacts
def answer(ev: Evidence, scope: Scope) -> Answer | Abstention
```

Everything is a plain dataclass. There is no agent loop, no planner, no router, and no
self-verifier — **§2 shows every one of those is either neutral or negative at matched cost,
and our retrieval is not the thing they fix.**

---

## 7. Cost budget — the arithmetic

### 7.1 What actually needs a paid model

| Bucket | n | Method | Paid? |
|---|---|---|---|
| Unanswerable | 699 | emit `None` | **$0** — `evaluate.py:229-231` never calls the API for `None` |
| `person` / `pr` / `company` / `url` | 577 | our exact sets → `f1_score_sets` directly | **$0** — we skip the gpt-4o *extractor* because we emit IDs, not prose |
| `content` — **generation** | 238 | 1 call each | **paid** |
| `content` — **judging** | 238 | `answer_likert_score` (gpt-4o) | **paid, and optional** |

**Label the 577 number "extraction-free F1" and state that it is an upper bound on what the
official harness would return.** That is the honest framing (`herb-data-analysis.md` §8.1).

### 7.2 Token estimate per `content` question

Evidence is the median-52-citation set, truncated to a 30-artifact budget. Measured artifact
text runs ~120–400 tokens (slack short, documents long); budget **250 tokens mean**:

```
input  = 30 artifacts × 250 tok  + 400 tok prompt/instructions  =  7,900 tok
output = 300 tok
```

### 7.3 Generation cost, 238 questions, current list prices

| Model | $/Mtok in | $/Mtok out | input cost | output cost | **total** |
|---|---|---|---|---|---|
| gpt-4o | 2.50 | 10.00 | 238×7,900×2.50e-6 = **$4.70** | 238×300×10e-6 = **$0.71** | **$5.41** |
| **claude-haiku-4-5** | **1.00** | **5.00** | **$1.88** | **$0.36** | **$2.24** |
| gpt-4o-mini | 0.15 | 0.60 | $0.28 | $0.04 | **$0.32** |
| gpt-5-nano | 0.05 | 0.40 | $0.09 | $0.03 | **$0.12** |
| **claude-haiku-4-5 + Batch (−50%)** | 0.50 | 2.50 | $0.94 | $0.18 | **$1.12** |

Anthropic prices from the `claude-api` skill's current-models table; OpenAI from
`developers.openai.com/api/docs/pricing`, both read today. Batch API is **−50%** on both
providers.

### 7.4 Judging cost, if we reproduce the official likert judge

`answer_likert_score` sends question + reference + candidate ≈ 700 in / 80 out:

```
gpt-4o : 238 × (700×2.50e-6 + 80×10e-6) = 238 × 0.00255 = $0.61
```

### 7.5 Totals

| Line | Cost |
|---|---|
| 699 unanswerable | $0.00 |
| 577 set-typed answerable (extraction-free F1) | $0.00 |
| 238 `content` generation — **claude-haiku-4-5, Batch API** | **$1.12** |
| 238 `content` judging — gpt-4o likert (official-equivalent) | $0.61 |
| **Full 1,514-question run, end to end** | **$1.73** |
| Contingency: 3 full re-runs during iteration | $5.19 |
| **Ceiling with 3 re-runs** | **$6.92** |
| Reserve for the final leaderboard run at gpt-4o generation | +$5.41 |
| **Absolute worst case** | **$12.33** |

**Yes, the budget works — with ~8× headroom on the expected path.** The dominant term is
`content` generation, and it is 238 calls, not 1,500. The "official-harness-equivalent"
number, for the record: replacing our direct `f1_score_sets` with gpt-4o *extraction* on all
577 set questions adds `577 × (500×2.50e-6 + 60×10e-6) = $1.07`. Even that fits.

**Cost discipline in code:** the harness refuses to make a paid call unless
`--budget-usd` is passed and the running `cost_usd` total is below it. Fail loud, not silently
over budget.

---

## 8. Runnable skeleton — **written, run, and tested**

`scripts/harness/trace.py` + `scripts/harness/test_trace.py` are committed and **pass**.

```
$ .venv/bin/python -V && .venv/bin/python scripts/harness/test_trace.py
Python 3.12.13
happy path      : ["eid_f944b0ee", "eid_4f731d34"] | cost 0.0 | recs 5
abstain path    : abstained = True | reason structural_absence
content path    : llm_calls 1 | cost_usd 0.004712
negative tests:
  ok I3 back-reference    : ValueError: source_seq 5 is not a back-reference from seq 0
  ok unknown stage        : ValueError: unknown stage 'frobnicate' must set ignorable=True
  ok I2 answer unlogged   : AssertionError: I2: answer element with no evidence …
  ok I2 phantom evidence  : AssertionError: I2: evidence cites an artifact no traverse returned
  ok I4 missing cypher    : AssertionError: I4: traverse record has no verbatim cypher
  ok lossless-JSON gate   : ValueError: scope record field(s) ['blob'] are not JSON-serialisable
  ok I5 cost sum mismatch : AssertionError: I5: run cost does not equal the sum of record costs
  ok ignorable escape hatch accepted

FAILURES: 0
```
**[measured]** — 3 happy paths + 7 negative tests, one per invariant plus the two guards.
Also passes on the system `/usr/bin/python3` (3.9.6), so it has no version dependency.

> **A bug this found.** The first version's JSON gate let `json.dumps` raise a bare
> `TypeError` that named neither the stage nor the field, and no caller could catch it
> alongside the other guards. Running the negative test is what surfaced it; it now raises a
> `ValueError` naming the offending key. This is the kind of thing that would have shipped
> silently if the skeleton had been written and not executed.

`scripts/harness/trace.py` — the emitter and its invariants:

```python
"""Append-only trace with the five invariants asserted at emit time.
Renderable with no database access. Schema in answer-harness-sota.md §5.3."""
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
    records: list[dict] = field(default_factory=list)
    answer: object = None
    abstained: bool = False
    abstain_reason: dict | None = None
    _t0: float = field(default_factory=time.perf_counter, repr=False)

    def emit(self, stage: str, *, source_seqs: list[int] | None = None,
             ignorable: bool = False, **data) -> int:
        # A stage we do not know must be explicitly marked skippable (§1.1c).
        if stage not in KNOWN_STAGES and not ignorable:
            raise ValueError(f"unknown stage {stage!r} must set ignorable=True")
        seq = len(self.records)
        for s in (source_seqs or []):                       # Invariant 3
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
    if ans and ans["stage"] == "answer":                                     # I2
        ev = ans.get("evidence", {})
        assert set(map(str, t["answer"] or [])) <= set(map(str, ev)), \
            "I2: answer element with no evidence — answer-visible must be logged"
        reached = {a for r in recs if r["stage"] == "traverse"
                     for a in r.get("artifact_ids", [])}
        if reached:
            cited = {a for v in ev.values() for a in v}
            assert cited <= reached, "I2: evidence cites an artifact no traverse returned"
    for r in recs:                                                            # I4
        if r["stage"] == "traverse":
            assert isinstance(r.get("cypher"), str) and r["cypher"].strip(), \
                "I4: traverse record has no verbatim cypher"
    assert abs(t["cost_usd"] - sum(r.get("cost_usd", 0.0) for r in recs)) < 1e-9, \
        "I5: run cost does not equal the sum of record costs"
```

`scripts/harness/loop.py` — the pipeline, with the A4 widening ladder:

```python
"""One question in, one trace out. No agent loop by design — see §2 of
plan/context/answer-harness-sota.md for the measurements that rule one out."""
from trace import Trace
from hydra import read           # Brief A §5.3 NDJSON client, verbatim

INTERNAL_HOST = "sf-internal.slack.com"


def run(q: dict, gaz, idmap, budget) -> dict:
    t = Trace(q["id"], q["question"], q["type"])

    sc = gaz.scope(q["question"])              # slots + required_relation; NEVER abstains (A1)
    s0 = t.emit("scope", slots=sc.slots, unresolved=sc.unresolved,
                vocab_misses=sc.misses, required_relation=sc.relation)

    sd = idmap.seed(sc)                        # includes the full actor closure (§0.3)
    s1 = t.emit("seed", source_seqs=[s0], nodes=sd.nodes,
                actor_closure=sd.closure_counts)

    # --- A4: tight bound first, then widen once. The widened probe is ~3 ms. ---
    ev = traverse(t, s1, sd.member_of, sc.relation, k=2, bound="member_of")
    if not ev.artifacts:
        ev = traverse(t, s1, sd.actor_closure, sc.relation, k=3, bound="actor_closure")

    kept, dropped = apply_predicates(ev.artifacts, sc)
    s3 = t.emit("filter", source_seqs=[ev.seq], predicates=sc.predicates,
                kept=len(kept), dropped=len(dropped), drop_reasons=dropped)

    result = project(kept, q["type"])          # typed projection σ_τ

    if not result:                             # THE RULE: |E_typed| == 0, nothing else (A2)
        t.emit("abstain", source_seqs=[s3], paths_found=0,
               reason_code="structural_absence", missing_relation=sc.relation,
               probe=ev.probe, cypher=ev.cypher,
               statement=explain_absence(sc, ev))
        return t.finish(answer=None, abstain_reason={"code": "structural_absence"})

    if q["type"] != "content":                 # 577 of 815 — zero LLM, zero dollars
        t.emit("answer", source_seqs=[s3], mode="graph", llm_calls=0, cost_usd=0.0,
               result=result, evidence=evidence_map(result, ev))
        return t.finish(answer=result)

    text, cost = budget.generate(q["question"], kept)   # 238 only; raises if over budget
    supported = minicheck(text, kept)                   # local, MPS, $0
    a = t.emit("answer", source_seqs=[s3], mode="llm", llm_calls=1, cost_usd=cost,
               result=text, evidence=evidence_map(kept, ev))
    t.emit("verify", source_seqs=[a], model="MiniCheck-Flan-T5-L",
           sentences=supported, llm_calls=0, cost_usd=0.0)
    return t.finish(answer=text)


def traverse(t, src_seq, sources, rel, k, bound):
    # sourceValues CANNOT be a parameter — Brief A §0.2. Interpolate, keep body < 1 MB.
    vals = ",".join(f"'{v}'" for v in sources)
    rels = ",".join(f"'{r}'" for r in rel_types(rel))
    cy = (f"CALL algo.MSpaths({{sourceLabel:'Node', sourceProperty:'key', "
          f"sourceValues:[{vals}], relTypes:[{rels}], relDirection:'both', "
          f"maxLen:{k}, pathCount:0, resultLimit:100000}}) YIELD path RETURN path")
    _, rows = read(cy)                                  # pathCount:0 = all minimum-weight
    arts = {n["id"] for r in rows for n in r[0]["value"]["nodes"] if "Artifact" in n["labels"]}
    seq = t.emit("traverse", source_seqs=[src_seq], cypher=cy, bound=bound,
                 hops_used=k, paths_returned=len(rows), artifacts=len(arts),
                 artifact_ids=sorted(arts))
    return Evidence(seq=seq, artifacts=arts, cypher=cy, probe={"bound": bound, "max_len": k})
```

---

## 9. Do **NOT** use these — the evidence is weak or negative

| Technique | Why not | Evidence |
|---|---|---|
| **Lexical / slot-failure abstention** (the plan's rule (a)) | Wrongly abstains on 101 answerable questions; ceilings at 73.5% on the 699 | §0.1 **[measured]** |
| **`MEMBER_OF`-bounded traversal** | Silently loses 50 of 260 `person` questions | §0.3 **[measured]** |
| **`@`-only mention regex** | Loses 12 gt eids that appear only as bare `eid_x` | §0.3 **[measured]** |
| **`REPLY_TO` edge** | `ThreadReplies` is empty in 0/33,632 records — the edge is unbuildable | §0.3 **[measured]** |
| **Confidence-threshold abstention** | Output confidence AUROC **0.54–0.67** on answerability (chance-adjacent on CREPE: 0.50–0.58) | arXiv:2607.08456 **[cited]** |
| **Conformal prediction / risk-coverage tuning** | No score to calibrate, exchangeability violated by the two-file split, and abstention has zero payoff on 815 questions | §3.3 |
| **Intrinsic self-verification / self-critique** | GPT-4 HotpotQA **49.0 → 43.0** after two rounds; every model drops on every benchmark | Huang et al. ICLR 2024, Table 3 **[cited]** |
| **Multi-agent debate** | **83.0 vs 88.2** for self-consistency at 9 matched responses | ibid. Table 7 **[cited]** |
| **HERB's own `finish_agent` retry loop** | An extra gpt-4o call per question to do exactly the thing above | `metadata_search_functions.py:426-442` |
| **ReAct-style agent loop** | 27.4 EM, *below* plain CoT's 29.4; 23% of its errors are empty/uninformative search — the thing we are replacing | ReAct Table 1–2 **[cited]** |
| **Adaptive retrieval routing** | Deleting the router **beats** it by +1.8 EM / +1.9 F1 (p<0.001) | arXiv:2606.21553 Table 2 **[cited]** |
| **Retrieval depth > 2–3 hops** | steps-2→steps-5 is worth **0.3 EM**; and Brief A measured `pathCount:0` adds **zero** artifacts past maxLen 1 while costing real time | ibid.; `hydradb-capabilities.md` §0.3 |
| **Query decomposition via LLM** | +1.4 EM for an extra LLM call that **doubles** per-question latency; we have no lexical retriever to guide | ibid. **[cited]** |
| **LLM-as-judge for groundedness** | All three Llama-4-Scout variants score **below Random** on WebQSP (36.5–41.0 vs 49.6) | KG-Guard Table 2 **[cited]** |
| **SelfCheckGPT-style sampling** | N forward passes per answer; loses to a 305×-smaller graph model by 33 F1 | ibid. **[cited]** |
| **Reasoning budget to improve abstention** | Reasoning fine-tuning **degrades** abstention ~24%; scaling has *"almost no effect"* | AbstentionBench **[cited]** |
| **Copying the DeepSeek Harness plugin architecture** | 453k lines / 219 packages solving a composability problem we do not have | §1.3 |
| **Rendering a narrative "reasoning" pane** | An incorrect rationale reduces trust *more than showing no rationale* — render only executed queries | CHI 2026 EA **[cited]** |
| **Optimising a coverage/risk frontier** | HERB gives no abstention reward on the answerable set; the frontier does not exist | §3.1 **[measured]** |

---

## 10. What I did **not** verify — stated explicitly

1. **The trace emitter is tested; the pipeline is not.** `scripts/harness/trace.py` runs and
   its 10 tests pass (§8). `loop.py` is a **skeleton** — no graph is loaded, and the Cypher in
   it follows Brief A's corrected forms but **has never executed**. `gaz`, `idmap`, `budget`,
   `minicheck`, `project`, `apply_predicates` and `explain_absence` are all unwritten.
2. **I did not run MiniCheck.** The 75.0 BAcc is from the published leaderboard, not my machine.
   Install and confirm it runs on MPS before committing to §4.
3. **The token estimate in §7.2 is an estimate** (250 tok/artifact mean), not a measurement.
   Run `count_tokens` on 20 real evidence bundles before the final run. Every dollar figure
   scales linearly with it, and the headroom is ~8×.
4. **`oracle_eval.py` has still not been run** — the perfect-retrieval ceiling remains unknown.
5. **The template→relation map (§3.5) covers the measured families**, but I derived
   `R(q)` by hand for eight families, not all 142 unanswerable / 357 answerable templates.
   The long tail needs the same treatment before the final run; budget half a day.
6. **The `EXTERNAL_DEMO` rule is 100% over 30 products — n=30.** It is exact on this corpus.
   It is not a general principle about the world.
