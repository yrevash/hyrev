# Architecture

The system, the ontology, and the query pipeline. Derived from the measured analysis in `context/herb-data-analysis.md` — read that first.

---

## 1. Shape of the system

```
                   ┌──────────────────────────────────────────┐
   HERB JSON  ───► │  INGEST      structural, zero LLM        │
   (28.9 MB)       │  parse → entities → edges → id-map       │
                   └──────────────────┬───────────────────────┘
                                      ▼
                   ┌──────────────────────────────────────────┐
                   │  RESOLVE     structural ER, zero LLM     │
                   │  channel slug → eid, transcript name →   │
                   │  eid, doc generation → SUPERSEDES chain  │
                   └──────────────────┬───────────────────────┘
                                      ▼
                   ┌══════════════════════════════════════════┐
                   ║          H Y D R A D B                   ║
                   ║  ontology graph · path procedures        ║
                   ╚══════════════════┬═══════════════════════╝
                                      ▼
   question  ────► ┌──────────────────────────────────────────┐
                   │  QUERY PIPELINE  (all stages traced)     │
                   │  1 scope   2 seed   3 traverse           │
                   │  4 filter  5 answer 6 abstain            │
                   └──────────────────┬───────────────────────┘
                                      ▼
                        answer + evidence + full trace
                                      ▼
                   ┌──────────────────────────────────────────┐
                   │  FRONTEND — renders the trace as a walk  │
                   └──────────────────────────────────────────┘
```

**The LLM appears in exactly one place:** step 5, and only for `content`-type questions (238 of 815). Everywhere else the answer is a graph query result.

---

## 2. The ontology

### Node labels

| Label | Natural key | Properties | Count (HERB) |
|---|---|---|---|
| `Person` | `eid_*` | `eid`, `name`, `role`, `location`, `org` | 530 |
| `Customer` | `CUST-*` | `cust_id`, `name`, `role` | 120 |
| `Company` | company name | `name` | ~40 |
| `Product` | product name | `name` | 30 |
| `Release` | `<product>:<codename>` | `codename`, `generation`, `label`, `first_date` | ~90 |
| `Channel` | `channelID` | `name`, `channel_id`, `kind`, `slug` | ~180 |
| `DocType` | type string | `name` | 5 |
| `Artifact` | artifact `id` | `aid`, `kind`, `date`, `title` | 38,600 |

`Artifact` carries a second label for its kind: `Slack`, `Document`, `Transcript`, `PR`, `Url`.
`Release.label` ∈ `previous` | `current` | `latest`, assigned by date order per product.
`Channel.kind` ∈ `planning` | `develop` | `bug`, parsed from the name prefix.

### Edge types

All directed, one type per pattern (HydraDB constraint).

| Edge | From → To | Source in data |
|---|---|---|
| `MEMBER_OF` | Person → Product | `product.team[]` |
| `SERVES` | Product → Customer | `product.customers[]` |
| `WORKS_AT` | Customer → Company | `customers_data.company` |
| `REPORTS_TO` | Person → Person | `salesforce_team.json` |
| `OF_PRODUCT` | Release → Product | derived from doc id prefixes |
| `ABOUT_PRODUCT` | Artifact → Product | the product file it came from |
| `IN_RELEASE` | Artifact → Release | doc id prefix; channel codename; date window |
| `AUTHORED` | Person → Artifact | `document.author`, `slack.Message.User.userId` |
| `PARTICIPATED_IN` | Person → Artifact | `transcript.participants[]` |
| `MENTIONED_IN` | Person → Artifact | `@'eid_*'` in slack text |
| `IN_CHANNEL` | Artifact → Channel | `slack.Channel.channelID` |
| `CHANNEL_OF` | Channel → Product | channel name suffix |
| `OWNS_CHANNEL` | Person → Channel | channel slug, **resolved structurally** |
| `REPLY_TO` | Artifact → Artifact | `slack.ThreadReplies` |
| `HAS_DOCTYPE` | Artifact → DocType | `document.type` |
| `SUPERSEDES` | Artifact → Artifact | same product + doctype, later generation |
| `MENTIONS_CUSTOMER` | Artifact → Customer | company/customer name in text |

### Node IDs — HydraDB requires non-negative integers

There are no string node ids. We own the mapping.

**Rule:** a single global counter. Assign sequentially over natural keys sorted by `(label, natural_key)`. Persist to `data/id_map.json`. Deterministic across runs — same input, same ids, so the graph is reproducible and diffable.

Do **not** hash. Hash collisions are silent corruption and you will not find them.

Reserve ranges per label purely for debuggability:
```
Person    1_000_000+     Customer  2_000_000+     Company  3_000_000+
Product   4_000_000+     Release   5_000_000+     Channel  6_000_000+
DocType   7_000_000+     Artifact 10_000_000+
```

---

## 3. Entity resolution — structural, not lexical

