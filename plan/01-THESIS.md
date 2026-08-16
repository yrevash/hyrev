# Thesis — Why This Wins

## The one-sentence claim

> **HERB's questions are scoped set-retrieval and aggregation queries. The published bottleneck is retrieval recall. A graph walks to the complete evidence set; vector search cannot. We turn retrieval from a similarity problem into a traversal problem.**

Everything else follows from that.

---

## 1. The benchmark authors already told us what's broken

From the HERB abstract ([arXiv 2506.23139](https://arxiv.org/abs/2506.23139)):

> "even the best-performing agentic RAG methods achieve an average performance score of **32.96**... we highlight **retrieval as the main bottleneck**: existing methods struggle to conduct deep searches and retrieve all necessary evidence. Consequently, they often reason over partial context, leading to significant performance degradation."

We are not guessing where to compete. The authors published it.

## 2. The number that explains 32.96

Measured directly from the data (see `context/herb-data-analysis.md`):

```
citations per question:   min 11   median 52   max 683
```

A system must retrieve a **median of 52** supporting artifacts to answer one question. Vector RAG with top-k = 10–20 physically cannot. Better embeddings do not fix this — **the ceiling is structural, not semantic.** You cannot rank your way to 52 documents when you only return 20.

This is the crack in the benchmark, and it is a crack only a graph can get through.

## 3. Why traversal reaches 52 and similarity doesn't

Scope reduction, in three steps:

```
38,600 artifacts
   → ~1,287 per product          (30× reduction, exact, from the product edge)
   → release / channel / role scoping   (exact, from typed edges)
   → ~52 artifacts               (the citation set)
```

Vector search hunts 52 needles in a haystack of 38,600 and ranks by similarity. The graph *walks to them* by structure. Every hop is exact, not probabilistic.

## 4. The questions are database queries wearing a costume

| Question | What it actually is |
|---|---|
| "Find employee IDs of Product Managers who worked on the previous release of TrendForce" | `SELECT` over Person filtered by role, joined to Release, joined to Product |
| "Find the name of company that has the maximum number of resolved bugs in PitchForce" | `GROUP BY company ORDER BY count DESC LIMIT 1` |
| "links to the PRs for the NLP enhancements in SearchFlow that need to be merged" | filter PRs by product + topic + `merged = false` |

Ground truth is **exact sets** — 260 lists of `eid_*`, 347 other lists, 208 scalars. Not prose.

**Consequence: for `person`, `pr`, `url`, and `company` types — 577 of 815 answerable questions — the answer is a graph query result, not generated text.** No LLM in the answer path at all. That is simultaneously cheaper, faster, and *more correct* than generation, because a graph query cannot hallucinate an employee ID.

## 5. Abstention is provable, not guessed

699 of 1,514 questions (46%) are unanswerable by design. Look at what they ask:

```
"What are the unique features of TrendForce's competitor products?"
"Find employee IDs of team members who shared demos of TrendForce's competitor products?"
```

There are **no competitor product nodes in the ontology**. Scope resolution fails at step one. We abstain because the entity does not exist, and we can *show* that.

A vector store always returns its top-k. The generator sees plausible-looking context and invents an answer. We return "no supporting path exists" and render the empty traversal.

This is where the biggest single score delta lives, and it costs nothing to compute.

## 6. Entity resolution: the trap everyone else walks into

The hackathon brief says the hard part is *"deciding that 'Sam', '@soham' and 'S. Ratnaparkhi' are one person."* **In HERB the problem is inverted, and far nastier:**

```
530 employees  →  98 distinct names
first names: 10 in the entire company    last names: 10
"Hannah Taylor" = 10 different people.  "Charlie Brown" = 10.
524 of 530 employees (98.9%) share a name with someone else.
```

**Any team that resolves identity by name similarity — Splink on name fields, or an LLM asked "are these the same person" — will merge ten distinct people into one and never notice.** Their graph will be quietly, catastrophically wrong, and their numbers will look fine until a judge asks.

We resolve identity **structurally**: product team membership, channel ownership, thread co-occurrence, role. This is *collective entity resolution*, and it is the harder and correct technique.

The data hands us a natural experiment. Channels are named `bug-iansmith-TrendForce`, `develop-juliataylor-TrendForce`. Resolving `iansmith` → a specific `eid_*` is impossible from the string and trivial from the graph: intersect the name with TrendForce's team roster. **We will build the ablation that shows string matching failing and structure succeeding**, and put it in the demo. It is the most convincing 30 seconds available to us.

## 7. Conflict resolution has a concrete home

Each product carries three dated generations of the same five documents:

```
dprox_market_research_report_final     2025-02-23   ← previous release
latest_daix_market_research_report     2025-04-05
new_daix_market_research_report        2026-03-27   ← latest
```

These are the brief's "near duplicates and statements that flatly contradict each other." Resolution is **temporal supersession over a provenance graph**, not a model's opinion: later generation supersedes earlier, and every claim keeps its `ASSERTED_IN → Artifact → AUTHORED_BY → Person` chain with a timestamp.

> **Unverified.** We have confirmed the versioning structure exists. We have *not* yet confirmed that the document contents actually contradict each other. Phase 1 must check this and report honestly. If HERB's versions don't conflict, we demonstrate conflict handling on EnterpriseRAG-Bench instead and say so.

## 8. What we can measure for $0

| Metric | Method | Cost |
|---|---|---|
| Retrieval recall / precision / F1 | set comparison vs `citations` | $0 |
| Answer exact-set match (person, pr, url, company — 577 q) | set comparison vs `ground_truth` | $0 |
| Abstention accuracy (699 q) | binary classification | $0 |
| Content answer quality (238 q) | LLM judge | the $10–15 |

**~70% of the benchmark is evaluable with zero API spend.** We can iterate all day and only spend money at the end. And the metric we can measure most cheaply — retrieval recall — is precisely the one the paper says is the bottleneck.

## 9. Why HydraDB is load-bearing

Not decorative. Remove it and these die:

- **Multi-type traversal.** Plain `MATCH` accepts one relationship type. `algo.MSpaths` accepts `relTypes: [...]`, many sources, many targets, bounded depth, weights and costs — resolved server-side with no client fan-out. Our retrieval engine is built on the path procedures, so the database is doing the retrieval, not a Python loop.
- **Structural abstention.** "Does any path exist within k hops" is one procedure call.
- **Evidence ranking.** Weighted path cost ranks retrieved artifacts by how they connect, not by embedding distance.
- **Entity disambiguation.** Intersecting a name with a team roster is a traversal.

If a judge asks "what would you lose without HydraDB", the answer is: retrieval, abstention, ranking, and disambiguation. All four.

---

## The three demo moments

Fixed targets. Everything we build serves these.

1. **The 10 Hannah Taylors.** Show string matching collapsing ten people into one. Show the graph separating them by team. ~30 seconds, and it lands.
2. **The correct refusal.** Judge asks about competitor products. Every other demo hallucinates. Ours shows the traversal terminating with no path, and says so.
3. **The why-trace.** Every answer renders the path actually walked — question → scope → traversal → evidence → answer. Explainability is what enterprise buyers pay for, and the judges know it.

## What would make this lose

- No UI. A notebook loses to a worse system with a frontend.
- HydraDB reduced to a key-value store.
- Reporting a number we tuned on.
- Claiming ER works without the ablation to prove it.
