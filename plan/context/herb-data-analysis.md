# HERB — First-Hand Data Analysis

Source: `.research/repos/HERB` (Salesforce/HERB, CC-BY-NC-4.0).
Paper: [Benchmarking Deep Search over Heterogeneous Enterprise Data](https://arxiv.org/abs/2506.23139), Choubey et al.
Every number below was computed directly from the data files, not taken from the paper.

---

## 1. The headline finding, from the paper's own abstract

> "even the best-performing agentic RAG methods achieve an average performance score of **32.96** on our benchmark. With further analysis, we highlight **retrieval as the main bottleneck**: existing methods struggle to conduct deep searches and retrieve all necessary evidence. Consequently, they often reason over partial context, leading to significant performance degradation."

The benchmark authors state that retrieval, not generation, is what's broken. Our architecture attacks exactly that.

---

## 2. Corpus shape (verified by counting)

| Artifact type | Count |
|---|---|
| slack | 33,632 |
| prs | 3,562 |
| urls | 635 |
| documents | 400 |
| meeting_transcripts | 321 |
| meeting_chats | 50 |
| **total** | **38,600** |

- 30 products, one JSON file each (`data/products/*.json`), ~850 KB–1.2 MB per file
- 530 employees (`data/metadata/employee.json`), 120 customers (`customers_data.json`), org tree (`salesforce_team.json`)
- Total on disk: 28.9 MB

Per product: `team` (list of eids), `customers` (list of CUST-ids), plus the six artifact arrays and the two question arrays.

---

## 3. Questions

**815 answerable + 699 unanswerable = 1,514.**

| Type | n | Ground-truth shape |
|---|---|---|
| person | 260 | list of `eid_*` |
| content | 238 | list / prose items |
| pr | 167 | list of PR URLs |
| company | 130 | list of company names |
| url | 20 | list of URLs |

**Ground truth is exact sets**, not free prose: 260 `list_of_eid`, 347 `list_other`, 208 `scalar_str`.
→ Answers are scoreable by set comparison. **No LLM judge required for the majority of scoring.**

### Citations = retrieval ground truth
Every answerable question carries a `citations` list of artifact IDs.

| | citations per question |
|---|---|
| min | 11 |
| **median** | **52** |
| max | 683 |

**This single number explains the 32.96.** A system must retrieve a *median of 52* supporting artifacts. Vector RAG with top-k = 10–20 cannot reach that recall no matter how good the embeddings are. The ceiling is structural.

### Representative questions
```
person:  "Find employee IDs of Marketing Research Analysts who worked on the
          previous release of TrendForce?"          → ['eid_9a9cf08a','eid_3bd7cd36']
company: "Find the name of company that has the maximum number of resolved
          bugs in PitchForce"                        → ['ComputeWorks']     (233 citations)
pr:      "links to the PRs for the NLP enhancements in SearchFlow that need
          to be merged?"                             → 2 PR URLs
url:     "demo URLs shared by team members for the previous version of
          LeadForce?"                                → 4 URLs
unans:   "What are the unique features of TrendForce's competitor products?"
```

**These are set-retrieval and aggregation queries scoped to a product and often to a release.** `"maximum number of resolved bugs"` is a GROUP BY + MAX. That is a database query wearing a natural-language costume — not a text-generation task.

Recurring scoping dimensions: **product** (always), **release/version** ("previous release", "latest version" — codenames like `dprox`, `daix`, `ortAIX`), **role** ("Product Managers", "Technical Architects"), **company/customer**, **status** ("unresolved", "need to be merged").

---

## 4. Entity resolution: the real problem is NOT string matching

The hackathon brief frames ER as *"deciding that 'Sam', '@soham' and 'S. Ratnaparkhi' are one person."* **HERB's actual difficulty is the exact opposite, and much harder.**

```
530 employees  →  only  98 distinct names
first-name pool: 10   (Hannah 63, Charlie 62, David 61, Julia 56, Alice 56, Emma 50)
last-name  pool: 10   (Taylor 69, Miller 69, Davis 66, Garcia 59, Smith 56, Jones 56)

92 names are shared by 2+ employees.
524 of 530 employees (98.9%) share their name with someone else.
"Hannah Taylor" = 10 different people.  "Charlie Brown" = 10.  "Charlie Miller" = 8.
```

**Consequences:**

1. **String/fuzzy matching on names is worse than useless — it will catastrophically over-merge.** Splink on name fields alone, or an LLM asked "are these the same person," will collapse 10 distinct Hannah Taylors into one entity. Every team that reaches for LLM name-matching will produce a badly wrong graph and won't notice.
2. Identity must be resolved **structurally** — by product team membership, channel, thread co-occurrence, and role — not lexically. This is *collective / graph-based entity resolution*, a genuinely different and stronger technique.
3. Where names appear in prose (meeting transcripts list attendees as "Ian Smith, Julia Taylor, …" while `participants` holds eids), name→eid linking is **one-to-many ambiguous** and must be disambiguated by the meeting's product context.

### ID namespaces do not line up
| Space | Example | Count | Mapped? |
|---|---|---|---|
| employee | `eid_9b023657` | 530 | canonical |
| customer | `CUST-0001` | 120 | canonical |
| slack user | `slack_admin_bot`, `@'eid_...'` in text | — | eids embedded in message text |
| GitHub login | `EMP_944940130` | **4,590** | **no mapping exists anywhere in metadata** |

Verified: the string `EMP_` appears nowhere in `employee.json`, `salesforce_team.json`, or `customers_data.json`.

4,590 GitHub logins vs 530 employees. **The inference that once stood here — that the GitHub
population is background noise — is now confirmed, and the "anonymized Apache Kafka PRs" detail
was too narrow.** See §8.3. Measured: PR links span **187 distinct upstream repos**
(`apache/kafka` 274, `tensorflow/tensorflow` 231, `kubernetes/kubernetes` 147, …), and
**1,267 of 3,562 PRs live under `salesforce/*`** — repos named for the product
(`salesforce/TrendForce`) or its release codename (`salesforce/dAIX`).

**All 370 ground-truth PR links across all 167 `pr` questions point at `salesforce/*`. Zero point
at the other 2,295 PRs.** The 2,295 are distractors that can never be a correct answer, and the
`salesforce/<product|codename>` path segment is an exact, free product- and release-scoping edge.
No `EMP_*` → `eid_*` resolution is required by any question.

---

## 5. Artifact schemas (verbatim field lists)

```jsonc
// slack  (33,632)
{ "Channel": {"name": "planning-dAIX", "channelID": "ch--daix-b73085"},
  "Message": {"User": {"userId": "...", "timestamp": "2026-03-12T01:32:00",
                       "text": "...", "utterranceID": "20260312-0-8c5c5"},
              "Reactions": []},
  "ThreadReplies": [], "id": "20260312-0-8c5c5" }

// documents  (400)
{ "content": "...", "date": "2025-02-23T01:35:00", "author": "eid_3bd7cd36",
  "document_link": "...", "type": "Market Research Report",
  "id": "dprox_market_research_report_final" }

// meeting_transcripts  (321)
{ "transcript": "Attendees\nIan Smith, Julia Taylor, ...", "date": "...",
  "document_type": "product-planning", "participants": "['eid_82e9fcef', ...]",
  "id": "product_dev_dAIX_1" }

// prs  (3,562)
{ "title": "...", "summary": "...", "link": "https://github.com/...",
  "mergeable": "True", "merged": "True", "number": "5101", "state": "closed",
  "user": "{'login': 'EMP_944940130'}", "created_at": "...",
  "reviews": "[{'state':'APPROVED','user':{'login':'EMP_428804904'}, ...}]",
  "id": "github_com_apache_kafka_pull_5101" }

// urls (635): {"link","description","id"}
```

> **CORRECTED in Stage 0 (17 Aug 2026).** This section previously claimed `participants`, `user`,
> and `reviews` are *stringified Python literals* needing `ast.literal_eval`. **That is wrong.**
> Measured across the whole corpus: `meeting_transcripts.participants` is a `list` in 321/321
> records; `prs.user` is a `dict` in 3,562/3,562; `prs.reviews` is a `list` in 3,562/3,562.
> Plain `json.loads` is sufficient everywhere. `oracle_eval.py:89-91` also indexes these as
> native objects, which independently confirms it. **Do not write `ast.literal_eval` into the
> ingest path.** The field lists above show `"['eid_...', ...]"` because they were transcribed
> from a `repr()`, not from the file.
>
> ```bash
> python3 -c "
> import json,glob,collections
> t=collections.Counter()
> for p in glob.glob('data/products/*.json'):
>     d=json.load(open(p))
>     for x in d['meeting_transcripts']: t['participants:'+type(x['participants']).__name__]+=1
>     for x in d['prs']: t['user:'+type(x['user']).__name__]+=1; t['reviews:'+type(x['reviews']).__name__]+=1
> print(dict(t))"
> # {'participants:list': 321, 'user:dict': 3562, 'reviews:list': 3562}
> ```

`meeting_chats` (50) has only two fields: `{"id", "text"}` — no participant list, no date.

Artifact ID conventions:
- slack: `YYYYMMDD-<seq>-<hash5>` — date is recoverable from the ID
- documents: semantic slug carrying release codename (`dprox_..._final`, `latest_daix_...`)
- transcripts: `product_dev_<codename>_<n>`
- prs: `github_com_<org>_<repo>_pull_<n>`

---

## 6. Why a graph wins here — the argument in one place

| What HERB demands | Why vector RAG fails | What the graph does |
|---|---|---|
| median **52** evidence artifacts per question | top-k truncates at 10–20; recall ceiling is structural | traverse to the *complete* connected evidence set |
| answers scoped to product + release | similarity has no notion of scope | product/release nodes bound the traversal exactly |
| aggregation ("max resolved bugs by company") | cannot enumerate or count via similarity | GROUP BY + MAX over typed edges |
| person identity among 10 identical names | text gives no signal whatsoever | identity from team/channel/thread structure |
| 699 unanswerable (46%) | always returns top-k → hallucinates | no path to evidence ⇒ provable abstention |

**Scope reduction is the mechanism:** 38,600 artifacts → ~1,287 per product (30×) → release/channel/role scoping → ~52. Vector search has to find 52 needles in 38,600; the graph walks to them.

---

## 7. Evaluation we can run for $0

- **Retrieval recall / precision / F1** against `citations` — pure set comparison, no model needed. This is the metric the paper says is the bottleneck, so it is also the metric worth winning.
- **Answer exact-set match** for `person`, `pr`, `url`, `company` types (577 of 815 answerable) — no LLM judge needed.
- **Abstention accuracy** on the 699 unanswerable — pure classification.
- Only `content` (238) genuinely needs a judge model.

→ We can iterate on ~70% of the benchmark with **zero API spend**, and reserve the $10–15 for `content` scoring and final answer generation.

---

## 8. Stage 0 — the cheap checks, answered

Run 17 Aug 2026 against `SalesforceAIResearch/HERB` @ `main`, no agents, no API spend.
Scripts are in `scripts/stage0/`; each is standalone and run from `.research/repos/HERB`.
Every number below is computed over the **full** population, not a sample.

```bash
cd .research/repos/HERB
python3 ../../../scripts/stage0/check_03_pr_identity.py          # 0.3
python3 ../../../scripts/stage0/check_02_doc_generations.py      # 0.2
python3 ../../../scripts/stage0/check_02b_by_transition.py       # 0.2, split by transition kind
python3 ../../../scripts/stage0/check_02c_conflict_demand.py     # 0.2, is conflict resolution demanded?
python3 ../../../scripts/stage0/check_02d_unanswerable_structure.py
python3 ../../../scripts/stage0/check_release_map.py             # §8 Q4
```

---

### 8.1 · How `evaluate.py` scores (was Q3) — **scoring is per-type, and abstention is never rewarded on answerable questions**

`code/evaluate.py` splits on the *filename*: `"unans" in output_file` routes to
`evaluate_unanswerable`, everything else to `evaluate_answerable` (`evaluate.py:256`).
The two sets are scored by different metrics and **never combined into one number.**

**Answerable** (`evaluate.py:184-220`), by question type:

| Type | n | Path | Metric |
|---|---|---|---|
| `content` | 238 | `answer_likert_score` | **gpt-4o judge, 0–100** |
| `person` | 260 | `answer_to_employee_ids` → `f1_score_sets` | set F1, 0–1 |
| `pr` | 167 | `answer_to_prs` → `f1_score_sets` | set F1, 0–1 |
| `company` | 130 | `answer_to_companies` → `f1_score_sets` | set F1, 0–1 |
| `url` | 20 | `answer_to_urls` → `f1_score_sets` | set F1, 0–1 |

Four things follow, and they change how we build:

1. **Every type calls gpt-4o**, not just `content`. The four set types use an LLM only to
   *extract* IDs/links/names out of a prose answer (`evaluate.py:43-118`), then compare sets
   deterministically. §7's "no LLM judge required for the majority of scoring" is right about
   the *judge* and wrong about the *pipeline*. **Because our system emits exact ID sets, we can
   call `f1_score_sets` directly on our structured output and skip the extractor entirely** —
   $0 for 577 of 815 answerable questions. We must label that number "extraction-free F1",
   because it is an upper bound on what the official harness would give us.
2. **`pr` is folded into `url` for reporting** (`evaluate.py:209-210`), so the paper's per-type
   breakdown has four buckets, not five, and its `url` bucket is 187 questions.
3. **Abstaining on an answerable question scores exactly 0 — the same as being entirely wrong,
   and worse than a bad guess.** Verified against the real function:

   | our answer (gt = 3 ids) | F1 |
   |---|---|
   | abstain / no ids extracted | **0.0** |
   | 3 ids, all wrong | **0.0** |
   | 1 right, 9 wrong (shotgun) | 0.1538 |
   | 3 right + 20 junk | 0.2308 |
   | 1 right, 0 wrong | 0.5 |
   | exact | 1.0 |

   There is no penalty term for wrong answers anywhere in the file. **This does not repeal
   PROMPT.md rule 4, but it does sharpen it: structural abstention must fire only on a genuinely
   empty evidence set. Any conservative "not confident enough" abstention is pure lost score.**
   Over-retrieval is punished but still beats silence, so when the graph returns a set, we emit it.
4. `evaluate_unanswerable` (`evaluate.py:223-242`) scores an abstention as correct via an
   LLM judge that asks whether the answer conveys any usable information, and reports
   **% unanswered**. Abstention only ever earns points here.

Two harness bugs worth knowing, neither of which affects us:
`f1_score_sets(op, reference)` passes our answer as `y_true` and the gold as `y_pred`
(`evaluate.py:208`), swapping precision and recall — harmless, F1 is symmetric (verified).
And `avg_correctness` (`evaluate.py:214-215`) averages 0–100 likert scores together with 0–1
F1 scores, so the flat mean is dominated ~100× by `content`; the meaningful output is the
per-type `averages` dict on the next line.

> **The finding that matters most for the thesis: HERB never scores retrieval.**
> `citations` is only ever *carried* — `oracle_eval.py:97-98` feeds it in as gold context,
> `rag.py:205` and `product_rag.py:151` pass it through — and is **never compared against
> anything**. The only `precision`/`recall` in the codebase is inside `f1_score_sets`, on
> *answers*. So **32.96 is an answer score, not a retrieval score, and there is no published
> retrieval baseline to beat.** Our recall-against-`citations` metric is one we define ourselves.
> It is well-founded — it measures exactly what the paper's prose blames — but we must never
> present it as comparable to a published number, and the Phase 3 gate's "must beat BM25"
> clause is therefore not optional rigour, it is *the only baseline that exists*.
> Separately, `oracle_eval.py` is the perfect-retrieval ceiling experiment (gold citations →
> gpt-4o); it defines our headroom and is the number to quote when arguing retrieval is the bottleneck.

---

### 8.2 · Do the document generations contradict? (was Q2) — **No. They extend and supersede. → Skip Brief E.**

First, the generation model in the plan (`dprox_*_final` → `latest_daix_*` → `new_daix_*`) is
one of *three* patterns, and conflating them was what made contradictions look plausible.
150 (product, doc_type) groups, 400 documents, 250 consecutive pairs. Splitting each pair by
whether the **release codename changes** separates two completely different things:

| Transition | pairs | same author | verbatim sentence survival | sections dropped |
|---|---|---|---|---|
| **REVISION** (codename stable: `x` → `final_x` → `latest_x`) | 200 | 150/200 | **0.759** | 43/200 pairs |
| **NEW_RELEASE** (codename changes: `dprox` → `daix`) | 50 | **0/50** | **0.002** | 50/50 pairs |

- **REVISION pairs are additive.** 76% of the earlier document's sentences survive *verbatim*;
  1,481 section headings kept vs 234 dropped; the later document is longer in 222/250 pairs.
  Read one end-to-end (`chaix_market_research_report` → `final_chaix_...`): every section is
  preserved word-for-word and the revision *inserts* a CAGR figure, a competitor comparison
  table, a limitations sentence, and a testimonials sentence. Nothing is retracted.
- **NEW_RELEASE pairs share essentially no text (2 sentences out of 1,262) and no author.**
  These are not competing accounts of one fact; they are separate documents about separate
  releases. That is a **scoping** problem, solved by binding the traversal to a release node —
  not a truth-discovery problem.

A numeric-conflict scan (same section, same unit, value replaced) over all 250 pairs returned
**3 hits, and reading them leaves 2**:

- *CoachForce* — **false positive.** "30% increase in sales closure" (a tech-company case study)
  vs "40% improvement" + "25% increase" (a medical-device and a financial-services case study).
  Different subjects sharing the `%` unit. Both true.
- *FeedbackForce* — "global AI market … CAGR of **42.2%** from 2020 to 2027" → "**38.1%** from
  2023 to 2030". Same claim, restated with a fresher figure over a **different forecast window**.
  Generation 3 keeps 38.1%.
- *SupportForce* — "AI in IT operations … CAGR of **26.2%** from 2021 to 2028" → "**28.5%** from
  2022 to 2029". Identical shape.

Both real hits are **supersession by recency over non-overlapping windows** — logically
compatible, and resolved by "take the latest generation". Neither is a case of two sources
asserting incompatible facts about the same thing at the same time, which is what
TruthFinder/JMLE-style truth discovery exists to solve.

**The decisive test is not whether contradictions exist but whether the benchmark scores
resolving one. It does not.** No question in the 1,514 asks which version is correct, which
value to trust, or how two sources disagree. The 113 answerable + 224 unanswerable questions
that matched conflict-language are the template *"What are the changes suggested by \<role\> to
improve the \<document\>?"* — retrieval of review feedback, not reconciliation — plus `pr`
questions about PRs "reverted due to changes in product direction", which is PR state over time.

And where a question *does* span generations, ground truth **unions** them:
90 `person` questions cite 2+ generations of the same document; in **0 of 90** is any
generation's author excluded from the answer. Generations accumulate contributors.

> **Gate outcome: 0.2 found no contradictions. Per PROMPT.md, Brief E is skipped in Stage 1,
> and `plan/03-ARCHITECTURE.md` §7 and `plan/05-PHASES.md` Phase 6 should be deleted in Stage 2.**
>
> One narrower, cheap capability survives and should be kept: **temporal supersession** —
> `latest`/`new` generation wins for a scalar restated within one release, and a reverted PR is
> no longer merged. That is an ordering rule on typed edges, not multi-source truth discovery,
> and it costs a fraction of Phase 6. The hackathon brief's promise of "flatly contradictory
> statements" is not honoured by HERB; if we want to demo conflict handling we must do it on
> EnterpriseRAG-Bench, and that is a *demo* decision, not an architecture decision.

---

### 8.3 · Do any `pr` questions need `EMP_*` → `eid_*` linking? (was Q1) — **No. All 167 checked, not 2.**

- Ground-truth element kinds across all 167 `pr` questions: `{('pr_link',): 167}`. **Every
  element of every answer is a PR URL.** Zero `eid_*`, zero `EMP_*`.
- `EMP_` appears in **0** of the 815 answerable question texts and **0** of their ground truths.
- `EMP_` appears **0** times across `employee.json`, `customers_data.json`, `salesforce_team.json`
  (`eid_` appears 1,590 times). The mapping does not exist because nothing needs it.
- 2 of 167 matched a person-term regex; both are the word "**lead**" inside "AI-driven **lead**
  scoring" in LeadForce. False positives.

**No unplanned workstream. Do not build `EMP_*` → `eid_*` resolution.** Reviewer logins on PRs
are attributes, not identities — treat `EMP_*` as an opaque string property, never as a Person node.

Two things the audit turned up that *do* change the design:

1. **PR retrieval gets a free 64% precision win.** All 370 gold PR links are under
   `salesforce/*`; the other 2,295 PRs (`apache/kafka`, `tensorflow/…`, 187 upstream repos) can
   never be a correct answer. Product and release scoping are recoverable from the URL path
   alone (`salesforce/TrendForce`, `salesforce/dAIX`). Exact, deterministic, $0.
2. **`pr` questions are answered mostly from Slack, not from PRs.** Citation mix across the 167:
   **5,247 slack, 695 transcript, 419 pr.** The PR record alone almost never contains the answer —
   the discussion identifying which PRs belong to a feature, and which were reverted, lives in
   Slack. Any design that routes `pr` questions to a PR index will fail regardless of embedding quality.

---

### 8.4 · Unanswerability is a missing edge — found while running 0.2, and it is the strongest result here

The template *"What are the changes suggested by \<role\> to improve the \<document\> for
\<product\>?"* appears **93 times in the answerable set and 200 times in the unanswerable set**,
covering 50 (product, document) slots. In **31** of those slots the same product and document
appear on *both* sides, differing only in the role named:

```
AnomalyForce / Market Research Report
  answerable roles   : ['Engineering Lead', 'Marketing Manager', 'UX Researcher']
  unanswerable roles : ['Chief Product Officer', 'Product Manager', 'QA Specialist', 'Technical Architect']
```

**In 0 of 50 slots is the same role both answerable and unanswerable.** The partition is clean:
a question is answerable iff that role actually left feedback on that document.

That is 293 questions — **19.4% of the whole benchmark** — whose answerability is decided by the
presence or absence of a `(Role)-[:COMMENTED_ON]->(Document)` edge. This is the sharpest possible
evidence for PROMPT.md rule 4: abstention here is a graph property that can be *proven*, and a
vector system, which always returns its top-k, cannot express "this role never commented" and
will hallucinate on all 200. It also gives us a clean, isolatable dev metric for Phase 3 that
needs no LLM. **Stage 2 should promote this from a rule to a headline capability.**

---

### 8.5 · Release codenames (was Q4) — no canonical list, but fully derivable

There is no release table anywhere in the data. It is recoverable exactly from document IDs
plus dates: a release *is* a document codename, and release order *is* the date order of that
codename's documents (`scripts/stage0/check_release_map.py` prints all 30).

| Shape | products | structure |
|---|---|---|
| Two releases | **20** | `<oldcode>` then `<newcode>`, e.g. TrendForce `dprox` (2025-02..03) → `daix` (2025-04..2026-04) |
| One release, three drafts | **10** | e.g. ActionGenie `onforcex`, generations `base` → `final` → `latest` |

Within the 20 two-release products there are two further sub-shapes: `*prox` (5 docs, `_final`
only) → `*aix` (10 docs, `latest_`/`new_`), and `*aix` (base/final) → `<productname>` (base/final).

⚠️ **The generation prefix does not mean the same thing in both shapes, and this is a trap.**
`latest_` marks the *newest draft* in a one-release product but the *older release* in TrendForce
(`latest_daix_*` is superseded by `new_daix_*`). **Never infer recency from the prefix — order by
`date`.** And for the 10 single-release products, *"the previous release"* has no second codename
to point at; it can only mean an earlier generation. Stage 2 must define which, because ~1/3 of
products depend on it.

---

---

### 8.6 · Where the `COMMENTED_ON` edge actually comes from — measured in Stage 2, 17 Aug 2026

§8.4 established that 293 questions (19.4%) are answerable iff a
`(role) → commented-on → (document)` edge exists, and Brief D §0.2 made that edge a hard
requirement of the abstention rule (constraint A3). **No brief specified how to build it**, so
Stage 2 measured it. Run read-only from `.research/repos/HERB` over all 30 product files.

**First, the obvious guess is wrong.** `documents[].feedback` exists — it is a `str` on 200 of
400 documents and `null` on the other 200 — but it is a bare bullet list of suggested changes
with **0 `eid_` occurrences corpus-wide** and no role attribution. It carries the *content* of
the answer and none of the *attribution*. **Do not build the edge from it.**

**Where it comes from: Slack.** Over all **93** answerable questions matching
`changes suggested by <ROLE> to improve the <DOC> for <P>`:

```
citation kinds across the 93 questions        : {'slack': 1206}      <- 100% slack, 0 documents
distinct (channel, date) groups cited/question: 2, for all 93
questions with >=1 cited message authored by a person holding the NAMED role : 93/93
questions whose citation set contains a message carrying a doc link          : 93/93
'/archives/docs/<slug>' slug == a documents[].id, exactly                    : 93/93
cited groups that are a CONTIGUOUS seq run starting at the group's 1st message: 186/186
cited runs that end BEFORE the end of their (channel,date) group             : 132/186
cited groups containing NO doc-link seed message                             :  93/186
slack messages corpus-wide containing an '/archives/docs/' link              : 299
```

Worked example (`AnomalyForce`, *"changes suggested by Engineering Lead to improve the Market
Research Report"*): a Marketing Research Analyst posts
`I've shared the <https://sf-internal.slack.com/archives/docs/alyaix_market_research_report|Market Research Report>`,
and the next four messages are review comments from a Marketing Manager, an Engineering Lead and
two UX Researchers. The ground-truth answer is the Engineering Lead's message, near-verbatim.

**Therefore:**

- `DISCUSSES` (Slack → Document) is exact and free: `slug == documents[].id`, 93/93.
- `COMMENTED_ON` (Person → Document) = the author of each message in a doc-review thread.
  The role comes from `employee.json`; there are only **10 distinct roles**
  (Software Engineer 248, QA Specialist 78, Engineering Lead 47, Product Manager 45,
  Technical Architect 22, VP of Engineering 18, UX Researcher 18, Marketing Research Analyst 18,
  Chief Product Officer 18, Marketing Manager 18).
- The retrieval unit is a **thread** (~13 citations over two groups), which is why `IN_THREAD`
  replaces the unbuildable `REPLY_TO` (`ThreadReplies` is empty in 0/33,632 records).

**Two things remain open and Phase 1 must close them — do not guess:**

1. **Where a thread ends.** The cited run ends before the end of its `(channel, date)` group in
   **132 of 186** cases, so "the whole day's channel traffic" is wrong (it is right in only
   6/93 questions).
2. **How the second group attaches.** **93 of the 186** cited groups contain no doc-link seed,
   so a second linking rule exists and has not been identified.

Acceptance for Phase 1: report the recall your rule achieves against the **1,206** known
citations, and list what it misses.

---

### Still open after Stage 0

- **The exact `content` rubric.** 238 questions scored by a 0–100 gpt-4o likert judge we cannot
  cheaply reproduce. Budget a fixed, counted sample rather than the full set.
- **What `oracle_eval.py` actually scores** — the perfect-retrieval ceiling is the number that
  proves the thesis, and we have not run it (needs an OpenAI key and spend). Check whether the
  paper reports it before considering paying for it.
- ~~**Whether Slack `text` reliably carries `@eid_*` mentions**~~ — **CLOSED by Brief B §3,
  measured corpus-wide, and the premise was wrong in our favour.** Identity is stated in a
  *field*, not recovered from text: `Message.User.userId` is already an `eid_*` on 96.1% of
  messages, and only 24 of 33,632 (0.1%) carry no resolvable identity at all. Only 28.0% of
  messages carry an in-text `eid_`. **But the text channel is not optional** — it is the sole
  source of 20 of the 1,053 ground-truth answer eids, and the regex must be **unanchored**
  (`@eid_x` 12,949 · `@'eid_x'` 20 · bare `eid_x` 20; the 20 bare ones are exactly those 20
  answers). See `entity-resolution-sota.md` §3.1a.
- **Where a document-review thread ends, and how the second cited group attaches** — §8.6.
  Load-bearing for 19.4% of the benchmark. Phase 1 owns it.
- **Whether MiniCheck-Flan-T5-Large runs on this machine's MPS** — Brief D recommends it for
  $0 groundedness on the 238 `content` answers but never installed it (`answer-harness-sota.md`
  §10.2). Confirm before depending on it.
