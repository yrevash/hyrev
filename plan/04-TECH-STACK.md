# Tech Stack

**Principle: use tools directly.** If we choose a database, we write its query language. No
ORMs, no wrapper frameworks, no abstraction layers we didn't need. Every dependency must earn
its place — a judge reading `pyproject.toml` should see a short list where each entry is
obviously load-bearing.

> **Status: revised 17 Aug 2026, Stage 2.** §1 and §4 are corrected against
> `context/hydradb-capabilities.md` (Brief A — measured against a live node on this machine),
> with two further corrections from Brief B §7.1. Changed lines are marked **[revised]**.

---

## 1. Decisions

| Layer | Choice | Why |
|---|---|---|
| Language (backend) | **Python 3.12 via `uv venv --python 3.12`** **[revised]** | The system `/usr/bin/python3` is **3.9.6**, not 3.14.4, and it has **no `neo4j` package**. Verified working: `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python neo4j` → `neo4j==6.2.0`. |
| Package manager | **uv** (at `~/.local/bin/uv`) | Fast, lockfile-based, reproducible for judges. |
| Graph database | **HydraDB via Docker, with MinIO** **[revised]** | The competition requires it. **`CLOUD_PROVIDER=local` is a trap** — see §4.7. Do not build from source; the HTTP path loads HERB in 24 s. |
| Index builder | **`graph-indexer`, mandatory** **[revised]** | Worth **8–15×** on our query shapes (23.85 s → 1.56 s; 3.01 s → 0.39 s) and **100×** on negative path existence. Without it the headline query sits at the 30 s deadline. |
| Graph client | **`neo4j` official Python driver over Bolt** *and* **plain HTTP/NDJSON** | HydraDB reports protocol **5.4**, agent `SlateDBGraph/0.1.0`. Write raw Cypher strings. **No OGM, no query builder.** **Bolt has no explicit transactions** (§4.6) — use NDJSON over HTTP for every multi-page read. |
| HTTP client | **stdlib `urllib`** (Brief A §5.3 is the reference implementation) | Three routes, Bearer token, one required header. `httpx` is optional sugar we do not need. |
| Ingest | **stdlib `json`** **[revised]** | HERB's `participants` / `user` / `reviews` are **native JSON** — measured `list` 321/321, `dict` 3562/3562, `list` 3562/3562. The old claim that they are stringified Python literals was wrong. **No `ast.literal_eval` anywhere in the ingest path.** |
| Numerics | **numpy** *(only if a scored aggregation needs it)* **[revised]** | Truth discovery is cut, so its main consumer is gone. Alignment scoring is stdlib + `rapidfuzz`. |
| String similarity | **`rapidfuzz`** | Jaro-Winkler / token Jaccard for the alignment name signal. 20 lines of use. |
| Groundedness (local, $0) | **MiniCheck-Flan-T5-Large** on MPS via `transformers` **— unvalidated** | 0.8B, 75.0 avg BAcc on LLM-AggreFact, versus gpt-4o's 75.9. **Nobody has run it on this machine yet** (Brief D §10.2). Confirm it loads before committing; fallback Vectara HHEM-2.1-Open (110M, <600 MB). |
| API server | **FastAPI + uvicorn** | Direct route handlers returning dicts. No dependency-injection ceremony. |
| Frontend | **Next.js (App Router) + TypeScript** | Judged on product completeness; a real UI is required. |
| Styling | **Tailwind** | No component library. ~6 screens. |
| Graph visualisation | **Cytoscape.js**, used directly | Renders the traversal path. No React wrapper. |
| Paid model | **one provider, one cheap model** | Only for the 238 `content` questions and the judge. **claude-haiku-4-5 + Batch API = $1.12** for all 238 (§5). |
| Evaluation | **plain Python** | Set comparison. No framework. |
| Tests | **pytest** | Assertions on real data, not mocks. |

---

## 2. Banned

Do not introduce these. If you think you need one, stop and make the case first.

