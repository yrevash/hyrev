# Demo video — shot list (target 2:45, hard cap 3:00)

**You have to record this; it cannot be automated.** Everything below is scripted so it
can be shot in one or two takes. Timings are cumulative.

Requirements it must satisfy (`plan/00-HACKATHON-CONTEXT.md` §4b): the problem, what was
built, a working demonstration, **and how HydraDB was used and why it matters**. A missing
video is an instant disqualifier, and so is a video behind an access request — upload as
unlisted YouTube and open it in a private window to confirm.

Before recording: `just up && just ingest && just index && just dev`, then open
`http://localhost:8000`. Have `results/retrieval.json` open in a second tab.

---

### 0:00–0:20 · The problem, stated as a number

> "This is HERB — 38,600 enterprise artifacts, 1,514 questions. The benchmark's own paper
> says the best agentic RAG scores 32.96, and that retrieval is the bottleneck. Here's why,
> in one number: **the median question needs 52 supporting documents.** Top-k retrieval
> cannot rank its way to 52 needles in 38,600. That ceiling is structural, not a tuning
> problem."

*Screen: the README thesis section, then the BM25 table.*

### 0:20–0:40 · The baseline, so nobody thinks we skipped it

> "We measured the lexical ceiling ourselves rather than asserting it. BM25, scoped per
> product — which is already generous — reaches **0.550 recall even when we let it return
> 500 artifacts per question**. Precision at that point is 0.072. It is not close."

*Screen: `results/bm25_baseline.json`, or the terminal output of `just bm25`.*

### 0:40–1:20 · The walk — ask a real question

Type: *"Find employee IDs of QA specialists who worked on the previous release of TrendForce?"*

> "Scope first — deterministic gazetteer matching over closed vocabularies, no model, no
> embeddings. It resolves the product, and it resolves 'previous release' to the codename
> **dprox** by date order, not by the id prefix — because in this dataset `latest_` is
> actually the *older* release."

*Screen: the trace panel, scope step.*

> "Then one `algo.MSpaths` call. **This is the whole retrieval step, and it runs inside
> HydraDB** — the client only unpacks the paths that come back. That Cypher on screen is
> the real query that just executed, not a reconstruction."

*Screen: the cypher block in the trace. Let it sit for 3 seconds — the judges wrote this
database and will read it.*

### 1:20–1:55 · The refusal — the part most systems get wrong

Click the **AnomalyForce competitor** example, then the **TrendForce competitor** one.

> "Same question template, two products. AnomalyForce answers. TrendForce refuses — and
> look at the evidence panel: it is empty. That is the point. We abstain because **no typed
> path to evidence exists**, not because a confidence score fell below a threshold.
>
> This family is answerable for exactly 10 products and unanswerable for 20, with **zero
> products in both and zero exact-string collisions** — so no rule that reads the question
> text can work. The structural rule gets **TP=10, FP=0, TN=20, FN=0** across all 30
> products and recovers 30 of 30 gold URLs. A top-k system always returns its best guesses
> here, and hallucinates on all 20."

*Screen: side-by-side of the two answers; then `results/abstention.json`.*

### 1:50–2:05 · The one family that needs a model — and it still costs nothing

Click the **"changes suggested by Engineering Lead"** example.

> "Four of the five question families have exact-set answers, so we project them
> straight off the graph — no model, no cost. Only prose questions need generation, and
> we run those on a **local** model. So the entire system, ingest to answer, has spent
> **zero dollars**."

*Screen: the prose answer, and the `generate` step in the trace naming the local model.*

### 2:05–2:25 · Identity, and the trap we avoided

> "The brief says the hard part is deciding that 'Sam' and '@soham' are one person. In this
> data the opposite is true and it is nastier: **530 employees share only 98 names.**
> 'Hannah Taylor' is ten different people. Anyone who reaches for fuzzy matching or asks an
> LLM 'same person?' silently merges ten people into one and never notices.
>
> So we measured before building — and **zero of the 1,514 questions contain any employee
> name at all.** Every reference is already an explicit id. We do no clustering, which
> makes over-merging structurally impossible rather than merely unlikely."

*Screen: the ER ablation table from `just ablation` — string-only vs structural.*

### 2:25–2:40 · Alignment, briefly and honestly

> "The other named hard part is ontology alignment, which most teams skip. We match 164
> core fields across EnterpriseRAG-Bench's nine real sources into **311 SSSOM mappings**
> with per-mapping justification. And we tried to reproduce the paper's headline: its
> 0.182 to 0.832 gain from stable matching collapses to **+0.02 F1** once both arms tune
> their own threshold — the 'stable' matcher is byte-identical to plain greedy."

*Screen: `results/erb_alignment.sssom.tsv`.*

### 2:40–2:55 · Close on HydraDB

> "What would break without HydraDB: retrieval is a single in-database many-to-many
> traversal, abstention is bounded path existence where a negative costs the same as a
> positive, and scope is typed edges rather than a similarity heuristic. Take the graph
> away and all three collapse back into top-k ranking — which is exactly the 32.96 ceiling
> we started from."

---

## Do not say

- **Do not** claim we beat a published retrieval number. HERB publishes none — `citations`
  is never scored anywhere in its code. Say "we beat our BM25 baseline", and say on what
  subset.
- **Do not** call the alignment result state-of-the-art. The paper we built on does not
  hold up (the isolated gain from stable matching is +0.0197 F1, not +0.65) and we say so
  in the README. Claiming otherwise invites exactly the scrutiny that would find it.
- **Do not** show a number that is not in `results/`. Everything on screen must be
  reproducible from a committed config.
- **Do not** quote the content score as a headline result. It is generated AND judged by
  the same local 7B model, which is self-evaluation. `results/content.json` marks it
  `indicative_only`. Say "the content path works end to end at zero cost" — not "we
  score X on content".
- **Do not** say retrieval recall is 1.000 without saying which stage. Stage 1 (graph
  traversal) is 1.000; the routed set answers are built from is lower. The README
  reports both, and so should you.
