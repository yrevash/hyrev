# Tech Stack

**Principle: use tools directly.** If we choose a database, we write its query language. No ORMs, no wrapper frameworks, no abstraction layers we didn't need. Every dependency must earn its place — a judge reading `pyproject.toml` should see a short list where each entry is obviously load-bearing.

---

## 1. Decisions

| Layer | Choice | Why |
|---|---|---|
| Language (backend) | **Python 3.14** | Already installed. HERB/ERB harnesses are Python, so our numbers stay comparable. |
| Package manager | **uv** | Already installed. Fast, lockfile-based, reproducible for judges. |
| Graph database | **HydraDB** via Docker | The competition requires it. Run the published image; do not build from source (needs `libcypher-parser` + SuiteSparse GraphBLAS and disk we don't have). |
| Graph client | **`neo4j` official Python driver** over Bolt | HydraDB is Bolt 5.x compatible. Write raw Cypher strings. **No OGM, no query builder.** |
| Secondary graph access | **`httpx`** against HydraDB's HTTP API | For NDJSON streaming and anything Bolt handles awkwardly. Raw JSON, no client wrapper. |
| Ingest | **stdlib `json` + `ast.literal_eval`** | HERB's `participants`, `user`, `reviews` fields are stringified **Python** literals, not JSON. `json.loads` will fail on them. |
| Numerics | **numpy** | Truth discovery and stable matching only. Nothing else. |
| API server | **FastAPI + uvicorn** | Direct route handlers returning dicts. No dependency-injection ceremony. |
| Frontend | **Next.js (App Router) + TypeScript** | Judged on product completeness; a real UI is required. |
| Styling | **Tailwind** | No component library. We are building ~6 screens. |
| Graph visualisation | **Cytoscape.js**, used directly | Renders the traversal path. No React wrapper. |
| Local models (if needed) | **ollama** / **sentence-transformers** on MPS | Free. Embedding is a forward pass — minutes on an M3. Generation is not. |
| Paid model | **one provider, one cheap model** | Only for `content` questions and the judge. Budget $10–15 total. |
| Evaluation | **plain Python** | Set comparison. No framework. |
| Tests | **pytest** | Assertions on real data, not mocks. |

---

## 2. Banned

Do not introduce these. If you think you need one, stop and make the case first.

| Banned | Why |
|---|---|
| **LangChain / LlamaIndex / Haystack** | Hides the retrieval logic, which *is* our contribution. A judge must be able to read exactly what we retrieve and why. |
| **Any ORM or OGM** (SQLAlchemy, neomodel, py2neo's OGM) | We write Cypher. The Cypher goes in the trace and on screen. |
| **A vector database** (Pinecone, Qdrant, Chroma, pgvector) | Our thesis is that similarity search is the wrong tool for this benchmark. Shipping one contradicts the entire submission. |
| **pandas** in the ingest path | 38,600 dicts. A loop is clearer and faster. Fine in analysis scripts. |
| **A state-management library** (Redux, Zustand, MobX) | Six screens. `useState` and the URL. |
| **A React component library** (MUI, Chakra, AntD) | Weight without benefit at this size. |
| **An agent framework** (CrewAI, AutoGen, LangGraph) | Our pipeline is six deterministic stages. An agent loop adds nondeterminism, cost, and no measured gain. |
| **Docker Compose orchestration of our own services** | One database container plus two processes. `just` recipes or a shell script. |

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
│   │   ├── herb.py            parse HERB JSON → entities + edges
│   │   ├── ids.py             deterministic string→int id map, persisted
│   │   └── load.py            batched UNWIND writes into HydraDB
│   ├── resolve/
│   │   ├── channels.py        channel slug → eid, structurally
│   │   ├── transcripts.py     attendee name → eid via participant set
│   │   ├── versions.py        SUPERSEDES chains
│   │   └── ablation.py        string-only vs structural. the demo.
│   ├── align/
│   │   ├── stable.py          Gale–Shapley schema alignment
│   │   └── sssom.py           emit SSSOM mappings with provenance
│   ├── query/
│   │   ├── scope.py           question → slots, gazetteer, deterministic
│   │   ├── traverse.py        algo.MSpaths. the core.
│   │   ├── answer.py          graph answers; LLM only for `content`
│   │   ├── abstain.py         structural abstention rule
│   │   └── trace.py           trace records
│   ├── truth/
│   │   └── discovery.py       TruthFinder / JMLE over claim↔source
│   ├── eval/
│   │   ├── retrieval.py       recall/precision/F1 vs citations   ($0)
│   │   ├── answers.py         exact-set match                     ($0)
│   │   ├── abstention.py      classification on the 699           ($0)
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

`results/` is committed deliberately. Reproducible numbers with the config that produced them are the difference between a claim and a result.

---

## 4. Cypher rules — HydraDB is a narrow subset

Authoritative source: `.research/repos/hydradb/cypher-compat.md`. **Read it before writing a query.** It is enforced at parse time, so violations fail loudly rather than running slowly.

### Not supported — do not write these
- `IN`, `CONTAINS`, `ENDS WITH`, `IS NULL` in `WHERE`
- `RETURN *`; projections other than `<binding>.<property>` or an aggregate
- `WITH` that aliases, filters, orders, or drops a binding — it is **pass-through only**
- Undirected patterns; more than one relationship type per pattern
- Unbounded variable-length traversal (`*` or `*1..`) — the max is required
- `min` / `max` aggregates (only `count`, `sum`, `avg`, `collect`)
- `count(DISTINCT *)`, `DISTINCT` inside an aggregate argument
- `ON CREATE` / `ON MATCH` on `MERGE`; `CREATE UNIQUE`
- Variable-length relationships in `CREATE` / `MERGE`
- More than one statement per request

### Workarounds we rely on
| Want | Do |
|---|---|
| `WHERE x IN [...]` | `algo.MSpaths` with `sourceValues` / `targetValues` — it takes lists |
| multi-type traversal | `algo.MSpaths` with `relTypes: [...]` — `MATCH` cannot |
| `max()` | `ORDER BY ... DESC LIMIT 1` |
| substring match | precompute the key as a property at ingest time |
| multi-stage aggregation | do it in Python over returned rows |

### Batched writes
`UNWIND $rows AS row` with a **parameter** holding a list of maps. Inline literal lists are rejected. Vertex upsert must be `MERGE` on id then `SET` — folding properties into the `MERGE` pattern is rejected.

```cypher
UNWIND $rows AS row
  MERGE (n {id: row.vertex})
  SET n:Person, n.eid = row.eid, n.name = row.name, n.role = row.role
```

`UNWIND` batches only work through the **client transport** (Bolt/HTTP), not the in-process shard API.

### Path procedures — the core of retrieval
`algo.SPpaths` (single source→target), `algo.SSpaths` (one source), `algo.MSpaths` (many sources and targets, resolved server-side).

Config keys include `sourceNode`, `targetNode`, `sourceLabel`, `sourceProperty`, `sourceValues`, `targetLabel`, `targetProperty`, `targetValues`, `pairwise`, `relTypes`, `relDirection`, `maxLen`, `pathCount`, `resultLimit`, `fairRelationshipVariants`, and weight/cost properties with an optional max cost. Yields `path`, `pathWeight`, `pathCost`; `RETURN` may only name yielded columns.

`EXPLAIN` is available via the shard API as `explain_opencypher_rows` — a free way to validate a query before it touches data.

### Values
Properties are integers, floats, booleans, strings. **Node ids are non-negative integers.** Parameters are `$name`; a list-of-maps parameter is accepted only as `UNWIND` input.

---

## 5. Cost policy

| Stage | LLM | Budget |
|---|---|---|
| Ingest | none | $0 |
| Entity resolution | none | $0 |
| Ontology alignment | none | $0 |
| Traversal | none | $0 |
| Answer — person/pr/url/company (577 q) | none | $0 |
| Answer — content (238 q) | 1 call each | share of $10–15 |
| Judge — content scoring | 1 call each | share of $10–15 |

**Rules:**
- Compute and state the total cost before any loop that calls a paid API.
- Every trace records `llm_calls` and `cost_usd`.
- Dev iteration runs on a fixed subset with local models or no model at all.
- If a stage seems to need an LLM, that is a design smell — escalate before spending.
