# Setup, Repositories, and Source Material

Everything to clone, every paper to read, and the exact recipe to get HydraDB running.

---

## 1. Repositories to clone

Clone into `.research/repos/` (gitignored — **never commit these**, several are AGPL or NC-licensed).

```bash
mkdir -p .research/repos && cd .research/repos

# --- Core: the database and the two datasets ---
git clone --depth 1 https://github.com/hydra-db/hydradb.git                    #  5.4 MB  AGPL-3.0
git clone --depth 1 https://github.com/SalesforceAIResearch/HERB.git           #   32 MB  CC-BY-NC-4.0  ← primary dataset
git clone --depth 1 https://github.com/onyx-dot-app/EnterpriseRAG-Bench.git    #   25 MB  ← secondary, has eval harness + leaderboard

# --- Reference systems: learn from, do NOT depend on ---
git clone --depth 1 https://github.com/getzep/graphiti.git                     #   29 MB  temporal KG, bitemporal invalidation
git clone --depth 1 https://github.com/microsoft/graphrag.git                  #   31 MB  the baseline every judge knows
git clone --depth 1 https://github.com/moj-analytical-services/splink.git      #   55 MB  probabilistic record linkage
```

**Check `df -h` before cloning anything else.** Only ~12 GB free. Skip any repo over ~200 MB.

### Repos to evaluate and clone if worthwhile (research agents decide)

| Repo | Why | Search for |
|---|---|---|
| AnyMatch | Zero-shot entity matching with a **small** LM — fits our budget | `AnyMatch entity matching` (arXiv 2409.04073) |
| DeepSeek Harness | Plugin architecture + traceability; model for our answer harness | `deepseek harness` / `Cordis` framework |
| Agent-OM | LLM agents for ontology matching | arXiv 2312.00326 |
| sssom-py | SSSOM mapping format tooling | `linkml/sssom-py` |

---

## 2. Papers to read

Grouped by the pillar they inform. Research agents must read the actual papers, not summaries.

### The datasets (read these first — they define what we're scored on)
- **HERB** — "Benchmarking Deep Search over Heterogeneous Enterprise Data", Choubey et al. — https://arxiv.org/abs/2506.23139
  - The abstract contains our thesis: best agentic RAG = **32.96**, "retrieval is the main bottleneck".
- **EnterpriseRAG-Bench** — "A RAG Benchmark for Company Internal Knowledge" — https://arxiv.org/abs/2605.05253
  - ~500k docs across the nine sources named in the track brief. Has an eval harness and a public leaderboard.

### Entity resolution
- SMBench (2026) — no-code benchmarking of learning-based entity matching — https://www.sciencedirect.com/science/article/pii/S0306437926000256
- DeepBlocker — "Deep learning for blocking in entity matching: a design space exploration", VLDB 2021 — https://vldb.org/pvldb/vol14/p2459-thirumuruganathan.pdf
- **AnyMatch** — "Efficient Zero-Shot Entity Matching with a Small Language Model" — https://arxiv.org/pdf/2409.04073 ← most budget-relevant
- "Pre-Trained Embeddings for Entity Resolution: An Experimental Analysis", VLDB — https://dl.acm.org/doi/abs/10.14778/3598581.3598594
- UCL-Blocker (2026) — unsupervised contrastive learning for blocking
- "The Impact of Fine-Tuning on Entity Resolution" (2026)

> ⚠️ **Read `context/herb-data-analysis.md` §4 before doing any ER work.** In HERB, 530 employees share only 98 names — standard record-linkage on name fields will catastrophically over-merge. The ER literature above is necessary background but its default methods are *wrong* for this data.

### Ontology alignment ← our differentiator
- **"Open Ontologies: Tool-Augmented Ontology Engineering with Stable Matching Alignment"** — https://arxiv.org/html/2605.09184
  - Reports **stable 1-to-1 matching is the dominant factor**: OAEI Anatomy F1 **0.182 → 0.832** (P=0.963, R=0.733). Deterministic, cheap, no LLM. **Highest-priority read.**
- Agent-OM — "Leveraging LLM Agents for Ontology Matching" — https://arxiv.org/html/2312.00326v27
- "Large Language Models as Oracles for Ontology Alignment" — https://aclanthology.org/2026.eacl-long.110/ (top-2 in OAEI 2025 bio-ml)
- OAEI-LLM — hallucinations in ontology matching — https://arxiv.org/abs/2409.14038
- OAEI-LLM-T (TBox variant) — https://arxiv.org/pdf/2503.21813
- "Ontology matching with LLMs and prioritized depth-first search" — https://www.sciencedirect.com/science/article/pii/S1566253525003276
- **SSSOM** — the standard mapping format with provenance/justification metadata. Emitting SSSOM is a strong credibility signal.

### Truth discovery / conflict resolution
- **TruthFinder** — Yin, Han, Yu, SIGKDD 2007 — https://dl.acm.org/doi/10.1145/1281192.1281309
- "A Survey on Truth Discovery", ACM SIGKDD Explorations 2016 — https://dl.acm.org/doi/10.1145/2897350.2897352
- **JMLE / UTD** — "A Joint Maximum Likelihood Estimation Framework for Truth Discovery: A Unified Perspective", IEEE TKDE — https://dl.acm.org/doi/abs/10.1109/TKDE.2022.3173911 (proven consistency + convergence)
- "Crowdsourced Truth Discovery in the Presence of Hierarchies for Knowledge Fusion" — https://arxiv.org/pdf/1904.10217 (HERB has an explicit org hierarchy)
- "Truth Discovery via Exploiting Implications from Multi-Source Data", CIKM 2016 — https://dl.acm.org/doi/10.1145/2983323.2983791
- Dong et al., "Truth Discovery and Copying Detection in a Dynamic World" — source dependency; directly relevant because HERB has near-duplicate document generations

