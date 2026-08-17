# Ontology Alignment / Schema Matching — SOTA, scrutinised and measured

Brief C, Stage 1. Written 17 Aug 2026.

Sources of truth: the papers named below (read end to end, not skimmed), the source code of
`.research/repos/open-ontologies` (cloned today, 396 MB), and **every number in §1, §6 and §7
computed today on this machine** by the scripts in `scripts/stage1/oa_*.py`.

Marking convention, as in `hydradb-capabilities.md` and `entity-resolution-sota.md`:
**[measured]** = I ran it and pasted the output · **[source]** = read from code/paper ·
**[inference]** = my reasoning, labelled as such.

Hardware for every timing: Apple M3, 16 GB, macOS 25.5.0. Python 3.12.13 via
`uv venv --python 3.12` (system `python3` is 3.9.6 — the plan's "3.14.4" is wrong).
Zero API spend was incurred producing this document.

---

## 0. Verdict first — what is wrong with the plan

### 0.1 The headline result the plan is built on does not survive scrutiny. The gain is +0.02 F1, not +0.65.

`plan/03-ARCHITECTURE.md` §6 and `RESEARCH.md` Q3 both lead with:

> "stable 1-to-1 matching lifts OAEI Anatomy F1 from **0.182 to 0.832**, and it is the
> dominant factor over the choice of similarity function"

I read the paper completely, cloned the implementation, and reproduced the experiment
independently in Python. **The number is real; the attribution is not.**

Three separate problems, in increasing severity:

**(a) The paper contradicts itself.** §4.1 says three changes produced the lift:
*"(a) stable 1-to-1 matching …; (b) a label penalty (`label_sim × 0.85`) when structural
signals are zero; and (c) raising the label pre-filter from 0.70 to 0.75"* **[source]**.
§5 "Implication" then says *"The alignment improvement from F1 = 0.182 to F1 = 0.832 is
**entirely attributable to the matching strategy**"* **[source]**. Both cannot be true.
The 0.182 baseline is a differently-configured system on three axes; the plan quotes the
version of the sentence that ignores two of them.

**(b) Its own ablation isolates a far smaller effect — and its own committed results file
contains a row the paper never prints.** Table 5 compares stable=Yes (F1 0.834) against
stable=No (F1 0.728) **at a single threshold, 0.80**. But
`benchmark/oaei/results/ablation_no_stable.json`, committed in the repo, also contains the
no-stable arm at threshold **0.85**: `{"candidates": 1106, "precision": 0.9611,
"recall": 0.7012, "f1": 0.8108}` **[source]**. That row appears nowhere in the paper, and
the threshold-sensitivity table (Table 6) is given for the with-stable arm only. Comparing
each arm at its own best tested threshold gives **0.8108 vs 0.8336 = +0.023 F1**, not +0.104
and certainly not +0.650.

**(c) I reproduced it from scratch and get the same answer.** I re-implemented the exact
scoring path of `src/align.rs` (label similarity = `max(Jaro-Winkler, token Jaccard)` over
all label/synonym pairs, `align.rs:284-308`; pre-filter 0.75, `align.rs:513`; confidence =
`label_sim × 0.85` when all structural signals are zero, `align.rs:535-544`; greedy 1-to-1,
`align.rs:605-631`) and swept the threshold for both arms **[measured]**:

```
$ uv run --python 3.12 scripts/stage1/oa_repro_anatomy.py
mouse classes 2744  human classes 3304  reference 1516
pairs with label_sim >= 0.75: 42825   scoring 4.2s
after greedy 1-to-1: 2227

      |  --- NO 1-to-1 (threshold only) ---   ||       --- WITH greedy 1-to-1 ---
  thr |  cands      P      R     F1  ||   cands      P      R     F1
 0.70 |  23564  0.055  0.858  0.104  ||    1924  0.636  0.807  0.711
 0.75 |   6031  0.208  0.826  0.332  ||    1498  0.804  0.795  0.800
 0.78 |   2485  0.476  0.781  0.592  ||    1259  0.916  0.761  0.831
 0.80 |   1603  0.707  0.748  0.727  ||    1161  0.955  0.732  0.829
 0.84 |   1117  0.956  0.704  0.811  ||    1080  0.967  0.689  0.804
 0.85 |   1112  0.956  0.701  0.809  ||    1075  0.967  0.685  0.802

best F1 without 1-to-1: 0.8112 at threshold 0.84
best F1 with    1-to-1: 0.8310 at threshold 0.78
isolated gain from the 1-to-1 constraint: +0.0197 F1
```

My reproduction lands within **0.006 F1 of every number in their committed results file**
(their 0.80/no-stable = 0.7283, mine 0.727; their 0.80/stable = 0.8307, mine 0.829; their
0.85/no-stable = 0.8108, mine 0.809). So the paper's raw measurements are sound. Its
*interpretation* is not.

**The honest sentence is: imposing a 1-to-1 constraint is worth about +0.02 F1 on OAEI
Anatomy versus simply raising the threshold, and it saves you from having to tune the
threshold. That is a real but modest benefit.** Write that into `03-ARCHITECTURE.md` §6, not
the 0.182 → 0.832 figure.

### 0.2 Why the two are near-substitutes, exactly

With no structural signal, confidence = `label_sim × 0.85`, so confidence ≤ 0.85 always and
a threshold of 0.85 means `label_sim = 1.0` — **exact normalised-string equality**. The
paper's "without stable matching" arm at its best threshold *is the trivial string-equality
baseline*: 1,112 pairs in my run against 1,106 for exact label/synonym equality **[measured]**.
Both the 1-to-1 constraint and a high threshold do the same job — kill the many-to-many
duplicate fan-out — so they cannot both pay. **[inference, but forced by the arithmetic]**

### 0.3 It is not Gale-Shapley, and Gale-Shapley would change nothing

`align.rs:617-631` sorts candidates by confidence descending and sweeps, keeping a pair only
if neither endpoint is used — **greedy maximum-weight matching**, ~11 ms, not deferred
acceptance **[source]**. When preferences on both sides are induced by one symmetric score
matrix with strict tie-breaking, greedy yields the unique stable matching. I verified this
rather than assuming it **[measured]**:

```
$ uv run --python 3.12 scripts/stage1/oa_repro_matching_variants.py
greedy         matched= 2227     11.3 ms   best F1=0.8320 @thr 0.79
gale_shapley   matched= 2227     10.6 ms   best F1=0.8320 @thr 0.79
hungarian      matched= 2679    106.3 ms   best F1=0.6869 @thr 0.79
mutual_best    matched= 1386      6.3 ms   best F1=0.8317 @thr 0.78

greedy vs gale_shapley : identical=True  |sym-diff|=0
greedy vs hungarian    : identical=False |sym-diff|=2182
```

Two implementation conclusions, both measured:
- **Implement greedy. Do not implement Gale-Shapley.** Identical output, 20 lines, O(n log n).
- **Do not use the Hungarian algorithm / `scipy.optimize.linear_sum_assignment`.** Maximising
  total weight drags low-scoring pairs into the assignment to fill it out and costs
  **0.832 → 0.687 F1**. The optimal assignment is the wrong objective. This is a trap worth
  knowing about because "1-to-1 matching" reads like "solve the assignment problem".

### 0.4 The system is below a 15-year-old free baseline, and its precision claim is false

The paper claims *"our system achieves the highest precision of any reported system"* and
compares against four rows it selected (AML, BERTMap, LogMap, OLaLa). Against the actual
OAEI 2025 Anatomy results table **[source,
`oaei.ontologymatching.org/2025/results/anatomy/`]** — columns are P / F / R / R+:

| System | P | **F** | R | R+ | runtime |
|---|---|---|---|---|---|
| Matcha | 0.951 | **0.941** | 0.931 | 0.820 | 47 s |
| Agent-OM | 0.959 | **0.920** | 0.883 | 0.698 | — |
| ALIN | 0.942 | **0.912** | 0.884 | 0.700 | 1004 s |
| **LogMapLLM** | **0.964** | **0.899** | 0.842 | 0.588 | 500 s |
| LogMapBio | 0.885 | 0.898 | 0.911 | 0.766 | 1750 s |
| MDMapper | 0.899 | 0.889 | 0.879 | 0.707 | 124 s |
| **LogMap** | 0.917 | **0.881** | 0.848 | 0.602 | **8 s** |
| LogMapLite | 0.962 | 0.828 | 0.728 | 0.288 | **2 s** |
| DRAL-OA | 0.830 | 0.828 | 0.827 | 0.560 | 877 s |
| LSMatch | 0.952 | 0.761 | 0.634 | 0.037 | 16 s |
| **StringEquiv** (trivial baseline) | **0.997** | 0.766 | 0.622 | **0.000** | — |
| *Open Ontologies (2605.09184)* | *0.963* | *0.832* | *0.733* | *not reported* | *~60 s* |

- Its precision (0.963) is beaten by StringEquiv (0.997) and by LogMapLLM (0.964).
  **The "highest precision of any reported system" claim is false.**
- Its F1 (0.832) would rank **9th of 11** participating systems, above only LogMapLite,
  DRAL-OA and LSMatch.
- **LogMap, free, Java, 2011, unconfigured, in 8 seconds, gets F1 = 0.881.**

**I also computed the metric the paper never reports — recall+, recall restricted to the 584
non-trivial reference correspondences (those whose two entities do *not* share a normalised
label)** **[measured]**:

```
$ uv run --python 3.12 scripts/stage1/oa_repro_recall_plus.py
reference 1516  trivial 932  non-trivial 584
config                                  n      P      R     F1      R+
no 1-to-1 @0.84 (its own best)       1117  0.956  0.704  0.811   0.233
greedy/stable @0.79 (its best)       1205  0.939  0.747  0.832   0.375
```

**recall+ ≈ 0.375**, between LogMapLite (0.288) and LogMap (0.602). Almost all of the
system's F1 is the 932 trivial correspondences that exact string equality already finds.
This is the number that says how much real matching is happening, and it is why the paper's
omission of it matters. **[measured]**

### 0.5 So is the technique worthless to us? No — but for a different reason than the plan gives

Keep the 1-to-1 constraint. Not because of 0.182 → 0.832, but because:
1. It is **~11 ms and 20 lines** on our data sizes.
2. It removes the need to tune a threshold precisely — the with-1-to-1 curve is flat
   (0.831 → 0.829 → 0.813 across 0.78–0.82) where the threshold-only curve is a cliff
   (0.592 → 0.727 → 0.811 across 0.78–0.84) **[measured]**. Robustness is the real product.
3. It makes the output *explainable*: "each field has exactly one counterpart" is a property
   a judge can check by eye.

**But it is only valid where the true cardinality is 1:1 — and on our data, half the problem
is n:1.** See §7.2. Forcing 1-to-1 where many fields map to one canonical concept is the
single biggest correctness error available here, and the paper's framing invites it.

### 0.6 Which dataset — recommend **EnterpriseRAG-Bench**, and say plainly what each dataset can support

`RESEARCH.md` Q3 asks whether HERB's alignment problem is too easy. **Measured, it is.**

| | HERB | EnterpriseRAG-Bench |
|---|---|---|
| schemas | 6 | 9 |
| **leaf fields, total** | **40** | **1,885** (738 seen in ≥5 docs; 164 with ≥50% fill) |
| largest schema | `prs`, 14 leaf fields | `linear`, 547 distinct field names |
| field-name drift within one source | none | **slack body text appears under 6 names**: `messages` (45%), `text` (41%), `thread`, `content`, `thread_text`, `body` |
| distinct names used as the document title | 1 per type | **22** across nine sources |
| distinct names used as content | — | **2,742** |
| gold alignment available | none | **yes, free** — see §8 |

Both counts are **[measured]**: `oa_align_erb.py` and the field walk in §6.1.

**HERB's alignment problem is 40 fields.** The mapping table in `03-ARCHITECTURE.md` §6 was
hand-written in minutes and is correct. An aligner that recovers it demonstrates nothing a
judge will credit, and §6's own caveat ("HERB's five doc types are not a hard alignment
problem. Do not overclaim") is right. Combined with Brief B's finding that HERB's entity
resolution also collapses to structured-field lookup, **HERB does not contain either of the
hackathon brief's two named hard problems at a scale worth demonstrating.**

**But be equally plain about what ERB cannot support.** Its `expected_doc_ids` are median 1,
mean 1.48, max 10 **[measured]**, against HERB's median 52. Our central retrieval thesis —
that top-k cannot reach a median of 52 supporting documents — **does not transfer**. And
only **68 of 500 ERB questions (13.6%) reference more than one source type** **[measured]**,
of which 38 are `project_related` and 18 `conflicting_info`. Cross-source alignment can
therefore affect at most 13.6% of ERB's own metric.

> **Recommendation: keep HERB as the retrieval-thesis venue and the primary scored result.
> Use EnterpriseRAG-Bench as the alignment venue, evaluated on its own gold field labels
> (§8), and do not claim alignment moves ERB's leaderboard number.** Two datasets, two
> claims, each stated where it is true. That is a stronger and more honest submission than
> forcing one dataset to carry both.

### 0.7 Two premises in the brief that the data does not support

- **"a Jira *Epic*, a Linear *Project*, a Confluence *Initiative* and a HubSpot *Deal*"** —
  ERB's Jira `issue_type` values are `Incident / Support Request / Bug / Task / Major
  Incident / Question / Billing Question`. **There is no Epic**, and HubSpot records are
  companies with a `stage`, not Deal objects **[measured]**. The example as written is not
  in this dataset; do not put it in the submission.
- What *does* exist is a genuine cross-source concept: `generated_data/initiatives.md` and
  `project_list.txt` give canonical initiative names, and Linear's `project` field carries
  slug and title variants of them in the same corpus (`runtime-performance` /
  `Serving Runtime Performance`, `observability-platform` / `Observability Platform`)
  **[measured]**. That is a real alignment target *with a shipped canonical list*, and it is
  a better demo than the Epic/Deal story.

### 0.8 One thing the brief mis-cites

"Large Language Models as Oracles for Ontology Alignment" is **EACL 2026**, not ACL 2026
(`aclanthology.org/2026.eacl-long.110/`, arXiv 2508.08500). The OAEI-2025 system paper is
separate (OM 2025 workshop, pp. 178–181). Fix the citation before it reaches a judge.

---

## 1. The stable-matching paper, in full

**"Open Ontologies: Tool-Augmented Ontology Engineering with Stable Matching Alignment"**,
Fabio Rovai (The Tesseract Academy), [arXiv:2605.09184v1](https://arxiv.org/abs/2605.09184),
9 May 2026, CC BY 4.0. Single author, single-run LLM benchmarks, **not peer reviewed, not
submitted to OAEI** (its own Limitations §7: *"We have not yet submitted to the official
OAEI campaign… Planned for OAEI 2026"*). Code: MIT, `github.com/fabio-rovai/open-ontologies`,
~17,400 lines of Rust. Its declaration of generative-AI use states Claude drafted sections of
the manuscript.

### 1.1 The algorithm, exactly

Scoring (`align.rs:466-547`) **[source]**:

```
score(cs, ct) = Σᵢ₌₁⁶ wᵢ · sᵢ(cs, ct)
  s1 label similarity  (Jaro-Winkler ⊔ token Jaccard, best over all label pairs)  w=0.25
  s2 property overlap  (Jaccard over local names)                                 w=0.20
  s3 parent overlap                                                               w=0.15
  s4 instance overlap                                                             w=0.15
  s5 restriction similarity                                                       w=0.15
  s6 neighbourhood similarity (2-hop domain/range)                                w=0.10

pre-filter:  drop the pair if s1 < 0.75
fallback:    if s2..s6 are ALL zero, confidence = s1 × 0.85   (else the weighted sum)
selection:   sort by confidence desc (ties by IRI); keep a pair iff neither endpoint used
```

Preferences are never constructed explicitly — there is one symmetric score matrix, and the
"stable matching" is the greedy sweep over it. Cost is **entirely in the scoring**:
O(|S|×|T|) pair scores; the matching itself is O(n log n) and took 11 ms on 42,825
candidates **[measured]**.

### 1.2 What the ablation actually isolates — and what it does not

Table 5 varies the six weights across five configurations with matching on, and three with
it off. All five with-matching rows land in F1 [0.830, 0.834]; all three without land on
F1 = 0.728 **to three decimals, with identical candidate counts (1,590)** **[source]**.

The paper reads this as "signal weights are irrelevant". **The correct reading is that on
Anatomy the weights are multiplying zeros.** Its own §5 "Why" concedes it: *"most class
pairs have no structural data… When structural signals are all zero, confidence falls back
to label similarity. Changing weights on zero-valued signals has no effect."* Three
configurations producing byte-identical P, R and F1 is not an ablation converging — it is
the same computation run three times.

Its own Limitations agree: *"The finding that weights are irrelevant is demonstrated on one
track where structural signals are mostly zero. On ontologies with richer metadata, weights
may matter."* **This is exactly our regime.** ERB fields carry rich instance evidence, and
§7.3 measures that the instance signal is the *stronger* half there. **Do not carry the
"signal design doesn't matter" conclusion into our design. It is contradicted on our own
data.**

### 1.3 What is genuinely worth taking from the paper

- The 1-to-1 constraint, sized honestly at +0.02 F1 and valued for threshold robustness (§0.5).
- The **zero-structural-signal fallback with a penalty** (`s1 × 0.85`) is a neat, cheap idea:
  it prevents a pair supported only by its name from ever reaching the same confidence as a
  structurally corroborated one. Worth copying.
- Its "Condition D" tool-access result — an LLM reading a raw OWL file scores **F1 = 0.323**,
  *worse* than the same LLM with no file at all (**0.431**), while structured tool access
  gets **0.717** — is the paper's more interesting finding and is orthogonal to alignment.
  It supports our architecture generally: **do not paste raw serialised structure into a
  prompt; hand the model typed, pre-extracted facts.** Note the paper's own caveat that
  Condition D used Claude subagents reading files via a Read tool rather than a controlled
  API call, which "may slightly overestimate Condition D performance".

---

## 2. What the 2026 SOTA actually is

Ranked by what it would cost us and what it would buy.

### 2.1 Classical, free, and still the top of the table

| System | Anatomy F | Conference F | Cost | Notes |
|---|---|---|---|---|
| **Matcha** (AML lineage) | **0.941** | — | free, Java, 47 s | best F and best recall+ (0.820), OAEI 2025 |
| **AML** / AgreementMakerLight | ~0.94 | — | free, Java | uses BioPortal/UMLS background knowledge |
| **LogMap** | **0.881** | 0.67 (per 2605.09184 Tbl 2 note) | free, Java, **8 s** | lexical + structural repair + logical consistency |
| LogMapLite | 0.828 | — | free, **2 s** | "core components only" |
| **StringEquiv** | 0.766 | — | trivial | **P = 0.997, recall+ = 0.000** |

The gap between the trivial baseline (0.766) and the best system (0.941) is **0.175 F1 on
Anatomy**. Anatomy is a track where labels are highly informative. That gap is the entire
budget the field has to fight over, and it is why a +0.02 result should not be described as
transformative.

**Conference track is the honest analogue for us** — 7 ontologies, 21 pairwise alignments,
heterogeneous modelling styles, low label overlap. Published SOTA there is **LogMap 0.67 /
BERTMap 0.71** and Open Ontologies gets **0.438 (P 0.693, R 0.320)** **[source]**. When
labels stop being informative, everything drops by ~0.25 F1. Our enterprise schemas are a
Conference-track problem, not an Anatomy problem. **[inference]**

### 2.2 Learned matchers

- **BERTMap** (He et al., AAAI 2022) — fine-tunes BERT on synonym/non-synonym pairs mined
  from the ontologies, then repairs with subsumption. Anatomy F ≈ 0.924. Needs a training
  loop; out of scope for four days.
- **OLaLa** (Hertling & Paulheim, ISWC 2023) — LLM adjudication of candidates. Anatomy
  F ≈ 0.890.
- **Matcha / DRAL-OA / ALIN** — 2025 participants; ALIN is interactive (1004 s runtime).

### 2.3 Agent-OM — read, and rejected on cost

**"Agent-OM: Leveraging LLM Agents for Ontology Matching"**, Qiang, Wang & Taylor,
[arXiv:2312.00326](https://arxiv.org/abs/2312.00326).

Architecture **[source]**: two *Siamese* agents. A **retrieval agent** extracts, per entity,
syntactic information (tokenised/normalised label — the paper notes that stop-word removal
and stemming *hurt* matching and are deliberately omitted), lexical information (synonyms)
and semantic information (definitions/context), and writes metadata to a relational DB and
content to a vector DB. A **matching agent** then does a top-k vector search per entity
instead of a Cartesian binary-question sweep, followed by an LLM **validator** (self-check
of candidates) and a **merger** that unions the S⇒T and S⇐T directions.

Its cost model, stated explicitly **[source]**: naive pairwise = `Ns × Nt` LLM calls;
Agent-OM = `(Ns + Nt)` for retrieval + `k(Ns + Nt)` for validation. With hyperparameters
`similarity_threshold = 0.90, top@k = 3`.

**Cost for us:** Anatomy has Ns=2,737 / Nt=3,304, so ~4× 6,041 ≈ **24,000 LLM calls**
**[inference from the stated formula]**. On our 738 ERB fields it would be ~3,000 calls.
That is not compatible with a $10–15 total project budget, and Agent-OM's own paper notes it
excluded frontier models "due to the high cost of API calls".

**Take the ideas, not the system**: (i) tokenise + normalise only, never stem; (ii) retrieve
then rerank rather than compare all pairs; (iii) run the match in both directions and
intersect — its "merger" ablation reports the merged direction improves precision and F1
with a slight recall loss, which is our `mutual_best` variant from §0.3.

### 2.4 LogMap-LLM — **this is the one that fits our budget, and it is the design to copy**

**"Large Language Models as Oracles for Ontology Alignment"**, Lushnei, Shumskyi, Shykula,
Jiménez-Ruiz & d'Avila Garcez, **EACL 2026**,
[arXiv:2508.08500](https://arxiv.org/abs/2508.08500). Code:
`github.com/city-artificial-intelligence/logmap-llm`.

The method in one line: **LogMap already emits a set `M_ask` of mappings it is uncertain
about; send only those to an LLM for a True/False verdict.**

Measured, from the paper **[source]**:

| Task | \|M_ask\| | LogMap alone P/R/F | + Gemini 2.5 Flash oracle P/R/F |
|---|---|---|---|
| Mouse-Human (Anatomy) | **259** (165 pos + 94 neg) | 0.915 / 0.848 / **0.880** | 0.963 / 0.842 / **0.898** |
| NCIT-DOID | 856 | 0.845 / 0.895 / 0.869 | 0.907 / 0.883 / 0.895 |
| SNOMED-NCI | 2,578 | 0.868 / 0.650 / 0.743 | 0.897 / 0.646 / 0.751 |
| **Average over 9 tasks** | 1,031 | 0.811 / 0.691 / **0.737** | 0.851 / 0.683 / **0.749** |

- **259 LLM calls decide the whole Anatomy track.** Each request is 100–250 input tokens and
  5–10 output tokens; the paper measures **$0.01–$0.04 per 1,000 requests** for Gemini Flash
  / GPT-4o-mini class models **[source]**. Anatomy costs on the order of **one cent**.
- The entire 9-task, 30-oracle-configuration study cost **under $50** **[source]**.
- Diagnostic quality on `M_ask`: Youden's index 0.550 average for the LLM oracle vs **0.094
  for LogMap's own automatic decisions**. The LLM performs comparably to a simulated human
  expert with a **20% error rate**, and even a 30%-error oracle still beats no oracle.
- OAEI 2025 bio-ml: LogMap ranked #5 (F 0.718); LogMapLLM ranked **#2 of 10** (F 0.751).
- Six prompt templates were compared; the winner was **natural-language-friendly phrasing
  with synonyms included** (`P^NLF_S`). Extended context (two levels of parents) helped;
  structured/terse prompts helped less.
- Open-weight fallback measured: Mistral Small < $0.23/1k requests, Llama-3-70B < $0.62/1k;
  **Qwen3-1.7b/8b run locally on an M2 laptop averaged >125 s per request** — i.e. local
  models are free but too slow to be the primary path at any volume **[source]**.

**This is our template. Answer to the brief's question 3: yes — an LLM can validate
candidate mappings sparingly rather than generate them, and doing so is both cheaper and
better-evidenced than generation.**

### 2.5 Hallucination risk — what actually goes wrong, and why it changes our output format

**OAEI-LLM** ([arXiv:2409.14038](https://arxiv.org/abs/2409.14038)) is the proposal;
**OAEI-LLM-T** ([arXiv:2503.21813](https://arxiv.org/abs/2503.21813), Qiang, Taylor, Wang &
Jiang) is the delivered TBox dataset: seven OAEI TBox datasets, ten LLMs, hallucinations
classified into **two primary categories and six sub-categories** **[source]**:

| Category | Sub-category | Meaning |
|---|---|---|
| **Missing** | missing from LLM | in the reference, the LLM did not produce it |
| | missing from OAEI | the LLM produced it, the reference does not have it |
| **Incorrect** | **align-up** | mapped to a **superclass** of the right entity |
| | **align-down** | mapped to a **subclass** of the right entity |
| | false | factually wrong |
| | disputed | arguably defensible against some real-world fact |

Their headline behavioural finding **[source]**: *"LLMs tend to generate relevant mappings,
and there are very few false mappings. These relevant mappings are commonly **disputed** and
**align-down** mappings, with a few align-up mappings."*

**This is precisely our risk profile and it dictates the output format.** An LLM asked
"is a Jira issue the same concept as a Linear issue?" will rarely invent nonsense — it will
assert **equivalence where the truth is subsumption or overlap**. Therefore:

- **Never emit `owl:equivalentClass` or `skos:exactMatch` from an LLM verdict.** Reserve
  `skos:exactMatch` for pairs with exact normalised-name agreement plus corroborating
  instance evidence.
- Default the LLM-adjudicated band to **`skos:closeMatch`**, and offer `skos:broadMatch` /
  `skos:narrowMatch` as explicit options in the prompt so align-up/align-down errors become
  *expressible* rather than being forced into an equivalence assertion.
- Record `mapping_justification: semapv:MappingReview` on every LLM-touched row so a judge
  can filter them out and see the un-adjudicated result (§9).

---

## 3. The adaptation question — OAEI is the wrong literature; schema matching is the right one

OAEI aligns formal OWL ontologies with class hierarchies, restrictions, and instances. We
align **implicit schemas induced from JSON records across SaaS products**. The nearest
literature is *schema matching for dataset discovery*, and it has a proper empirical
benchmark.

### 3.1 Valentine (Koutras et al., ICDE 2021) — the study that actually applies

**"Valentine: Evaluating Matching Techniques for Dataset Discovery"**
([pdf](http://disi.unitn.it/~pavel/OM/articles/Koutras_ICDE21.pdf), code
`github.com/delftdata/valentine`). It implements and compares seven matchers over four
formally-defined relatedness scenarios (unionable, view-unionable, joinable,
semantically-joinable), measuring **recall at ground-truth size**.

The methods, and the honest summary of each **[source]**:

| Family | Method | Verdict from the paper |
|---|---|---|
| schema-only | **Cupid** (linguistic + structural tree similarity) | worst of the three schema-based |
| schema-only | **Similarity Flooding** (graph propagation to fixpoint) | with COMA, the better pair; **median ≈ 0.6** on noisy schemata |
| schema-only | **COMA-schema** | as above |
| instance-only | **Distribution-based**, **COMA-instance**, **Jaccard-Levenshtein baseline** | "high skew in effectiveness"; view-unionable much harder than unionable |
| hybrid | **SemProp** (pre-trained word embeddings) | *"unexpectedly low over all relatedness scenarios, worse than any other matching method we tested"* |
| hybrid | **EmbDI** (local embeddings) | *"performs the worst among all schema- and instance-based methods"* |

Three conclusions we should act on:

1. **In the absence of good attribute names, schema structure does not save you.** Verbatim:
   *"there is no schema-based method that can provide satisfying and consistent results in
   any scenario… the rest of the schema information graph (e.g., types, transitive
   relationships) or contextual information such as the neighborhood of columns do not
   actually give any useful insights."*
2. **Pre-trained embeddings underperformed a Jaccard-Levenshtein baseline** in this study.
   That is a direct warning against reaching for sentence-transformers first. (I installed
   `sentence-transformers` to test this and did not need it — the cheap signals already win;
   see §7.3. It remains available if the hybrid path is later wanted.)
3. **A simple Jaccard-Levenshtein baseline is competitive with COMA.** Our §7 pipeline is
   deliberately in that family.

### 3.2 The modern LLM-era schema matchers

- **Magneto** (Liu et al., VLDB 2025, [arXiv:2412.08194](https://arxiv.org/abs/2412.08194),
  code `github.com/VIDA-NYU/magneto-matcher`) — **retrieve with a small language model,
  rerank with an LLM**. Same two-phase shape as Agent-OM and LogMap-LLM.
- **Matchmaker**, **ReMatch**, **Schemora** ([arXiv:2507.14376](https://arxiv.org/abs/2507.14376))
  — LLM-guided candidate recommendation, reported on HitRate@k rather than F1 (Schemora
  72.05% HitRate@3 vs Matchmaker 68.8%).

**The architectural consensus across every 2025–2026 system worth citing is identical:
cheap local candidate generation, then sparing LLM adjudication of the uncertain band.**
Three independent literatures converged on it. That is the design we should ship, and we can
say it is the consensus rather than our invention.

### 3.3 How to construct the "ontologies" to align in the first place

There is no OWL here. Induce a schema per source directly from the records
(`oa_align_erb.py:induce`, `oa_eval_content_vs_meta.py:profile`), producing for each field:

```
field name, dotted path, fill rate over sampled documents,
value-shape distribution over {short, text, longtext, list, dict, number, bool,
                               datetime, identifier},
mean value length and mean word count, distinct-value ratio,
top-60 value tokens, three example values
```

Sample, do not scan. 400 documents per source is enough to stabilise the profile and takes
24 s for all nine sources **[measured]**. 1,500 documents per source takes 20–59 s
**[measured]**.

---

## 4. The recommended pipeline

Zero LLM calls in stages 1–4. One bounded, budgeted LLM stage at step 5. Everything runs on
an M3 in well under a minute.

```
 (1) INDUCE      per source, profile every field from a 1,500-doc sample
                 -> 738 fields seen in >=5 docs across nine ERB sources     [measured: 20 s]

 (2) SCORE       two independent layers:
                 (a) source x source, field x field       -> 11,717 pairs   [measured: 0.1 s]
                 (b) field -> canonical concept (mediated schema)

 (3) SELECT      layer (a): greedy 1-to-1 per source pair  (== stable matching)
                 layer (b): NO 1-to-1 -- the true cardinality is n:1

 (4) BAND        confidence >= high  -> auto-accept, skos:exactMatch / closeMatch
                 low <= conf < high  -> M_ask, the uncertain band
                 conf <  low         -> drop

 (5) ADJUDICATE  send ONLY M_ask to an LLM, one mapping per call, True/False,
                 natural-language-friendly prompt with parents + synonyms + 3 example
                 values.  Emit skos:closeMatch / broadMatch / narrowMatch, never
                 equivalentClass.                                  [budget: see §10]

 (6) EMIT        SSSOM TSV with mapping_justification + confidence per row (§9)

 (7) STORE       write mappings into HydraDB as typed edges (§11)
```

### 4.1 Two layers, two cardinalities — the design decision that matters most

**Layer (a): source ↔ source, 1-to-1, use greedy stable matching.**
`github.created_at` ↔ `jira.created_at` ↔ `linear.created_at`. Each field in A has at most
one counterpart in B. This is where the paper's technique is valid and where it is worth its
11 ms. 36 source pairs × ~11,717 field pairs, 0.1 s total **[measured]**.

**Layer (b): field → canonical concept, n:1, do NOT use 1-to-1.**
`content`, `body`, `summary`, `notes`, `transcript`, `messages`, `text` all denote the same
canonical slot. Forcing 1-to-1 here would keep one and discard the rest — and the discarded
ones are 45% of Slack's corpus **[measured]**. SSSOM has a `mapping_cardinality` slot with
value `n:1` precisely for this.

**Stating this distinction, with the measurement that forces it, is a better differentiator
than implementing Gale-Shapley.** Every team that reads 2605.09184 and implements it
literally will collapse their body-text fields. **[inference]**

---

## 5. Runnable Python — the stable matching step

Verified against Gale-Shapley on OAEI Anatomy: **2,227 of 2,227 pairs identical**
(`scripts/stage1/oa_repro_matching_variants.py`) **[measured]**.

```python
def greedy_1to1(candidates):
    """1-to-1 selection over scored cross-schema candidate pairs.

    `candidates` is an iterable of (confidence, subject, object, signals).
    Returns the subset in which no subject and no object appears twice.

    This IS the stable matching of arXiv 2605.09184 -- when both sides' preferences
    are induced by one symmetric score matrix with strict tie-breaking, greedy
    yields the unique stable matching. Verified bit-for-bit against a real
    deferred-acceptance implementation on OAEI Anatomy (2227/2227 identical,
    scripts/stage1/oa_repro_matching_variants.py). Do NOT reach for
    scipy.optimize.linear_sum_assignment: maximising total weight pulls low-scoring
    pairs into the assignment and cost 0.832 -> 0.687 F1 on the same input.

    Ties on confidence are broken on (subject, object) so the result does not
    depend on the order candidates happened to be generated in -- align.rs:596-611
    hit exactly this bug and documents it.

    O(n log n). 42,825 candidates -> 11 ms on an M3.
    """
    ordered = sorted(candidates, key=lambda c: (-c[0], c[1], c[2]))
    used_subjects, used_objects, kept = set(), set(), []
    for conf, subj, obj, signals in ordered:
        if subj in used_subjects or obj in used_objects:
            continue
        used_subjects.add(subj)
        used_objects.add(obj)
        kept.append((conf, subj, obj, signals))
    return kept
```

The scorer it consumes (`scripts/stage1/oa_align_erb.py`, complete and runnable):

```python
W = {"name": 0.45, "shape": 0.20, "inst": 0.20, "len": 0.15}

def score(a, b):
    s = {
        "name":  max(jaccard(a["name_tokens"], b["name_tokens"]),   # token overlap
                     jaro_winkler(sorted_tokens(a), sorted_tokens(b))),
        "shape": histogram_intersection(a["shape_dist"], b["shape_dist"]),
        "inst":  jaccard(a["val_tokens"], b["val_tokens"]),         # value-token overlap
        "len":   min(a["avg_len"], b["avg_len"]) / max(a["avg_len"], b["avg_len"]),
    }
    return sum(W[k] * s[k] for k in W), s
```

Measured on the nine ERB sources at threshold 0.55 **[measured]**:

```
$ uv run --python 3.12 scripts/stage1/oa_align_erb.py 0.55
induction: 164 core fields in 24.0s
scored 11717 cross-source field pairs in 0.1s
above threshold 0.55: 878
after greedy 1-to-1 per source pair: 311 mappings

1.000  github.updated_at            -> jira.updated_at
0.907  confluence.last_updated      -> google_drive.last_modified
0.907  jira.assignee                -> linear.assignee
0.867  hubspot.se_assigned          -> linear.assignee
0.835  fireflies.redwood_owner      -> hubspot.owner
0.817  fireflies.competitors_mentioned -> hubspot.competitors
...
0.553  confluence.content           -> fireflies.transcript      <-- correct, nearly cut
0.553  github.ci_status             -> google_drive.doc_type      <-- wrong, kept
```

**Read that last pair of lines carefully — it is the honest failure mode.** The mapping that
matters most for retrieval (`content` ↔ `transcript`, the body text) sits at 0.553, one
notch above the cut, while a meaningless pair sits at the same score. Name similarity is
weakest exactly where the stakes are highest, and the high-confidence mappings it *does* find
(`created_at` ↔ `created_at`) are the ones nobody needed an algorithm for. This is why §7.3
matters.

---

## 6. Sizing the two datasets — the measurements

### 6.1 HERB — 40 leaf fields, six schemas

```
slack                9   Channel.channelID, Channel.name, Message.Reactions,
                         Message.User.{text,timestamp,userId,utteranceID},
                         ThreadReplies, id
prs                 14   created_at, id, link, mergeable, merged, number,
                         reviews[].{comment,state,submitted_at,user.login},
                         state, summary, title, user.login
urls                 3   description, id, link
documents            7   author, content, date, document_link, feedback, id, type
meeting_transcripts  5   date, document_type, id, participants[], transcript
meeting_chats        2   id, text
TOTAL               40
```
**[measured]**, full corpus, 30 product files.

### 6.2 EnterpriseRAG-Bench — 1,885 field names, and deliberate schema drift

```
confluence   5,189 docs   158 distinct fields in a 400-doc sample
fireflies   10,173         64
github       8,052        390
gmail      121,390         36
google_drive 25,108       283
hubspot     15,017        418
jira         6,120        312
linear      35,308        547
slack      285,605         26
-------------------------------------------------------------
distinct field NAMES across all nine sources: 1,885
names appearing in >= 2 sources:                205
names appearing in all nine:                      4  (all four are export
                                                      bookkeeping, not SaaS fields)
```
**[measured]**, `oa_align_erb.py`.

The drift is deliberate: `src/scripts/data_gen_stage_2_add_noise/` contains
`step_1_random_shuffle.py`, `step_2_llm_based_shuffle.py`, `step_3_generate_misc_files.py`,
`step_4_generate_near_duplicates.py`, and `methodology.md` states the corpus *"must have a
realistic level of noise… misplaced documents, contradictory statements, ambiguous
information"*. Slack's message body appears under **`messages` (45%), `text` (41%),
`thread`, `content`, `thread_text`, `body`** **[measured]** — a fill-rate cutoff of 50%
silently drops all of them, which is a trap I hit and had to back out of.

---

## 7. Which signals actually work — measured on our data, and the answer is not the plan's

### 7.1 The free gold standard nobody has used

ERB records **per document** which field is the title (`title_field_name`) and which fields
carry content (`content_field_names`). Over a 1,500-doc sample per source (13,500 documents)
**[measured]**:

- **22 distinct field names serve as the title**: `title, subject, company_name, channel,
  summary, thread_ts, file_name, filename, file_path, original_location, document, note, id,
  title_pretty, short_summary, summary_short, crm_display_name, thread_title, thread_text,
  _description, _filename, __filename`
- **2,742 distinct field names serve as content.**

Hold those two fields out of the matcher and they are a **gold alignment for free**: no
labelling, no LLM, no OAEI reference file. This is the answer to "how do we evaluate without
gold mappings" for ERB — we do not have to solve that problem, the benchmark hands us one.

**One correction I had to make to myself, and it must not be papered over.** My first run
scored a canonical `doc:body` concept against `content_field_names` and got F1 = 0.403. Then
I read the gold: it contains `competitors`, `interested_products`, `latency_targets`,
`use_cases`, `deployment_requirements`. **`content_field_names` does not mean "the prose
body" — it means "every field whose value is exported into the retrievable text".** The task
it actually defines is a binary alignment of every field onto:

- `erb:ContentBearing` — value is evidence, goes into the searchable text
- `erb:StructuralMeta` — id, timestamp, enum, pointer; becomes a typed property or edge

That is exactly the decision our ingest must make on every field of every record. Reporting
the 0.403 as if it validated a body-detector would have been the wrong number for the wrong
task.

### 7.2 The measured result

Three matchers, identical input, `scripts/stage1/oa_eval_content_vs_meta.py`. 738 fields
seen in ≥5 documents across nine sources, 507 of them gold-positive **[measured]**:

```
$ uv run --python 3.12 scripts/stage1/oa_eval_content_vs_meta.py 1500 5

--- A  name lexicon only ---
MICRO     738 fields  507 gold   P=0.864  R=0.753  F1=0.805   (TP=382 FP=60 FN=125)

--- B  instance-based only (value shape + word count) ---
MICRO     738 fields  507 gold   P=0.859  R=0.972  F1=0.912   (TP=493 FP=81 FN=14)

--- C  fused (0.5A + 0.5B) ---
MICRO     738 fields  507 gold   P=0.880  R=0.968  F1=0.922   (TP=491 FP=67 FN=16)

wall 20.3s, $0
```

Per source, matcher C: confluence 0.842 · fireflies 0.759 · github 0.891 · gmail 0.769 ·
google_drive 0.955 · hubspot 0.948 · jira 0.931 · linear 0.952 · slack 0.714.

### 7.3 What this overturns

**`plan/03-ARCHITECTURE.md` §6 says to "build preferences from field-name similarity +
value-type agreement + value-distribution overlap", leading with the name. On our data the
name signal is the weaker half.**

- instance-based alone beats name-based alone by **+0.107 F1** (0.912 vs 0.805)
- fusing the name signal onto the instance signal adds only **+0.010** (0.912 → 0.922)
- name-based recall is **0.753**; instance-based recall is **0.972**

The reason is structural, not incidental: ERB's noise stage *deliberately randomises field
names* while leaving the value shapes intact. **Where names are adversarial, values are the
signal.** This is the exact inverse of OAEI Anatomy, where 2605.09184's ablation found label
similarity carries everything — and it is why §1.2's warning against importing that paper's
"signal design doesn't matter" conclusion is load-bearing, not pedantic.

It is also consistent with Valentine's finding that schema-only methods collapse on noisy
schemata, and it is a *counter*-example to Valentine's finding that instance-based matchers
are unreliable — because our instance signal is value *shape and length*, not value overlap.
**[inference, but the two experiments are directly comparable]**

> **Rewrite `03-ARCHITECTURE.md` §6 to lead with the instance signal.** Weight it
> `0.5 instance + 0.5 name` at most; measured, name-only costs you 0.107 F1 and
> instance-only costs you 0.010.

---

## 8. Evaluating without gold mappings

Four tiers, in decreasing order of how much a judge should believe them. Use all four.

**Tier 1 — the free ERB gold (§7.1).** Real precision/recall/F1 on 738 fields against
labels shipped with the benchmark, denominator stated, zero cost. **This is the number to
put on the slide.** Hold `title_field_name` and `content_field_names` out of the matcher and
say so loudly.

**Tier 2 — HERB as a hand-verified control.** 40 leaf fields, the correct mapping already
written by hand in `03-ARCHITECTURE.md` §6. Run the same aligner and report agreement with
the hand mapping. Framing: *"the aligner recovers the human mapping on a small, verifiable
case, then scales to 738 fields where a human mapping would be impractical."* Do not present
HERB as the hard case.

**Tier 3 — internal consistency checks, no labels needed.** Each is a bug detector:
- **Cycle consistency / transitive closure**: if A.x↔B.y and B.y↔C.z, does the aligner
  independently produce A.x↔C.z? Report the closure violation rate. A high rate means the
  score is not a metric.
- **Bidirectional agreement**: run S⇒T and T⇒S and report the intersection ratio
  (Agent-OM's "merger" ablation; my `mutual_best` variant kept 1,386 of 2,227 greedy pairs
  on Anatomy at equal F1 **[measured]**).
- **Sample stability**: profile on two disjoint document samples and report the Jaccard
  overlap of the resulting mapping sets. This directly measures whether 400 documents was
  enough.
- **Held-out source**: align eight sources, then align the ninth in, and check it does not
  perturb the existing eight.

**Tier 4 — a small hand-labelled audit.** Take a *random* sample of 60 accepted mappings,
label them by hand, report precision with the denominator. Random, not cherry-picked, and
state that it is 60. This is the honest way to put a precision number on the source↔source
layer, which has no gold.

**Do not report an LLM-judged alignment score.** OAEI-LLM-T (§2.5) measures exactly how the
LLM's error mode (disputed / align-down) correlates with the errors we would be judging.

---

## 9. SSSOM output schema

**"A Simple Standard for Sharing Ontological Mappings"**, Matentzoglu et al.,
*Database* 2022, baac035. Schema:
`github.com/mapping-commons/sssom/blob/master/src/sssom_schema/schema/sssom_schema.yaml`
(1,528 lines, read directly) **[source]**.

**Required at mapping level:** `predicate_id`, `mapping_justification`; plus `subject_id`
(unless `subject_type` is `rdfs literal`, in which case `subject_label`) and `object_id`
(same rule). **Required at set level:** `mapping_set_id`, `license`.

**`mapping_justification` is a closed vocabulary** (regex-enforced in the schema) — thirteen
`semapv:` terms:

```
semapv:LexicalMatching                       semapv:StructuralMatching
semapv:InstanceBasedMatching                 semapv:BackgroundKnowledgeBasedMatching
semapv:CompositeMatching                     semapv:LogicalReasoning
semapv:LexicalSimilarityThresholdMatching    semapv:SemanticSimilarityThresholdMatching
semapv:MappingChaining                       semapv:MappingInversion
semapv:MappingReview                         semapv:ManualMappingCuration
semapv:UnspecifiedMatching
```

**`mapping_cardinality`** takes `1:1 | 1:n | n:1 | n:n` — use `n:1` on the canonical layer
(§4.1). Other slots we should populate: `confidence`, `similarity_score`, `similarity_measure`,
`subject_match_field`, `object_match_field`, `match_string`, `subject_preprocessing`,
`object_preprocessing`, `mapping_tool`, `mapping_tool_version`, `mapping_date`,
`subject_source`, `object_source`, `author_id`, `comment`.

Serialisation is TSV with the set-level metadata as a YAML block in leading `#` comment
lines. Our emitter:

```
#curie_map:
#  erb: "https://github.com/onyx-dot-app/EnterpriseRAG-Bench/field/"
#  canon: "https://hyrev.dev/ontology/"
#  semapv: "https://w3id.org/semapv/vocab/"
#  skos: "http://www.w3.org/2004/02/skos/core#"
#mapping_set_id: "https://hyrev.dev/mappings/erb-nine-source-alignment"
#mapping_set_title: "EnterpriseRAG-Bench nine-source field alignment"
#license: "https://creativecommons.org/licenses/by/4.0/"
#mapping_tool: "hyrev-aligner"
#mapping_tool_version: "0.1.0"
#mapping_date: "2026-08-17"
#mapping_provider: "https://github.com/<team>/hyrev"
subject_id	subject_label	predicate_id	object_id	object_label	mapping_justification	mapping_cardinality	confidence	similarity_measure	subject_match_field	object_match_field	comment
erb:jira.assignee	assignee	skos:exactMatch	erb:linear.assignee	assignee	semapv:LexicalMatching	1:1	0.907	jaro_winkler+token_jaccard	field_name	field_name	auto-accepted, name and value shape agree
erb:hubspot.se_assigned	se_assigned	skos:closeMatch	erb:linear.assignee	assignee	semapv:MappingReview	1:1	0.867	fused	field_name+values	field_name+values	LLM-adjudicated: solutions engineer is one kind of assignee
erb:slack.messages	messages	skos:exactMatch	canon:body	body	semapv:InstanceBasedMatching	n:1	0.940	shape+word_count	values	-	name signal 0.0; admitted on instance evidence
erb:slack.text	text	skos:exactMatch	canon:body	body	semapv:InstanceBasedMatching	n:1	0.930	shape+word_count	values	-	same concept, different name, same source
```

Three cheap credibility wins in that file: `mapping_justification` per row distinguishes
lexical from instance-based from LLM-reviewed; `mapping_cardinality: n:1` shows we understood
the cardinality question; and a judge can `grep -v MappingReview` to see the zero-LLM result.

The `sssom` Python package (`pip install sssom`) validates and converts TSV↔JSON↔RDF. **We
do not need the library to emit valid TSV** — it is 30 lines of `csv.writer` — but running
its validator once and pasting the output is worth doing.

---

## 10. Cost

Stages 1–4 and 6–7 are **$0**: no network, no model, ~60 s total on an M3 **[measured]**.

Stage 5 is the only spend. Sizing it from LogMap-LLM's measured figures **[source: 100–250
input tokens and 5–10 output tokens per request; $0.01–$0.04 per 1,000 requests for
Flash/mini-class models]**:

