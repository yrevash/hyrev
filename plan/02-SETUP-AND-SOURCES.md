# Setup, Repositories, and Source Material

Everything to clone, every paper that mattered, and the exact recipe to get HydraDB running.

> **Status: revised 17 Aug 2026, Stage 2.** §3 was wrong in three ways and is corrected against
> `context/hydradb-capabilities.md`; §4's ERB figures were off by 200×. Changed items are marked
> **[revised]**.

---

## 1. Repositories

Cloned into `.research/repos/` (gitignored — **never commit these**, several are AGPL or
NC-licensed).

```bash
mkdir -p .research/repos && cd .research/repos

# --- Core: the database and the two datasets ---
git clone --depth 1 https://github.com/hydra-db/hydradb.git                    #  5.4 MB  AGPL-3.0
git clone --depth 1 https://github.com/SalesforceAIResearch/HERB.git           #   32 MB  CC-BY-NC-4.0  ← primary dataset
git clone --depth 1 https://github.com/onyx-dot-app/EnterpriseRAG-Bench.git    #  5.0 GB  ← secondary; alignment venue  [revised]

# --- Read during Stage 1 research; learn from, do NOT depend on ---
git clone --depth 1 https://github.com/Jantory/anymatch.git                    #  entity matching with a 124M model
git clone --depth 1 https://github.com/moj-analytical-services/splink.git      #   55 MB  probabilistic record linkage
git clone --depth 1 https://github.com/fabio-rovai/open-ontologies.git         #  396 MB  the stable-matching paper's code + OAEI data
git clone --depth 1 https://github.com/deepseek-ai/deepseek-harness.git        #   80 MB  MIT; trace patterns only
```

**[revised] Disk is not a constraint.** The plan previously said "~12 GB free, skip any repo
over ~200 MB". Actual: **362 GiB free** at Stage 2 (Brief A measured 375 GiB earlier the same
day; it drifts as repos are cloned — either way it is not binding). The HERB-shaped graph costs
**271 MB** of object store. **Clone what the work needs.**

Reference systems we did *not* need after all: `graphiti` and `graphrag` (nothing in the
research pointed at them), and `sssom-py` (emitting valid SSSOM TSV is 30 lines of
`csv.writer`; run its validator once if you want the stamp).

---

## 2. Source material that changed a decision

The full surveys live in `plan/context/`. This is the short list of things that actually moved
the design, with the verdict attached — read the brief, not just the paper.

### The datasets — read these first, they define what we are scored on
- **HERB** — "Benchmarking Deep Search over Heterogeneous Enterprise Data", Choubey et al. —
  https://arxiv.org/abs/2506.23139. Best agentic RAG = **32.96**; "retrieval is the main
  bottleneck". ⚠️ **32.96 is an *answer* score. HERB never scores retrieval** — see
  `context/herb-data-analysis.md` §8.1.
- **EnterpriseRAG-Bench** — https://arxiv.org/abs/2605.05253. Nine sources, 500 questions.
  ⚠️ Its `expected_doc_ids` are **median 1**; it cannot carry the retrieval thesis.
- `HERB/code/evaluate.py` — **read it before writing an eval**. Per-type metrics, two
  separately-scored files, no penalty for a wrong answer, and abstention scores 0 on the
  answerable set.