| Banned | Why |
|---|---|
| **LangChain / LlamaIndex / Haystack** | Hides the retrieval logic, which *is* our contribution. A judge must be able to read exactly what we retrieve and why. |
| **Any ORM or OGM** (SQLAlchemy, neomodel, py2neo's OGM) | We write Cypher. The Cypher goes in the trace and on screen. |
| **A vector database** (Pinecone, Qdrant, Chroma, pgvector) | Our thesis is that similarity search is the wrong tool for this benchmark. Shipping one contradicts the submission. |
| **`scipy.optimize.linear_sum_assignment` / the Hungarian algorithm** **[new]** | Measured: maximising total weight drags low-scoring pairs into the assignment to fill it out — **0.832 → 0.687 F1** on identical input. "1-to-1 matching" reads like "solve the assignment problem"; it is not. Use greedy (which is bit-identical to Gale–Shapley here, 2227/2227). |
| **Any entity matcher / blocker / linkage model** (Splink, AnyMatch, Ditto, connected-components clustering) **[new]** | HERB has no entity-matching problem: 0 of 1,514 questions name a person, and 1053/1053 ground-truth eids are recoverable by field reads. A matcher here would over-merge 10 distinct "Hannah Taylor"s and score nothing. |
| **`ast.literal_eval` in the ingest path** **[new]** | The fields are native JSON. Using it hides a real parse error behind a working-looking call. |
| **pandas** in the ingest path | 38,600 dicts. A loop is clearer and faster. Fine in analysis scripts. |
| **A state-management library** (Redux, Zustand, MobX) | Six screens. `useState` and the URL. |
| **A React component library** (MUI, Chakra, AntD) | Weight without benefit at this size. |
| **An agent framework** (CrewAI, AutoGen, LangGraph) | Our pipeline is deterministic stages. Measured: adaptive routing is *negative* (+1.8 EM from **deleting** the router), self-verification is a regression (GPT-4 HotpotQA 49.0 → 43.0), debate loses to majority voting at matched cost (83.0 vs 88.2). |
| **`EXPLAIN` / `PROFILE` over the wire as a "free" check** **[new]** | They are silent no-ops that **execute the query** (2291 ms vs 2248 ms for the plain form). There is no remote plan inspection. |

---

## 3. Repository layout

```
hyrev/
├── README.md                  ← judged. setup, HydraDB usage, attribution, results
├── LICENSE                    ← MIT or Apache-2.0. Missing = disqualification
├── pyproject.toml             ← uv
├── justfile                   ← every command a judge needs, one word each
│
├── plan/                      ← this directory
│
├── src/hyrev/
│   ├── ingest/
│   │   ├── herb.py            parse HERB JSON → entities + typed edges
│   │   ├── ids.py             deterministic string→int id map, persisted
│   │   └── load.py            batched UNWIND writes (two-pass labels), then graph-indexer
│   ├── resolve/               ← keeps the name in code; it is EXTRACTION, not resolution
│   │   ├── actors.py          6 structured actor channels; unanchored eid regex
│   │   ├── channels.py        OWNS_CHANNEL from the creator notice (302/302)
│   │   ├── threads.py         IN_THREAD, DISCUSSES, COMMENTED_ON
│   │   ├── versions.py        SUPERSEDES chains, ordered by date
│   │   └── ablation.py        masked-label ER ablation — demo + regression test only
│   ├── align/
│   │   ├── induce.py          per-source field profiles (instance signals first)
│   │   ├── match.py           greedy 1-to-1 (layer a) + n:1 canonical layer (layer b)
│   │   └── sssom.py           emit SSSOM TSV with provenance and justification
│   ├── query/
│   │   ├── scope.py           question → slots + R(q). gazetteer, deterministic
│   │   ├── traverse.py        algo.MSpaths. interpolated lists. the core.
│   │   ├── answer.py          graph answers; LLM only for `content`
│   │   ├── abstain.py         E_typed == 0, with the one-step widening ladder
│   │   ├── verify.py          MiniCheck groundedness, local, $0
│   │   └── trace.py           trace records + the five invariants
│   ├── eval/
│   │   ├── retrieval.py       recall/precision/F1 vs citations   ($0, our own metric)
│   │   ├── answers.py         extraction-free F1                  ($0)
│   │   ├── abstention.py      classification on the 699           ($0)
│   │   ├── alignment.py       vs ERB's free gold field labels     ($0)
│   │   └── content.py         LLM judge for the 238               (the budget)
│   └── api/
│       └── main.py            FastAPI
│
├── web/                       Next.js
│   └── app/
│       ├── page.tsx           ask a question
│       ├── trace/[id]/        the why-trace
│       └── ontology/          graph explorer
│
├── data/                      gitignored. id_map.json, caches
└── results/                   COMMITTED. every eval run, with its config
```

`src/hyrev/truth/` is **deleted** — truth discovery is cut (`03-ARCHITECTURE.md` §7).
`results/` is committed deliberately: reproducible numbers with the config that produced them
are the difference between a claim and a result.

---

## 4. HydraDB — the operating manual

Authoritative source: **`context/hydradb-capabilities.md`**, measured against a live node on
this machine. `.research/repos/hydradb/cypher-compat.md` is correct as far as it goes but is
**incomplete** — everything in §4.2 below is missing from it.

### 4.1 Not supported — do not write these

- `IN`, `CONTAINS`, `ENDS WITH`, `IS NULL` / `IS NOT NULL`, `XOR`, `=~`, `exists()` in `WHERE`
- `RETURN *`; projections other than `<binding>.<property>` or an aggregate
- returning a path variable — `MATCH p = … RETURN p` is rejected; whole paths come only from `algo.*`
- `WITH` that aliases, filters, orders, or drops a binding — **pass-through only**
- undirected patterns; **more than one relationship type per pattern**
- unbounded variable-length traversal; the max must be an **integer literal** (`*1..$k` is rejected)
- `min` / `max` aggregates (only `count`, `sum`, `avg`, `collect`)
- `count(DISTINCT *)`, `DISTINCT` inside an aggregate argument
- `ON CREATE` / `ON MATCH` on `MERGE`; `CREATE UNIQUE`; `SET`/`REMOVE` on `id`
- variable-length relationships in `CREATE` / `MERGE`
- more than one statement per request
- `MATCH (n)` with only a `WHERE` equality (`node-only MATCH requires an id, label, or property predicate`)
- a label or non-id property on an **unnamed** node (`MATCH (:P)-[:R]->(b)`)

### 4.2 What `cypher-compat.md` does not tell you **[new]**

| Finding | Consequence |
|---|---|
| **Variable-length `MATCH` and `maxLen` are capped at 16** (`max_traversal_hops`), enforced at *admission* with HTTP **429**, not at parse | plan for ≤3 anyway; cost is ≈4× per hop |
| **A label on a node pattern disables the property index — 600×** | `MATCH (n:Artifact) WHERE n.key='x'` = **2.4 s**; `MATCH (n:Artifact {key:'x'})` = **3 ms**. Never put a label on a node you intend to reach through a property. Combining `STARTS WITH` with any other predicate also loses the fast seed. |
| **`ORDER BY` accepts any `<binding>.<property>`**, not just projected aliases | `RETURN n.id AS i ORDER BY n.score` works |
| **Property-to-property comparison and chained comparison work** | `WHERE n.a = n.b`, `WHERE 1 < n.a < 5` |
| **`EXPLAIN`/`PROFILE` over HTTP/Bolt silently execute the query** | `explain_opencypher_rows` is an in-process Rust API only. There is no free remote plan check. |
| **`UNWIND MATCH … RETURN` forbids node labels; the write form requires them** | read batch: no labels. write batch: exactly one label per endpoint. |
| **`UNWIND` vertex upsert accepts exactly one `SET` label** (Brief B §7.1, correcting Brief A §4.3/§5.3) | `SET n:Node, n:Artifact, n.key=…` → **400**. **Two passes:** one with the type label + properties, one with `SET n:Node` alone. |
| **Full relationship scans are impossible above 250k edges and `LIMIT` is not pushed down** | `MATCH (a)-[:LINK]->(b) RETURN a.id LIMIT 5` on 400k edges runs 30 s and fails. **Always anchor an expansion on a bound node.** There is no way to `count(*)` a relation type larger than 250k. |
| **A read producing > 100,000 rows is rejected outright, before paging** | add `LIMIT` or narrow the query; paging does not help |
| **Duplicate `CREATE` makes parallel relationships, which multiply path rows** | use `MERGE` for edges, or a fresh cell. Re-running an edge load doubles every path result. |
| **HTTP body over 1 MiB → 413 with a *plain-text* body**, not the JSON envelope | handle that error path separately |
| **HTTP cursor paging needs a stable `query_id`** | omit it and page two fails with `result cursor does not belong to this query request`. **Use NDJSON and sidestep it.** |
| **`timeout_ms` above the server ceiling is rejected, not clamped** | raise `GRAPH_MAX_QUERY_RUNTIME_MS` on the container instead |
| **500 responses hide the real error** — it is only in `docker logs` | always tail them |
| **Identifiers are `[A-Za-z0-9_.-]+`** | labels and property *names* with a space fail at write time; values are unconstrained |

Hard limits worth memorising: query text **1 MiB**; parameters and **`UNWIND` batch rows 1024**;
page size ≤ 4096; query runtime **30 s** (`GRAPH_MAX_QUERY_RUNTIME_MS`); cursor buffer **64 MiB**;
result rows **100,000**; intermediate rows **250,000**; scan edges 1,000,000.

### 4.3 Workarounds we rely on

| Want | Do |
|---|---|
| `WHERE x IN [...]` | `algo.MSpaths` with `sourceValues` / `targetValues` — **interpolated literal lists** |
| multi-type traversal | `algo.MSpaths` with `relTypes: [...]` — `MATCH` cannot |
| `max()` | `ORDER BY … DESC LIMIT 1`, or aggregate client-side |
| substring / host / path match | **precompute the key as a property at ingest time** (`Url.netloc`, `Url.path`, `PR.repo_org`, `Slack.doc_slug`) |
| multi-stage aggregation | do it in Python over returned rows |
| connected components / transitive closure | **not available, and not needed** — we never cluster |

### 4.4 Batched writes

```cypher
-- pass 1: type label + properties (exactly ONE SET label)
UNWIND $rows AS row
  MERGE (n {id: row.vertex})
  SET n:Person, n.eid = row.eid, n.name = row.name, n.role = row.role

-- pass 2: the shared :Node label, so one generic edge statement works for every type
UNWIND $rows AS row MERGE (n {id: row.vertex}) SET n:Node

-- edges: endpoints need exactly one label each; MERGE, not CREATE
UNWIND $rows AS row
  MATCH (s:Node {id: row.src}), (d:Node {id: row.dst})
  MERGE (s)-[r:AUTHORED {id: row.rid}]->(d)
```

Inline literal lists are rejected (`UNWIND batch input must be a parameter`). Batch **1024** —
2000 is rejected by admission control. `UNWIND` works only through the client transport
(Bolt/HTTP), never the in-process shard API.

**Measured throughput on this M3 (HTTP, batch 1024):** vertices ~50,000 rows/s single-writer,
**~90,000 rows/s** at 2+ writers (it plateaus at 2 — `max_concurrent_graph_writes = 1`, writes
serialise); edges **~6,600 rows/s** at 4 threads. The full HERB-shaped graph — 39,485 nodes and
166,667 edges across 10 typed relations — **loaded in 24 s** (2 s nodes, 22 s edges), 271 MB of
object store, 438 MB RSS.

### 4.5 Path procedures — the core of retrieval

`algo.SPpaths` (single source→target), `algo.SSpaths` (one source), `algo.MSpaths` (many
sources and targets, resolved server-side).

**The four rules that decide whether your query runs at all:**

1. **`sourceValues`, `targetValues`, `relTypes` cannot be parameters.** They must be inline
   literal lists of *string* literals, built by interpolation. `sourceValues: $products` →
   `composite parameter $products is only supported as an UNWIND input`. Integer values are
   rejected — the selector property must hold a String. **Scalars** (`sourceNode`, `targetNode`,
   `maxLen`, `pathCount`, `resultLimit`, `maxCost`, `relDirection`, `weightProp`, `costProp`)
   **do** accept `$params`.
2. **`pathCount: 0` = minimum-weight paths only; `pathCount: n` = best n *per source/target
   group*; the default is 1.** `pathCount: 1` returns literally one path. With `pathCount: 0`,
   raising `maxLen` adds **zero** artifacts and only costs time.
3. **`weightProp` changes the algorithm, not just the scoring** — from grouped multi-target BFS
   to per-pair DFS over every simple path. Exponential, bounded only by the 250k row limit.
4. **Weight is a sum over *relationship* properties, and lower ranks first.** Store `1/trust` or
   `-log(trust)`. Without `weightProp`/`costProp`, every `pathCost` is 0.0 and `RETURN pathCost`
   ranks nothing.

`YIELD` columns are `path`, `pathWeight`, `pathCost`; `RETURN` may name only yielded columns;
omitting `YIELD` is an error. Path objects are **heavy** (full property map per node) — a
4,510-row depth-2 result approached the 64 MiB cursor budget.

**The native-path result cache** returns byte-identical repeats at the same epoch in ~40 ms
whatever the original cost. **Benchmark with fresh value windows or you will report fantasy
numbers.**

### 4.6 Bolt

`neo4j://` and `bolt://` both connect; driver 6.2.0; protocol 5.4; auth `("neo4j", "<token>")`;
paths deserialise to `neo4j.graph.Path`; a 1024-row `UNWIND` takes 31–52 ms.

**`session.begin_transaction()`, `execute_read()` and `execute_write()` all fail** with
`explicit transactions are not supported; use auto-commit RUN queries`. **The standard driver
idiom does not work** — only `session.run(...)`.

### 4.7 Operations

- **Run with MinIO, not `CLOUD_PROVIDER=local`.** On `local`, once `graph-indexer` publishes a
  generation for a cell, **every subsequent write to that cell fails permanently** (HTTP 500;
  `PutMode::Update not yet implemented by LocalFileSystem`), and the indexer loses readiness
  after 3 failed cycles. Isolated with a controlled four-cell experiment. With MinIO: 0 cycle
  failures, 11 generations published, writes after indexing return 200. Recipe in
  `02-SETUP-AND-SOURCES.md` §3.
- **`RUST_MIN_STACK=33554432` and `--user "$(id -u):$(id -g)"` are both genuinely required.**
  The auth token must be ≥32 non-placeholder characters.
- **`GRAPH_CELLS` must contain `GRAPH_CELL_ID`** or the node refuses to start; adding a cell
  needs a restart.
- **`GRAPH_SPARSE_KERNEL=adjacency` is a capability downgrade, not a slower path** — a traversal
  that succeeds on the default `suitesparse` can fail outright. Never set it.
- Whole stack RSS on the HERB-shaped graph: graph-node 438 MB + indexer 70 MB + MinIO 534 MB ≈
  **1.0 GB**, plus 271 MB of object store.

---

## 5. Cost policy

| Stage | LLM | Budget |
|---|---|---|
| Ingest | none | $0 |
| Identity extraction | none | $0 |
| Ontology alignment — induce, score, select, emit | none | $0 (~60 s total) |
| Ontology alignment — adjudicate the uncertain band *(optional)* | ~240 calls | **< $0.02**; ceiling **< $0.10** |
| Traversal and abstention | none | $0 |
| Answer — person/pr/url/company (577 q) | none | $0 |
| Groundedness verification (238 q) | local MiniCheck on MPS | $0 |
| Answer — content (238 q) | 1 call each | **$1.12** (claude-haiku-4-5 + Batch) |
| Judge — content scoring (238 q) | 1 call each | **$0.61** (gpt-4o likert, official-equivalent) |

**Measured arithmetic (Brief D §7):** a full 1,514-question run end to end is **$1.73**; three
full re-runs during iteration bring it to **$6.92**; reserving a final leaderboard run at gpt-4o
generation gives an absolute worst case of **$12.33**. Roughly 8× headroom on the expected path.

**Rules:**
- The harness **refuses to make a paid call unless `--budget-usd` is passed** and the running
  `cost_usd` total is below it. Fail loud, never silently over budget.
- Compute and state the total cost before any loop that calls a paid API.
- Every trace records `llm_calls` and `cost_usd`, on the record that spent them.
- Dev iteration runs on a fixed subset with no paid model at all.
- The §7.2 token estimate (250 tokens/artifact mean, 30 artifacts) is an **estimate, not a
  measurement** — every dollar figure scales linearly with it. Count tokens on 20 real evidence
  bundles before the final run.
- If a stage seems to need an LLM, that is a design smell — escalate before spending.