### Answer harness, multi-hop, abstention
- DeepSeek Harness (July 2026) — plugin architecture on the **Cordis** meta-framework, "spatiotemporal composability", replayable sessions, traceability. Find and read the source.
- Multi-hop QA: IRCoT, Self-Ask, ReAct — and honest evidence on which actually help on HotpotQA / MuSiQue / 2WikiMultihopQA
- Selective prediction / calibration / conformal prediction for QA
- NLI-based groundedness checking with small local models

---

## 3. Environment

### Verified present on the build machine
```
Apple M3, 8 cores, 16 GB RAM, ~12 GB free disk
Python 3.14.4   uv 0.6.7   node v25.5.0   pnpm 10.28.1   bun 1.3.9
docker 29.1.3   cargo/rustc 1.93.0   ollama 0.21.0 (no models pulled)
just: MISSING  →  cargo install just --locked   (only needed to build HydraDB from source)
```

### Running HydraDB — Docker path (recommended)

Do **not** build from source unless you must; the source build needs `libcypher-parser` and SuiteSparse GraphBLAS and eats disk we don't have.

```bash
mkdir -p hydradb-data/store hydradb-data/cache
printf '%s\n' 'local-development-token-32-bytes' > hydradb-data/auth-token

docker run --rm \
  --user "$(id -u):$(id -g)" \
  -p 7687:7687 -p 8443:8443 -p 9090:9090 \
  -v "$PWD/hydradb-data:/data" \
  -e CLOUD_PROVIDER=local \
  -e LOCAL_PATH=/data/store \
  -e GRAPH_NAMESPACE=default \
  -e GRAPH_ID=default \
  -e GRAPH_CELL_ID=cell-0 \
  -e GRAPH_CELLS=cell-0 \
  -e GRAPH_NODE_ID=node-0 \
  -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
  -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
  -e GRAPH_DATA_CACHE_DIR=/data/cache \
  -e GRAPH_AUTH_TOKEN_FILE=/data/auth-token \
  -e GRAPH_ALLOW_PLAINTEXT=true \
  -e RUST_MIN_STACK=33554432 \
  ghcr.io/hydra-db/hydradb:latest
```

The node holds the foreground and never returns — **that is it working, not hanging.** Run it in its own shell.

| Port | Purpose |
|---|---|
| 7687 | Bolt (Neo4j-driver compatible) |
| 8443 | HTTP JSON / NDJSON query API |
| 9090 | Admin: `/readyz`, `/metrics` |

### Verify it — a listening port is not proof, a round-tripped write is

```bash
TOKEN='local-development-token-32-bytes'

curl -sS http://127.0.0.1:8443/v1/graphs/default/query \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Graph-Namespace: default' \
  -H 'Content-Type: application/json' \
  --data '{"cell_id":"cell-0","query":"CREATE (a {id: 1})-[:FOLLOWS]->(b {id: 2})"}'

curl -sS http://127.0.0.1:8443/v1/graphs/default/query \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Graph-Namespace: default' \
  -H 'Content-Type: application/json' \
  --data '{"cell_id":"cell-0","query":"MATCH (a {id: 1})-[:FOLLOWS]->(b) RETURN b.id AS id"}'
```

Second call must return `{"type":"vertex_id","value":2}`.

### Known failure modes

| Symptom | Cause and fix |
|---|---|
| Answers `/readyz`, then aborts with "has overflowed its stack" on first query | `RUST_MIN_STACK` unset → export `33554432` |
| Container can't write its store | Missing `--user "$(id -u):$(id -g)"` — image runs as UID 10001, bind mount is host-owned |
| `invalid environment variable CLOUD_PROVIDER value 'null'` | Unset. `local` also requires `LOCAL_PATH` pointing at a directory that **already exists** |
| `curl: (7) Failed to connect` | Node isn't running; it holds the foreground |
| `no matching manifest for linux/arm64` | Tag predates multi-arch publishing; use a release after 0.1.0 |

### Docs inside the HydraDB repo — read these, they are authoritative

| File | Contents |
|---|---|
| `cypher-compat.md` | **Exactly** what Cypher parses and what is rejected. Read before writing a single query. |
| `architecture.md` | Storage model, query pipeline, index lifecycle, failure semantics |
| `AGENTS.md` | Repo conventions and failure modes for agents |
| `README.md` | Getting started, path procedures, consistency modes |
| `docs/runbooks/duration-histograms.md` | Required reading before building latency dashboards |

---

## 4. Datasets

### HERB — primary
```
.research/repos/HERB/
  data/metadata/employee.json          530 employees
  data/metadata/customers_data.json    120 customers
  data/metadata/salesforce_team.json   org hierarchy
  data/products/*.json                 30 products, ~850 KB–1.2 MB each
  code/                                rag.py, product_rag.py, long_context_eval.py,
                                       oracle_eval.py, evaluate.py, react.py
```
28.9 MB total, 38,600 artifacts, 1,514 questions. **Full analysis in `context/herb-data-analysis.md` — read it before writing ingestion code.**

`code/evaluate.py` defines how the paper scores answers. Read it early so our numbers are comparable.

### EnterpriseRAG-Bench — secondary
~500k documents across the nine sources in the track brief, 500 questions in ten categories, with an eval harness and leaderboard. **Do not attempt to index the full corpus** — 12 GB of disk will not survive it. Use it for the ontology-alignment story (nine heterogeneous schemas) and a capped subset.
