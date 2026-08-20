# Submission form — copy-paste answers

Form: https://forms.gle/WEwqEmmN7Bkp4HyJ6
Every field below is filled in. Paste, adjust team names, submit.

---

**Project name**

hyrev

---

**Short description**

An enterprise knowledge graph in HydraDB that answers questions over 38,600 noisy
artifacts — and correctly refuses when the answer is not in the data. Retrieval runs
inside the database as graph traversal, not top-k ranking. Zero LLM calls in ingest,
identity, retrieval or abstention; $0.00 spent on the measured run.

---

**Problem addressed**

Salesforce's HERB benchmark reports that the best agentic RAG scores 32.96, and names
retrieval as the bottleneck. The reason is one number: the median question needs 52
supporting documents, with a maximum of 683. Top-k retrieval cannot rank its way to 52
needles in 38,600 documents — the ceiling is structural, not a tuning problem.

We measured that ceiling rather than asserting it. A BM25 baseline, scoped per product
(already generous), reaches only 0.550 recall even when allowed to return 500 artifacts
per question, at 0.072 precision.

---

**What we built**

A graph-native QA system over HERB, with three things most entries will not have:

1. Structural abstention. 46% of HERB is unanswerable by design. We abstain when the
   typed evidence set is empty — never on a model confidence score. Measured on the
   sharpest family: TP=10, FP=0, TN=20, FN=0 across all 30 products, recovering 30/30
   gold URLs. That family is answerable for exactly 10 products and unanswerable for 20,
   with zero products in both, so no rule that reads the question text can work.

2. Identity without name matching. 530 employees share only 98 distinct names — "Hannah
   Taylor" is 10 different people, and 98.9% of employees share a name with someone else,
   so fuzzy matching or an LLM asked "same person?" over-merges catastrophically and never
   notices. We measured something stronger than a better matcher: 0 of 1,514 questions
   contain any employee name, and every person reference is already an explicit `eid_`
   string. So we do no clustering at all, which makes transitive over-merging structurally
   impossible rather than merely avoided. A masked-label ablation (name matching alone
   18.9%, one MEMBER_OF edge 76.8%, against a gold-given oracle ceiling of 100%) is kept in
   `src/hyrev/resolve/ablation.py` as a robustness demonstration, not a pipeline stage.
   Zero labelling cost, zero LLM calls.

3. Ontology alignment, the half of the brief most teams skip — 164 core fields across
   EnterpriseRAG-Bench's nine real sources, emitted as standard SSSOM with per-mapping
   provenance and justification.

Results: retrieval recall 1.000 against BM25's 0.550 on a frozen 200-question dev
subset; end-to-end answer F1 0.352 with zero LLM calls; traversal p50 709 ms.

---

**How the HydraDB OSS repo was used**

HydraDB is not a store we read rows out of — retrieval itself executes inside it. Each
question becomes a single `algo.MSpaths` many-to-many traversal; the client only unpacks
the returned paths.

- Complete evidence sets: `algo.MSpaths` batched traversal reaches the whole connected
  evidence set. Without it we fall back to top-k ranking, which is the 32.96 ceiling.
- Structural abstention: bounded path existence, where a negative costs the same as a
  positive, so refusing is not a slow path. Without it, abstention degenerates into a
  confidence threshold — a guess.
- Scoping: typed edges plus automatic property indexes. Without them scope becomes a
  similarity heuristic.
- Identity: AUTHORED / MENTIONED_IN / PARTICIPATED_IN edges instead of name similarity.

We read the engine source to design against it and fed the findings back. Measured on an
M3: the full graph (38,600 artifacts, 134,650 edges) loads in 18.4 s; 683x683 many-to-many
traversal at depth 3 runs in 1.6 s; there is no `sourceValues` cardinality cap (12,000
values parse and execute in 623 ms). We also documented engine behaviours that silently
break naive applications — HTTP results page at 1024 rows, a label on a node pattern
disables the property index (2.4 s vs 3 ms), UNWIND vertex upsert takes exactly one SET
label, and `CLOUD_PROVIDER=local` permanently breaks writes once graph-indexer runs.

---

**Tech stack**

HydraDB (graph database, AGPL-3.0, used as a service over HTTP/Bolt), Python 3.12,
HydraDB over its HTTP query API (urllib, no driver), FastAPI + uvicorn, rank-bm25 (baseline only), MinIO (object store
backing HydraDB), Docker. No ORM, no vector database, no embeddings, no LLM in the
pipeline.

---

**GitHub repo**

https://github.com/yrevash/hyrev

---

**Demo video**

<paste the unlisted YouTube link here — see DEMO.md for the shot list>

---

**Team members and contributions**

<fill in>
