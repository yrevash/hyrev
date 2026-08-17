# Architecture

The system, the ontology, and the query pipeline.

> **Status: revised 17 Aug 2026, Stage 2.** Reconciled against `context/herb-data-analysis.md`
> (the data, measured), `context/hydradb-capabilities.md` (Brief A), `context/entity-resolution-sota.md`
> (Brief B), `context/ontology-alignment-sota.md` (Brief C), `context/answer-harness-sota.md`
> (Brief D). Every place the research contradicted the pre-research design carries a
> **[revised]** note saying what changed and why. Assumptions the research did not settle are
> marked **unvalidated** rather than promoted to fact.
>
> **Read `context/herb-data-analysis.md` and `context/hydradb-capabilities.md` before writing
> any code.** Brief A's §8 footgun list will save you a day each.

---

## 1. Shape of the system

```
                   ┌──────────────────────────────────────────┐
   HERB JSON  ───► │  INGEST      structural, zero LLM        │
   (28.9 MB)       │  parse → entities → typed edges → id-map │
                   └──────────────────┬───────────────────────┘
                                      ▼
                   ┌──────────────────────────────────────────┐
                   │  EXTRACT     field reads, zero LLM       │
                   │  actors from 6 structured channels;      │
                   │  channel owner from the creator notice;  │
                   │  SUPERSEDES chains by date               │
                   └──────────────────┬───────────────────────┘
                                      ▼
                   ┌══════════════════════════════════════════┐
                   ║          H Y D R A D B                   ║
                   ║  ontology graph · algo.MSpaths            ║
                   ║  + graph-indexer (CSC generations)        ║
                   ╚══════════════════┬═══════════════════════╝
                                      ▼
   question  ────► ┌──────────────────────────────────────────┐
                   │  QUERY PIPELINE  (all stages traced)     │
                   │  1 scope  2 seed  3 traverse  4 filter   │
                   │  5a abstain | 5b answer   6 verify       │
                   └──────────────────┬───────────────────────┘
                                      ▼
                        answer + evidence + full trace
                                      ▼
                   ┌──────────────────────────────────────────┐
                   │  FRONTEND — renders the trace as a walk  │
                   └──────────────────────────────────────────┘
```

**The paid LLM appears in exactly one place:** stage 5b, and only for `content`-type questions
(238 of 815). Everywhere else the answer is a graph query result. Stage 6 (groundedness) runs a
local model on MPS at $0.

> **[revised]** Stage 2 is no longer called "RESOLVE". Brief B measured that HERB has no entity
> resolution to do — see §3. It is an extraction stage.

---

## 2. The ontology

### Node labels

| Label | Natural key (`key` property) | Properties | Count (HERB) |
|---|---|---|---|
| `Person` | `eid_*` | `eid`, `name`, `name_norm`, `role`, `location`, `org` | 530 |
| `Role` | role string, normalised | `name` | **10** (measured: Software Engineer 248, QA Specialist 78, Engineering Lead 47, Product Manager 45, Technical Architect 22, VP of Engineering 18, UX Researcher 18, Marketing Research Analyst 18, Chief Product Officer 18, Marketing Manager 18) |
| `Customer` | `CUST-*` | `cust_id`, `name`, `role` | 120 |
| `Company` | company name | `name` | ~40 |
| `Product` | product name | `name` | 30 |
| `Release` | `<product>:<codename>` | `codename`, `generation`, `label`, `first_date` | ~90 |
| `Channel` | `channelID` | `name`, `channel_id`, `kind`, `slug` | 302 |
| `Thread` | `<channelID>:<YYYYMMDD>:<startseq>` | `channel_id`, `date`, `start_seq`, `n_messages` | *derived, count unvalidated* |
| `DocType` | type string | `name` | 5 |
| `Artifact` | artifact `id` | `aid`, `kind`, `date`, `title` | 38,600 |

`Artifact` carries a second label for its kind: `Slack`, `Document`, `Transcript`, `PR`, `Url`,
`Chat`.
`Release.label` ∈ `previous` | `current` | `latest`, assigned by **date order per product**.
`Channel.kind` ∈ `planning` | `develop` | `bug`, parsed from the name prefix.

**Precomputed properties — HydraDB has no `CONTAINS`, no `IN`, no regex, no substring
predicate.** Anything you would want to match a substring on must be a property at ingest time:

| Node | Property | Value | Why |
|---|---|---|---|
| `Url` | `netloc`, `path`, `is_external_demo` | parsed from `link` | the `EXTERNAL_DEMO` rule (§4.6) is exact only on `netloc` + `/demo` in `path` |
| `PR` | `repo_org`, `repo_name`, `is_salesforce` | parsed from `link` path | all 370 gold PR links are under `salesforce/*`; the other 2,295 PRs can never be a correct answer — a free 64% precision win |
| `PR` | `merged`, `mergeable`, `state` | fields, normalised to Bool/String | `"need to be merged"` questions |
| `Slack` | `channel_id`, `date`, `seq`, `doc_slug` | parsed from `id` and text | thread grouping; `doc_slug` from `/archives/docs/<slug>` |

### Edge types

All directed, one type per pattern (HydraDB constraint, verified).

| Edge | From → To | Source in data | Status |
|---|---|---|---|
| `MEMBER_OF` | Person → Product | `product.team[]` | |
| `HAS_ROLE` | Person → Role | `employee.role` | **new** — lets a role-scoped probe run as one `MSpaths` call |
| `SERVES` | Product → Customer | `product.customers[]` | |
| `WORKS_AT` | Customer → Company | `customers_data.company` | |
| `REPORTS_TO` | Person → Person | `salesforce_team.json` | |
| `OF_PRODUCT` | Release → Product | derived from doc id prefixes | |
| `ABOUT_PRODUCT` | Artifact → Product | the product file it came from | |
| `IN_RELEASE` | Artifact → Release | doc id prefix; channel codename; date window | |
| `AUTHORED` | Person → Artifact | slack `Message.User.userId`, `document.author`, `pr.user.login` | |
| `REVIEWED` | Person → PR | `pr.reviews[].user.login` where it is an `eid_*` | **new** — Brief B §0.5 |
| `PARTICIPATED_IN` | Person → Artifact | `transcript.participants[]` | |
| `MENTIONED_IN` | Person → Artifact | **unanchored** `eid_[0-9a-f]{8}` in slack text | **regex corrected** |
| `IN_CHANNEL` | Artifact → Channel | `slack.Channel.channelID` | |
| `IN_THREAD` | Artifact → Thread | `(channelID, date)` + contiguous seq run | **new, replaces `REPLY_TO`** |
| `CHANNEL_OF` | Channel → Product | channel name suffix | |
| `OWNS_CHANNEL` | Person → Channel | the `created this channel` notice — exact, 302/302 | |
| `DISCUSSES` | Slack → Document | `/archives/docs/<slug>` in message text, `slug == document.id` | **new** |
| `COMMENTED_ON` | Person → Document | author of a message in a thread that `DISCUSSES` that document | **new, load-bearing** |
| `HAS_DOCTYPE` | Artifact → DocType | `document.type` | |
| `SUPERSEDES` | Artifact → Artifact | same `(product, doctype)`, later generation **by date** | |
| `MENTIONS_CUSTOMER` | Artifact → Customer | company/customer name in text | |
| `EXTERNAL_DEMO` | Product → Url | `Url.netloc != 'sf-internal.slack.com'` ∧ `'/demo' in path` | **new, derived** |