| Scope | \|M_ask\| | tokens in / out | order-of-magnitude cost |
|---|---|---|---|
| ERB source↔source uncertain band (~15% of 878 above-threshold pairs) | ~130 | ~26k / ~1k | **< $0.01** |
| ERB canonical layer uncertain band (~15% of 738 fields) | ~110 | ~22k / ~1k | **< $0.01** |
| Generous ceiling if we adjudicate every above-threshold pair | 878 | ~180k / ~7k | **< $0.10** |

**Even the ceiling is under a tenth of one percent of the $10–15 budget.** Alignment is not
where the money goes; it is a rounding error against answer generation. Say so explicitly
when the team weighs whether alignment "earns its place" — the argument against it is
schedule, never cost.

**Hard rules for stage 5, all traceable to §2.5:**
- one mapping per call, structured boolean/enum output, retry on unparseable
- natural-language-friendly prompt including parents/container, synonyms and **three example
  values** per side (the `P^NLF_S` template won in the paper's six-way comparison)
- **cap the call count in code and fail loudly on the cap**, do not let a loop run free
- log every prompt and verdict to disk so the run is replayable at $0
- allowed verdicts: `exact | close | broader | narrower | unrelated` — never a bare yes/no,
  so align-up/align-down errors are expressible

---

## 11. Storing mappings in HydraDB

Per `hydradb-capabilities.md` §1 and §6 — **there is no vector index and no full-text
search**, so every similarity computation above is offline and local, and the database only
ever stores and retrieves the resulting mappings. That is a good fit: our mapping set is
~300–900 rows.

Constraints this code must respect **[source: `hydradb-capabilities.md`]**:

- **`UNWIND` batches cap at 1024 rows** (§4.3). Our mapping set fits in one batch; chunk anyway.
- **`UNWIND` vertex upsert requires exactly one `SET` label** (§1.2): write
  `SET n:Field, n.key = row.key`, not `SET n.key = row.key`.
- **The read form of `UNWIND … MATCH` forbids labels** while the write form requires them (§1.2).
- **Never put a label on a node pattern you reach through a property** (§0.5, §6.2):
  `MATCH (n:Field) WHERE n.key='x'` is **2.4 s**; `MATCH (n:Field {key:'x'})` is **3 ms**.
  600×, measured by Brief A.
- Node ids must be non-negative integers (§2); allocate `Field` and `Concept` ids from the
  global counter in `03-ARCHITECTURE.md` §2, in new reserved ranges.
- Property values may only be `Integer | SignedInteger | Bool | Float | String` (§1.4) — no
  lists. Store `signals` as separate float properties, not a JSON blob.

Suggested shape:

```
(:Field {key:'jira.assignee', source:'jira', name:'assignee', shape:'short'})
(:Concept {key:'canon:actor', name:'actor'})

(Field)-[:ALIGNS_TO {confidence, justification, cardinality}]->(Concept)   -- layer (b), n:1
(Field)-[:SAME_AS   {confidence, justification}]->(Field)                  -- layer (a), 1:1
```

Write:

```cypher
UNWIND $rows AS row
MERGE (n {id: row.vertex})
SET n:Field, n.key = row.key, n.source = row.source, n.name = row.name
```

Read (indexed point lookup, inline map, no label on a WHERE-reached pattern):

```cypher
MATCH (f:Field {key: 'slack.messages'})-[:ALIGNS_TO]->(c) RETURN c.key AS concept
```

---

## 12. Honest failure modes

1. **The body-text mapping is the one name similarity gets wrong.** `confluence.content` ↔
   `fireflies.transcript` scored 0.553 — one notch above the cut, tied with garbage
   **[measured, §5]**. Mitigation: the instance signal (§7.3), which recovers it. Without
   that, the highest-value mapping in the corpus is a coin flip.

2. **Transitive over-merge on the canonical layer.** Nine sources × many aliases, clustered
   by connected components, collapses into one blob at the wrong threshold. This is the same
   failure Brief B flags for entity resolution. Mitigation: **do not cluster** — align each
   field to a hand-written mediated schema (9 alignments, not 36), which makes over-merge
   structurally impossible. This is the main reason to prefer the mediated-schema formulation
   over pairwise-plus-closure. **[inference]**

3. **Forcing 1-to-1 where the cardinality is n:1** discards 45% of Slack's body text (§4.1).
   The literature this brief was pointed at actively encourages this error.

4. **Fill-rate cutoffs silently delete the drifted fields**, which are the interesting ones.
   I hit this: a 50% cutoff removed every Slack body field. Use a **document-count** floor
   (≥5) not a fill-rate floor, and always print what was dropped.

5. **Sampling bias.** 400–1,500 documents per source out of 285,605 for Slack. Rare-but-real
   field names will be missed. Mitigation: report Tier-3 sample stability (§8) rather than
   pretending the profile is complete.

6. **`content_field_names` is not "the body".** Documented in §7.1. Anyone reusing that gold
   for a different concept will get a wrong number and not notice.

7. **The LLM validator asserts equivalence where the truth is subsumption** — OAEI-LLM-T's
   dominant measured error mode (§2.5). Mitigation: never emit `owl:equivalentClass` from an
   LLM verdict; make broader/narrower expressible in the answer space.

8. **ERB's JSON is not the leaderboard's input.** `quickstart.md` states the released
   documents are flat `.txt` files that begin with the title followed by all content fields —
   the official evaluation path discards the schema entirely. Aligning
   `generated_data/sources/*.json` is legitimate and reproducible from the repo, but **any
   leaderboard-comparable number must be produced from the `.txt` export.** Do not let those
   two runs get conflated in the writeup.

9. **13.6% ceiling.** Only 68 of 500 ERB questions span more than one source (§0.6). Even a
   perfect alignment cannot move the other 86%.

10. **A judge who has read 2605.09184 may expect the 0.832 headline.** Get ahead of it: show
    the reproduction and the +0.02 isolation. Being the team that *checked* is worth more
    than being the team that implemented.

---

## 13. Reproducing every number here

```bash
cd /Users/hqpl/Desktop/hacks/hyrev
uv venv --python 3.12 .venv && . .venv/bin/activate
uv pip install rapidfuzz lxml numpy scipy

# clone the implementation under scrutiny (396 MB, includes the OAEI Anatomy data
# and the committed ablation results)
git clone --depth 1 https://github.com/fabio-rovai/open-ontologies.git .research/repos/open-ontologies

# 1. reproduce the OAEI Anatomy claim, both arms, full threshold sweep     (~5 s)
python scripts/stage1/oa_repro_anatomy.py

# 2. greedy vs Gale-Shapley vs Hungarian vs mutual-best                    (~18 s)
python scripts/stage1/oa_repro_matching_variants.py

# 3. recall+ -- the metric the paper omits                                 (~5 s)
python scripts/stage1/oa_repro_recall_plus.py

# 4. align the nine EnterpriseRAG-Bench schemas, source x source     (24 s cold, 7 s warm)
python scripts/stage1/oa_align_erb.py 0.55

# 5. the headline measurement: name vs instance vs fused, against the
#    benchmark's own free gold labels                                (20 s cold, 8 s warm)
python scripts/stage1/oa_eval_content_vs_meta.py 1500 5

# the paper's own committed evidence, including the row it never printed
cat .research/repos/open-ontologies/benchmark/oaei/results/ablation_no_stable.json
```

Everything above runs offline after the clone. Total wall time under two minutes. $0.

---

## 14. What I did not do

- **I did not run `open-ontologies`' own Rust binary.** `run_ablation.py` hardcodes
  `os.chdir('/Users/fabio/projects/open-ontologies')` and patches `align.rs` before each
  `cargo build --release`; reproducing it means five Rust rebuilds. I reproduced the pipeline
  in Python instead and matched their committed numbers to within 0.006 F1 everywhere, which
  is stronger evidence than re-running their script would have been.
- **I did not run LogMap or Matcha.** Both are free Java; if we want a published baseline
  number on our own data, LogMap in 8 seconds is the one to run.
- **I did not build the LLM validator.** Its cost is bounded (§10) but it needs the Stage 5
  harness design from Brief D, and it should not be built before the free stages are measured.
- **I did not use embeddings.** `sentence-transformers` is installed and works; the measured
  result (§7.2) is that shape + word count already gets R = 0.972, so an embedding signal has
  ~14 false negatives to win back. Valentine's finding that pre-trained embeddings
  underperformed a Jaccard-Levenshtein baseline argues against spending the time. Revisit
  only if §7.2's precision (0.880) needs to rise.
- **I did not build a HERB↔ERB joint ontology.** The recommendation (§0.6) is deliberately to
  keep them separate, each carrying the claim it can support.

---

## 15. Bibliography

- Rovai, F. *Open Ontologies: Tool-Augmented Ontology Engineering with Stable Matching
  Alignment.* [arXiv:2605.09184](https://arxiv.org/abs/2605.09184) (2026). Code:
  `github.com/fabio-rovai/open-ontologies`.
- Lushnei, S., Shumskyi, D., Shykula, S., Jiménez-Ruiz, E., d'Avila Garcez, A. *Large Language
  Models as Oracles for Ontology Alignment.* **EACL 2026**,
  [aclanthology.org/2026.eacl-long.110](https://aclanthology.org/2026.eacl-long.110/),
  [arXiv:2508.08500](https://arxiv.org/abs/2508.08500). Code:
  `github.com/city-artificial-intelligence/logmap-llm`.
- Qiang, Z., Wang, W., Taylor, K. *Agent-OM: Leveraging LLM Agents for Ontology Matching.*
  [arXiv:2312.00326](https://arxiv.org/abs/2312.00326).
- Qiang, Z., Taylor, K., Wang, W., Jiang, J. *OAEI-LLM: A Benchmark Dataset for Understanding
  LLM Hallucinations in Ontology Matching.* [arXiv:2409.14038](https://arxiv.org/abs/2409.14038).
- Qiang, Z., Taylor, K., Wang, W., Jiang, J. *OAEI-LLM-T: A TBox Benchmark Dataset…*
  [arXiv:2503.21813](https://arxiv.org/abs/2503.21813).
- Koutras, C. et al. *Valentine: Evaluating Matching Techniques for Dataset Discovery.*
  ICDE 2021. [pdf](http://disi.unitn.it/~pavel/OM/articles/Koutras_ICDE21.pdf). Code:
  `github.com/delftdata/valentine`.
- Liu, Y. et al. *Magneto: Combining Small and Large Language Models for Schema Matching.*
  VLDB 2025, [arXiv:2412.08194](https://arxiv.org/abs/2412.08194).
- Jiménez-Ruiz, E., Cuenca Grau, B. *LogMap: Logic-Based and Scalable Ontology Matching.*
  ISWC 2011, 273–288.
- Faria, D. et al. *The AgreementMakerLight Ontology Matching System.* OTM 2013, 527–541.
- He, Y., Chen, J., Antonyrajah, D., Horrocks, I. *BERTMap: A BERT-Based Ontology Alignment
  System.* AAAI 2022, 5570–5578.
- Hertling, S., Paulheim, H. *OLaLa: Ontology Matching with Large Language Models.*
  ISWC 2023, 442–459.
- Madhavan, J., Bernstein, P., Rahm, E. *Generic Schema Matching with Cupid.* VLDB 2001.
- Melnik, S., Garcia-Molina, H., Rahm, E. *Similarity Flooding.* ICDE 2002.
- Do, H.-H., Rahm, E. *COMA — A System for Flexible Combination of Schema Matching
  Approaches.* VLDB 2002.
- Matentzoglu, N. et al. *A Simple Standard for Sharing Ontological Mappings (SSSOM).*
  *Database* 2022, baac035. Schema: `github.com/mapping-commons/sssom`.
- OAEI 2025 Anatomy results:
  [oaei.ontologymatching.org/2025/results/anatomy](https://oaei.ontologymatching.org/2025/results/anatomy/index.html).
  OAEI 2025 campaign report:
  [openaccess.city.ac.uk/id/eprint/37641](https://openaccess.city.ac.uk/id/eprint/37641/1/om2025-oaei-paper0.pdf).