**Read `context/herb-data-analysis.md` §4 before writing any of this.** 530 employees share 98 names; "Hannah Taylor" is ten different people. **Name similarity is not a signal here. It is noise.**

Three real ER tasks, all solved by structure:

### (a) Channel slug → person
Channels are named `bug-iansmith-TrendForce`, `develop-juliataylor-TrendForce`.

```
slug "iansmith" → candidates = all Person WHERE normalize(name) == "iansmith"   (N candidates, N > 1)
                → intersect with MEMBER_OF → Product("TrendForce")
                → if exactly one survives: resolved
                → if >1 survives: rank by activity in that channel's artifacts
                → if 0: report, do not guess
```

**This is the flagship demo.** String matching alone returns N people and cannot choose. The graph intersection returns one. Build the ablation that shows both.

### (b) Transcript attendee name → person
`transcript.transcript` opens with `"Attendees\nIan Smith, Julia Taylor, ..."` while `transcript.participants` holds eids. Use the participants list as the candidate set and match names within it. Where the name is ambiguous *inside* the participant list, fall back to product-team context.

This also gives us **free ground truth**: mask `participants`, resolve from the text, compare. That is a real ER evaluation with no labelling effort.

### (c) Document generation → SUPERSEDES chain
Per product, five doc types × three generations:
```
dprox_market_research_report_final     2025-02-23   generation 1  (previous)
latest_daix_market_research_report     2025-04-05   generation 2
new_daix_market_research_report        2026-03-27   generation 3  (latest)
```
Group by `(product, doctype)`, order by date, link `SUPERSEDES` newest → oldest.

### Not attempted, and why
`EMP_*` GitHub logins (4,590 of them) have **no mapping to eids anywhere** in the metadata, and PR links point at `github.com/apache/kafka/...` — anonymised real PRs, a separate population. Sampled `pr` questions ask about PR content, not identity. **Phase 2 must confirm this across all 167 `pr` questions and report.** If any require EMP→eid linking, escalate; do not silently guess.

---

## 4. Query pipeline

### Stage 1 — Scope resolution (deterministic, no LLM)

Extract slots from the question by gazetteer matching:

| Slot | Source of vocabulary | Example |
|---|---|---|
| product | the 30 product names | "TrendForce" |
| release | `previous`/`prior` → gen 1; `latest`/`new`/`current` → max gen | "previous release" |
| role | distinct `employee.role` values | "Product Managers" |
| company | the ~40 company names | "CloudSync" |
| customer | the 120 customer names | |
| doctype | the 5 document types | |
| status | `resolved`/`unresolved`, `merged`/`need to be merged` | |
| answer_type | question stem → `person`/`pr`/`url`/`company`/`content` | "Find employee IDs of" → person |

All exact/normalised string matching against closed vocabularies. **No model. No embeddings.** These vocabularies are small and fully known.

### Stage 2 — Seed
Map resolved slots to integer node ids via `id_map`.

### Stage 3 — Traverse ← **where HydraDB does the work**

Use the **path procedures, not `MATCH`**. Plain `MATCH` takes one relationship type per pattern; `algo.MSpaths` takes a `relTypes` list, many sources, many targets, bounded depth, and weights — resolved server-side with no client fan-out.

```cypher
CALL algo.MSpaths({
  sourceLabel: 'Product',
  sourceProperty: 'name',
  sourceValues: $products,
  relTypes: ['ABOUT_PRODUCT','IN_RELEASE','IN_CHANNEL','CHANNEL_OF',
             'AUTHORED','PARTICIPATED_IN','MENTIONED_IN','REPLY_TO'],
  relDirection: 'both',
  maxLen: $depth,
  pathCount: $k,
  resultLimit: $limit
})
YIELD path, pathCost
RETURN path, pathCost
```

Collect every `Artifact` on the returned paths. That is the candidate evidence set.

**Target: recall ≥ 0.90 against `citations` at median 52 artifacts.** That is the number that beats 32.96.

### Stage 4 — Filter
Apply `status`, `doctype`, `release` predicates to the candidate set.

### Stage 5 — Answer

| answer_type | n | How |
|---|---|---|
| `person` | 260 | Return the `Person` nodes reached. **No LLM.** |
| `pr` | 167 | Return `PR.link` for reached PR nodes. **No LLM.** |
| `url` | 20 | Return `Url.link`. **No LLM.** |
| `company` | 130 | Aggregate over reached artifacts, `GROUP BY` company, apply max/count. **No LLM.** |
| `content` | 238 | Assemble evidence text → **one LLM call.** |

577 of 815 answerable questions never touch a model. A graph query cannot hallucinate an employee ID.

### Stage 6 — Abstention

Abstain if **any** of:

```
(a) a required slot fails to resolve against its closed vocabulary
    → e.g. "competitor products": no Product node matches, no such entity class exists
(b) traversal returns zero artifacts
(c) the answer set is empty after filtering
```