#### `REPLY_TO` is deleted **[revised]**

`ThreadReplies` is empty in **0 of 33,632** slack records — measured independently by Brief B
§0.2b and Brief D §0.3. The edge would produce zero rows. It is removed from the edge table
**and from every `relTypes` list**. An extractor for it is harmless but contributes nothing;
do not write one.

#### `MENTIONED_IN` — the regex must NOT be anchored on `@` **[revised]**

Mention syntax measured across all 33,632 messages (Brief B §3.1a):

| form | occurrences | example |
|---|---|---|
| `@eid_x` | **12,949** (99.7%) | `@eid_13fdff84 created this channel on …` |
| `@'eid_x'` | **20** (0.2%) | `@'eid_6bd20afa' created this channel on…` |
| **bare `eid_x`** | **20** (0.2%) | `…reported by QA Specialist eid_dc8bf84e.` |

The 20 bare occurrences are **exactly** the 20 ground-truth eids that no other channel supplies,
across **10 questions** (verified as a set identity). An `@`-anchored regex loses precisely
those, **silently**, because 99.8% of mentions still resolve.

```python
EID = re.compile(r"eid_[0-9a-f]{8}")      # UNANCHORED. Matches all three forms.
```

**Mitigation, mandatory: assert `len(bare_mentions) == 20` at ingest**, so the regex cannot be
narrowed later without a loud failure.

> *Minor disagreement between briefs, recorded:* Brief B counts the `@eid_x` form at **12,949**
> and Brief D at **12,964**. Both agree on `@'eid_x'` = 20 and bare = 20, which are the two
> that decide anything. Use the unanchored regex and the discrepancy is unreachable.

#### `COMMENTED_ON` and `IN_THREAD` — the edge that decides 293 questions

**This edge is worth 19.4% of the benchmark and no brief specified how to build it, so Stage 2
measured it.** Read-only spot check over HERB, 17 Aug 2026, covering all 93 answerable
questions of the `changes suggested by <ROLE> to improve the <DOC>` template:

```
questions matching the template                                    : 93
citation kinds                                                     : {'slack': 1206}   ← 100% slack
distinct (channel, date) groups cited per question                 : 2 for all 93
questions with >=1 cited message authored by the NAMED role        : 93/93
questions whose citation set contains a doc-link seed message      : 93/93
'/archives/docs/<slug>' slug == a documents[].id, exactly          : 93/93
cited groups that are a CONTIGUOUS seq run starting at the group's
  first message                                                    : 186/186
slack messages corpus-wide containing an /archives/docs/ link      : 299
documents[].feedback: bullet-list string on 200/400 docs, null on 200,
  containing ZERO eid and effectively zero role attribution        : measured
```

Consequences:

1. **`documents[].feedback` is NOT the source of this edge.** It is an unattributed bullet list.
   Anyone who builds `COMMENTED_ON` from it gets no role and no person. (This was the obvious
   guess; it is wrong.)
2. The edge is built from **Slack**: a message whose text carries `/archives/docs/<doc_id>`
   seeds a review thread; every message in that thread is a `COMMENTED_ON` from its author to
   that Document, and the author's role comes from `employee.json`.
3. The retrieval unit for these questions is the **thread** (mean ~13 citations across two
   groups), which is why `IN_THREAD` replaces the dead `REPLY_TO`.

**Unvalidated, and Phase 1 must close it:** (a) *where a thread ends* — the cited run ends
before the end of its (channel, date) group in 132 of 186 cases; (b) *how the second group
attaches* — 93 of the 186 cited groups contain **no** doc-link seed, so a second linking rule
exists and has not been identified. Do not guess. Measure it against the 1,206 known citations
and report the recall you achieve.

### Node IDs — HydraDB requires non-negative integers

`pub type VertexId = u64` (`src/lib.rs:160`). Node ids come only from the `id` property and must
be a non-negative integer literal or `$param`; `MATCH (n {id:'x'})` and `{id:-1}` are both
rejected. There are no string node ids. We own the mapping.

**Rule:** a single global counter. Assign sequentially over natural keys sorted by
`(label, natural_key)`. Persist to `data/id_map.json`. Deterministic across runs — same input,
same ids, so the graph is reproducible and diffable. Do **not** hash; hash collisions are
silent corruption and you will not find them.

Reserve ranges per label purely for debuggability:
```
Person    1_000_000+     Customer  2_000_000+     Company   3_000_000+
Product   4_000_000+     Release   5_000_000+     Channel   6_000_000+
DocType   7_000_000+     Field     8_000_000+     Concept   9_000_000+
Role        900_000+     Thread      950_000+     Artifact 10_000_000+
```
(`Field` / `Concept` are the alignment layer, §6.)

### Two write rules that are not negotiable

1. **`UNWIND` vertex upsert accepts exactly one `SET` label** — Brief B §7.1 measured this
   against a live node and it contradicts Brief A §4.3/§5.3's "give every node a common `:Node`
   label" advice. `SET n:Node, n:Artifact, n.key = …` → **400**. **Write two passes per node
   type:** one carrying the type label and the properties, one carrying only `SET n:Node`
   (which does return 200). ~0.5 s extra for the whole HERB graph.
2. **Identifiers are `[A-Za-z0-9_.-]+`.** Labels and property *names* with a space fail with
   `InvalidKeyComponent` at write time. Product names and roles must be normalised before they
   become labels or property names. Property *values* are unconstrained.

---

## 3. Identity — extraction, not resolution **[revised, wholesale]**

> **What this section used to say.** That structural entity resolution is one of the two hard
> parts of the project, with three ER tasks and a flagship channel-slug demo.
> **Brief B measured the whole premise and it is wrong — in our favour.**

### 3.1 There is no entity-resolution problem in HERB

Five measured facts, each independently sufficient (Brief B §0):

```
questions containing an employee full name / first name / last name : 0 / 0 / 0  of 1514
ground-truth person eids                                            : 1053
  present in a structured actor field of a cited artifact           : 1053/1053 = 100.0%
questions whose FULL answer set is covered by field reads           : 260/260  = 100.0%
employee keys: 530 eids, 0 unknown, 0 duplicates
candidate set per mention                                           : mean 6.2 people (there is no n²)
```

**Build no matcher, no blocker, no linkage model, and no clustering step.** No pairwise scores
are produced, therefore nothing is clustered, therefore transitive over-merging is
*structurally impossible* — which also sidesteps the fact that HydraDB has no connected-components
procedure (Brief A §9.2). The correct citation for the frame is **collective entity resolution
(Bhattacharya & Getoor, ACM TKDD 2007)**; use that name, not "structural ER".