### Entity resolution — surveyed, then not built
`context/entity-resolution-sota.md` is a proper survey (SMBench, DeepBlocker, **Sparkly**,
Ditto, **AnyMatch**, Splink/Fellegi-Sunter, Bhattacharya & Getoor's collective ER, ReFinED).
**Its conclusion is that almost none of it applies**: HERB has a clean key (`eid_*`) in every
actor field, 0 of 1,514 questions name a person, and a name-based matcher would over-merge ten
distinct "Hannah Taylor"s. The two ideas worth carrying:
- **collective entity resolution (Bhattacharya & Getoor, ACM TKDD 2007)** — the correct name for
  attribute ∧ relational-membership ∧ type-constraint, which is what the ablation demonstrates;
- **Sparkly (PVLDB 2023)** — BM25 top-k beats every deep blocker on recall *and* runtime, which
  is the reason our baseline is BM25 and not an embedding index.

### Ontology alignment — our differentiator
- **"Open Ontologies: … Stable Matching Alignment"** — https://arxiv.org/abs/2605.09184.
  ⚠️ **The 0.182 → 0.832 headline does not survive scrutiny**; the isolated 1-to-1 gain is
  **+0.0197 F1** and its recall+ is 0.375. Reproduced independently — `context/ontology-alignment-sota.md` §0.
- **"Large Language Models as Oracles for Ontology Alignment"**, **EACL 2026** (not ACL) —
  https://aclanthology.org/2026.eacl-long.110/. **The design we copy:** adjudicate only the
  uncertain band; 259 calls decide OAEI Anatomy.
- **Valentine** (ICDE 2021) — schema matching for dataset discovery; pre-trained embeddings
  *underperformed* a Jaccard-Levenshtein baseline. The reason we do not reach for
  sentence-transformers.
- **OAEI-LLM-T** — https://arxiv.org/abs/2503.21813. The dominant LLM error is asserting
  equivalence where the truth is subsumption. Dictates our SSSOM predicate policy.
- **SSSOM** — Matentzoglu et al., *Database* 2022. `mapping_justification` is a closed
  vocabulary; `mapping_cardinality` has `n:1` for exactly our canonical layer.
- OAEI 2025 Anatomy results table — the honest context: LogMap, free and 15 years old, gets
  F1 0.881 in 8 seconds.

### Answer harness, multi-hop, abstention
- **DeepSeek Harness** (13 Aug 2026, MIT) — worth ~40 lines of influence on our trace schema
  and zero on our architecture: `sourceEventSeqs` provenance, "model-visible ⟺ logged" as a
  runtime invariant, `ignorable?: true` forward-compat, log-the-request-before-dispatch.
- **"Dissecting Agentic RAG"**, arXiv:2606.21553 — the controlled ablation: the whole agentic
  gain is +10.1 EM for **10.3× latency**, steps-2 → steps-5 is worth 0.3 EM, and **deleting the
  adaptive router beats the full pipeline** by +1.8 EM.
- **ReAct** (ICLR 2023) Table 1 — ReAct alone 27.4 EM, *below* plain CoT's 29.4; 23% of its
  errors are empty/uninformative search.
- **Huang et al., "LLMs Cannot Self-Correct Reasoning Yet"** (ICLR 2024) — self-correction is a
  measured regression; debate loses to self-consistency at matched cost.
- **AbstentionBench** (arXiv:2506.09038) — reasoning fine-tuning *degrades* abstention ~24%.
- **"Two Axes of LLM Abstention"** (arXiv:2607.08456) — output confidence AUROC 0.54–0.67 on
  answerability. The reason A2 forbids thresholds.
- **KG-Guard** (arXiv:2606.00328) — graph structure beats LLM judges at hallucination detection
  with zero LLM calls at detection time.
- **MiniCheck** (EMNLP 2024) — 0.8B, 75.0 avg BAcc, "GPT-4-level performance at 400× lower cost".

### Truth discovery — **cut, and the reading list with it** **[revised]**
TruthFinder, JMLE/UTD, the SIGKDD survey and the copying-detection line were on this list
because we expected HERB's document generations to contradict. **Stage 0.2 measured that they
do not**, and no HERB question is scored on resolving a conflict. Brief E was never run.
See `03-ARCHITECTURE.md` §7 for the evidence and for what survives (temporal supersession).

---

## 3. Environment

### Verified present on the build machine **[revised]**
```
Apple M3, 8 cores, 16 GB RAM, ~362 GiB free disk        ← NOT ~12 GB
/usr/bin/python3 is 3.9.6, with NO neo4j package        ← NOT 3.14.4
uv at ~/.local/bin/uv    node v25.5.0   pnpm 10.28.1   bun 1.3.9
docker 29.6.2   cargo/rustc 1.93.0   ollama 0.21.0 (no models pulled)

# working Python recipe, verified:
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python neo4j        # → neo4j==6.2.0
```

`just` is only needed to build HydraDB from source, which we do not do.

### Running HydraDB — Docker + **MinIO** **[revised]**

> **Do not use `CLOUD_PROVIDER=local`.** It works until `graph-indexer` runs, and then **every
> write to that cell fails permanently** (HTTP 500,
> `PutMode::Update not yet implemented by LocalFileSystem`); the indexer also loses readiness
> after 3 failed cycles. Reproduced with a controlled four-cell experiment. Reads keep working,
> so it fails in the most confusing possible way. MinIO fixes both: **0 indexer cycle failures,
> 11 generations published, writes after indexing return 200.**

```bash
docker network create hydranet
mkdir -p hydradb-data/cache hydradb-data/icache minio-data
printf '%s\n' 'local-development-token-32-bytes' > hydradb-data/auth-token

docker run -d --name minio --network hydranet -p 9000:9000 \
  -e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=minioadmin \
  -v "$PWD/minio-data:/data" quay.io/minio/minio:latest server /data

docker run --rm --network hydranet --entrypoint sh quay.io/minio/mc:latest -c \
  "mc alias set m http://minio:9000 minioadmin minioadmin && mc mb -p m/hydradb"

S3="-e CLOUD_PROVIDER=aws -e AWS_BUCKET=hydradb -e AWS_ENDPOINT=http://minio:9000
    -e AWS_REGION=us-east-1 -e AWS_ACCESS_KEY_ID=minioadmin
    -e AWS_SECRET_ACCESS_KEY=minioadmin -e AWS_ALLOW_HTTP=true"

docker run -d --name hydradb --network hydranet --user "$(id -u):$(id -g)" \
  -p 7687:7687 -p 8443:8443 -p 9090:9090 -v "$PWD/hydradb-data:/data" $S3 \
  -e GRAPH_NAMESPACE=default -e GRAPH_ID=default \
  -e GRAPH_CELL_ID=cell-0 -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
  -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
  -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
  -e GRAPH_DATA_CACHE_DIR=/data/cache -e GRAPH_AUTH_TOKEN_FILE=/data/auth-token \
  -e GRAPH_ALLOW_PLAINTEXT=true -e RUST_MIN_STACK=33554432 \
  -e GRAPH_MAX_QUERY_RUNTIME_MS=120000 \
  ghcr.io/hydra-db/hydradb:latest

# start AFTER ingest; it may then stay running
docker run -d --name hydradb-indexer --network hydranet --user "$(id -u):$(id -g)" \
  -v "$PWD/hydradb-data:/data" $S3 \
  -e GRAPH_NAMESPACE=default -e GRAPH_ID=default -e GRAPH_CELLS=cell-0 \
  -e GRAPH_DATA_CACHE_DIR=/data/icache -e GRAPH_INDEXER_INTERVAL_MS=5000 \
  -e RUST_MIN_STACK=33554432 \
  --entrypoint /usr/local/bin/graph-indexer ghcr.io/hydra-db/hydradb:latest
```

`latest` carries a real `linux/arm64` manifest (122 MB); no `--platform` flag needed. The auth
token must be ≥32 non-placeholder characters — `local-development-token-32-bytes` is exactly 32.
Whole stack ≈ **1.0 GB RSS** (node 438 MB + indexer 70 MB + MinIO 534 MB).

| Port | Purpose |
|---|---|
| 7687 | Bolt (Neo4j-driver compatible, protocol 5.4) |
| 8443 | HTTP JSON / NDJSON query API |
| 9090 | Admin: `/readyz`, `/metrics` |

### Verify it — a listening port is not proof, a round-tripped write is

```bash
TOKEN='local-development-token-32-bytes'

curl -sS http://127.0.0.1:8443/v1/graphs/default/query \
  -H "Authorization: Bearer $TOKEN" -H 'X-Graph-Namespace: default' \
  -H 'Content-Type: application/json' \
  --data '{"cell_id":"cell-0","query":"CREATE (a {id: 1})-[:FOLLOWS]->(b {id: 2})"}'

curl -sS http://127.0.0.1:8443/v1/graphs/default/query \
  -H "Authorization: Bearer $TOKEN" -H 'X-Graph-Namespace: default' \
  -H 'Content-Type: application/json' \
  --data '{"cell_id":"cell-0","query":"MATCH (a {id: 1})-[:FOLLOWS]->(b) RETURN b.id AS id"}'
```

Second call must return `{"type":"vertex_id","value":2}`. **Then verify the indexer separately —
the node being healthy tells you nothing about generations:**

```bash
docker logs hydradb-indexer 2>&1 | grep -c 'index generation published'   # want >= 1 per edge type
docker logs hydradb-indexer 2>&1 | grep -c 'index cycle failed'           # want 0
curl -s localhost:9090/metrics | grep graph_query_graphblas_artifact_snapshots
```

### Known failure modes

| Symptom | Cause and fix |
|---|---|
| Answers `/readyz`, then aborts with "has overflowed its stack" on first query | `RUST_MIN_STACK` unset → export `33554432` |
| Container can't write its store | Missing `--user "$(id -u):$(id -g)"` — image runs as UID 10001 |
| `invalid environment variable CLOUD_PROVIDER value 'null'` | Unset it. `local` also needs an **existing** `LOCAL_PATH` dir — but use MinIO instead |
| **HTTP 500 on every write after the indexer runs** | **`CLOUD_PROVIDER=local` cannot do conditional put — use MinIO** |
| **Indexer loses readiness after 3 cycles** | same cause |
| `client_query_batch_items … exceeds limit 1024` | `UNWIND` batch over 1024 rows |
| `result cursor does not belong to this query request` | `query_id` changed between pages — pin it, or use NDJSON |
| `client_query_runtime_ms … exceeds limit 30000` | `timeout_ms` above the ceiling is **rejected, not clamped** — raise `GRAPH_MAX_QUERY_RUNTIME_MS` |
| `composite parameter $x is only supported as an UNWIND input` | `sourceValues`/`targetValues`/`relTypes` must be interpolated literals |
| `curl: (7) Failed to connect` | Node isn't running |
| A query is inexplicably 600× slow | A label on a node pattern reached through a property. `04-TECH-STACK.md` §4.2 |

### Docs inside the HydraDB repo

| File | Contents |
|---|---|
| `cypher-compat.md` | What Cypher parses and what is rejected. **Correct but incomplete** — `04-TECH-STACK.md` §4.2 lists what it omits. |
| `architecture.md` | Storage model, query pipeline, index lifecycle, failure semantics |
| `AGENTS.md` | Repo conventions and failure modes for agents |
| `README.md` | Getting started, path procedures, consistency modes |
| ~~`docs/runbooks/duration-histograms.md`~~ | **[revised] Does not exist and never will.** The public repo tracks **zero** files under `docs/` (`git ls-files \| grep -c '^docs/'` → `0`); `README.md:451`, `README.md:492-495` and `AGENTS.md` all link into a tree that was stripped before publication, as do the MinIO harnesses referenced by `justfile:279-312`. Nearest real equivalents in-tree: **`src/core/histogram.rs`** (`DURATION_BUCKET_BOUNDS_US`) and **`grafana/`**. |

---

## 4. Datasets

### HERB — primary, and where the scored result comes from
```
.research/repos/HERB/
  data/metadata/employee.json          530 employees, 10 distinct roles
  data/metadata/customers_data.json    120 customers
  data/metadata/salesforce_team.json   org hierarchy
  data/products/*.json                 30 products, ~850 KB–1.2 MB each
  code/                                rag.py, product_rag.py, long_context_eval.py,
                                       oracle_eval.py, evaluate.py, react.py
```
28.9 MB total, 38,600 artifacts, 1,514 questions. **Full analysis in
`context/herb-data-analysis.md` — read it before writing ingestion code.**
`code/oracle_eval.py` is the perfect-retrieval ceiling experiment (gold citations → gpt-4o); it
defines our headroom and **has still not been run** (needs a key and spend).

### EnterpriseRAG-Bench — the alignment venue **[revised]**
**5.0 GB, 511,971 documents** across nine sources (confluence 5,189 · fireflies 10,173 ·
github 8,052 · gmail 121,390 · google_drive 25,108 · hubspot 15,017 · jira 6,120 · linear 35,308
· slack 285,605), 500 questions in ten categories, with an eval harness and a leaderboard.

The old warning that "12 GB of disk will not survive it" is **removed** — disk is 362 GiB and
the corpus is 5.0 GB. Use it for the ontology-alignment story (1,885 field names, a free gold
alignment in `title_field_name` / `content_field_names`, and Slack's body under six names) and,
if time appears, the 20 `conflicting_info` questions. **Do not use it for retrieval claims:
median 1 expected document, and only 68 of 500 questions span more than one source.**

⚠️ The released documents for the leaderboard are flat `.txt` files that discard the schema.
Aligning `generated_data/sources/*.json` is legitimate and reproducible, but any
leaderboard-comparable number must be produced from the `.txt` export.
