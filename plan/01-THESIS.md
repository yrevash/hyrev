# Thesis — Why This Wins

> **Status: revised 17 Aug 2026, Stage 2.** Reconciled against Briefs A–D in `context/`.
> Where the pre-research argument was wrong, the old claim is kept in a note and marked
> **[revised]** so the reversal is legible. Nothing here is an estimate presented as a result.

## The one-sentence claim

> **HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall. A graph walks to the complete evidence set; vector search cannot. We turn retrieval from a similarity problem into a traversal problem.**

Everything else follows from that. It survived the research. Three of the five supporting
arguments underneath it did not, and are rewritten below.

---

## 1. The benchmark authors already told us what's broken

From the HERB abstract ([arXiv 2506.23139](https://arxiv.org/abs/2506.23139)):

> "even the best-performing agentic RAG methods achieve an average performance score of **32.96**... we highlight **retrieval as the main bottleneck**: existing methods struggle to conduct deep searches and retrieve all necessary evidence. Consequently, they often reason over partial context, leading to significant performance degradation."

We are not guessing where to compete. The authors published it.

### 1.1 But HERB publishes no retrieval metric — say this before a judge says it **[revised]**

Measured in Stage 0 (`context/herb-data-analysis.md` §8.1), from HERB's own source:

- `citations` is **never scored anywhere in the codebase.** It is only ever *carried*:
  `oracle_eval.py:97-98` feeds it in as gold context; `rag.py:205` and `product_rag.py:151`
  pass it through. The only `precision`/`recall` in the repo is inside `f1_score_sets`, and
  that runs on **answers**.
- **32.96 is an answer score, not a retrieval score.** There is no published retrieval
  baseline to beat.

Therefore, stated exactly:

> **Our retrieval recall is a metric we define ourselves: |retrieved ∩ citations| / |citations|.
> It is well-founded — it measures precisely what the paper's prose blames — but it is not
> comparable to any published number, and we will never present it as such. The only baseline
> that exists is the one we build: BM25 over the same corpus, on the same questions.**

That is why the Phase 3 gate says "≥ 0.85 **and clearly above BM25**". The BM25 clause is not
extra rigour; it is the entire external validity of the number.

## 2. The number that explains 32.96

Measured directly from the data (`context/herb-data-analysis.md`):

```
citations per question:   min 11   median 52   max 683
```

A system must retrieve a **median of 52** supporting artifacts to answer one question. Vector
RAG with top-k = 10–20 physically cannot. Better embeddings do not fix this — **the ceiling is
structural, not semantic.** You cannot rank your way to 52 documents when you only return 20.

HERB's own baseline is a `ReActAgent(max_iterations=10)` over an ensemble BM25+vector
retriever at `similarity_top_k=20` (`react.py:135-141`, `rag.py:27-33`) — 20 against a median
of 52. Brief D §2.2 also notes ReAct's own failure analysis attributes **23% of its errors to
"search return empty or does not contain useful information."** That 23% is our number.

## 3. Why traversal reaches 52 and similarity doesn't

Scope reduction, in three steps — and the first step is now **measured against a live HydraDB
node**, not projected:

```
38,600 artifacts
   → 1,287 per product        algo.MSpaths maxLen:1 pathCount:0 → 0.16 s, exactly 1287   [Brief A §0.3]
   → release / channel / role / thread scoping   (exact, from typed edges)
   → ~52 artifacts            (the citation set)
```

Vector search hunts 52 needles in a haystack of 38,600 and ranks by similarity. The graph
*walks to them* by structure. Every hop is exact, not probabilistic.

## 4. The questions are database queries wearing a costume

| Question | What it actually is |
|---|---|
| "Find employee IDs of Product Managers who worked on the previous release of TrendForce" | `SELECT` over Person filtered by role, joined to Release, joined to Product |
| "Find the name of company that has the maximum number of resolved bugs in PitchForce" | `GROUP BY company ORDER BY count DESC LIMIT 1` |
| "links to the PRs for the NLP enhancements in SearchFlow that need to be merged" | filter PRs by product + topic + `merged = false` |

Ground truth is **exact sets** — 260 lists of `eid_*`, 347 other lists, 208 scalars. Not prose.

**Consequence: for `person`, `pr`, `url`, and `company` types — 577 of 815 answerable questions
— the answer is a graph query result, not generated text.** No LLM in the answer path at all.
Cheaper, faster, and *more correct* than generation, because a graph query cannot hallucinate
an employee ID.

Two honesty constraints on that claim, both from Stage 0 §8.1:

1. HERB's harness runs a **gpt-4o extractor** over prose answers before comparing sets. Because
   we emit ID sets directly, we call `f1_score_sets` on our structured output and skip the
   extractor. Label that number **"extraction-free F1"** and state that it is an **upper bound**
   on what the official harness would return.
2. `pr` is folded into `url` for reporting (`evaluate.py:209-210`), so the paper's per-type
   table has four buckets and its `url` bucket is 187 questions, not 20.

## 5. Abstention is structural — but not for the reason we first wrote **[revised]**

> **What this section used to say, and why it was wrong.** It claimed the 699 unanswerable
> questions fail at scope resolution — *"there are no competitor product nodes in the ontology"*
> — so we abstain when a slot fails to resolve. **Brief D §0.1 measured that and it is false,
> and expensively so.**

Measured over all 1,514 questions (Brief D §0.1):

| | |
|---|---|
| Answerable questions containing "competitor" | **50**, with real ground truth |
| Unanswerable questions containing "competitor" | 70 |
| Products where competitor questions are **answerable** | **10** |
| Products where they are **unanswerable** | 20 |
| Products in **both** | **0** |
| Exact question strings appearing in both sets | **0** |

```
templates: 357 answerable, 149 unanswerable, 16 shared
questions under a shared template: 185 unanswerable / 101 answerable
→ a lexical/template abstention rule ceilings at 73.5% recall on the 699
  AND wrongly abstains on 101 answerable questions
```

Abstaining on an answerable question scores exactly **0.0** — identical to being entirely
wrong, and worse than a bad guess (Stage 0 §8.1; re-verified Brief D §0.4). So those 101 are
pure lost score. **No rule that reads the question text can work here.**

**The rule that does work is emptiness of a typed evidence set**, and on the competitor case it
is exact:

```
RULE: a Url node whose netloc != 'sf-internal.slack.com' and whose path contains '/demo'
      is an EXTERNAL_DEMO  (⇒ competitor evidence)

  TP=10  FP=0  TN=20  FN=0   over all 30 products
  and all 30 gold URL answers are recovered by the rule
```

The naive variant — "does this product's corpus contain *any* demo URL" — scores **33%**
(TP=10, FP=20). "Any demo URL not containing the product name" still returns non-empty for
14 of the 20 unanswerable products.

> **The design conclusion, and it is the most important sentence in this document:**
> **the precision of structural abstention equals the precision of the edge typing.**
> Where the ontology has a typed edge for the relation the question names, abstention is exact
> and free. Where it only has co-occurrence, "traversal returned zero" over-answers.
> Budget ingest effort for edge typing, not for abstention logic.

A vector store always returns its top-k. The generator sees plausible-looking context and
invents an answer. We return the probe that came back empty, and render it.

### 5.1 The sharpest single result in the dataset

The template *"What are the changes suggested by \<role\> to improve the \<document\> for
\<product\>?"* appears **93 times answerable and 200 times unanswerable** — **293 questions,
19.4% of the benchmark** — over 50 (product, document) slots. In **31** slots the same product
and document appear on both sides, differing only in the role named. **In 0 of 50 slots is the
same role both answerable and unanswerable** (Stage 0 §8.4, re-verified Brief D §0.2).

Answerability is decided by the presence or absence of one typed edge:
`(Person with role R) -[:COMMENTED_ON]-> (Document D)`. That is a graph property we can
*prove*, it needs no LLM, and a vector system cannot express "this role never commented".

**This is a headline capability, not a footnote.** Brief A §9.3 measured the check itself:
path-existence at k=3 with a CSC generation is **3 ms**, negatives cost the same as positives,
and the batched 50-source × 683-target form runs in **0.11 s**.

## 6. Entity resolution: the trap everyone else walks into — and the trap we nearly walked into **[revised]**

> **What this section used to say.** That structural entity resolution is one of the two hard
> parts of the project, and that channel-slug → person resolution is our flagship. **Brief B
> measured both claims and both are wrong.**

**HERB contains no entity-resolution problem.** Measured (Brief B §0.1–0.2):

```
questions containing an employee full name : 0 / 1514
questions containing any first name        : 0 / 1514
questions containing any last name         : 0 / 1514
ground-truth person eids, total            : 1053
  present in a structured actor field of a cited artifact : 1053/1053 = 100.0%
  questions whose FULL answer set is covered by field reads: 260/260 = 100.0%
```

People are always requested by **role**, never by name. Every person reference in the corpus is
already an explicit `eid_*` string in a structured field or a literal inside message text.
There is no matcher to build, no blocker, no linkage model, and **no clustering step — so
transitive over-merging is not merely unlikely, it is structurally impossible.**

The lexical danger is real, and it remains the best thing we can *show*:

```
530 employees → 98 distinct names.  "Hannah Taylor" = 10 people.  524/530 (98.9%) share a name.
name-string hits in slack text: 12,636
  candidates before team scoping: mean 47.25   after team scoping: mean 4.92
  uniquely resolved after scoping: 1374/12636 = 10.9%
→ building MENTIONED_IN from prose names would create ~62,000 wrong edges
```

**We build `MENTIONED_IN` from the literal `eid_[0-9a-f]{8}` and from nothing else.** That is
the counterfactual demo: *"we could have had a bigger graph; it would have been wrong."*

The channel-slug ablation stays, **relabelled**. It is a *robustness demonstration and
regression test*, not a pipeline stage: channel ownership is read exactly from the
`@eid_… created this channel` notice in 302/302 channels. With that notice masked, scored
through a live HydraDB node in 34.9 ms over two queries (Brief B §4.4):

| | accuracy on 232 labelled channels |
|---|---|
| 0 name only (expected under random tiebreak) | 44.8/232 = **19.3%** |
| 1 name + `MEMBER_OF` intersection | 173.8/232 = **74.9%** |
| 2 name + `MEMBER_OF` + role | 224.0/232 = **96.6%** |
| 3 + activity rank | 227.0/232 = **97.8%** |
| 4 **the exact field read we actually ship** | 232.0/232 = **100.0%** |

Note that the plan's original two-signal version — name ∧ team — leaves exactly one candidate
in only **121/232 = 52.2%** of cases. The missing third constraint is `role`. And the reason
role works ("all 232 channel creators are Engineering Leads") is a **regularity of this
synthetic dataset that we measured**, not a general technique. It must be presented that way.

## 7. Conflict resolution: cut, on evidence and on schedule **[revised]**

> **What this section used to say.** That HERB's three dated document generations are the
> brief's "statements that flatly contradict each other", and that truth discovery has a
> concrete home here. **Stage 0.2 measured it and it does not.**

| Transition | pairs | same author | verbatim sentence survival | sections dropped |
|---|---|---|---|---|
| **REVISION** (codename stable) | 200 | 150/200 | **0.759** | 43/200 pairs |
| **NEW_RELEASE** (codename changes) | 50 | **0/50** | **0.002** | 50/50 pairs |

Revisions *extend*: 76% of sentences survive verbatim, nothing is retracted. New releases share
2 sentences out of 1,262 and no author — they are different documents about different releases,
which is a **scoping** problem solved by binding traversal to a release node.

A numeric-conflict scan over all 250 consecutive pairs returned 3 hits, of which 2 survive
reading, and both are *supersession by recency over non-overlapping forecast windows*
(FeedbackForce 42.2% [2020–2027] → 38.1% [2023–2030]; SupportForce 26.2% [2021–2028] →
28.5% [2022–2029]). Logically compatible, not contradictory.

**And the decisive test is not whether contradictions exist but whether the benchmark scores
resolving one. No question in the 1,514 does.** Where a question spans generations, ground
truth *unions* them: 90 `person` questions cite 2+ generations, and in **0 of 90** is any
generation's author excluded.

**What we keep:** temporal supersession — the latest generation wins for a scalar restated
within one release, and a reverted PR is no longer merged. An ordering rule on typed edges, a
fraction of the cost of the phase it replaces.

**What we cut, and why the wording matters:** truth discovery (TruthFinder / JMLE) is cut
**on evidence and on schedule, not because it is impossible.** EnterpriseRAG-Bench does ship
**20 scored `conflicting_info` questions** (18 of which span more than one source, Brief C
§0.6), so a conflict demo has a real venue — it is simply not where four days buy the most
score. Say that plainly rather than pretending the capability is unreachable.

## 8. What we can measure for $0

| Metric | Method | Cost |
|---|---|---|
| Retrieval recall / precision / F1 (**our own definition**, §1.1) | set comparison vs `citations` | $0 |
| Answer extraction-free F1 (person, pr, url, company — 577 q) | `f1_score_sets` on our ID sets | $0 |
| Abstention accuracy (699 q) | binary classification | $0 |
| Groundedness of prose answers (238 q) | MiniCheck-Flan-T5-L locally on MPS *(unvalidated: not yet run — Brief D §10.2)* | $0 |
| Content answer quality (238 q) | LLM generation + judge | **$1.73 full run; $12.33 absolute worst case** (Brief D §7.5) |

**~70% of the benchmark is evaluable with zero API spend.** We iterate all day and only spend
at the end. And the metric we can measure most cheaply — retrieval recall — is precisely the
one the paper's prose blames.

## 9. Why HydraDB is load-bearing

Not decorative, and now measured rather than asserted (Brief A):

- **Multi-type traversal.** Plain `MATCH` accepts exactly one relationship type per pattern —
  verified, the server rejects anything else with `relationship pattern must have exactly one
  type in Query engine`. `algo.MSpaths` takes `relTypes: [...]`, many sources, many targets,
  bounded depth, weights and costs, resolved server-side with no client fan-out.
- **There is no `sourceValues` cardinality cap** — the risk Stage 0 flagged as project-killing.
  12,000 string values in one call parsed and executed in **623 ms**; HERB's worst case,
  **683 sources × 683 targets, runs in 0.17 s at depth 2 and 1.6 s at depth 3** with an index
  generation present. The real ceiling is depth: cost grows ≈4× per hop.
- **Structural abstention is the strongest thing in the engine and it is cheap.**
  Path-existence with a CSC generation: 26 ms at k=2, **3 ms at k=3**, 12 ms at k=6, on
  105k nodes / 420k edges. True negatives cost the same as true positives.
- **Evidence ranking.** Weighted path cost ranks by how nodes connect, not by embedding
  distance — with the constraint that weight lives on the *relationship*, is a **sum**, and
  **lower ranks first**, so trust must be stored as `1/trust` or `-log(trust)`.
- **Disambiguation as traversal.** The 232-case ER ablation runs entirely in the database:
  34.9 ms, two queries.

The one correction the research forces: **`sourceValues`, `targetValues` and `relTypes` cannot
be parameters** — they must be inline literal string lists built by interpolation
(`composite parameter $products is only supported as an UNWIND input`). The capability is
intact; the syntax in the old plan was not. See `03-ARCHITECTURE.md` §4.

If a judge asks "what would you lose without HydraDB", the answer is: retrieval, abstention,
ranking, and disambiguation. All four, with the timings above.

---

## The three demo moments

Fixed targets. Everything we build serves these.

1. **The graph we did not build.** Side-by-side edge counts: `MENTIONED_IN` from `eid_`
   literals versus `MENTIONED_IN` from names — ~62,000 edges we could have had, and they would
   have been wrong. Then the masked-label ablation, 19.3% → 100%, running in HydraDB in 34.9 ms.
2. **The correct refusal.** Ask about competitor products. Every other demo hallucinates.
   Ours shows the `EXTERNAL_DEMO` probe returning zero paths in 3 ms and says so — and then
   answers the *same question on AnomalyForce*, where the edge exists, with the three gold URLs.
   That contrast is the whole argument in fifteen seconds.
3. **The why-trace.** Every answer renders the walk actually taken — slots → seed → the
   verbatim Cypher → the paths → the evidence — with `llm_calls: 0 · cost_usd: 0.0000`.
   Explainability is what enterprise buyers pay for, and the judges wrote the engine.

## What would make this lose

- No UI. A notebook loses to a worse system with a frontend.
- HydraDB reduced to a key-value store, or retrieval degenerating into a Python loop over
  `MATCH` results.
- Reporting a number we tuned on, or presenting our recall metric as comparable to a
  published one.
- Presenting the ER ablation as a shipped pipeline stage, or the "channel creators are
  Engineering Leads" regularity as a general algorithm. A judge who catches that is right to
  mark us down.