Every unanswerable question sampled so far fails at (a) — they ask about competitor products, which do not exist in the ontology. **This should score very high on the 699, and it costs nothing.**

Emit the reason, not just the refusal: *"No entity matching 'competitor products' exists in the ontology; 0 candidate nodes; traversal not attempted."*

---

## 5. Trace model

The trace is a product feature, not a log. Every stage appends one record.

```jsonc
{
  "question_id": "...",
  "question": "...",
  "stages": [
    { "stage": "scope",     "slots": {"product":"TrendForce","release":"previous","role":"Product Manager"},
      "unresolved": [], "vocab_misses": [], "ms": 3 },
    { "stage": "seed",      "nodes": [{"id":4000007,"label":"Product","name":"TrendForce"}], "ms": 1 },
    { "stage": "traverse",  "cypher": "CALL algo.MSpaths({...})",
      "params": {...}, "paths_returned": 412, "artifacts": 57, "ms": 88 },
    { "stage": "filter",    "predicates": {"release":"previous"}, "kept": 52, "dropped": 5, "ms": 2 },
    { "stage": "answer",    "mode": "graph", "llm_calls": 0,
      "result": ["eid_aa99608e","eid_5b61c55e"], "ms": 4 }
  ],
  "answer": [...],
  "abstained": false,
  "abstain_reason": null,
  "evidence": ["dprox_product_vision_document_final", "..."],
  "cost_usd": 0.0
}
```

Rules:
- `cypher` is the **real query that ran**, verbatim. The frontend shows it. Judges will read it.
- `llm_calls` and `cost_usd` on every trace. Non-negotiable — we claim near-zero cost, so we must prove it.
- A trace must be renderable with no access to the database.

---

## 6. Ontology alignment

The track names this as one of two hard parts, and most teams will skip it entirely.

**In HERB:** six artifact types with incompatible field names must map onto one `Artifact` supertype.

| Concept | slack | documents | transcripts | prs | urls |
|---|---|---|---|---|---|
| identity | `id` | `id` | `id` | `id` | `id` |
| timestamp | `Message.User.timestamp` | `date` | `date` | `created_at` | — |
| actor | `Message.User.userId` | `author` | `participants[]` | `user.login` | — |
| body | `Message.User.text` | `content` | `transcript` | `summary` | `description` |
| container | `Channel.channelID` | — | — | repo | — |

That table **is** a schema alignment, and we should produce it by algorithm rather than by hand, then show it agreeing with the hand-written one.

**Method — stable 1-to-1 matching** ([arXiv 2605.09184](https://arxiv.org/html/2605.09184)): reported to lift OAEI Anatomy F1 from 0.182 to 0.832, and it is the dominant factor over the choice of similarity function. Deterministic, cheap, no LLM. Build preferences from field-name similarity + value-type agreement + value-distribution overlap, then run Gale–Shapley for a stable matching.

**Emit [SSSOM](https://mapping-commons.github.io/sssom/)** — the standard mapping format with provenance and justification metadata. Standards compliance is cheap credibility.

**On EnterpriseRAG-Bench** the same machinery aligns nine genuinely different SaaS schemas. That is the stronger demo if time allows.

> Caveat to state honestly: HERB's five doc types are not a hard alignment problem. Do not overclaim. The honest framing is "our aligner recovers the correct mapping on HERB and scales to ERB's nine sources."

---

## 7. Conflict resolution

**Status: the mechanism is designed; the data has not been verified to contain contradictions.** Phase 1 must check and report.

Structure: three dated generations of each document per product, linked by `SUPERSEDES`.

Resolution walks provenance rather than asking a model:
```
Claim → ASSERTED_IN → Artifact → AUTHORED_BY → Person → REPORTS_TO* → seniority
                              └→ date → recency
                              └→ SUPERSEDES chain → generation
```
Rank by generation, then recency, then author authority. Where sources genuinely disagree at equal standing, run truth discovery (TruthFinder / JMLE) over the claim↔source bipartite graph — iterative, numeric, free.

**Critical distinction the literature makes and we must respect:** a launch date moving from March to May is *temporal change*, not falsehood. Model validity intervals; do not mark superseded facts as wrong.

If HERB turns out to have no real contradictions, say so and demonstrate on EnterpriseRAG-Bench. **Do not manufacture contradictions to demo against.**

---

## 8. What must stay true

1. **Zero LLM calls in ingest, ER, alignment, traversal, or abstention.** If a design needs one there, it is the wrong design — escalate.
2. **Retrieval runs in HydraDB via path procedures.** If retrieval becomes a Python loop over `MATCH` results, we have lost the graph-native claim.
3. **Every answer carries its evidence and its trace.** No exceptions.
4. **Abstention is structural.** Never a confidence threshold on a model score.
5. **Identity is never resolved by name similarity.** The data makes that provably wrong.