The real risk is **precision, not identity**: mean 16.0 structured eids are reachable per
question against a mean ground truth of 4.0, so "return everyone cited" would score ~0.253
precision. Every point of `person` F1 is won or lost in the **filter** (§4, Stage 4), not here.

### 3.2 The pipeline — six channels, all field reads

| Stage | What | Measured accuracy | Runtime |
|---|---|---|---|
| **E0** Canonical table | read `employee.json`, assert `eid_[0-9a-f]{8}` | exact by construction | 4 ms |
| **E1** Actor extraction | 6 channels, below | see table | 1.0 s over 38,600 artifacts |
| **E2** Structural links | channel owner + transcript attendees | 302/302 and 321/321 | 0.34 s |
| **E3** Clustering | **none — deliberately** | n/a | 0 |
| **E4** Write to HydraDB | `UNWIND` upserts, two-pass labels | — | ≈9 s for the actor graph *(inference from measured rates)* |

The six actor channels and their measured coverage (Brief B §3):

```
slack   n=33,632  author is eid_*   32,328 = 96.1% · slack_admin_bot 1,282 = 3.8% · other 22 = 0.1%
                  text carries >=1 eid mention  9,425 = 28.0%  (12,962 distinct-eid occurrences, 2 unknown)
                  ZERO resolvable identity      24 = 0.1%
documents  n=400   author is eid_*         400/400 = 100.0%
transcripts n=321  participants list       321/321 = 100.0%  (8,884 slots, 0 unknown, 0 off-team)
prs      n=3,562   user.login present   3,562/3,562 = 100.0%;  login is an eid: 1,267
meeting_chats n=50 contains an eid           0/50 = 0.0%   ← the only gap
urls     n=635     contains an eid                 0
```

**Hard rules:**

- **`MENTIONED_IN` comes from the literal `eid_[0-9a-f]{8}` and from nothing else. Never from a
  name.** Names would create ~62,000 wrong edges (12,636 name hits × mean 4.92 candidates).
- **The regex is unanchored** (§2). Assert the 20 bare mentions at ingest.
- **`EMP_*` is an opaque string property, never a Person node.** All 167 `pr` questions checked:
  every ground-truth element is a PR URL, zero eids, zero `EMP_*`. The mapping does not exist
  because nothing needs it. But the PRs that *matter* — the 1,267 under `salesforce/*` — carry
  `eid_*` directly in `user.login` and `reviews[].user.login`, which is where `AUTHORED` and
  `REVIEWED` come from and which supplies **267 of the 1,053** ground-truth person answers.
- **`meeting_chats` (50 records, `{id, text}` only) are unattributable by any method.** Ingest
  them as `Artifact` nodes with text and **no actor edges**. Bounded: 50 of 815 answerable
  questions cite exactly one each, all `person`, and **0 cite one exclusively**. Flag it, do
  not model it.
- **Transcript attendee ↔ eid is a `zip()`, not a resolution.** The Attendees block and
  `participants[]` are positionally aligned in **321/321** transcripts. Raise on a length
  mismatch; never fall back to per-name lookup (69.7% unique) — the fallback, if ever needed,
  is a cardinality-constrained bipartite assignment. **R1: this alignment is an undocumented
  regularity. It holds 321/321 today; nothing promises it.**
- **Do not build a `SAID` edge from transcript speaker names.** Speaker turns resolve uniquely
  inside the participant list only 77.1% of the time and 46 speakers (1.5%) are not in the
  attendee list at all.

### 3.3 The one real ER instance: 22 malformed Slack `userId`s

0.065% of one artifact type. Two defects: 4 are quote-wrapped (`"'eid_3b36c220'"`), 18 dropped
a hex character. All 18 resolve uniquely from string candidates alone (prefix + 1-deletion over
the 530-key space). The product-team constraint agrees on all 18 but contributes **zero**
disambiguation — it is a free consistency check, and reporting it as a lift would be an
unearned claim. **Raise unless exactly one candidate survives. Never guess.**

### 3.4 The masked-label ablation — a robustness demonstration and a regression test

**It is not a pipeline stage. Nothing depends on it. If it were deleted tomorrow, no answer
would change.** Channel ownership ships as the exact field read from the
`@eid_… created this channel` notice (302/302).

Its purpose: a scored, labelled number on a genuinely hard 1-of-6.2 disambiguation, with free
exact labels, run **inside HydraDB** (34.9 ms, two queries) — see `01-THESIS.md` §6 for the
five-row table. Two honesty requirements that must survive into the demo script:

- **Say we ship row 4** (the field read) and that rows 0–3 exist to evidence that the identity
  layer is not fragile.
- **"All channel creators are Engineering Leads" is a measured regularity of this synthetic
  dataset (232/232), not a general technique.** The generalisable part is the shape:
  attribute ∧ relational-membership ∧ type-constraint.

### 3.5 Document generation → `SUPERSEDES`

Group by `(product, doctype)`, **order by `date`**, link `SUPERSEDES` newest → oldest.

⚠️ **Never infer recency from the id prefix.** `latest_` marks the newest draft in a
one-release product but the *older* release in TrendForce (`latest_daix_*` is superseded by
`new_daix_*`). 20 products have two releases; 10 have one release with three drafts, and for
those *"the previous release"* can only mean an earlier generation. **Phase 1 must define and
document which, because ~1/3 of products depend on it** (Stage 0 §8.5).

---

## 4. Query pipeline

### Stage 1 — Scope resolution (deterministic, no LLM)

Extract slots from the question by gazetteer matching over closed vocabularies:

| Slot | Source of vocabulary | Example |
|---|---|---|
| product | the 30 product names | "TrendForce" |
| release | `previous`/`prior` → earlier generation; `latest`/`new`/`current` → max generation **by date** | "previous release" |
| role | the **10** distinct `employee.role` values | "Product Managers" |
| company | the ~40 company names | "CloudSync" |
| customer | the 120 customer names | |
| doctype | the 5 document types | |
| status | `resolved`/`unresolved`, `merged`/`need to be merged`, `reverted` | |
| answer_type | question stem → `person`/`pr`/`url`/`company`/`content` | "Find employee IDs of" → person |
| **`R(q)`** | **the closed template → relation map (§4.7)** | → `COMMENTED_ON` |

All exact/normalised string matching against closed vocabularies. **No model. No embeddings.**

**Stage 1 never abstains** (constraint A1, §4.6). An unresolved slot is a *scope event*: it is
logged in the trace as `unresolved` / `vocab_misses`, and the traversal runs with the remaining
slots.

### Stage 2 — Seed

Map resolved slots to integer node ids via `id_map`, and build the **actor closure** (Stage 3b).

### Stage 3 — Traverse ← **where HydraDB does the work**

Use the **path procedures, not `MATCH`**: plain `MATCH` takes exactly one relationship type per
pattern; `algo.MSpaths` takes a `relTypes` list, many sources, many targets, bounded depth, and
weights, resolved server-side with no client fan-out.

