# Entity Resolution — SOTA survey, and what HERB actually needs

Brief B, Stage 1. Written 17 Aug 2026.

Sources of truth: the papers named below (read, not skimmed — page/table cited where a
number is quoted), the code in `.research/repos/{anymatch,splink}`, and **every HERB
number here computed today over the full corpus** by the scripts in `scripts/stage1/`.

Marking convention, as in `hydradb-capabilities.md`:
**[measured]** = I ran it and pasted the output · **[source]** = read from code/paper ·
**[inference]** = my reasoning, labelled as such.

Hardware for every timing: Apple M3, 16 GB, macOS 25.5.0. Python 3.12.13 via
`uv venv --python 3.12` (system `python3` is 3.9.6 — the plan's "3.14.4" is wrong).

---

## 0. Verdict first — the plan is wrong about entity resolution, and it is wrong in our favour

`plan/03-ARCHITECTURE.md` §3 and `PROMPT.md` rule 5 treat entity resolution as one of the
two hard parts of this project. **It is not a part of this project at all.** Five measured
facts, each independently sufficient:

### 0.1 No question in HERB ever names a person

All 1,514 questions scanned for the 98 employee full names, the 10 first names and the
10 last names **[measured]**:

```
total questions 1514
{'answerable_questions': 815, 'unanswerable_questions': 699,
 'full_name': 0, 'first_name': 0, 'last_name': 0,
 'role': 435, 'eid_in_q': 11}
```

**Zero.** People are always requested by *role* ("Marketing Research Analysts"), never by
name. The lexical-ambiguity problem that §4 of `herb-data-analysis.md` correctly identifies
— "Hannah Taylor" is 10 people — **never reaches the query side**. It is a property of the
employee table that the benchmark never exercises.

### 0.2 Every `person` answer is already an `eid`, sitting in a structured field

For all 260 `person` questions, I collected the eids reachable from the gold-cited
artifacts through **six** structured actor channels — slack `userId`, **`eid_*` occurring in
slack message text**, document `author`, transcript `participants[]`,
PR `user.login`, PR `reviews[].user.login` — with zero string matching **[measured]**:

```
ground-truth eids, total across all questions: 1053
  present in a structured actor field of a cited artifact: 1053/1053 = 100.0%
  MISSING from every structured field:                     0/1053 = 0.0%
questions whose FULL answer set is covered by structured fields: 260/260 = 100.0%
```

**There is no answer anywhere in HERB that a name resolver could recover and a field read
could not.** Any budget spent on matching, blocking or linkage is spent on nothing.

#### 0.2b Adjudication of an independent audit — 1053 vs 1033, and the real bug it found

An independent audit of this section measured **1033/1053 (98.1%)** and reported 20 missing
eids across 10 questions. **Both numbers are right; they measure different channel sets.**
Reproduced on one code path (`scripts/stage1/audit_text_mention_channel.py`) **[measured]**:

```
ground-truth person eids, total: 1053
  audit's channel set (no slack message text): 1033/1053 = 98.1%
  my channel set (WITH slack text mentions):   1053/1053 = 100.0%
  eids recovered ONLY by the text channel:     20
  questions affected: 10
```

The audit's extraction list omitted `eid_*` strings inside slack message **text** — the
channel that is `S2` in `measure_person_answer_provenance.py` and `MENTIONED_IN` in the
recommended pipeline (Stage E1). **The 1053/1053 figure and the pipeline both stand
unchanged.** But the audit surfaced three things that matter, and one of them was a live
bug in this document:

1. **The 20 rescued eids are all `QA Specialist`, and all 20 are OFF the product team**
   (2/2 for each of the ten `*prox`→`*aix` products) **[measured]**. Every one of the 10
   questions is the same template, *"Find employee IDs of QA specialists who worked on the
   previous release of \<product\>?"*. **This is a warning for Brief D, not for Brief B:
   a team-scoped traversal — `MEMBER_OF`-bounded, as `03-ARCHITECTURE.md` §4 Stage 3
   proposes — cannot reach these people.** They are named in Slack by an author who *is* on
   the team, about a person who is not. Retrieval must follow `MENTIONED_IN` out of the
   team boundary or it loses these 10 questions outright.
2. **The bug: 20 of the 12,989 mention occurrences are BARE `eid_x`, not `@eid_x`** — and
   those 20 are *exactly* the 20 answers above. See §3.1; my prose rule there specified an
   `@`-anchored regex, which would have lost precisely these 10 questions. Corrected.
3. **`ThreadReplies` is empty in the entire corpus** — 0 messages with replies, 0 reply
   records **[measured]**. An extractor for it is harmless but contributes nothing.

### 0.3 The real problem is precision, and it is a filter, not an identity question

Same run **[measured]**:

```
|structured eids reachable| mean 16.0  median 14.5  max 49
|ground truth|              mean  4.0  median  3.0  max 14
=> naive 'return everyone cited' precision would be ~0.253
```

Recall of the *people* is trivially 1.0 once you have the right artifacts. We must discard
three of every four candidates. That is a **role/release/document predicate over typed
edges** — the thing `03-ARCHITECTURE.md` §4 already describes — not entity resolution.
**Brief D owns this, not Brief B.**

### 0.4 The "flagship ER demo" in §3(a) is both unnecessary and, as specified, only 52% correct

`03-ARCHITECTURE.md` §3(a) proposes resolving `bug-iansmith-TrendForce` to a person by
intersecting name candidates with the product team, and says "if exactly one survives:
resolved… **This is the flagship demo.**"

Two measured problems:

1. **The answer is written in the data.** Every one of the 302 channels carries a
   `slack_admin_bot` message `@'eid_XXXXXXXX' created this channel on …`. For the 232
   channels whose name embeds an employee name, that eid's name equals the slug in
   **232/232 = 100.0%** of cases **[measured]**. Reading it is exact, free, and needs no ER.
2. **The proposed method does not work.** Name + product-team intersection leaves exactly
   one candidate in only **121/232 = 52.2%** of cases **[measured]**; mean candidate count
   falls from 6.20 to 1.55, not to 1.

The plan's §3(a) claim — *"The graph intersection returns one"* — is false as written.
It returns one about half the time. It needs a third constraint — `role` — see §4.4 and Stage E2.

### 0.5 `03-ARCHITECTURE.md` §3 "Not attempted" is wrong about PRs, and this is free score

§3 says PR identity is unresolvable. Measured across all 3,562 PRs **[measured]**:

```
salesforce/* PRs: eid author 1267   EMP author 0
upstream    PRs: eid author    0    EMP author 2295
review logins:   eid 2313          non-eid 2296
```

The 1,267 `salesforce/*` PRs — the *only* PRs that are ever ground truth
(`herb-data-analysis.md` §8.3) — carry **`eid_*` directly** in `user.login` and in
`reviews[].user.login`. `EMP_*` appears only on the 2,295 upstream distractors.
`AUTHORED` and `REVIEWED` `Person → PR` edges are free and exact, and they already supply
**267 of the 1,053** ground-truth person answers **[measured]**. Stage 2 must add them to
the ontology.

> ### The one-line verdict
> **HERB contains no entity-matching problem and no entity-linking problem. It contains an
> ID-extraction problem (solved by `json` field reads) and a candidate-filtering problem
> (solved by graph predicates). The correct recommendation is: build no matcher, no
> blocker, no linkage model, and no clustering step — and spend the saved days on
> retrieval, which is where the benchmark is actually lost.**
>
> The literature below is surveyed properly and honestly, because the brief asked for it and
> because we must be able to defend the decision to a judge. But the survey's conclusion is
> that almost none of it applies.

---

## 1. The modern framework, and where HERB sits inside it

The 2026 consensus pipeline — **SMBench** ([Astappiev, Neuhof, Fisichella & Papadakis,
*Information Systems* 139, 2026](https://www.sciencedirect.com/science/article/pii/S0306437926000256);
[SSRN preprint](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5340362);
code <https://github.com/erbench/erbench>) — frames end-to-end ER as
**Filtering → Verification**, and benchmarks 3 filtering methods × 7 verification methods
over 9 datasets. Clustering is the third stage in the fuller treatment of
[Christophides, Efthymiou, Palpanas, Papadakis & Stefanidis, *ACM Computing Surveys* 53(6),
2021](https://dl.acm.org/doi/10.1145/3418896), and in
[Binette & Steorts, "(Almost) All of Entity Resolution", *Science Advances* 8(12), 2022](https://www.science.org/doi/10.1126/sciadv.abi8021).

```
        records ──► BLOCKING ──► MATCHING ──► CLUSTERING ──► entities
                   (filtering)  (verification)  (combining)
```

Every stage exists to solve a problem HERB does not have:

| Stage | Exists because… | HERB |
|---|---|---|
| Blocking | *n²* pair comparisons are infeasible | Candidate set per mention is **6.2 people** **[measured]**. There is no *n²*. |
| Matching | Records lack a shared key | Every actor field **is** the canonical key (`eid_*`). 530 eids, **0** unknown, **0** duplicates **[measured]**. |
| Clustering | Pairwise scores are intransitive | There are no pairwise scores, because there is nothing to merge. |

**HERB is not a dirty-ER dataset. It is a clean-key dataset with an ambiguous *display
name*, and the display name is never queried.** [inference, from 0.1 + 0.2]

---

## 2. Ranked survey, with reported numbers

Ranked by *relevance to this project*, which is the ranking the brief asked for. Reported
numbers are the papers' own; I did not re-run any of them.

### Tier A — genuinely relevant to HERB

#### A1. Collective / graph-based entity resolution — **the right frame, and the one we use**

[Bhattacharya & Getoor, "Collective Entity Resolution in Relational Data", *ACM TKDD* 1(1),
2007](https://linqs.org/assets/resources/bhattacharya-tkdd07.pdf).

The founding statement of the idea the plan reached independently: build a **reference
graph** whose edges are co-occurrences, then cluster references *jointly*, so that the
cluster assignment of one reference informs its neighbours', rather than deciding each pair
in isolation. Their relational-clustering objective mixes an attribute term with a
neighbourhood term; the neighbourhood term is what beats attribute-only baselines on
author-disambiguation data (arXiv/CiteSeer/BioBase in the paper).

**This is the correct name for what `03-ARCHITECTURE.md` §3 proposes.** The plan's instinct
is right and it is well supported by a 19-year-old, heavily cited line of work. Stage 2
should say "collective entity resolution (Bhattacharya & Getoor 2007)" rather than inventing
the term "structural ER" — free credibility with a database-literate judge.

**But** the plan applies it to a task that is already solved by a field read (§0.4), and
the plan's two-signal version measures 52.2%. See §5.3 for the three-signal version that
measures 96.6%.

#### A2. One-to-one / cardinality-constrained clustering — **the answer to over-merging**

This is the single most transferable idea in the whole survey, and it is the answer to the
central risk the brief names.

- **The failure mode.** Connected components takes the transitive closure of the match
  graph. The surveys are blunt about the consequence: transitive closure "increases recall
  while being rather sensitive to noise", and "may result in false identifications in
  datasets with higher ambiguity"
  ([Christophides et al. 2021](https://dl.acm.org/doi/10.1145/3418896);
  [End-to-End ER for Big Data survey, arXiv:1905.06397](https://arxiv.org/pdf/1905.06397)).
  One spurious edge merges two clusters, permanently. With 10 people sharing a name, a
  single bad link collapses all 10.
- **The production answer.** Splink 5.0.0.dev4 ships **two** clustering entry points
  (`.research/repos/splink/splink/internals/linker_components/clustering.py:43,180`) **[source]**:
  - `cluster_pairwise_predictions_at_threshold` — connected components, the naive one;
  - `cluster_using_single_best_links` — *"will include a record into a cluster if it is
    **mutually the best match** for the record and for the cluster, and if adding the
    record will **not violate the criteria of having at most one record from each of the
    `duplicate_free_datasets`**"* (`clustering.py:190-197`), with explicit tie handling
    (`ties_method` ∈ `drop`, `lowest_id`) implemented in
    `splink/internals/one_to_one_clustering.py:14-60` **[source]**.

  That is: **mutual-best-link + a cardinality constraint.** The constraint is what makes
  over-merging structurally impossible rather than statistically unlikely.
- **The theory.** Correlation clustering — partition to minimise disagreements — is the
  principled alternative to connected components and does not chase transitivity; it is
  NP-hard, so practice uses approximations
  ([Christophides et al. 2021](https://dl.acm.org/doi/10.1145/3418896)).
  [LLM-CER (*PACMMOD*/SIGMOD 2026, arXiv:2506.02509)](https://arxiv.org/html/2506.02509v1)
  makes the same argument from the LLM side: pairwise matching "heavily relies on
  transitivity", so they cluster records *simultaneously and hierarchically* instead,
  reporting up to 150% higher accuracy and 5× fewer API calls versus pairwise baselines
  with `gpt-4o-mini` **[source]**.

**What we take from this:** the cardinality constraint, not the algorithm. HERB's meeting
transcripts are a textbook instance — see §4.1 — and the constraint is *exactly* expressible
because we know the true cardinality. **We take zero risk of transitive over-merging,
because we never take a transitive closure.** That also sidesteps
`hydradb-capabilities.md` §9.2 entirely: HydraDB has no connected-components procedure and
we do not need one.

#### A3. Entity linking from text — relevant in principle, worth **0** answers here

- **BLINK** ([Wu et al., EMNLP 2020](https://github.com/facebookresearch/BLINK)) —
  bi-encoder retrieval over entity descriptions + cross-encoder rerank.
- **GENRE** (De Cao et al., ICLR 2021) — autoregressive generation of the entity name,
  constrained-beam decoded over a prefix trie.
- **ReFinED** ([Ayoola et al., NAACL 2022 industry track, arXiv:2207.04108](https://arxiv.org/pdf/2207.04108))
  — mention detection + fine-grained typing + disambiguation in **one forward pass**.
  Reported: **+3.7 F1** average over prior SOTA on standard EL datasets; **6×** faster than
  the BLINK bi-encoder (which is 9 F1 lower), **60×** faster than the BLINK cross-encoder,
  **140×** faster than GENRE; scales to Wikidata (15× more entities than Wikipedia) and
  **emits NIL** when no candidate fits **[source]**.

ReFinED is the right choice *if you need entity linking*. **We do not**: §0.1 shows no
question contains a name, and §0.2 shows no answer needs one. A NIL-capable linker would be
the correct tool if we were mining prose mentions — and the honest reason to skip it is that
mining prose mentions adds **0/1053** answer eids **[measured]**, not that it is hard.

Cross-document coreference is the same story: the current SOTA is around **CoNLL F1 88.4 on
ECB+**, and the systems are contrastive-representation or discourse-structure models
(e.g. [xCoRe, EMNLP 2025](https://aclanthology.org/2025.emnlp-main.1737/);
[ACL 2025 discourse-coherence work](https://aclanthology.org/2025.acl-long.1134/)). At 88.4
F1 on a *clean* benchmark, a coreference layer over 33,632 Slack messages would **inject
error into a substrate that is currently 96.1% exact** (§4.1). It is a strict downgrade.

### Tier B — the mainstream ER literature, correct and well-benchmarked, inapplicable here

#### B1. Blocking / filtering

| System | Venue | Reported |
|---|---|---|
| **DeepBlocker** ([Thirumuruganathan et al.](https://vldb.org/pvldb/vol14/p2459-thirumuruganathan.pdf)) | PVLDB 14(11), 2021 | Self-supervised, no labels; DL blockers "significantly outperform many other blockers". Objective: maximise recall `\|C∩G\|/\|G\|` while minimising `\|C\|`. |
| **Sparkly** ([Paulsen, Govind & Doan](https://www.vldb.org/pvldb/vol16/p1507-paulsen.pdf)) | PVLDB 16(6):1507–1519, 2023 | Lucene BM25 top-*k*. **Beats 8 SOTA blockers.** Recall **92.5–100%** @k=10, **96.4–100%** @k=20, **98.7–100%** @k=50 across 15 datasets (Table 2) **[source, extracted from the PDF]**. |
| **Pre-trained embeddings for ER** ([Zeakis, Papadakis, Skoutas & Koubarakis](https://arxiv.org/abs/2304.12329)) | PVLDB 16(9):2225–2238, 2023; extended in *VLDB Journal* 34(1), 2025 | 12 language models × 17 benchmark datasets — the reference study for "which embedding for ER". |
| **UCL-Blocker** ([Cao et al.](https://www.sciencedirect.com/science/article/abs/pii/S1568494626002826)) | *Applied Soft Computing*, Feb 2026 | Unsupervised contrastive learning + multi-granularity dynamic fusion; positions against UniBlocker's "fixed contrastive strategy and largely static representation fusion". |

**The result that matters, and it is uncomfortable for the deep-learning line:** Sparkly's
head-to-head against DeepBlocker on large data (Table 3) **[source]**:

| Dataset | Sparkly recall@50 | DeepBlocker-Autoencoder recall@50 | Sparkly time | DL time |
|---|---|---|---|---|
| MB 10M | **94 / 98** | **40** | 132 / 61 min | 691 min |
| BC 2.5M | **100 / 94** | **85** | 44 / 11 min | 146 min |
| BC 2.5M (Hybrid) | — | **78** | — | **2719 min** |

Sparkly's own conclusion is that tf/idf blocking "needs more attention" and "forms a strong
baseline that future blocking work should compare against". **A BM25 blocker beats
self-supervised neural blocking on recall, runtime and predictability.** [source]

**Applies to us:** no. Blocking exists to avoid *n²*. Our candidate set is a mean of
**6.2** people per mention **[measured]** — a dict lookup. Building a blocker here would be
pure theatre.

#### B2. Matching / verification

| System | Venue | Reported F1 |
|---|---|---|
| **Ditto** ([Li, Li, Suhara, Doan & Tan](https://www.vldb.org/pvldb/vol14/p50-li.pdf)) | PVLDB 14(1):50–60, 2020 | BERT/DistilBERT/RoBERTa + domain knowledge injection, summarisation, augmentation. **Up to +29 F1 over prior SOTA**; 96.5 F1 on a 789K×412K company task. Zero-shot avg **66.05** (per AnyMatch Table 4). |
| **HierGAT** | VLDB 2021 | Hierarchical graph attention over attributes *and* across ER decisions — i.e. joint, collective decisions rather than independent pairs. |
| **Sudowoodo** ([Wang, Li & Wang](https://megagon.ai/sudowoodo-data-integration-apps/)) | ICDE 2023 | Contrastive self-supervised representation from unlabelled data. **Up to +16 F1** vs SOTA with **⅓ fewer labels**. |
| **Unicorn** ([Tu et al.](https://dbgroup.cs.tsinghua.edu.cn/ligl/papers/Unicorn_PACMMOD.pdf)) | *PACMMOD* 1(1), SIGMOD 2023 | One encoder + Mixture-of-Experts + matcher across 7 data-integration matching tasks; supports zero-shot on unseen tasks. |
| **Jellyfish** | 2023 | Llama2-13B instruction-tuned for data preprocessing. Avg **77.83** in AnyMatch's table, but **flagged for training-data contamination** on 6 of 9 datasets. |
| **AnyMatch** ([Zhang, Groth, Calixto & Schelter, arXiv:2409.04073](https://arxiv.org/abs/2409.04073)) | 2024 | **See below — the budget-relevant one.** |

##### AnyMatch, read properly

The brief singled this out, correctly, as the most budget-relevant paper in the field.

- **Model: GPT-2, 124M parameters**, decoder-only. Confirmed in the released code —
  `.research/repos/anymatch/README.md` runs `python loo.py --base_model gpt2` **[source]**.
- **Training:** transfer learning in a leave-one-dataset-out setup (`loo.py`), so the target
  dataset is genuinely unseen. Three data-selection tricks: (a) an **AutoML filter** that
  keeps positively-labelled pairs the AutoML model *misclassifies* — i.e. hard pairs;
  (b) **attribute-level augmentation**, single-attribute pairs added alongside whole-record
  pairs; (c) **label-imbalance control** at 2 negatives per positive.
- **Reported F1 (Table 4), 9 datasets, 13 baselines:**

  | | avg F1 |
  |---|---|
  | MatchGPT [GPT-4] | **86.36** |
  | **AnyMatch** | **81.96** |
  | Jellyfish (Llama2-13B) | 77.83 *(contaminated on 6/9)* |
  | Ditto | 66.05 |

  Best on BEER (96.55), FOZA (100.00), ITAM (90.91), DBGO (90.59); worst on WAAM (61.51 vs
  89.67) and WDC (63.31 vs 85.83).
- **Cost:** `$0.0000038` per 1K tokens vs GPT-4's `$0.015` — **3,899×** cheaper.
  Throughput **693,999 tok/s** on 4×A100 at batch 8,192, vs 26,721 (Jellyfish) and 752
  (MatchGPT[SOLAR]) — up to **922×** **[source]**.

**Assessment.** This is the correct architecture for a budget-constrained team facing a
*real* matching problem: a 124M model, fine-tunable and runnable locally on an M3, within
4.4 F1 of GPT-4. If HERB had an EM task I would recommend it without hesitation, and its
GPT-2 backbone would fit in our RAM with room to spare.

**It does not apply.** AnyMatch consumes a serialised record *pair* and emits yes/no. In
HERB the two records for two different Hannah Taylors are
`{name, role, location, org}` — and **they are not duplicates**; they are two real,
distinct employees with distinct canonical ids. Asking a matcher whether they are the same
person is asking the wrong question, and the honest answer for any matcher that sees only
these attributes is "indistinguishable". This is precisely the catastrophic over-merge
`herb-data-analysis.md` §4 predicts, and **AnyMatch would commit it**, at 81.96 F1 on tasks
where merging is the right answer.

#### B3. Probabilistic linkage — Fellegi-Sunter and Splink

The Fellegi–Sunter (1969) model scores a comparison vector by the likelihood ratio
`m(γ)/u(γ)` — probability of an agreement pattern among true matches versus among true
non-matches — with `m` and `u` estimated by EM. Splink is the mature open implementation
(`.research/repos/splink`, v5.0.0.dev4).

**The property that makes FS the *most* dangerous choice for HERB is also its most
celebrated feature: frequency-based (term-frequency) adjustment.** FS explicitly weights
rare agreements more than common ones — agreeing on "Zbigniew" is strong evidence,
agreeing on "John" is weak. In HERB there are **10 first names and 10 last names for 530
people**, so *every* name agreement is a maximally-common agreement, and the `u` probability
of agreeing on a name by chance is enormous. A correctly-fitted FS model would therefore
assign name agreement a **near-zero match weight** — which is *correct*, and which leaves it
with no evidence at all, because there are no other comparable attributes.

> **Answer to the brief's question 4 — is there published support for a hybrid (Splink for
> the confident band, small LM for the uncertain band)?**
> I found none. There is a well-established *family* of hybrids — active learning and
> human-in-the-loop for the uncertain band is standard practice, and Splink's own
> production guidance is threshold-then-cluster
> (`.research/repos/splink/docs/blog/posts/2026-01-29-running-splink-in-production.md:365`).
> But a published, benchmarked "FS for the confident band, small LM for the uncertain band"
> pipeline is not something I can cite, and **I will not claim one exists.** [measured
> absence — searched; treat as "not found", not "does not exist"]
> It is in any case moot here: in HERB the confident band is 100% of the data (the eid is
> written down) and the uncertain band is empty.

### Tier C — what is genuinely SOTA in 2026 vs merely popular

Asked directly by the brief, answered directly:

| Claim | Verdict |
|---|---|
| "Deep blocking is SOTA" | **Merely popular.** [Sparkly (PVLDB 2023)](https://www.vldb.org/pvldb/vol16/p1507-paulsen.pdf) shows BM25 top-*k* beats it on recall, runtime and predictability, and DL blockers OOM on datasets where Lucene is comfortable (Table 3). Use tf/idf first, always. |
| "LLM matchers are SOTA" | **True on F1, false on cost-effectiveness.** MatchGPT[GPT-4] 86.36 is the top number, but [AnyMatch](https://arxiv.org/abs/2409.04073) reaches 81.96 with **124M** parameters at **1/3899** the cost. For anyone not selling GPU time, the 124M model is the SOTA choice. |
| "Ditto is SOTA" | **Superseded.** 2020 work; 66.05 zero-shot avg vs AnyMatch's 81.96. Still the standard *supervised* baseline. |
| "Jellyfish is SOTA" | **Treat with suspicion.** AnyMatch flags training-data contamination on 6 of its 9 datasets; the parenthesised numbers in Table 4 are not comparable. |
| "Connected components is how you cluster" | **Popular and wrong for ambiguous data.** Both major surveys warn it trades precision for recall; Splink ships `cluster_using_single_best_links` specifically to avoid it. |
| "Collective ER is old / superseded" | **False.** Bhattacharya & Getoor 2007 is the correct frame for relational data, and the 2026 LLM literature is independently rediscovering it (LLM-CER's "cluster simultaneously, don't rely on transitivity"). |
| "You need ER before you can build a knowledge graph" | **False for HERB, and this is our finding, not the literature's.** §0.1–0.2. |

---

## 3. What HERB's identity substrate actually is — measured corpus-wide

The brief asked for this explicitly: *"the whole structural-identity approach rests on Slack
message `text` reliably carrying `@eid_*` mentions … this has never been measured
corpus-wide."*

**It has now. The assumption is false as stated, and the substrate is far stronger than the
assumption.**

`scripts/stage1/measure_identity_substrate.py`, run over all 38,600 artifacts, 1.5 s
**[measured]**:

```
slack        n=33632
  author is eid_*                                     32328/33632 = 96.1%
  author is slack_admin_bot                            1282/33632 =  3.8%
  author other                                           22/33632 =  0.1%
  author eid unknown to employee.json                           0
  text carries >=1 @eid                                9425/33632 = 28.0%
  ZERO resolvable identity (no eid author, no eid in text)  24/33632 = 0.1%
  distinct-eid mention occurrences                          12962
    of those, eid not in employee.json                           2
  messages carrying a doc link                          299/33632 =  0.9%

documents    n=400     author is eid_*        400/400 = 100.0%
transcripts  n=321     has participants list  321/321 = 100.0%  (8884 slots, 0 unknown, 0 off-team)
meeting_chats n=50     contains an eid          0/50 =   0.0%   <-- the only gap
prs          n=3562    user.login present    3562/3562 = 100.0%; login is an eid: 1267
urls         n=635     contains eid              0
```

Read that carefully — it inverts the plan's premise:

1. **The mention channel is not the *primary* one — but it is load-bearing, and dropping it
   costs 10 questions.** Only 28.0% of messages carry an in-text `eid_`, whereas
   `Message.User.userId` is already an `eid_*` on 96.1%. So the plan's premise is wrong in
   our favour: identity is *stated in a field*, not *recovered from text*. **But do not
   read that as "the text channel is optional".** It is the sole source of 20 of the 1,053
   ground-truth answer eids (§0.2b). Both channels ship.
   [An earlier draft of this document said the mention channel "is NOT the load-bearing
   one" without qualification. That was too strong and is corrected here.]
2. **Only 24 of 33,632 Slack messages (0.1%) carry no resolvable identity at all.** The
   substrate is not thinner than assumed — it is ~1000× cleaner.
3. **`eid_*` mentions are essentially never ambiguous or dangling:** 2 unresolvable eids in
   12,962 occurrences (`eid_87654321`, `eid_12345678` — obvious placeholders). An eid is a
   canonical key; ambiguity is 0 by construction.
4. **The one real gap is `meeting_chats`: 50/50 records have `{id, text}` only** — no
   author, no participants, no date, no eid. These 50 artifacts are unattributable by any
   method. They are 0.13% of the corpus. **Flag them, do not model them.**

### 3.1 The lexical trap, quantified — why we must *not* do the obvious thing

The same script scans all 33,632 message bodies for employee names **[measured]**:

```
name-string hits in slack text: 12636  (full-name 1605, first-name 11031)
  candidates BEFORE team scoping: mean 47.25  median 50.0  max 63
  candidates AFTER  team scoping: mean  4.92  median  4.0  max 13
  uniquely resolved BEFORE scoping:    9/12636 =  0.1%
  uniquely resolved AFTER  scoping: 1374/12636 = 10.9%
```

A message saying "Thanks, Julia!" has **47 candidate Julias**, and product-team scoping —
the plan's proposed remedy — still leaves **4.92**, resolving uniquely only **10.9%** of the
time. If anyone builds a `MENTIONED_IN` edge from prose names, they will create roughly
**62,000 wrong edges** (12,636 hits × ~4.9 candidates) **[inference from the measured
counts]**. That is the catastrophic over-merge, and it is *entirely avoidable* by matching
`eid_` literals only.

> **Hard rule for Stage 3: `MENTIONED_IN` is built by matching the bare literal
> `eid_[0-9a-f]{8}` anywhere in the text, and from nothing else.** Never from a name.
> This is the one place where PROMPT.md rule 5 does real work, and it is a one-line rule.

#### 3.1a The regex must NOT be anchored on `@` — this exact mistake costs 10 questions

An earlier draft of this rule said *"`MENTIONED_IN` is built from the `@'eid_*'` regex"*.
**That is wrong and would have been a real bug.** Mention syntax across all 33,632 messages
**[measured]**:

| form | occurrences | example |
|---|---|---|
| `@eid_x` | 12,949 (99.7%) | `@eid_13fdff84 created this channel on …` |
| `@'eid_x'` | 20 (0.2%) | `@'eid_6bd20afa' created this channel on…` |
| **bare `eid_x`** | **20 (0.2%)** | `…reported by QA Specialist eid_dc8bf84e.` |

The 20 bare occurrences are **exactly** the 20 ground-truth eids from §0.2b — verified as a
set identity, `bare == rescued → True`, with `in bare not rescued: []` and
`in rescued not bare: []` **[measured]**. Scoring reachability with an `@`-anchored regex:

```
ground-truth eids lost by an @-ANCHORED mention regex: 20/1053
```

**The three syntaxes are covered by one unanchored pattern** — which is what the Stage E1
code below actually uses. The `@` and the quotes are noise; match the literal.

---

## 4. Three "ER tasks" the plan names, measured

### 4.1 Transcript attendee name → eid — **it is a `zip()`, not a resolution problem**

`scripts/stage1/measure_transcript_er.py` **[measured]**:

```
transcripts 321   with a parsable Attendees block 321/321 = 100.0%
name slots 8884   participant slots 8884
|names| vs |participants|: {'equal': 321}
attendee list order == participants order (name-for-name): 321/321 = 100.0%
meetings containing a DUPLICATE name 267/321 = 83.2%  duplicate slots 1450
names not in employee.json: 0
```

The attendee block and `participants[]` are **positionally aligned in all 321 transcripts**.
`zip(names, participants)` is exact. `03-ARCHITECTURE.md` §3(b) proposes matching names
*within* the participant list; that is unnecessary work with a worse result:

```
  global (name only)         mean 6.57  candidates, unique 105/8884 =  1.2%
  scoped to PRODUCT TEAM     mean 1.57  candidates, unique 5111/8884 = 57.5%
  scoped to PARTICIPANTS     mean 1.38  candidates, unique 6188/8884 = 69.7%
```

Even scoped to the meeting's own participant list, per-name lookup is unique only **69.7%**
of the time — because **83.2% of meetings contain the same name twice**, referring to two
different people in the same room. That is the over-merging failure mode in its purest
form, present in 1,450 name slots.

**And it is exactly the case §2/A2's cardinality constraint solves.** Because
`|names| == |participants|` in 321/321 meetings, the assignment is *forced*: it is a
bipartite matching with known cardinality, not a threshold decision. Greedy assignment
covers every slot name-consistently in **321/321** meetings **[measured]**. If we ever need
this (we do not — position is exact), that is how to do it. **Never connected components.**

> §3(b) also claims this gives "free ground truth" for an ER evaluation. It does not: since
> the alignment is positional and exact, masking `participants` and resolving from text is
> circular — you are scoring against the thing you removed. **The channel task in §4.4 is
> the real free-ground-truth benchmark.** Stage 2 should swap them.

Body speaker turns (`^Name: utterance`, 5,387 turns, 2,969 distinct meeting-speaker pairs)
resolve uniquely inside the participant list only **77.1%** of the time, and 46 speakers
(1.5%) are not in the attendee list at all **[measured]**. Attributing utterances to people
is therefore lossy — **do not build a `SAID` edge from speaker names.**

### 4.2 `EMP_*` → `eid_*` — confirmed closed, and better than closed

`herb-data-analysis.md` §8.3 already closed this: no question needs it. I spent no budget
re-litigating it. But see §0.5 — the PRs that *matter* carry eids natively, so we get
`AUTHORED`/`REVIEWED` edges for free, which §3 said we could not have.

### 4.3 Malformed `userId`s — **the only genuine ER instance in the corpus, and it is 22 messages**

Found while checking my own recommended code, which would have crashed on them.
22 of 33,632 Slack `userId`s (0.065%) are neither `eid_<8hex>` nor `slack_admin_bot`
**[measured]**. Two distinct defects, `scripts/stage1/resolve_malformed_ids.py`:

```
malformed userIds                     22 / 33632 = 0.065%
  (a) fixed by stripping quotes       4       "'eid_3b36c220'"  -> eid_3b36c220
  (b) truncated -> needs resolution   18      'eid_8658e19'     -> eid_8658e19c

stage contributions on the 18 that need resolution:
  string candidates (prefix + 1-deletion): mean 1.00   uniquely resolved 18/18 = 100.0%
  + product-team constraint (collective):  mean 1.00   uniquely resolved 18/18 = 100.0%
  resolved to zero candidates:             0
```

3 of the 4 truncated ids are unique *prefixes* of a real eid; the fourth
(`eid_a7ddc52` → `eid_a7dd9c52`) needs a single-character deletion. All 18 resolve
uniquely.

> **I initially wrote — and had to retract — the claim that the product-team constraint is
> what disambiguates these.** It is not: a 7-hex prefix is already unique inside a 530-key
> space, so string candidate generation alone gets 18/18. All 18 *also* pass the team
> constraint, which makes it a free **consistency check** that would catch a bad match, but
> it contributes **zero** disambiguation. Reporting it as a lift would have been exactly the
> kind of unearned claim `AGENT-BRIEF.md` forbids.

This is the whole of HERB's entity-resolution problem: **22 messages, 0.065% of one
artifact type, fixed by 12 lines of stdlib string handling with a hard uniqueness
assertion.**

### 4.4 Channel slug → person — **a robustness demonstration, NOT a pipeline stage**

> **Status, stated unambiguously so nobody builds this by mistake.**
> **The shipped pipeline does not contain this stage.** Channel ownership is read from the
> `created this channel` notice, exactly, in 302/302 cases (§0.4), and that is Stage E2.
> Everything below is an **ablation run with that notice masked** — it exists to *evidence*
> that our identity claims survive without the easy signal, and to give a judge a scored,
> labelled number on a genuinely hard 1-of-6.2 disambiguation. It is a **demo and a
> regression test**, not a dependency. If it were deleted tomorrow, no answer would change.

This is the one genuine, hard, *labelled* mention-disambiguation task in HERB, and the labels
are free and exact (§0.4). 232 cases, mean 6.20 candidates, max 11.

`scripts/stage1/er_ablation_in_hydradb.py`, scored **through a live HydraDB node** with the
creator message masked **[measured]**:

```
==========================================================================
ER ABLATION SCORED THROUGH HYDRADB — 232 channels, creator message masked
==========================================================================
  0  name only (expected acc. of a random pick)     44.8/232 =  19.3%
  1  name  + MEMBER_OF intersection                173.8/232 =  74.9%
  2  name  + MEMBER_OF + role constraint           224.0/232 =  96.6%
  3  name  + MEMBER_OF + role + activity rank      227.0/232 =  97.8%
  4  ORACLE OWNS_CHANNEL edge (what we ship)       232.0/232 = 100.0%

  stage 1 left exactly one candidate 121/232 = 52.2%
  stage 2 left exactly one candidate 216/232 = 93.1%

  total HydraDB time for the whole 232-case ablation: 34.9 ms  (2 queries)
```

Stages 0–1 are expected-accuracy under a uniform random tiebreak, so they are not inflated
by lucky guesses; stages 3–4 are hard accuracy.

**The third constraint the plan is missing is `role`.** All 232 channel creators are
Engineering Leads, and there are ~4.0 Engineering Leads per product team, so
`name ∧ team ∧ role` leaves exactly one candidate in **216/232 = 93.1%** of cases with
**zero errors among them** **[measured]**.

> **Honesty note, and it must survive into the demo script:** "channel creators are always
> Engineering Leads" is a *regularity of this synthetic dataset*, discovered by measuring
> it, not a general ER technique. It is legitimate to exploit (we measured it; it holds
> 232/232) but it must be **stated as a learned constraint**, not presented as though the
> method generalises. A judge who spots us passing off a dataset artefact as an algorithm
> will be right to mark us down. The generalisable part is the *shape*:
> attribute ∧ relational-membership ∧ type-constraint, which is Bhattacharya & Getoor's
> collective objective with a hard constraint instead of a soft one.

### 4.5 The two remaining blind spots, now measured

Both were flagged as unmeasured in the first draft. Both are now closed
(`scripts/stage1/audit_text_mention_channel.py`) **[measured]**.

**(a) `meeting_chats` — bounded, and harmless.**

```
answerable questions citing >=1 meeting_chat: 50/815  by type {'person': 50}
meeting_chat citation slots: 50
questions citing ONLY meeting_chats: 0
```

50 of 815 answerable questions cite exactly one `meeting_chat` each; all 50 are `person`
questions; **none cites a `meeting_chat` exclusively.** Since §0.2 shows all 260 `person`
questions are fully covered without them, these 50 artifacts supply **zero** required
identity. The blind spot is real but costs nothing. **Ingest them as `Artifact` nodes with
text and no actor edges; do not attempt to attribute them.**

**(b) Do other question types depend on the text-mention channel?** The audit asked this
because only `person` was checked. Answer: **no type other than `person` has any `eid` in
its ground truth at all** **[measured]**, so no other type's *answer* can depend on identity
extraction. The text channel does enlarge the reachable actor set for some of them —

```
company   n= 130   questions whose actor set grows with the text channel: 22
content   n= 238   questions whose actor set grows with the text channel: 30
person    n= 260   questions whose actor set grows with the text channel: 20
pr        n= 167   questions whose actor set grows with the text channel:  0
url       n=  20   questions whose actor set grows with the text channel: 10
any non-person question with an eid in ground truth: none
```

— which matters for *evidence assembly* on the 238 `content` questions (a bigger actor set
means more context for the one LLM call), but cannot change a scored ID set. **Only the 20
`person` eids are answer-critical.**

---

## 5. Recommended pipeline

**Total LLM calls: 0. Total API spend: $0. Total model downloads: 0. No `sentence-transformers`,
no `torch`, no `faiss`, no Splink, no AnyMatch.** Everything below is stdlib Python plus the
HydraDB HTTP client.

### Stage E0 — Canonical entity table (replaces "blocking + matching")

Read `employee.json`. 530 rows, already canonical. There is nothing to block and nothing to
match.

```python
import json, re

norm = lambda s: re.sub(r"[^a-z]", "", s.lower())

def load_people(herb):
    """530 canonical Person entities. No resolution: the key is given."""
    emps = json.load(open(f"{herb}/data/metadata/employee.json"))
    people = {}
    for eid, r in emps.items():
        if not re.fullmatch(r"eid_[0-9a-f]{8}", eid):
            raise ValueError(f"unexpected employee key {eid!r}; expected eid_<8 hex>")
        people[eid] = dict(eid=eid, name=r["name"], name_norm=norm(r["name"]),
                           role=r["role"], location=r["location"], org=r["org"])
    return people
```

**Runtime: 4 ms. Accuracy: exact by construction.**

### Stage E1 — Actor extraction (replaces "entity linking")

**Six** channels, all field reads or literal-ID matches, all exact. This is where **100% of
the `person` answers** come from (§0.2). Channel 2 — `eid_` literals in Slack message text —
is the sole source of 20 of them (§0.2b) and must not be `@`-anchored (§3.1a).

```python
import re

EID    = re.compile(r"eid_[0-9a-f]{8}")     # UNANCHORED — matches @eid_x, @'eid_x' and bare eid_x
STRICT = re.compile(r"^eid_[0-9a-f]{8}$")   # anchored — for validating an id-bearing FIELD


def repair_userid(bad, eids):
    """The one real ER instance in HERB (22 messages). Two defects, both exactly resolvable."""
    stripped = bad.strip("\'\"")                      # (a) quote-wrapped: 4 messages
    if stripped in eids:
        return stripped
    body = stripped[4:]                               # (b) one hex char dropped: 18 messages
    cands = {e for e in eids if e.startswith(stripped)}
    cands |= {e for e in eids if len(e) == 12
              and any(e[4:][:i] + e[4:][i + 1:] == body for i in range(8))}
    if len(cands) != 1:
        raise LookupError(f"userId {bad!r}: {len(cands)} candidates, expected exactly 1")
    return cands.pop()


def actors(kind, rec, eids):
    """{edge_type: {eid, ...}} for one artifact. Never looks at a name."""
    if kind == "slack":
        u = rec["Message"]["User"]
        out = {"AUTHORED": set(), "MENTIONED_IN": set()}

        # channel 1 — the sender field (96.1% of messages carry an eid here)
        uid = u["userId"]
        if STRICT.fullmatch(uid):
            out["AUTHORED"] = {uid}
        elif uid != "slack_admin_bot":
            out["AUTHORED"] = {repair_userid(uid, eids)}          # 22 of 33,632; §4.3

        # channel 2 — eid literals in the BODY. The person is a subject, not the author,
        # so this is MENTIONED_IN, never AUTHORED. Do NOT anchor on '@': 20 of the 12,989
        # occurrences are bare, and those 20 are 20 ground-truth answers (§3.1a).
        out["MENTIONED_IN"] = set(EID.findall(u["text"])) - out["AUTHORED"]

        # ThreadReplies is empty in all 33,632 messages [measured]; handled for safety only.
        for rep in rec.get("ThreadReplies") or []:
            ru = rep.get("User", rep)
            rid = ru.get("userId", "")
            if STRICT.fullmatch(rid):
                out["AUTHORED"].add(rid)
            out["MENTIONED_IN"] |= set(EID.findall(ru.get("text", "")))
        return out

    if kind == "documents":
        return {"AUTHORED": {rec["author"]}}
    if kind == "meeting_transcripts":
        return {"PARTICIPATED_IN": set(rec["participants"])}
    if kind == "prs":                                   # eids only on salesforce/* PRs
        a = {rec["user"]["login"]} if STRICT.fullmatch(rec["user"]["login"]) else set()
        r = {x["user"]["login"] for x in rec["reviews"]
             if STRICT.fullmatch((x.get("user") or {}).get("login", ""))}
        return {"AUTHORED": a, "REVIEWED": r}
    if kind in ("meeting_chats", "urls"):
        return {}                                       # 50 + 635 artifacts, no actor. §4.5
    raise ValueError(f"unknown artifact kind {kind!r}")
```

**Measured coverage after the text-mention channel is included** — this is the number the
audit asked for, and it does reach 1053/1053 **[measured]**:

```
audit's channel set (no slack message text): 1033/1053 = 98.1%
this channel set (WITH slack text mentions): 1053/1053 = 100.0%
questions whose FULL answer set is covered:   260/260  = 100.0%
```

**Runtime: 1.0 s over all 38,600 artifacts** **[measured]**.
**Coverage: 96.1% slack sender (+22 repaired = exact on all 32,350 human messages),
28.0% slack body mentions, 100% documents, 100% transcripts, 100% PR (35.6% carrying eids),
0% meeting_chats.** **Accuracy: exact.**

### Stage E2 — Structural links that need a constraint (the only real resolution)

Two, and only two.

```python
CREATED = re.compile(r"@'?(eid_[0-9a-f]{8})'?\s+created this channel")

def resolve_channel_owner(channel_msgs, name_index, team, people):
    """OWNS_CHANNEL. Primary: the creator notice. Fallback: collective constraints.

    Returns (eid, method, n_candidates). Raises rather than guessing when nothing fits.
    """
    for m in channel_msgs:                                    # 302/302 channels have this
        hit = CREATED.search(m["Message"]["User"]["text"])
        if hit:
            return hit.group(1), "creator_notice", 1

    # --- fallback: only reached if a channel lacks the notice (0 of 302 today) ---
    slug = norm(channel_msgs[0]["Channel"]["name"].split("-")[1])
    cands = name_index.get(slug, set())
    if not cands:
        raise LookupError(f"slug {slug!r} matches no employee name")
    scoped = cands & team                                     # collective: MEMBER_OF
    scoped = {e for e in scoped if people[e]["role"] == "Engineering Lead"} or scoped
    if len(scoped) == 1:
        return next(iter(scoped)), "name+team+role", 1
    # rank by activity in this channel; still deterministic
    act = collections.Counter(m["Message"]["User"]["userId"] for m in channel_msgs)
    ranked = sorted(scoped, key=lambda e: (-act[e], e))
    if not ranked:
        raise LookupError(f"slug {slug!r}: 0 candidates after team+role constraints")
    return ranked[0], "name+team+role+activity", len(scoped)


def resolve_transcript_attendees(tr):
    """Attendee name -> eid. Positional; verified exact on 321/321 transcripts."""
    head, _, _ = tr["transcript"].partition("\nTranscript\n")
    names = [x.strip() for x in head.replace("Attendees\n", "", 1).split(",") if x.strip()]
    parts = tr["participants"]
    if len(names) != len(parts):
        # never happens today (321/321 equal); if HERB changes, fall back to the
        # cardinality-constrained bipartite assignment, NEVER to per-name lookup.
        raise ValueError(f"{tr['id']}: {len(names)} names vs {len(parts)} participants")
    return list(zip(names, parts))
```

**Runtime: 0.34 s for all 302 channels + all 321 transcripts** **[measured]**.
**Accuracy: 302/302 and 321/321 exact** **[measured]**.

### Stage E3 — Clustering

**There is none, and that is the recommendation.** No pairwise scores are produced, so
there is nothing to cluster; no transitive closure is taken, so transitive over-merging is
not merely unlikely but **structurally impossible**. This also resolves the constraint in
`hydradb-capabilities.md` §9.2 — we never need a connected-components procedure HydraDB
does not have.

### Stage E4 — Write to HydraDB

Straight `UNWIND` upserts. **Two corrections to `hydradb-capabilities.md`, both measured
today against a live node** — see §7.

```python
# one label per UNWIND upsert (see §7.1), then a second pass for the shared :Node label
write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Person, "
            "n.eid = row.eid, n.name = row.name, n.name_norm = row.name_norm, n.role = row.role",
            person_rows)
write_batch("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Node", [{"id": i} for i in ids])
write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            "MERGE (s)-[r:AUTHORED {id: row.rid}]->(d)", edge_rows)
```

**Runtime: 0.3 s for 862 nodes + 1,974 edges** **[measured]**; extrapolating Brief A's
measured 90k nodes/s and 6.6k edges/s, the full actor graph (~530 Person nodes,
~55k actor edges) lands at **≈9 s**. [inference from measured rates]

### Stage E5 — The judge-facing ablation query

Verified running (`scripts/stage1/verify_er_in_hydradb.py`) **[measured]**:

```
case: channel slug 'ianmiller' on product 'ActionGenie'
  1  name only        MATCH (n:Person {name_norm:...})            2.6 ms   -> 8 candidates
  2  + product team   algo.MSpaths maxLen:1 pathCount:0           2.0 ms   -> 3 candidates
                      + role constraint                                    -> 1: eid_bed67c52
  4  OWNS_CHANNEL edge written by the ER stage                    1.2 ms   -> eid_bed67c52 "Ian Miller"
batched MSpaths 230 sources x 30 targets                         37.4 ms   -> 597 memberships
nonexistent eid -> MSpaths (negative control)                     2.1 ms   -> 0 rows
```

Note the query forms, which follow `hydradb-capabilities.md` §0.2 / §6.2 exactly:
`sourceValues` **interpolated, not parameterised**; the point lookup uses the **inline map**
form `(n:Person {name_norm: '…'})`, never `(n:Person) WHERE n.name_norm = '…'`.

### Total pipeline budget

| | |
|---|---|
| Wall clock, whole ER stage on HERB | **< 3 s** (E0 4 ms + E1 1.0 s + E2 0.34 s + E4 0.3 s) **[measured]** |
| Peak RSS | under 300 MB (whole corpus is 28 MB of JSON) **[measured, by construction]** |
| Models downloaded | **0** |
| API calls | **0** |
| Cost | **$0.00** |
| New dependencies | **none** — `json`, `re`, `collections`, `urllib` |

---

## 6. Expected accuracy, and honest failure modes

| Sub-task | n | Method | Measured accuracy | How it fails |
|---|---|---|---|---|
| Person entity table | 530 | field read | **exact** | cannot |
| Slack author | 33,632 | `userId` + `repair_userid` | **96.1%** direct + 22 repaired = **exact on all 32,350 human messages**; 3.8% are the bot | `repair_userid` raises unless exactly one candidate |
| Slack body mentions | 12,989 occ. | **unanchored** `eid_[0-9a-f]{8}` | **99.98%** (2 placeholder eids); sole source of **20/1053** answers | an `@`-anchored regex silently loses exactly those 20 — see R3 |
| Document author | 400 | field read | **100.0%** | cannot |
| Transcript participants | 8,884 slots | field read | **100.0%** | cannot |
| Transcript attendee ↔ eid | 8,884 | positional `zip` | **100.0%** | **brittle**: relies on ordering, which we did not choose. `len` mismatch raises. See risk R1. |
| PR author/reviewer | 1,267 + 2,313 | field read | **exact on `salesforce/*`** | none on the 2,295 upstream PRs, which are distractors anyway |
| Channel owner | 302 | creator notice | **100.0%** | if the notice were absent → 96.6% fallback |
| Channel owner (fallback, masked) | 232 | name+team+role | **96.6%** | 16 cases have ≥2 Engineering Leads with the same name on one team |
| `meeting_chats` | 50 | — | **0%** — unattributable | **known gap, now bounded**: cited by 50 questions, **0** exclusively; supplies no required identity (§4.5) |

### The failure modes that would actually hurt us

1. **R1 — the transcript positional alignment is an undocumented regularity.** It holds
   321/321 today **[measured]**, but nothing in HERB *promises* it. `resolve_transcript_attendees`
   raises on a length mismatch rather than degrading, so a change breaks loudly. The
   fallback if it ever fires is the cardinality-constrained bipartite assignment (§4.1),
   **not** per-name lookup (69.7%).
2. **R2 — the role constraint is a dataset artefact.** "All channel creators are Engineering
   Leads" is 232/232 true here and would be false in a real company. It only matters for the
   *fallback* path, which never executes; but the demo must label it honestly (§4.4).
3. **R3 — the mention regex gets anchored on `@`.** This is now the highest-likelihood
   real bug in the whole design, because the `@` form is 99.8% of occurrences and looks
   like the rule. Anchoring loses **exactly 20/1053 answer eids and 10 whole questions**
   **[measured, §3.1a]** — and it fails *silently*, since 99.8% of mentions still resolve.
   **Mitigation: assert `len(bare_mentions) == 20` at ingest**, so the regex cannot be
   narrowed without a loud failure.
4. **R3b — someone builds `MENTIONED_IN` from names.** ~62,000 wrong edges [inference from
   §3.1's measured counts]. Prevented by one code review.
5. **R4 — the 20 QA-Specialist answers are OFF the product team.** Identity extraction gets
   them (§0.2b), but a `MEMBER_OF`-bounded traversal cannot reach the artifacts that carry
   them. **This is a live risk for Brief D's retrieval design, not for this stage**, and it
   is the single most important thing in this document for whoever writes Stage 3's
   traversal. Raised explicitly in §0.2b item 1.
6. **R5 — precision, not identity, is the real risk.** §0.3: 16 candidates, 4 correct. Every
   point of `person` F1 is won or lost in the filter, which is not this brief's stage. If
   Stage 2 reads this brief and concludes "ER is solved, we're fine", that is the wrong
   lesson. **ER is free; the filter is the whole game.**

---

## 7. Two corrections to `plan/context/hydradb-capabilities.md` (Brief A)

Both found by running Brief A's own copy-paste code against a fresh node today.

### 7.1 §5.3's client example does not run — `SET` accepts exactly one label

```
$ SET n:Node, n:Artifact, n.key = row.key
400 OpenCypher query is not supported yet: UNWIND vertex upsert requires exactly one SET label
```
**[measured]**

This breaks §5.3's "copy this" block *and* §4.3's stated "design consequence" (*"give every
node a common `:Node` label in addition to its type label"* — not achievable in one UNWIND
upsert). Verified behaviours **[measured]**:

| Form | Result |
|---|---|
| `MERGE (n {id: row.id}) SET n:Node, n:Artifact, n.key = row.key` | **400** — exactly one SET label |
| `MERGE (n {id: row.id}) SET n:Artifact, n.key = row.key` | **200** |
| `MERGE (n {id: row.id}) SET n:Node, n:Artifact` (no props) | **400** |
| `MERGE (n {id: row.id}) SET n:Node` (label only, second pass) | **200** ✅ **the workaround** |
| `UNWIND $rows AS row MATCH (n {id: row.id}) SET n:Node` | **400** — `UNWIND MATCH must end in RETURN or DELETE` |
| `MATCH (s:Artifact {id:…}), (d:Node {id:…}) MERGE (s)-[:X]->(d)` (mixed labels) | **200** |

**Fix for Stage 3: two upsert passes per node type** — one carrying the type label and the
properties, one carrying only `SET n:Node`. Costs one extra 90k-rows/s pass (~0.5 s for the
whole HERB graph) [inference from Brief A's measured rate]. Edge endpoints may also use
different labels, so grouping edge loads by endpoint type is an alternative.

### 7.2 §7.2's MinIO recipe works verbatim — confirmed independently

Reproduced end to end on a clean `.hydra/` directory: MinIO up, bucket created, node
`READY after 1s`, ingest and `algo.MSpaths` both fine **[measured]**. Brief A's §7.2 is
good; only §5.3 and §4.3 need the correction above.

---

## 8. Evidencing quality to a judge with no ground-truth labels

The brief asks for this specifically. We are in an unusually strong position: **we have
exact labels, for free, on the only hard task.**

1. **The 232-case channel benchmark is a real held-out ER evaluation.** Labels come from the
   creator notice; we mask it, resolve from relational context, and unmask to score. No
   annotation, no LLM judge, no ambiguity. Show the five-row ablation table from §4.4 —
   19.3 → 74.9 → 96.6 → 97.8 → 100 — and say plainly that **we ship row 4 (the exact field
   read) and that rows 0–3 exist to prove the identity layer is not fragile**. Presenting
   the ablation as though it were a shipped stage would be overclaiming; §4.4 carries the
   same warning at the point of use.
2. **Show the ablation running in HydraDB, not in Python.** 34.9 ms, two queries. That is
   the graph-native claim, evidenced. The script is `scripts/stage1/er_ablation_in_hydradb.py`.
3. **Show the negative control.** `algo.MSpaths` from a non-existent eid returns **0 rows in
   2.1 ms** **[measured]** — abstention is a graph property with a measured cost, not a
   threshold.
4. **Show the counterfactual we did not build.** Name-based `MENTIONED_IN` would create
   ~62,000 edges from 12,636 name hits at mean 4.92 candidates. Print both graphs' edge
   counts side by side. *"We could have had a bigger graph. It would have been wrong."* This
   is the most persuasive thing in the whole brief and it costs nothing to demonstrate.
5. **Publish the coverage table from §3 verbatim.** 96.1% / 100% / 100% / 100% / 0%, with
   the denominators, and the 50 `meeting_chats` named as a known gap. Reviewers trust a
   system that declares its blind spots more than one that reports 100% everywhere.
6. **Consistency checks that need no labels** (standard practice where ER labels are absent —
   cf. [Binette & Steorts 2022](https://www.science.org/doi/10.1126/sciadv.abi8021) on
   evaluation without a gold standard):
   - every `eid` written to the graph exists in `employee.json` (**measured: 0 violations**);
   - every `AUTHORED` edge's Person is on the artifact's product team, or is flagged
     (**measured: 92.8% in-team; the 7.2% cross-team authors are real and must not be
     "corrected"**);
   - node/edge counts per relation match the source counts exactly, asserted at ingest.

---

## 9. What I did not do

- **I did not build or run any matcher, blocker, linker, or clustering algorithm.** Sections
  0–4 argue that would be work with no measurable benefit. If Stage 2 disagrees, the decision
  point is §0.2's `1053/1053`.
- **I did not benchmark AnyMatch/Ditto/Splink on HERB.** There is no task to benchmark them
  on — no duplicate records exist. Fabricating a synthetic dedup task to produce a number
  would be exactly the self-deception `AGENT-BRIEF.md` warns about.
- **`meeting_chat` citations and non-`person` dependence on text mentions are now measured**
  (§4.5), after an independent audit asked for them. Both are closed.
- **I did not verify the FS/small-LM hybrid literature exhaustively.** I searched and found
  no published, benchmarked instance; I am reporting "not found", not "does not exist".
- **I did not re-measure Brief A's `MSpaths` performance envelope.** I used its numbers and
  independently confirmed the query shapes run.
- **I did not run `graph-indexer`.** My queries were sub-40 ms without CSC generations
  because the identity sub-graph is tiny (862 nodes / 1,974 edges). The full graph will need
  it, per Brief A §3.7.

---

## 10. Reproducing every number here

```bash
# HERB measurements (no database required; ~3 s total on an M3)
cd .research/repos/HERB
python3 ../../../scripts/stage1/measure_identity_substrate.py        # §3, §3.1   1.5 s
python3 ../../../scripts/stage1/measure_transcript_er.py             # §4.1       0.3 s
python3 ../../../scripts/stage1/measure_person_answer_provenance.py  # §0.2, §0.3 1.0 s
python3 ../../../scripts/stage1/measure_channel_and_role_rule.py     # §0.4
python3 ../../../scripts/stage1/resolve_malformed_ids.py             # §4.3       0.3 s
python3 ../../../scripts/stage1/er_channel_benchmark.py              # §4.4 (pure Python) 0.3 s
python3 ../../../scripts/stage1/audit_text_mention_channel.py        # §0.2b, §3.1a, §4.5  1.6 s

# HydraDB verification (needs the MinIO + node recipe from hydradb-capabilities.md §7.2)
uv venv --python 3.12 .venv-er
cd /Users/hqpl/Desktop/hacks/hyrev
.venv-er/bin/python scripts/stage1/verify_er_in_hydradb.py           # Stage E5, §7.1
.venv-er/bin/python scripts/stage1/er_ablation_in_hydradb.py         # §4.4 (in-database)
```

Repos cloned for this brief (`--depth 1`): `.research/repos/anymatch`,
`.research/repos/splink`.

---

## 11. Bibliography

**Framework and surveys**
- Astappiev, Neuhof, Fisichella, Papadakis. *SMBench: No-code benchmarking of learning-based entity matching.* Information Systems 139, 2026. [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0306437926000256) · [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5340362) · [code](https://github.com/erbench/erbench)
- Christophides, Efthymiou, Palpanas, Papadakis, Stefanidis. *An Overview of End-to-End Entity Resolution for Big Data.* ACM CSUR 53(6), 2021. [ACM](https://dl.acm.org/doi/10.1145/3418896) · [arXiv:1905.06397](https://arxiv.org/pdf/1905.06397)
- Binette & Steorts. *(Almost) All of Entity Resolution.* Science Advances 8(12), 2022. [link](https://www.science.org/doi/10.1126/sciadv.abi8021)
- Papadakis et al. *A Survey of Blocking and Filtering Techniques for Entity Resolution.* [arXiv:1905.06167](https://arxiv.org/pdf/1905.06167)

**Blocking**
- Thirumuruganathan, Li, Tang, Ouzzani, et al. *Deep Learning for Blocking in Entity Matching: A Design Space Exploration.* PVLDB 14(11):2459–2472, 2021. [PDF](https://vldb.org/pvldb/vol14/p2459-thirumuruganathan.pdf) · [code](https://github.com/qcri/DeepBlocker)
- Paulsen, Govind, Doan. *Sparkly: A Simple yet Surprisingly Strong TF/IDF Blocker for Entity Matching.* PVLDB 16(6):1507–1519, 2023. [PDF](https://www.vldb.org/pvldb/vol16/p1507-paulsen.pdf) · [code](https://github.com/anhaidgroup/sparkly)
- Zeakis, Papadakis, Skoutas, Koubarakis. *Pre-trained Embeddings for Entity Resolution: An Experimental Analysis.* PVLDB 16(9):2225–2238, 2023. [arXiv:2304.12329](https://arxiv.org/abs/2304.12329) · extended in VLDB Journal 34(1), 2025
- Cao et al. *UCL-Blocker: Unsupervised contrastive learning with multi-granularity dynamic fusion for entity blocking.* Applied Soft Computing, 2026. [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1568494626002826)

**Matching**
- Li, Li, Suhara, Doan, Tan. *Deep Entity Matching with Pre-Trained Language Models (Ditto).* PVLDB 14(1):50–60, 2020. [PDF](https://www.vldb.org/pvldb/vol14/p50-li.pdf) · [arXiv:2004.00584](https://arxiv.org/abs/2004.00584)
- Zhang, Groth, Calixto, Schelter. *AnyMatch — Efficient Zero-Shot Entity Matching with a Small Language Model.* [arXiv:2409.04073](https://arxiv.org/abs/2409.04073) · [OpenReview](https://openreview.net/pdf?id=Nees1OD5td) · [code](https://github.com/Jantory/anymatch)
- Wang, Li, Wang. *Sudowoodo: Contrastive Self-supervised Learning for Multi-purpose Data Integration and Preparation.* ICDE 2023.
- Tu et al. *Unicorn: A Unified Multi-tasking Model for Supporting Matching Tasks in Data Integration.* PACMMOD 1(1), 2023. [PDF](https://dbgroup.cs.tsinghua.edu.cn/ligl/papers/Unicorn_PACMMOD.pdf) · [code](https://github.com/ruc-datalab/Unicorn)
- Yao et al. *HierGAT: Entity Resolution with Hierarchical Graph Attention Networks.* VLDB 2021.

**Probabilistic linkage**
- Fellegi & Sunter. *A Theory for Record Linkage.* JASA 64(328), 1969.
- Splink v5.0.0.dev4, Ministry of Justice. [code](https://github.com/moj-analytical-services/splink) — clustering entry points at `splink/internals/linker_components/clustering.py:43,180`; cardinality constraint at `splink/internals/one_to_one_clustering.py`.

**Collective / graph ER and clustering**
- Bhattacharya & Getoor. *Collective Entity Resolution in Relational Data.* ACM TKDD 1(1), 2007. [PDF](https://linqs.org/assets/resources/bhattacharya-tkdd07.pdf)
- *In-context Clustering-based Entity Resolution with Large Language Models: A Design Space Exploration.* PACMMOD/SIGMOD 2026. [arXiv:2506.02509](https://arxiv.org/html/2506.02509v1) · [ACM](https://dl.acm.org/doi/10.1145/3749170)

**Entity linking and coreference**
- Wu, Petroni, Josifoski, Riedel, Zettlemoyer. *Zero-shot Entity Linking with Dense Entity Retrieval (BLINK).* EMNLP 2020. [code](https://github.com/facebookresearch/BLINK)
- De Cao, Izacard, Riedel, Petroni. *Autoregressive Entity Retrieval (GENRE).* ICLR 2021.
- Ayoola, Tyagi, Fisher, Christodoulopoulos, Pierleoni. *ReFinED: An Efficient Zero-shot-capable Approach to End-to-End Entity Linking.* NAACL 2022 (industry). [arXiv:2207.04108](https://arxiv.org/pdf/2207.04108) · [code](https://github.com/amazon-science/ReFinED)
- *xCoRe: Cross-context Coreference Resolution.* EMNLP 2025. [ACL](https://aclanthology.org/2025.emnlp-main.1737/)