> **[revised] The query in the previous version of this document does not execute.** Four
> separate defects, all measured by Brief A:
>
> 1. `sourceValues: $products` → `400 ClientProtocol query is not supported yet: composite
>    parameter $products is only supported as an UNWIND input`. **`sourceValues`, `targetValues`
>    and `relTypes` must be inline literal lists of string literals**, built by interpolation.
>    Individual elements cannot be parameters either. *Scalars* (`sourceNode`, `targetNode`,
>    `maxLen`, `pathCount`, `resultLimit`, `maxCost`, `relDirection`, `weightProp`, `costProp`)
>    **do** accept `$params`.
> 2. The selector property must hold a **String**. Integer values are rejected.
> 3. `pathCount: 1` returns literally **one path**, not an evidence set. `pathCount: 0` means
>    *minimum-weight paths only* — so with `pathCount: 0`, raising `maxLen` from 1 to 3 adds
>    **zero** artifacts and only costs time (1287 artifacts at every depth; 0.16 s / 0.19 s /
>    0.39 s indexed).
> 4. `RETURN pathCost` ranks nothing unless a `costProp` is set — without `weightProp`/`costProp`
>    every `pathCost` is 0.0.

**Step A — product scope.** One call, `maxLen: 1, pathCount: 0`, measured at **0.16 s returning
exactly 1,287 artifacts** on the HERB-shaped graph with an index generation:

```cypher
CALL algo.MSpaths({
  sourceLabel: 'Product',
  sourceProperty: 'key',
  sourceValues: ['TrendForce'],
  relTypes: ['ABOUT_PRODUCT','IN_RELEASE','IN_CHANNEL','CHANNEL_OF',
             'AUTHORED','PARTICIPATED_IN','MENTIONED_IN','REVIEWED'],
  relDirection: 'both',
  maxLen: 1,
  pathCount: 0,
  resultLimit: 100000
}) YIELD path RETURN path
```

Built by interpolation (Brief A §5.3's client is the reference implementation):

```python
vals = ",".join(f"'{v}'" for v in products)          # NOT a parameter
rels = ",".join(f"'{r}'" for r in rel_types)         # NOT a parameter
cy = (f"CALL algo.MSpaths({{sourceLabel:'Product', sourceProperty:'key', "
      f"sourceValues:[{vals}], relTypes:[{rels}], relDirection:'both', "
      f"maxLen:1, pathCount:0, resultLimit:100000}}) YIELD path RETURN path")
```

Keep the request body under **1 MiB** (~12,000 forty-byte values; over it you get HTTP **413**
with a *plain-text* body, not the JSON envelope). Read results over **NDJSON** — the server
pages internally and the whole 683×683 result came back in one call.

**Step B — the typed probe.** Traverse along `R(q)` from the seed set. This is the call whose
emptiness decides abstention (§4.6), and it is the one that must be bounded by the **actor
closure**, not by team membership.

Collect every `Artifact` on the returned paths. That is the candidate evidence set.

**Target: recall ≥ 0.85 against `citations` on the dev subset, and clearly above BM25**
(`05-PHASES.md` Phase 3). *Note the target moved from 0.90 to 0.85 to match the gate that was
always written in the phases doc; there is one number, and it is 0.85.*

**Performance rules, all measured (Brief A §3, §8):**

- **Run `graph-indexer`.** It is worth 8–15× (23.85 s → 1.56 s; 3.01 s → 0.39 s; 2.28 s →
  0.19 s) and 100× on negative path existence. It is not optional.
- **Do not add `weightProp` casually.** It switches enumeration from grouped multi-target BFS
  to per-pair DFS over *every simple path* — exponential, bounded only by the 250k
  intermediate-row limit. Benchmark weighted variants separately, keep `maxLen ≤ 3`.
- **Weight is a sum and lower ranks first.** Store `1/trust` or `-log(trust)`, never `trust`,
  and put it on the **relationship** — node properties are never read.
- **Path objects are heavy** (full property map on every node). A 4,510-row depth-2 result
  approached the 64 MiB cursor budget; depth 3 exceeded it. Project narrowly, page aggressively.
- **The native-path result cache returns byte-identical repeats at the same epoch in ~40 ms
  regardless of original cost.** Benchmark with fresh value windows or you will report fantasy
  numbers.

### Stage 3b — the actor bound **[revised — critical]**

> **What this used to say.** That the traversal is bounded by the product team. **Brief D §0.3
> measured that and it silently drops 50 answerable questions.**

| | |
|---|---|
| `person` questions with ≥1 ground-truth eid **not on the product's `team` list** | **50 of 260 = 19.2%** |
| distinct off-team ground-truth eids | **96** |
| roles involved | **five**: Product Manager 34, Marketing Research Analyst 20, Technical Architect 20, Engineering Lead 20, QA Specialist 20 |
| template | `Find employee IDs of <ROLE>s who worked on the previous release of <P>?` — 5 roles × 10 products |
| off-team eids **unreachable** inside the product | **0** |

How each off-team eid *is* reachable: `@mention` + `AUTHORED` 53, `AUTHORED` only 41,
**bare `eid_x` mention only 12**, all three 8.

**The bound is therefore:**

```
A(p) = MEMBER_OF⁻¹(p)
     ∪ AUTHORED⁻¹(artifacts(p))
     ∪ MENTIONED_IN⁻¹(artifacts(p))
     ∪ PARTICIPATED_IN⁻¹(artifacts(p))
```

**Never `MEMBER_OF` alone.** The closure counts per dimension must be logged in the `seed`
trace record so a reader can see which dimension supplied which person.

### Stage 4 — Filter

Apply `status`, `doctype`, `release`, `role` predicates to the candidate set. **This is where
`person` F1 is won**: mean 16.0 candidates against mean 4.0 correct (§3.1). Record `kept`,
`dropped`, and `drop_reasons` per predicate in the trace — a filter with no drop accounting is
not auditable.

**→ Control flow from here:** apply the typed projection `σ_τ`. If it is empty, go to **§4.6
(Stage 5a, abstain)**. Otherwise continue to Stage 5b below. The abstention rule is written out
last because it is the longest, not because it runs last.

### Stage 5 (5b) — Answer

| answer_type | n | How |
|---|---|---|
| `person` | 260 | Return the `Person` nodes reached. **No LLM.** |
| `pr` | 167 | Return `PR.link` for reached PR nodes, `is_salesforce` only. **No LLM.** |
| `url` | 20 | Return `Url.link`. **No LLM.** |
| `company` | 130 | Aggregate over reached artifacts in Python, `GROUP BY` company, apply max/count. **No LLM.** (HydraDB has no `min`/`max` aggregate — use `ORDER BY … DESC LIMIT 1`, or do it client-side.) |
| `content` | 238 | Assemble evidence text → **one LLM call**, then Stage 6. |

577 of 815 answerable questions never touch a paid model. A graph query cannot hallucinate an
employee ID. Report that number as **extraction-free F1** (`01-THESIS.md` §4).

### Stage 6 — Verify (content answers only, local, $0)

Run **MiniCheck-Flan-T5-Large** (0.8B, 75.0 avg BAcc on LLM-AggreFact, Tang/Laban/Durrett EMNLP
2024) over every `(generated sentence, evidence artifact)` pair on MPS. Emit per-sentence
`supported: bool` + `support_seq` into the trace. Every sentence of every prose answer then
carries a citation that a local NLI model independently scored, at zero marginal cost.

> **Unvalidated: nobody has run MiniCheck on this machine** (Brief D §10.2). Install and confirm
> it loads on MPS before committing to it. Fallback: Vectara HHEM-2.1-Open (110M, <600 MB RAM,
> 67.1 avg acc). **Do not** substitute an LLM judge — all three Llama-4-Scout judge variants
> scored *below Random* on WebQSP in KG-Guard's Table 2.

### 4.6 · Stage 5a — Abstention **[revised, wholesale]**

> **What this used to say.** Abstain if (a) a required slot fails to resolve, or (b) traversal
> returns zero artifacts, or (c) the answer set is empty after filtering. **Rule (a) is
> measurably wrong: it wrongly abstains on 101 answerable questions**, each of which then
> scores exactly 0.0. Competitor questions are answerable for 10 products and unanswerable for
> 20, with **zero** products in both and **zero** exact-string collisions — so **no rule that
> reads the question text can work.** Rule (a) is deleted, not tuned.

**The rule:**

```
ABSTAIN(q) ⟺ E_typed(q) = ∅

where, for question q with resolved slots S and answer type τ:

  1.  R(q)  := the typed relation the question names, from the closed template map (§4.7).
              R is an EDGE TYPE in the ontology, never a keyword.
  2.  A(p)  := the actor closure of product p (Stage 3b) — NEVER MEMBER_OF alone.
  3.  E_raw(q)   := nodes reached from seed(S) along R(q), maxLen ≤ 3
  4.  E_typed(q) := σ_τ( π_release( π_status( E_raw(q) ) ) )     — typed projection to τ,
                    then the resolved predicates
  5.  ABSTAIN iff |E_typed(q)| == 0.
```

**Four hard constraints. Each exists because violating it is measurably expensive.**

| # | Constraint | Why |
|---|---|---|
| **A1** | **Never abstain on slot-resolution failure.** A slot that does not resolve is a logged scope event; the traversal still runs. | wrongly abstains on 101 answerable questions; lexical rules ceiling at 73.5% recall on the 699 |
| **A2** | **Never abstain on a confidence, score, or count threshold. The only admissible predicate is `== 0`.** | output-confidence AUROC on *answerability* is 0.54–0.67, and 0.50–0.58 (chance) on CREPE (arXiv:2607.08456). There is no reward for a threshold: HERB gives no abstention credit on the answerable set, so the entire risk-coverage apparatus is inapplicable |
| **A3** | **`R(q)` must be a typed edge, not co-occurrence.** If a template's relation has no edge type, that is a *modelling* bug — fix the ontology, do not weaken the rule. | typed `EXTERNAL_DEMO` scores 100% (TP=10 FP=0 TN=20 FN=0 over all 30 products, and recovers 30/30 gold URLs); untyped "any demo URL" co-occurrence scores **33%** |
| **A4** | **Emptiness is evaluated on the *widest correct* bound, and the bound is logged.** | *"no path exists within the bound I chose"* ≠ *"no path exists"* |

**A4 in practice — the one-step widening ladder.** Widen once, and only in the actor dimension,
because that is the dimension the design gets wrong:

```
E1 := traverse(seed = product ∩ MEMBER_OF,  R, maxLen=2)
if E1 ≠ ∅ : answer(E1)                                      # fast path
E2 := traverse(seed = product ∩ A(product), R, maxLen=3)     # full actor closure
if E2 ≠ ∅ : answer(E2);  trace.bound_widened_to = "actor_closure"
else      : ABSTAIN(reason = structural_absence(R, seed, k=3))
```

**The safety margin is free.** Path existence at k=3 with a CSC generation is 3 ms, true
negatives cost the same as positives, and the batched 50 × 683 form runs in 0.11 s. There is no
latency argument for the tight bound.

**Emit the missing edge, not the refusal:**

```jsonc
{"abstained": true,
 "reason_code": "structural_absence",
 "missing_relation": "COMMENTED_ON",
 "probe": {"from": {"label":"Role","value":"Technical Architect"},
           "to":   {"label":"Document","value":"prox_product_requirements_document"},
           "rel_types": ["HAS_ROLE","COMMENTED_ON"], "max_len": 3, "bound": "actor_closure"},
 "cypher": "CALL algo.MSpaths({...}) YIELD path RETURN path",
 "paths_found": 0, "ms": 3,
 "statement": "No COMMENTED_ON edge exists from any Technical Architect to
               prox_product_requirements_document within 3 hops of TrendForce.
               Checked 4 role-holders against 1 document. This is a property of the
               graph, not a confidence judgement."}
```

One more measured fact that shapes the answer side: the shotgun (returning all 530 employees)
scores **0.0113**, not 1.0. Over-retrieval beats silence but is still a 1% strategy. **When the
graph returns a set, emit it — tightly.**

### 4.7 · The template → relation map (closed, zero LLM)

Derived from the measured template census (Brief D §3.5). `R(q)` is looked up here, never
inferred:

| template family | n (ans/unans) | `R(q)` — required typed edge | answer type |
|---|---|---|---|
| `changes suggested by <ROLE> to improve the <DOC>` | 93 / 200 | `COMMENTED_ON` (Person→Document), via `HAS_ROLE` | content |
| `demo URLs … <P>'s competitor products` | 10 / 20 | `EXTERNAL_DEMO` (Product→Url) | url |
| `unique features / weaknesses of <P>'s competitor products` | 20 / 20 | `EXTERNAL_DEMO` ∪ `MENTIONS_COMPETITOR` | content |
| `employee IDs … shared demos of <P>'s competitor products` | 10 / 20 | `AUTHORED` ∘ `EXTERNAL_DEMO` | person |
| `employee IDs of <ROLE>s who worked on the previous release` | 50 / — | `A(p)` ∩ `HAS_ROLE` ∩ `IN_RELEASE(prev)` | person |
| `bugs reported by <COMPANY> … that did not require any fixes` | — / ~110 | `REPORTED_BY` ∧ `¬FIXED_BY` | content |
| `engineers who authored maximum PRs / dismissed maximum bugs` | — / 40 | `AUTHORED`(PR) requiring `EMP_*`→`eid_*` — **edge does not exist** | person |
| `company with maximum reopened bugs` | — / 20 | `REOPENED` status — **not in the data** | company |

The last three are the honest core of the unanswerable set: they name relations the corpus does
not contain. **A3 is satisfiable for all of them**, which is why the rule works.

> **Unvalidated:** `R(q)` was derived by hand for these eight families, not for all 357
> answerable / 149 unanswerable templates. The long tail needs the same treatment before the
> final run — **budget half a day** (Brief D §10.5).

---

## 5. Trace model

The trace is a product feature, not a log. Append-only, monotonic `seq`, discriminated on
`stage`, lossless JSON, **renderable with no database access**. Four patterns are lifted from
the DeepSeek Harness (`.research/repos/deepseek-harness` @ `47f9438`, MIT) and marked ←.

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
      "required_relation": "IN_RELEASE",         // R(q) from the closed map, §4.7
      "ignorable": false },

    { "seq": 1, "stage": "seed", "ms": 1, "source_seqs": [0],
      "nodes": [{"id":4000027,"label":"Product","key":"TrendForce"},
                {"id":5000061,"label":"Release","key":"TrendForce:dprox","release_label":"previous"}],
      "actor_closure": {"member_of": 17, "authored": 9, "mentioned_in": 4,
                        "participated_in": 6, "union": 23} },   // Stage 3b — must be logged

    { "seq": 2, "stage": "traverse", "ms": 41, "source_seqs": [1],
      "cypher": "CALL algo.MSpaths({sourceLabel:'Person', sourceProperty:'key', sourceValues:['eid_f944b0ee',...], relTypes:['AUTHORED','MENTIONED_IN','PARTICIPATED_IN','IN_RELEASE'], relDirection:'both', maxLen:3, pathCount:0, resultLimit:100000}) YIELD path RETURN path",
      "params": {"maxLen":3,"pathCount":0},        // scalars only; lists are interpolated
      "bound": "member_of", "bound_widened_to": "actor_closure",   // A4
      "hops_used": 3, "paths_returned": 412, "artifacts": 57, "artifact_ids": [...],
      "header_reason": "initial" },                 // ← initial | resume | change

    { "seq": 3, "stage": "filter", "ms": 2, "source_seqs": [2],
      "predicates": {"release":"previous","role":"QA Specialist"},
      "kept": 2, "dropped": 55,
      "drop_reasons": {"release_mismatch": 51, "role_mismatch": 4} },

    { "seq": 4, "stage": "answer", "ms": 1, "source_seqs": [3],
      "mode": "graph", "llm_calls": 0, "cost_usd": 0.0,
      "result": ["eid_f944b0ee","eid_4f731d34"],
      "evidence": {"eid_f944b0ee": [10021144, 10021702], "eid_4f731d34": [10021144]},
      "groundedness": null }                        // set only for content answers
  ],
  "answer": ["eid_f944b0ee","eid_4f731d34"],
  "abstained": false, "abstain_reason": null,
  "llm_calls": 0, "cost_usd": 0.0, "total_ms": 47
}
```

### Five invariants, each assertable in ~3 lines and each with a negative test

1. **`seq` is contiguous from 0** and strictly increasing.
2. **Answer-visible ⟺ logged** ←. Every element of `answer` appears in the `evidence` map, and
   every artifact id in `evidence` appears in the `traverse` record it cites. This is the
   runtime invariant that makes the trace *provably* complete rather than decoratively
   complete — the harness's own rule is *"anything that reaches a model request must be
   reconstructable from the session log"*.
3. **`source_seqs` are back-references only** ← (`sourceEventSeqs`): every value is `< seq`.
   Provenance is a graph over the trace itself, checkable without re-running anything.
4. **`cypher` is the string that was executed**, byte-for-byte. Never a pretty-print. The
   frontend shows it; the judges wrote this engine and will read it first.
5. **`cost_usd` on the run equals the sum over records** ←. `llm_calls` and `cost_usd` live on
   the record that spent them, never in a side ledger. We claim near-zero cost, so we prove it.

**Forward-compat, adopted verbatim ←:** an unrecognised `stage` **without** `"ignorable": true`
must make a reader *refuse* the trace rather than render a partial one. Defaulting to
"required" means a forgotten marker over-refuses (annoying) instead of silently rendering a
gutted trace (corrupt).

`scripts/harness/trace.py` + `test_trace.py` already implement this — 3 happy paths and 7
negative tests, one per invariant, all passing on both 3.12 and 3.9.6.

### What to render — five panes

1. **Slots** — what resolved, and what didn't, with the misses shown. Evidence of honest
   scoping, *not* an abstention trigger.
2. **The seed set** — node ids + labels + natural keys, plus the actor-closure counts.
3. **The query, verbatim** — with lists inlined exactly as they were interpolated.
4. **The walk** — returned paths drawn; artifacts that survived filtering versus those dropped,
   each with the predicate that dropped it.
5. **The answer**, each element hyperlinked to the path that produced it; each `content`
   sentence carrying its MiniCheck `supported` flag; and the cost banner
   `llm_calls: 0 · cost_usd: 0.0000 · 41 ms`.

For an **abstention**, panes 1–3 are identical and pane 4 renders **the probe that came back
empty** — the same walk, greyed, `paths_found: 0`, with the `statement` string. *Rendering the
failed probe is the product.* A vector system has nothing to put in that pane.

**One rule governs all of it:** render only what is mechanically true. Every line of our trace
is generated from an executed query. The moment we render a narrative the system did not
follow, we are worse off than rendering nothing — an incorrect rationale reduces trust
*significantly more* than showing no rationale at all (CHI 2026 EA, `10.1145/3772363.3798613`).

---

## 6. Ontology alignment **[revised, wholesale]**

The track names this as one of two hard parts, and most teams will skip it.

### 6.1 The venue decision: demo on EnterpriseRAG-Bench, not HERB

| | HERB | EnterpriseRAG-Bench |
|---|---|---|
| schemas | 6 | 9 |
| **leaf fields, total** | **40** | **1,885** (738 seen in ≥5 docs) |
| largest schema | `prs`, 14 leaf fields | `linear`, 547 distinct field names |
| field-name drift within one source | none | **Slack's body appears under 6 names**: `messages` 45%, `text` 41%, `thread`, `content`, `thread_text`, `body` |
| distinct names used as the title | 1 per type | **22** |
| distinct names used as content | — | **2,742** |
| gold alignment available | none | **yes, free** (§6.4) |

**HERB's alignment problem is 40 fields and its table below was hand-written in minutes and is
correct.** An aligner that recovers it demonstrates nothing a judge will credit. ERB's noise
stage *deliberately randomises field names* (`src/scripts/data_gen_stage_2_add_noise/`).

**And be equally plain about what ERB cannot carry.** Its `expected_doc_ids` are **median 1,
mean 1.48, max 10**, against HERB's median 52. **ERB's median 1 expected doc cannot carry the
retrieval thesis.** Only **68 of 500 ERB questions (13.6%)** reference more than one source
type — a hard ceiling on how much alignment can move ERB's own metric, and we will say so
rather than let a judge find it.

> **HERB carries retrieval. ERB carries alignment. Two datasets, two claims, each stated where
> it is true.**

### 6.2 The HERB table stays — as a hand-verified control, not as the demo

| Concept | slack | documents | transcripts | prs | urls |
|---|---|---|---|---|---|
| identity | `id` | `id` | `id` | `id` | `id` |
| timestamp | `Message.User.timestamp` | `date` | `date` | `created_at` | — |
| actor | `Message.User.userId` | `author` | `participants[]` | `user.login` | — |
| body | `Message.User.text` | `content` | `transcript` | `summary` | `description` |
| container | `Channel.channelID` | — | — | repo | — |

Framing: *"the aligner recovers the human mapping on a small, verifiable case, then scales to
738 fields where a human mapping would be impractical."* **Do not present HERB as the hard case.**

### 6.3 The method — lead with instances, not names **[revised]**

> **What this used to say.** *"Build preferences from field-name similarity + value-type
> agreement + value-distribution overlap"*, leading with the name. **On our data the name
> signal is the weaker half.** Measured against ERB's own gold labels, 738 fields, 507
> gold-positive (Brief C §7.2):

```
A  name lexicon only        P=0.864  R=0.753  F1=0.805   (TP=382 FP=60 FN=125)
B  instance-based only      P=0.859  R=0.972  F1=0.912   (TP=493 FP=81 FN=14)
C  fused (0.5A + 0.5B)      P=0.880  R=0.968  F1=0.922   (TP=491 FP=67 FN=16)
wall 20.3 s, $0
```

Instance-based alone beats name-based alone by **+0.107 F1**; fusing the name signal onto it
adds only **+0.010**. Name-based recall is 0.753; instance-based recall is 0.972. **Where names
are adversarial, values are the signal.** Weight `0.5 instance + 0.5 name` at most.

The failure mode this fixes is the one that matters most: `confluence.content` ↔
`fireflies.transcript` — the body-text mapping, the highest-value mapping in the corpus —
scores **0.553** on names alone, one notch above the cut and tied with a meaningless pair
(`github.ci_status` ↔ `google_drive.doc_type`, also 0.553).

**Signals per field** (induce from a 1,500-document sample per source, 20 s for all nine):
field name, dotted path, fill rate, value-shape distribution over
`{short, text, longtext, list, dict, number, bool, datetime, identifier}`, mean value length and
word count, distinct-value ratio, top-60 value tokens, three example values.

⚠️ **Use a document-count floor (≥5), never a fill-rate floor.** A 50% fill cutoff silently
deletes every Slack body field — the drifted ones are exactly the interesting ones. Always print
what was dropped.

### 6.4 Two layers, two cardinalities — the decision that matters most

**Layer (a): source ↔ source, 1-to-1, greedy selection.**
`github.created_at` ↔ `jira.created_at` ↔ `linear.created_at`. 36 source pairs, 11,717 field
pairs scored in 0.1 s, 878 above threshold 0.55, 311 mappings after selection.

**Layer (b): field → canonical concept, n:1, NO 1-to-1.** `content`, `body`, `summary`, `notes`,
`transcript`, `messages`, `text` all denote the same canonical slot. **Forcing 1-to-1 here keeps
one and discards the rest — and the discarded ones are 45% of Slack's body text.** SSSOM has
`mapping_cardinality: n:1` for exactly this. Align each field to a hand-written mediated schema
(9 alignments, not 36 pairwise + closure), which makes transitive over-merge structurally
impossible.

**Stating this distinction, with the measurement that forces it, is a better differentiator than
implementing Gale–Shapley.** Every team that reads arXiv 2605.09184 and implements it literally
will collapse their body-text fields.

### 6.5 The selection algorithm — and the honest sizing of it

**Implement greedy maximum-weight matching. Do not implement Gale–Shapley.** When both sides'
preferences come from one symmetric score matrix with strict tie-breaking, greedy yields the
unique stable matching — verified bit-for-bit on OAEI Anatomy: **2,227 of 2,227 pairs
identical**, 11.3 ms vs 10.6 ms. Twenty lines, O(n log n).

**Never use the Hungarian algorithm / `scipy.optimize.linear_sum_assignment`.** Maximising total
weight drags low-scoring pairs into the assignment to fill it out: **0.832 → 0.687 F1** on the
same input. "1-to-1 matching" reads like "solve the assignment problem"; it is not.

Break ties on `(subject, object)` so the result does not depend on candidate generation order.

> **[revised] The headline number this plan was built on does not survive scrutiny.** The plan
> said stable 1-to-1 matching lifts OAEI Anatomy F1 from **0.182 to 0.832** and is the dominant
> factor. Brief C read the paper, cloned the implementation, and reproduced the experiment
> independently, landing within **0.006 F1** of every number in the authors' own committed
> results file. The reproduction:
>
> ```
> best F1 without 1-to-1: 0.8112 at threshold 0.84
> best F1 with    1-to-1: 0.8310 at threshold 0.78
> isolated gain from the 1-to-1 constraint: +0.0197 F1
> ```
>
> The paper's own committed `ablation_no_stable.json` contains a threshold-0.85 no-stable row
> (F1 0.8108) that the paper never prints. The 0.182 baseline is a differently-configured
> system on three axes, and the paper contradicts itself about which of the three caused the
> lift.
>
> **The honest sentence: imposing a 1-to-1 constraint is worth about +0.02 F1 versus simply
> raising the threshold, and it saves you from having to tune the threshold.** Keep it, for
> three real reasons: it is 11 ms and 20 lines; the with-1-to-1 curve is **flat** (0.831 →
> 0.829 → 0.813 across thresholds 0.78–0.82) where the threshold-only curve is a **cliff**
> (0.592 → 0.727 → 0.811 across 0.78–0.84) — robustness is the product; and "each field has
> exactly one counterpart" is a property a judge can check by eye.
>
> Also report **recall+** (recall on the 584 non-trivial correspondences), which the paper
> omits: **0.375**, between LogMapLite (0.288) and LogMap (0.602), against OAEI 2025's field
> where Matcha reaches 0.820. Almost all of that system's F1 is the 932 trivial
> correspondences exact string equality already finds. **Get ahead of a judge who has read the
> paper: being the team that checked is worth more than being the team that implemented.**

### 6.6 Banding and (optional) LLM adjudication

```
confidence >= high  → auto-accept        skos:exactMatch / skos:closeMatch
low <= conf < high  → M_ask, the uncertain band
conf <  low         → drop
```

Only `M_ask` may go to a model — the consensus design across LogMap-LLM (EACL 2026), Agent-OM
and Magneto: **cheap local candidate generation, sparing LLM adjudication of the uncertain
band.** LogMap-LLM decides the whole Anatomy track with **259** calls at $0.01–$0.04 per 1,000
requests.

Sizing for us: ~130 + ~110 calls, **< $0.02**; adjudicating every above-threshold pair is
**< $0.10**. **The argument against alignment is schedule, never cost.**

Hard rules: one mapping per call; allowed verdicts `exact | close | broader | narrower |
unrelated`, never a bare yes/no; **never emit `owl:equivalentClass` or `skos:exactMatch` from an
LLM verdict** — OAEI-LLM-T measured that the dominant LLM error mode is asserting equivalence
where the truth is subsumption (*disputed* and *align-down*), so make broader/narrower
expressible; cap the call count in code and fail loudly on the cap; log every prompt and verdict
so the run replays at $0.

### 6.7 Output — SSSOM

Emit [SSSOM](https://mapping-commons.github.io/sssom/) TSV (Matentzoglu et al., *Database* 2022).
Required at mapping level: `predicate_id`, `mapping_justification`, `subject_id`, `object_id`;
at set level: `mapping_set_id`, `license`. `mapping_justification` is a **closed vocabulary** of
thirteen `semapv:` terms — use `semapv:LexicalMatching`, `semapv:InstanceBasedMatching`,
`semapv:CompositeMatching`, and `semapv:MappingReview` for anything an LLM touched. Populate
`mapping_cardinality` (`n:1` on the canonical layer), `confidence`, `similarity_measure`,
`subject_match_field`, `object_match_field`, `mapping_tool`, `mapping_date`.

Three cheap credibility wins in one file: the justification column distinguishes lexical from
instance-based from LLM-reviewed; `n:1` shows we understood the cardinality question; and a
judge can `grep -v MappingReview` to see the zero-LLM result. Run the `sssom` validator once and
paste the output.

### 6.8 Storing mappings in HydraDB

```
(:Field   {key:'jira.assignee', source:'jira', name:'assignee', shape:'short'})
(:Concept {key:'canon:actor',   name:'actor'})

(Field)-[:ALIGNS_TO {confidence, justification, cardinality}]->(Concept)   -- layer (b), n:1
(Field)-[:SAME_AS   {confidence, justification}]->(Field)                  -- layer (a), 1:1
```

~300–900 rows, one `UNWIND` batch. Property values may only be `Integer | SignedInteger | Bool |
Float | String` — store `signals` as separate float properties, never a JSON blob. Read with the
**inline map** form (`MATCH (f:Field {key:'slack.messages'})…`), never
`MATCH (f:Field) WHERE f.key = …` (600× slower, §4 / `04-TECH-STACK.md`).

### 6.9 Evaluating alignment without gold mappings

**Tier 1 — the free ERB gold.** ERB records per document which field is the title
(`title_field_name`) and which carry content (`content_field_names`). **Hold both out of the
matcher** and they are a gold alignment for free: 738 fields, 507 positive, real P/R/F1 at $0.
**This is the number for the slide.**

⚠️ **`content_field_names` does not mean "the prose body"** — it contains `competitors`,
`latency_targets`, `use_cases`. It means *"every field whose value is exported into the
retrievable text"*. The task it defines is a binary alignment of every field onto
`erb:ContentBearing` vs `erb:StructuralMeta` — which is exactly the decision our ingest makes on
every field of every record. Scoring a "body detector" against it gives 0.403 and is the wrong
number for the wrong task.

**Tier 2** — HERB as a hand-verified control (§6.2).
**Tier 3** — label-free consistency checks, each a bug detector: cycle consistency (does
A.x↔B.y ∧ B.y↔C.z imply A.x↔C.z?), bidirectional agreement (S⇒T ∩ T⇒S; the mutual-best variant
kept 1,386 of 2,227 greedy pairs at equal F1), sample stability across two disjoint document
samples, held-out source.
**Tier 4** — a *random* 60-mapping hand audit with the denominator stated.

**Do not report an LLM-judged alignment score.** Its error mode correlates with the errors being
judged.

⚠️ **ERB's JSON is not the leaderboard's input.** The released documents are flat `.txt` files
that begin with the title followed by all content fields — the official path discards the schema.
Aligning `generated_data/sources/*.json` is legitimate and reproducible, but **any
leaderboard-comparable number must come from the `.txt` export.** Do not conflate the two runs.

> Two premises from the original brief that the data does not support, so they must not reach a
> judge: ERB has **no Jira Epic** (`issue_type` ∈ Incident / Support Request / Bug / Task / Major
> Incident / Question / Billing Question) and HubSpot records are companies with a `stage`, not
> Deal objects. What *does* exist is better: `generated_data/initiatives.md` and
> `project_list.txt` give canonical initiative names, and Linear's `project` field carries slug
> and title variants of them (`runtime-performance` / `Serving Runtime Performance`).
> Also: "Large Language Models as Oracles for Ontology Alignment" is **EACL 2026**, not ACL.

---

## 7. Temporal supersession — all that survives of conflict resolution **[revised]**

> **Truth discovery is CUT. The record of why is kept here deliberately; a cut with a reason is
> information, a silent deletion is not.**
>
> This section previously specified TruthFinder / JMLE over a claim↔source bipartite graph.
> **Stage 0.2 measured HERB's document generations and they do not contradict** — REVISION pairs
> keep **0.759** of the earlier document's sentences verbatim with nothing retracted;
> NEW_RELEASE pairs share **0.002** and have **zero** shared authors, making them different
> documents about different releases (a *scoping* problem, solved by binding traversal to a
> release node). A numeric-conflict scan over all 250 consecutive pairs left 2 real hits, both
> supersession by recency over non-overlapping forecast windows.
>
> **Decisively: no question in the 1,514 is scored on resolving a conflict**, and where a
> question spans generations ground truth *unions* them (90 `person` questions cite 2+
> generations; in **0 of 90** is any generation's author excluded).
>
> **This was cut on evidence and on schedule, not because it is impossible.**
> EnterpriseRAG-Bench ships **20 scored `conflicting_info` questions** (18 of which span more
> than one source), so the capability has a real venue if time appears. It is a *demo* decision,
> not an architecture decision. `hydradb-capabilities.md` §9.1 also settles the mechanics if it
> ever returns: iterative numeric propagation must be done by exporting edges to numpy and
> writing converged scores back in one `UNWIND` pass — there is no way to do it in Cypher here.

**What we keep, and it is cheap:**

- **Generation ordering.** `SUPERSEDES` per `(product, doctype)` **by date**, never by id prefix
  (§3.5).
- **Latest-wins for a scalar restated within one release.** FeedbackForce's CAGR resolves to
  38.1%, SupportForce's to 28.5% — because generation 3 says so, not because a model voted.
- **A reverted PR is no longer merged.** PR state over time, read from the PR record and the
  Slack discussion that identifies the revert.
- **Validity intervals, not falsehood.** A launch date moving from March to May is *temporal
  change*. Never mark a superseded fact wrong.

---

## 8. What must stay true

1. **Zero LLM calls in ingest, extraction, alignment scoring, traversal, or abstention.** If a
   design needs one there, it is the wrong design — escalate, do not spend.
2. **Retrieval runs in HydraDB via the path procedures.** If retrieval becomes a Python loop
   over `MATCH` results, the graph-native claim is dead.
3. **Every answer carries its evidence and its trace, and answer-visible ⟺ logged.** No
   exceptions.
4. **Abstention is structural: `E_typed(q) = ∅`, evaluated on the widest correct bound.** Never
   a threshold, never a slot-resolution failure, never a keyword.
5. **Identity is never resolved by name similarity — and never needs to be.** Every person
   reference in HERB is already an `eid_*`. The name-based graph is the counterfactual we show,
   not the one we build.
6. **The actor bound is the closure, never `MEMBER_OF` alone.** 19.2% of `person` questions
   depend on it.
