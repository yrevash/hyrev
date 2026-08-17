# HydraDB — Engineering Reference

Source of truth: `.research/repos/hydradb` @ `6a2fbb1`, plus a live node run on this
machine (Apple M3, 16 GB, macOS 25.5.0, Docker 29.6.2, image
`ghcr.io/hydra-db/hydradb:latest` digest `sha256:db78309a…`, `linux/arm64`, 122 MB).

Every timing below was measured today on that node against graphs I loaded. Where a
claim comes only from reading source it is marked **[source]**; where it comes from
running a query it is marked **[measured]**. Inferences are marked **[inference]**.

---

## 0. Verdict first — what is wrong with the plan

**The project thesis survives. Four specific things in the plan documents do not.**

### 0.1 The `sourceValues` cardinality ceiling — the question Stage 0 flagged as project-killing

**There is no cardinality cap.** `sourceValues`/`targetValues` are bounded only by the
**1 MB HTTP body limit** and the **30 s query deadline**, both configurable.
12,000 string values in one call parsed and executed in 623 ms **[measured]**.
683 sources × 683 targets — HERB's worst case — runs in **0.17 s at depth 2 and 1.6 s
at depth 3** with an index generation present **[measured]**.

**The architecture is not falsified. Do not escalate.**

The real ceiling is **depth**, not cardinality: cost grows ≈4× per hop.

### 0.2 `sourceValues` cannot be a parameter — `plan/03-ARCHITECTURE.md` §4 Stage 3 does not run

The plan's Stage-3 query is:

```cypher
CALL algo.MSpaths({ ..., sourceValues: $products, ... })
```

This is **rejected**:

```
400 {"error":{"code":"invalid_request","message":
  "ClientProtocol query is not supported yet: composite parameter $products is only supported as an UNWIND input"}}
```

`sourceValues`, `targetValues` and `relTypes` must be **inline literal lists of string
literals in the query text**. `src/query/path_procedure.rs:467-483` (`config_string_list`)
accepts only `ConfigValue::List` of `ConfigValue::String`; a `ConfigValue::Parameter`
falls to the error arm. Individual elements cannot be parameters either
(`sourceValues:[$v]` → `sourceValues must be a list of strings`) **[measured]**.
Integer values are also rejected — the selector property must hold a **String**.

Scalars (`sourceNode`, `targetNode`, `maxLen`, `pathCount`, `resultLimit`, `maxCost`,
`relDirection`, `weightProp`, `costProp`) **do** accept `$params` **[measured]**.

**Fix:** build the value list by string interpolation. Keep the total request body
under 1 MB (~12,000 forty-byte values).

### 0.3 `pathCount: $k` in that query returns one path, not an evidence set

`pathCount` semantics (`src/shard/path_procedure.rs:1476-1502`):

| `pathCount` | Behaviour |
|---|---|
| `0` | keep **only minimum-weight** paths per (source,target) group — for an unweighted graph, only the shortest ones |
| `n > 0` | keep the `n` best paths **per source/target group** (default `1`) |

The plan's `pathCount: 1` returns literally 1 row **[measured]**. Worse: with
`pathCount: 0`, raising `maxLen` from 1 → 3 adds **zero** new artifacts because only
minimum-hop paths survive; it only costs time. On the HERB-shaped graph, one product,
8 relTypes:

| maxLen | pathCount | time (no index) | time (indexed) | distinct artifacts |
|---|---|---|---|---|
| 1 | 0 | 0.23 s | 0.16 s | 1287 |
| 2 | 0 | 2.28 s | 0.19 s | 1287 |
| 3 | 0 | 3.01 s | 0.39 s | 1287 |
| 2 | 100000 | 1.99 s | 0.51 s | 1930 |
| 3 | 100000 | — | `client_cursor_buffer_bytes 67109142 > 64 MB` | — |

**[measured]**

**Fix:** for the product-scope step use `maxLen: 1, pathCount: 0` (0.16 s, exactly the
1287 artifacts the thesis predicts), or plain `MATCH` expansion (0.24 s, same set,
no path-object overhead). Use `MSpaths` where it is genuinely better — many-to-many
connectivity, ranking and abstention — not for "collect everything within k hops".

### 0.4 `plan/02-SETUP-AND-SOURCES.md` §3 is broken in three ways

1. **Disk is not 12 GB.** `df -h` today: **375 GiB free**. The stale figure has been
   driving bad decisions (skipping repos, "do not index the full corpus"). Disk is not
   a binding constraint. The HERB-shaped graph costs **271 MB** of object store
   **[measured]**.
2. **`docs/runbooks/duration-histograms.md` does not exist and never will.** The public
   repo tracks **zero** files under `docs/` (`git ls-files | grep -c '^docs/'` → `0`).
   `README.md:451`, `README.md:492-495` and `AGENTS.md` all link into a `docs/` tree
   that was stripped before publication. `scripts/minio_smoke.sh` and the other MinIO
   harnesses referenced by `justfile:279-312` are absent too. The nearest real
   equivalents in-tree: `src/core/histogram.rs` (`DURATION_BUCKET_BOUNDS_US`,
   `DURATION_BUCKET_COUNT`) and `grafana/`.
3. **`CLOUD_PROVIDER=local` is a trap.** See §7.2 — it works until `graph-indexer`
   runs, then every write to that cell fails permanently. Use MinIO.

The Docker recipe itself **does work verbatim** on this M3 — see §7.1 for the
round-tripped proof.

### 0.5 Two engine behaviours that will silently wreck the retrieval layer

- **A label on a node pattern disables the property index.**
  `MATCH (n:Artifact) WHERE n.key = 'x'` → **2.4 s**;
  `MATCH (n:Artifact {key:'x'})` → **3 ms**. 600×, reproducible **[measured]**.
- **Full relationship scans are impossible above 250k edges, and `LIMIT` is not pushed
  down.** `MATCH (a)-[:LINK]->(b) RETURN a.id LIMIT 5` on 400k edges runs for 30 s and
  then fails **[measured]**.

Everything else in `01-THESIS.md` §9 checks out. Section 9 below answers each
feasibility question with numbers.

---

## 1. Cypher subset

Parser: `src/query/opencypher.rs` (4605 lines), a lowering layer over
**libcypher-parser** (C, via FFI). Native path procedures use a separate hand-written
parser in `src/query/path_procedure.rs`. One statement per request
(`opencypher.rs:861`, `:1234`). Parsed statements are cached by exact query text
(`src/lib.rs:185-196`, cache bound `max_parsed_row_queries: 4096`,
`src/core/metrics.rs:156`).

### 1.1 `cypher-compat.md` claims, verified

Every row below was executed against a live node **[measured]**.

| `cypher-compat.md` says | Verdict | Actual server message |
|---|---|---|
| no `IN` | correct | `WHERE currently supports boolean combinations of property comparisons` |
| no `CONTAINS` | correct | same message |
| no `ENDS WITH` | correct | same message |
| no `IS NULL` | correct | same message (also `IS NOT NULL`) |
| `WITH` pass-through only | correct | `WITH aliases are not executable in Query engine` / `WITH currently supports only pass-through identifiers without DISTINCT, WHERE, ORDER BY, SKIP, or LIMIT` |
| one relationship type per pattern | correct | `relationship pattern must have exactly one type in Query engine` (also for `-->` with no type) |
| directed only | correct | `undirected relationships are not executable in Query engine` |
| bounded var-length only | correct | `unbounded variable-length MATCH requires an explicit max hop` |
| no `min`/`max` | correct, **but the message is generic** | `RETURN currently supports <binding>.<property> or count(*)` — `min`/`max` are not recognised as aggregates at all (`opencypher.rs:2876-2888`) |
| `STARTS WITH` takes a literal or parameter | correct | a non-string parameter gives `STARTS WITH requires a string literal or parameter` |

### 1.2 What `cypher-compat.md` misses

| Finding | Evidence |
|---|---|
| **Variable-length `MATCH` is capped at `max_traversal_hops` = 16**, enforced at *admission*, not parse. `*1..20` → HTTP **429** `cypher_match_reachable rejected by admission control: actual 20 exceeds limit 16`. `src/shard/query.rs:5414`. Not mentioned anywhere in the doc. | **[measured]** |
| **The var-length maximum must be an integer literal.** `*1..$k` → `unbounded variable-length MATCH requires an explicit max hop`, because `lower_hop_range` calls `integer_u8` with an *empty* parameter map (`opencypher.rs:3259-3277`, `:3545-3548`). Literal max is a `u8`, so ≤255 syntactically and ≤16 at admission. | **[measured]** |
| **`ORDER BY` accepts any `<binding>.<property>`, not just projected aliases.** `RETURN n.id AS i ORDER BY n.score` works. `lower_sort_expression` (`opencypher.rs:2701-2719`) accepts `count(*)`, `<binding>.id`, `<binding>.<property>`, or a bare identifier (alias). Only under `RETURN DISTINCT` must the sort key be projected (`opencypher.rs:2649-2663`). | **[measured]** |
| **Property-to-property comparison works.** `WHERE n.a = n.b` parses and runs. | **[measured]** |
| **Chained comparison works.** `WHERE 1 < n.a < 5` lowers to an `AND` chain (`opencypher.rs:2726-2748`). | **[measured]** |
| **Path variables parse but cannot be returned.** `MATCH p = (a)-[:R]->(b) RETURN p` → `RETURN currently supports <binding>.<property> or count(*)`. Whole paths come only from `algo.*`. | **[measured]** |
| **`MATCH (n)` with only a `WHERE` equality is rejected**: `node-only MATCH requires an id, label, or property predicate` (`src/shard/query.rs:3572`). But `MATCH (n) WHERE n.key STARTS WITH 'x'` is accepted, and is the **fast** form. | **[measured]** |
| **An unnamed node cannot carry a label or non-id property**: `MATCH (:P)-[:R]->(b)` → `node labels and non-id properties require a named node` (`opencypher.rs:3305-3309`). | **[measured]** |
| **`EXPLAIN` and `PROFILE` over HTTP/Bolt are silent no-ops that execute the query.** `EXPLAIN MATCH (n:Artifact) WHERE n.key='…' RETURN n.id` took 2291 ms and returned data rows, identical to the plain query (2248 ms). `cypher-compat.md:272-278` says `EXPLAIN` is available "through the shard API as `explain_opencypher_rows`" — that is an in-process Rust API only. **Never use `EXPLAIN` over the wire believing it is free.** | **[measured]** |
| **`XOR`, `=~`, `exists()` rejected** with the generic `WHERE` message. | **[measured]** |
| **`UNWIND MATCH … RETURN` cannot carry node labels**: `UNWIND batch node patterns do not support labels`. The write batch form *requires* labels; the read batch form *forbids* them. | **[measured]** |
| **`UNWIND` vertex upsert requires exactly one `SET` label.** `UNWIND $rows AS row MERGE (n {id: row.vertex}) SET n.k = row.k` → `UNWIND vertex upsert requires exactly one SET label`. You must write `SET n:Label, n.k = row.k`. | **[measured]** |

### 1.3 Supported forms (all verified running)

```cypher
-- reads
MATCH (n:Artifact {key: 'art0000005'}) RETURN n.id AS i          -- indexed, 3 ms
MATCH (n)  WHERE n.key STARTS WITH 'art00'  RETURN n.id AS i     -- indexed, 4-23 ms
MATCH (a {id: 4000007})<-[:ABOUT_PRODUCT]-(b) RETURN b.id AS i   -- bound expand, 0.24 s / 1287 rows
MATCH (u {id: 1})-[:LINK*1..3]->(v) WHERE v.id = 2 RETURN v.id AS i LIMIT 1
MATCH (n:P) RETURN n.tag AS t, count(*) AS c ORDER BY c DESC SKIP 1 LIMIT $k
MATCH (a {id:1}) OPTIONAL MATCH (a)-[:R]->(b) RETURN a.id, b.id
MATCH (a {id:1}) RETURN a.id AS i UNION ALL MATCH (b {id:2}) RETURN b.id AS i
MATCH (a {id:1})-[:R]->(b) WITH a, b RETURN b.id                 -- every binding, bare, no alias
```

### 1.4 Property value types

`VertexPropertyValue` (`src/core/model.rs:141-147`): `Integer(u64)`,
`SignedInteger(i64)`, `Bool`, `Float(f64)`, `String`. No lists, no maps, no temporal
types, no null. Literal lowering: `opencypher.rs:3350-3429`. Unary `+`/`-` apply to
numbers only. Over HTTP a JSON number becomes `Integer` if it fits `u64`, else
`SignedInteger`, else a finite `Float` (`src/client/http.rs:641-664`).

**String comparison is byte-wise on the UTF-8 bytes.** The index key encoding is
`s{hex(utf8)}` (`src/codec.rs:513`), so lexicographic order on the encoded key equals
byte order on the string. Integers sort as `i{value:020}`, floats as sortable bits,
signed integers sign-flipped — so range predicates are order-correct across types
(`src/codec.rs:504-515`).

**Identifier charset:** cell ids, edge types, labels and property *names* must match
`[A-Za-z0-9_.-]+` and be non-empty (`validate_component`, `src/codec.rs:183-195`).
Property *values* are unconstrained. A label or property name with a space is rejected
with `InvalidKeyComponent`.

---

## 2. Node identity and limits

- **`pub type VertexId = u64;`** (`src/lib.rs:160`). Range `0 .. 2^64-1`.
- Node ids come only from the `id` property and must be a **non-negative integer
  literal or `$param`** (`opencypher.rs:3431-3455`). `MATCH (n {id:'x'})` and
  `MATCH (n {id:-1})` both → `node id property must be an integer` **[measured]**.
- `id` cannot be `SET` or `REMOVE`d (`opencypher.rs:2512`, `:2569`).
- **Labels** are a `BTreeSet<String>` per node (`src/core/model.rs:233`), stored as one
  key per (label, vertex): `cell/{cell}/vlabel/{label}/{vertex:020}` (`src/keys.rs:195`).
  Many labels per node are allowed. `MATCH (n:A:B)` works but plans as a single label
  scan and was **2154 ms vs 1.8 ms** for the selective label alone **[measured]** —
  prefer the selective label.
- **Properties are schemaless.** `BTreeMap<String, VertexPropertyValue>`. Every property
  write also writes an index entry
  `cell/{cell}/vprop_idx/{property}/{encoded}/{vertex:020}` (`src/keys.rs:204-211`,
  written at `src/shard/write.rs:5475`, `:5499`). **There is no declared-index step.**

### `GraphLimits` — every field and default

`src/core/config.rs:17-58`. **The plan's assumption that this struct carries
`max property size`, `max properties per node`, `max labels` is wrong — those fields do
not exist**, and I found no enforcement of them anywhere in `src/`.

| Field | Default | Env override | Meaning / observed error |
|---|---|---|---|
| `max_bulk_import_edges` | `1_000_000` | — | in-process `bulk_import_edges` batch only |
| `max_artifact_source_epochs` | `10_000_000` | — | indexer artifact source span |
| `max_traversal_hops` | `16` | — | caps `maxLen` **and** var-length `MATCH`; `native_path_max_len` / `cypher_match_reachable` |
| `max_artifact_build_edges` | `10_000_000` | — | indexer generation size |
| `max_query_result_vertices` | `100_000` | — | `query_result_rows`; also caps `pathCount` and `resultLimit` |
| `max_query_intermediate_rows` | `250_000` | — | `cypher_edge_rows`, `native_path_candidates`, `native_path_parallel_candidates`, `native_path_frontier_paths`, `native_path_vertices` |
| `max_query_index_candidates` | `250_000` | — | `cypher_vertex_property_index_candidates`, `native_path_selector_candidates` |
| `max_query_scan_edges` | `1_000_000` | `GRAPH_MAX_QUERY_SCAN_EDGES` | `native_path_edges` |
| `max_query_runtime_ms` | `Some(30_000)` | `GRAPH_MAX_QUERY_RUNTIME_MS` | per-request deadline |
| `max_wal_tail_files` | `4_096` | — | WAL-tail walk before falling back to snapshot adjacency |

Only two of these are settable on the container. `GRAPH_MAX_QUERY_RUNTIME_MS=120000`
verified working — the same query then ran 75 s before hitting a row limit **[measured]**.

### Client / transport limits

`src/client/service.rs:36-42`, `src/client/http.rs:33-34`, `src/bin/graph_node/config.rs`.

| Limit | Default | Env | Error operation |
|---|---|---|---|
| query text bytes | 1 MiB | — | `client_query_bytes` |
| parameters **and UNWIND batch rows** | 1024 | — | `client_query_parameters` / `client_query_batch_items` |
| page size | 4096 | — | `client_query_page_size` |
| default page size (graph-node) | 1024 | `GRAPH_DEFAULT_PAGE_SIZE` | — |
| query runtime | 30 s | `GRAPH_MAX_QUERY_RUNTIME_MS` | `client_query_runtime_ms` (a larger `timeout_ms` is rejected, not clamped) |
| server cursors | 1024 | `GRAPH_MAX_SERVER_CURSORS` | — |
| cursor buffer bytes | 64 MiB | `GRAPH_MAX_CURSOR_BUFFER_BYTES` | `client_cursor_buffer_bytes` |
| cursor TTL | 60 s | `GRAPH_CURSOR_TTL_MS` | — |
| concurrent queries | 256 | `GRAPH_MAX_CONCURRENT_QUERIES` | — |
| HTTP body bytes | 1 MiB | — | HTTP **413**, plain-text body, **not** the JSON envelope |
| native-path page cursors | 1024 / 64 MiB / 60 s | — | `src/shard/path_procedure.rs:18-20` |

---

## 3. Path procedures

### 3.1 The two files

- `src/query/path_procedure.rs` (925 lines) — **parse and validate**. Its own
  lexer/parser (`Token`, `Parser`, `lex`), independent of libcypher-parser. Produces
  `NativePathProcedure`. Entry: `parse_native_path_procedure` (`:90`), dispatched when
  the query starts with `CALL algo.` (`is_native_path_procedure`, `:79`).
- `src/shard/path_procedure.rs` (1684 lines) — **execute**. `impl GraphShard`.
  `execute_native_path_rows_page` (`:62`) → `execute_native_path_rows_inner` (`:270`).

They are strictly parse → execute; the query-side struct is the only interface.

### 3.2 Execution pipeline (`execute_native_path_rows_inner`)

1. Budget + admission: `pathCount ≤ 100_000`, `resultLimit ≤ 100_000` (`:282-300`).
2. Pin one SlateDB snapshot; reject if it moved (`SnapshotAhead`, `:304-311`).
3. **Result cache** keyed on `(scope, cell_id, format!("{procedure:?}"), read_epoch,
   max_result_bytes)` (`:312-330`). Repeats of a byte-identical call at the same epoch
   return in **~40 ms regardless of original cost** **[measured]**. Any write
   invalidates it (new epoch).
4. Topology per relType: compiled GraphBLAS matrix + WAL overlay if a generation
   exists, else raw storage adjacency (`native_path_topologies`, `:708-751`).
5. Selector resolution: one property-index prefix scan per value, 16-way concurrent,
   metadata hydrated in batches of 256, then filtered on `label ∈ labels` **and**
   `properties[property] == value` (`resolve_native_path_selector`, `:591-659`).
6. **Reverse target pruning**: BFS backwards from all targets to `maxLen`, producing the
   `target_relevant` set that forward expansion is restricted to
   (`native_path_target_relevant_vertices`, `:833-884`). This is what makes many-to-many
   affordable.
7. Shared bounded adjacency over all sources (`native_path_adjacency`, `:753-831`).
8. Enumerate — **and this is the branch that matters**:
   - **unweighted** (no `weightProp`, no `costProp`, no `maxCost`) → grouped
     multi-target BFS, one pass for all targets
     (`enumerate_unweighted_candidate_paths_to_targets`, `:1316`).
   - **weighted** → per-(source,target) **depth-first enumeration of every simple path**
     (`enumerate_candidate_paths_from`, `:1416`). Exponential, bounded only by
     `max_query_intermediate_rows`. **Adding `weightProp` changes the algorithm, not
     just the scoring.**
9. Expand parallel relationships (cartesian product over concrete relationships per
   structural edge, `:998-1065`).
10. Score, select, hydrate, page.

### 3.3 Config keys — complete

Source of truth `src/query/path_procedure.rs:104-229`. Unknown keys →
`unknown native path option {key}`. Duplicate keys → `duplicate native path option {key}`.

| Key | Type | Param? | Default | Applies to | Semantics |
|---|---|---|---|---|---|
| `sourceNode` | int | **yes** | — | SP, SS | required; must be a non-negative `u64` |
| `targetNode` | int | **yes** | — | SP | required for SP; rejected on SS/MS |
| `sourceLabel` | string literal | no | — | MS | required with `sourceValues` |
| `sourceProperty` | string literal | no | — | MS | required with `sourceValues` |
| `sourceValues` | **literal list of string literals** | **no** | — | MS | required; must be non-empty and contain no empty strings; **no documented cap** |
| `targetLabel` | string literal | no | `sourceLabel` | MS | requires `targetValues` |
| `targetProperty` | string literal | no | `sourceProperty` | MS | requires `targetValues` |
| `targetValues` | **literal list of string literals** | **no** | none | MS | optional; absent ⇒ single-source semantics per source |
| `relTypes` | **literal list of string literals** | **no** | — | all | required, non-empty; each validated as an identifier; multiple types are unioned |
| `relDirection` | string | **yes** | `'outgoing'` | all | `'incoming'` \| `'outgoing'` \| `'both'`; anything else → `relDirection must be 'incoming', 'outgoing', or 'both'` |
| `maxLen` | int | **yes** | `max_traversal_hops` (16) | all | `> 16` → `native_path_max_len` admission rejection (429) |
| `pathCount` | int | **yes** | `1` | all | `0` = all minimum-weight; `n` = best `n` **per source/target group**; `> 100_000` → `native_path_count` rejection |
| `resultLimit` | int | **yes** | `max_query_result_vertices` (100 000) | all | global row cap; `0` → `resultLimit must be greater than zero`; `> 100_000` → `native_path_result_limit` rejection |
| `weightProp` | string | **yes** | none | all | **relationship** property; missing ⇒ 1.0 per edge |
| `costProp` | string | **yes** | none | all | **relationship** property; missing ⇒ 0.0 per edge |
| `maxCost` | number | **yes** | none | all | must be finite and ≥ 0; filters `pathCost ≤ maxCost` |
| `pairwise` | bare `true`/`false` | no | `false` | MS | requires `targetValues`; emits only `source < target` |
| `fairRelationshipVariants` | bare `true`/`false` | no | `false` | MS | requires `pairwise` **and** no weight/cost/maxCost |

`null` is accepted for any key and treated as absent (`:370`, `:453`, …).

`YIELD` columns: `path`, `pathWeight`, `pathCost` — case-insensitive, no duplicates.
`RETURN` may name only yielded columns. Omitting `YIELD` → `expected YIELD, found RETURN`.

### 3.4 Weight and cost — exact computation

`score_native_paths`, `src/shard/path_procedure.rs:1067-1102`:

```
weight = Σ_edges ( weightProp ? numeric(rel.properties[weightProp], default 1.0) : 1.0 )
cost   = Σ_edges ( costProp   ? numeric(rel.properties[costProp],   default 0.0) : 0.0 )
```

`numeric_property` (`:1539-1546`) reads `Integer`, `SignedInteger`, `Float` from
**`EdgeMetadata` — relationship properties only**. Node properties are never read.
A string or bool property silently yields the default.

Unweighted paths get `weight = edge count` (`:1288`, `:1389`).

**Ordering is ascending by weight, then cost, then hop count, then node ids, then edges**
(`select_native_paths`, `:1484-1491`). **Lower weight wins.** To rank by *trust* you must
store an inverted quantity — `1/trust` or `-log(trust)` — as the relationship property.
Verified: weights returned `1, 2, 3, 3, 4` in that order **[measured]**.

`maxCost` filters *after* scoring, dropping non-finite results (`:1477-1483`).
Verified: `maxCost:2` returned only costs `1, 2` **[measured]**.

### 3.5 `pathCount` vs `resultLimit`

- `pathCount` is **per source/target group** and truncates *sorted* candidates.
  30 sources × `pathCount:1000` produced 30 000 rows **[measured]**.
- `resultLimit` is the **global** row cap; the enumeration loop breaks out entirely
  when `rows.len() >= result_limit` (`:486-488`).
- `fairRelationshipVariants` divides `resultLimit` evenly across structural paths so one
  dense pair cannot eat the budget (`:492-527`, `fair_relationship_variant_candidates`
  `:1504`).

### 3.6 The `path` object

`QueryPath { nodes: Vec<QueryPathNode>, relationships: Vec<QueryPathRelationship> }`.
Over HTTP **[measured]**:

```json
{"type":"path","value":{
  "nodes":[{"id":10000000,"labels":["Artifact"],
            "properties":{"key":{"String":"art0000000"},"score":{"Float":0.5}}}],
  "relationships":[{"id":1040,"edge_type":"LINK","src":10000000,"dst":10000001,
                    "properties":{"id":{"Integer":500000000},"w":{"Integer":1}}}]}}
```

Property values are **externally tagged** (`{"String": …}`, `{"Integer": …}`,
`{"Float": …}`, `{"Bool": …}`, `{"SignedInteger": …}`) — different from the
`{"type":…,"value":…}` shape used for scalar columns. `relationships[].id` is
`null` for a structural edge with no relationship record.

Over Bolt the driver materialises a real `neo4j.graph.Path` **[measured]**.

**Paths are heavy.** Every node carries its full property map. A 4510-row result at
depth 2 already pushed the cursor buffer near 64 MB; depth 3 exceeded it
(`client_cursor_buffer_bytes 67109142 exceeds limit 67108864`) **[measured]**.
Project only what you need and page aggressively.

### 3.7 GraphBLAS vs the Rust kernel, and the cost model

Three kernels (`src/sparse_kernel/mod.rs:1-77`):

| # | Kernel | `GRAPH_SPARSE_KERNEL` | Representation | Extra capability |
|---|---|---|---|---|
| 1 | Adjacency BFS | `adjacency` | `BTreeMap<VertexId, BTreeSet<VertexId>>` | none |
| 2 | Compact CSC BFS | `compact` | flat `u32`/`u64` CSC + bitmap | count/window pushdown, `contains_edge` |
| 3 | SuiteSparse GraphBLAS | `suitesparse` (**default**) | `GrB_Matrix`, masked `GrB_mxv` | as 2, plus fused expand+exclude |

`AGENTS.md:427-434`: `adjacency` is a **capability downgrade**, not merely slower —
a traversal that succeeds on `suitesparse` can fail outright on `adjacency`.
SuiteSparse is always linked (`#[link(name="graphblas")]`), never a Cargo feature.
It keeps up to four replicas of hot matrices, budgeted by
`GRAPH_MAX_GRAPHBLAS_BYTES` (default 128 MB).

**Kernels 2 and 3 only engage when a compiled matrix artifact exists**, i.e. when
`graph-indexer` has published a CSC generation for that edge type
(`native_path_topologies`, `src/shard/path_procedure.rs:718-744`). Without one,
`PathTopologySource::Storage` — raw prefix scans.

Measured effect of publishing generations, HERB-shaped graph
(39 485 nodes / 166 667 edges / 10 relation types), cold cache, fresh value windows:

| Query | no generation | with generation | speedup |
|---|---|---|---|
| MSpaths 50 people → 683 artifacts, 4 relTypes, `maxLen:3, pathCount:0` | **23.85 s** | **1.56 s** | 15× |
| MSpaths 1 product, 8 relTypes, `maxLen:3, pathCount:0` | 3.01 s | **0.39 s** | 8× |
| MSpaths 1 product, 8 relTypes, `maxLen:2, pathCount:0` | 2.28 s | **0.19 s** | 12× |
| SPpaths negative existence, `maxLen:6`, 105k nodes / 420k edges | 1.377 s | **0.012 s** | 100× |

**[measured]**

**`graph-indexer` is not optional for this project.** Without it the headline query sits
at the 30 s deadline; with it, sub-2 s.

Cost model, empirically: **≈4× per hop** (the graph's branching factor), linear in
`|relTypes|` (each type is scanned separately per frontier vertex,
`native_path_successors`, `:886-996`), and **sub-linear in `|sourceValues|`** because
adjacency, topology and target pruning are shared across sources.

---

## 4. Ingest

### 4.1 Measured throughput on this M3 (HTTP, `UNWIND`, batch = 1024)

| Operation | Threads | Rate |
|---|---|---|
| vertex `MERGE … SET` | 1 | ~50 000 rows/s |
| vertex `MERGE … SET` | 2–8 | **~90 000 rows/s** (plateaus at 2) |
| edge `UNWIND MATCH … CREATE` | 4 | **~6 600 rows/s** |

Batch-size sweep, single writer, 1024-row cap enforced by the server:

| batch | latency | rate |
|---|---|---|
| 1 | 31.9 ms | 31/s |
| 100 | 11.5 ms | 8 672/s |
| 500 | 15.1 ms | 33 141/s |
| **1024** | ~20 ms | **~50 000/s** |
| 2000 | — | `client_query_batch_items rejected by admission control: actual 2000 exceeds limit 1024` |

**[measured]**

**Real end-to-end result: the full HERB-shaped graph — 39 485 nodes and 166 667 edges
across 10 typed relations — loaded in 24 s** (2 s nodes, 22 s edges) **[measured]**.
Object-store footprint **271 MB**; graph-node RSS 438 MB.

### 4.2 Estimate for 500k nodes + 2M edges

Extrapolating the measured rates: **nodes ~8 s, edges ~5 min, total ≈ 5–6 minutes**,
plus ~30–60 s for the indexer to publish generations. Disk ≈ 3–4 GB **[inference from
measured rates]**. This is comfortable; HERB needs a fifth of it.

### 4.3 Accepted `UNWIND` forms — exactly

Verified accepted **[measured]**:

```cypher
-- vertex upsert. The SET label is MANDATORY.
UNWIND $rows AS row MERGE (n {id: row.vertex})
  SET n:Source, n.source_id = row.source_id, n.active = row.active

-- edge create. Endpoints need exactly ONE label each.
UNWIND $rows AS row
  MATCH (s:Entity {id: row.src}), (d:Entity {id: row.dst})
  CREATE (s)-[:RELATES {id: row.rid, w: row.w}]->(d)

-- idempotent edge upsert
UNWIND $rows AS row
  MATCH (s:Entity {id: row.src}), (d:Entity {id: row.dst})
  MERGE (s)-[r:RELATES {id: row.rid}]->(d) SET r.w = row.w

UNWIND $rows AS row MATCH (n {id: row.vertex}) DETACH DELETE n
UNWIND $rows AS row MATCH ()-[r:RELATES {chunk_id: row.chunk_id}]->() DELETE r
```

Verified rejected **[measured]**:

| Form | Message |
|---|---|
| `MERGE (n:Source {id: row.vertex})` | `UNWIND vertex upsert MERGE pattern matches only id; apply labels with SET` |
| `MERGE (n {id: row.vertex, source_id: row.source_id})` | `UNWIND vertex upsert requires MERGE by id followed by SET` |
| `MERGE (n {id: row.vertex}) SET n.k = row.k` (no label) | `UNWIND vertex upsert requires exactly one SET label` |
| `UNWIND [{…}] AS row …` (inline list) | `UNWIND batch input must be a parameter` |
| `MATCH (s {id: row.src}), (d {id: row.dst}) CREATE …` (no labels) | `UNWIND MATCH CREATE endpoints require exactly one label` |
| `MERGE (s {id: row.src})-[:R]->(d {id: row.dst})` | `UNWIND vertex upsert requires MERGE by id followed by SET` |
| `UNWIND … MATCH (s:Label …) … RETURN` | `UNWIND batch node patterns do not support labels` |

**Design consequence:** because edge endpoints need exactly one label and node upserts
need exactly one `SET` label, give every node a common `:Node` label in addition to its
type label. That is what makes one generic edge-loading statement work across all node
types. Verified in the HERB-shaped loader.

### 4.4 In-process `GraphShard` API vs the client service

`examples/falkor_import.rs` uses `GraphShard::open_standalone_writer_with_options`
(`:52-58`) and reads `nodes.jsonl`/`edges.jsonl` straight from an object store, with
`GraphLimits` raised per-import (`:38-49`). That path exposes
`bulk_import_edges` / `bulk_append_edges_trusted` / `import_vertex_metadata_batch` /
`import_relationships_batch` (`src/shard/write.rs:303`, `:1212`, `:3966`, `:3983`,
`:4115`, `:4636`) — bounded by `max_bulk_import_edges` (1 M) rather than 1024.

**It is not reachable from the container.** Using it means building from source
(`libcypher-parser` + SuiteSparse via Homebrew, `just native-check`). Given that the
HTTP path loads HERB in 24 s, **do not**. `cypher-compat.md:200-206` also notes the
shard API rejects every `UNWIND` form, because a list-of-maps parameter is a
transport-level type.

### 4.5 Benchmarks in the repo

`examples/query_bench.rs`, `examples/multigraph_bench.rs`, `examples/bolt_benchmark.rs`,
`examples/falkor_query_bench.rs` all *measure* latency/QPS at runtime; **none contains a
committed throughput figure**. The published numbers live at
<https://hydra-db.github.io/benchmark/> (README:479-481), not in-tree. Everything in
§4.1 is mine.

---

## 5. Client access

### 5.1 HTTP API — complete surface

`src/client/http.rs`. Router at `:194-202`. Three routes, that is all:

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/healthz` | none | `{"status":"ok"}` |
| `POST` | `/v1/graphs/{graph_id}/query` | Bearer | run a query / fetch a page |
| `POST` | `/v1/graphs/{graph_id}/queries/{query_id}/cancel` | Bearer | cancel; `204 No Content` |

Admin server (separate port 9090, no auth): `GET /readyz`, `GET /metrics` (Prometheus).

**Headers.** `Authorization: Bearer <token>` (`:573-593`; scheme is case-insensitive,
empty token rejected). `X-Graph-Namespace: <ns>` **required** unless the server was
built with `allow_default_namespace` — `graph-node` does not set it, so always send it
(`:595-627`). `Content-Type: application/json`. `Accept: application/x-ndjson` switches
to streaming.

**Request body** (`HttpQueryRequestBody`, `:282-302`):

```jsonc
{
  "cell_id":    "cell-0",          // required
  "query":      "MATCH …",         // required
  "query_id":   "my-q-1",          // optional; REQUIRED and STABLE to page with a cursor
  "parameters": {"k": 5},          // optional; scalars, lists, string-keyed maps, depth ≤ 16
  "bookmark":   "sgk:1:…",         // optional; causal read fence
  "timeout_ms": 30000,             // optional; must be ≤ GRAPH_MAX_QUERY_RUNTIME_MS
  "page_size":  1024,              // optional; ≤ 4096
  "cursor":     12,                // optional; from a previous next_cursor
  "consistency":"causal"           // optional; "causal" | "strong"
}
```

`read_epoch` in the request is **always rejected** (`:509-515`) — use `bookmark`.

**Success body** (`:304-312`):

```jsonc
{ "query_id":"http-query-1", "columns":["i"],
  "rows":[[{"type":"vertex_id","value":2}]],
  "read_epoch":1, "next_cursor":null, "bookmark":"sgk:1:…" }
```

Scalar value tags (`HttpQueryValue`, `:314-326`): `null`, `vertex_id`, `integer`,
`signed_integer`, `float`, `boolean`, `string`, `list`, `path`.

**Error body** (`:328-342`) and status mapping (`:363-439`):

```jsonc
{"error":{"code":"invalid_request","message":"…","owner":"node-1"}}
```

| GraphError | Status | `code` |
|---|---|---|
| `QueryParse`, `UnsupportedQuery`, `MissingQueryParameter`, `InvalidKeyComponent`, `GraphScopeMismatch`, `SnapshotAhead` | 400 | `invalid_request` |
| auth missing/bad | 401 (+`WWW-Authenticate`) | `unauthenticated` |
| `GraphScopeAccessDenied` | 403 | `permission_denied` |
| `QueryTimeout` | 408 | `query_timeout` |
| `NotCellWriter` | 421 | `not_cell_writer` (+`owner`) |
| `AdmissionRejected` | 429 | `resource_exhausted` |
| `RoutingUnavailable` | 503 | `routing_unavailable` |
| anything else | 500 | `internal` (real message only in the server log) |

**Body over 1 MiB → 413 with a plain-text body**, not JSON: `Failed to buffer the
request body: length limit exceeded` **[measured]**. Handle that separately.

All responses carry `Cache-Control: no-store`.

**NDJSON streaming** (`:785-869`) — send `Accept: application/x-ndjson`. Response is
`application/x-ndjson; charset=utf-8`, one JSON object per line:

```jsonc
{"type":"header","query_id":"…","columns":["path"],"read_epoch":257}
{"type":"row","values":[ … ]}
{"type":"summary","bookmark":"sgk:…","has_more":false}
{"type":"error","code":"query_timeout","message":"…"}     // terminal, HTTP status is still 200
```

**Use NDJSON for every multi-page read.** The server drives pagination internally, so
you never touch cursors, and the whole 683×683 result came back in one call **[measured]**.
Note the deadline spans the *entire* stream (`remaining_http_runtime_ms`, `:871-881`).

**Consistency** (README:402-413, `architecture.md:288-306`): `causal` (default, node's
current durable reader view, refreshed to a supplied bookmark) or `strong` (refresh the
SlateDB reader from object storage first, then pin). Both are internally consistent once
pinned.

### 5.2 Bolt

**[measured]** with the official `neo4j` Python driver **6.2.0**:

- `neo4j://127.0.0.1:7687` and `bolt://127.0.0.1:7687` both connect.
- `get_server_info().agent` → `SlateDBGraph/0.1.0`; protocol **5.4**.
- Auth `("neo4j", "<token>")` — basic; schemes accepted are `none`, `bearer`, `basic`
  (`src/client/bolt.rs:1161-1181`).
- `session(database="default")` works.
- Paths deserialise to `neo4j.graph.Path`.
- `UNWIND` batch of 1024 rows: **31–52 ms**.
- Consistency via `RUN` metadata `consistency` or tx metadata `hydradb.consistency`
  (`src/client/bolt.rs:1372`, `:1515-1542`).

**The big one:** `session.begin_transaction()`, `session.execute_read()` and
`session.execute_write()` **all fail**:

```
Neo.ClientError.Transaction.TransactionStartFailed
explicit transactions are not supported; use auto-commit RUN queries
```

(`src/client/bolt/values.rs:220`.) **The standard driver idiom does not work.** Only
`session.run(...)` auto-commit. There is no official Python client — use `neo4j` with
that restriction, or plain HTTP.

### 5.3 Working Python — copy this

```python
"""HydraDB HTTP client. Verified against ghcr.io/hydra-db/hydradb:latest."""
import json, urllib.request, urllib.error

BASE, TOKEN, GRAPH, CELL = "http://127.0.0.1:8443", "local-development-token-32-bytes", "default", "cell-0"
_HDR = {"Authorization": f"Bearer {TOKEN}", "X-Graph-Namespace": "default",
        "Content-Type": "application/json"}


def _post(body, accept=None):
    headers = dict(_HDR) | ({"Accept": accept} if accept else {})
    req = urllib.request.Request(f"{BASE}/v1/graphs/{GRAPH}/query",
                                 data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            raise RuntimeError(f"HydraDB {e.code}: {json.loads(raw)['error']['message']}")
        except (ValueError, KeyError):
            raise RuntimeError(f"HydraDB {e.code}: {raw[:200]!r}")   # 413 has a plain-text body


def read(query, parameters=None):
    """Stream every row via NDJSON. The server pages internally, so no cursor handling."""
    body = {"cell_id": CELL, "query": query, "page_size": 1024}
    if parameters:
        body["parameters"] = parameters
    columns, rows = None, []
    with _post(body, accept="application/x-ndjson") as resp:
        for line in resp:
            obj = json.loads(line)
            if obj["type"] == "header":
                columns = obj["columns"]
            elif obj["type"] == "row":
                rows.append(obj["values"])
            elif obj["type"] == "error":                 # terminal; HTTP status is still 200
                raise RuntimeError(f"HydraDB {obj['code']}: {obj['message']}")
    return columns, rows


def write_batch(query, rows, batch=1024):
    """UNWIND write. 1024 is the server's hard cap (client_query_batch_items)."""
    assert batch <= 1024, "server rejects UNWIND batches over 1024 rows"
    for i in range(0, len(rows), batch):
        with _post({"cell_id": CELL, "query": query, "parameters": {"rows": rows[i:i + batch]}}):
            pass


# --- usage -------------------------------------------------------------------
write_batch("UNWIND $rows AS row MERGE (n {id: row.vertex}) SET n:Node, n:Artifact, n.key = row.key",
            [{"vertex": 10_000_000 + i, "key": f"art{i:07d}"} for i in range(5000)])

write_batch("UNWIND $rows AS row MATCH (s:Node {id: row.src}), (d:Node {id: row.dst}) "
            "CREATE (s)-[:ABOUT_PRODUCT {id: row.rid}]->(d)",
            [{"src": 10_000_000 + i, "dst": 4_000_000 + i % 30, "rid": i} for i in range(5000)])

# indexed point lookup — inline map, NOT `WHERE n.key = …`  (see §6.2)
print(read("MATCH (n:Artifact {key: 'art0000005'}) RETURN n.id AS i"))

# many-to-many paths: sourceValues MUST be interpolated, it cannot be a parameter
srcs = ",".join(f"'{k}'" for k in ["eid000001", "eid000002"])
tgts = ",".join(f"'{k}'" for k in ["art0000001", "art0000002"])
cols, rows = read(
    f"CALL algo.MSpaths({{sourceLabel:'Person', sourceProperty:'name', sourceValues:[{srcs}], "
    f"targetLabel:'Artifact', targetProperty:'name', targetValues:[{tgts}], "
    "relTypes:['AUTHORED','MENTIONED_IN'], relDirection:'both', maxLen:2, pathCount:0, "
    "resultLimit:100000}) YIELD path RETURN path")
artifacts = {n["id"] for r in rows for n in r[0]["value"]["nodes"] if "Artifact" in n["labels"]}
```

---

## 6. Indexes

### 6.1 What exists

All **automatic**; there is no `CREATE INDEX` and none is needed.

| Index | Key (`src/keys.rs`) | Written by |
|---|---|---|
| vertex label | `cell/{c}/vlabel/{label}/{vertex:020}` (`:195`) | every label write |
| vertex property | `cell/{c}/vprop_idx/{prop}/{encoded}/{vertex:020}` (`:204`) | every property write (`src/shard/write.rs:5475`, `:5499`) |
| edge property | `cell/{c}/eprop_idx/{type}/{prop}/{encoded}/{src}/{dst}` (`:223`) | every edge-property write |
| relationship property | `cell/{c}/rprop_idx/{type}/{prop}/{encoded}/{src}/{dst}/{rid}` (`:234`) | every relationship-property write |
| out / in adjacency | `cell/{c}/e/out|in/{type}/…` (`:68`, `:72`) | every edge write (reverse index only when `GraphIndexPolicy::Full`, the graph-node default) |
| degree counters | `cell/{c}/cnt/out|in/{type}/{vertex}` (`:183`) | every edge write |
| query stats | `cell/{c}/qstats/…` (`:290-341`) | planner cardinality estimates |

### 6.2 How the planner picks — and where it fails

`best_row_node_access` (`src/shard/query_optimizer.rs:553-620`) considers, in order:

1. `VertexIdSeek` if the node is already bound or has an `id` — estimate 1.
2. `VertexPropertyIndex` for each **inline pattern property** (`node.properties`).
3. `VertexLabelScan` for each label.
4. `AllVertexScan` fallback, estimate 1 000 000.

**`WHERE` predicates are `RowPredicate`s, not `node.properties`, so they are never
candidates for `VertexPropertyIndex`.** The single exception is a dedicated runtime seed
for `STARTS WITH` (`prefix_predicate_seed_rows`, `src/shard/query.rs:3244-3300`), which
fires only when the group's predicate is *exactly* one `StartsWith` on a property, the
binding is not already bound, and `read_epoch == current_epoch`.

Measured on 105 000 `:Artifact` nodes, three runs each, distinct values to defeat caching:

| Form | Time |
|---|---|
| `MATCH (n:Artifact {key: 'art…'}) RETURN n.id` | **1.4 – 10.8 ms** |
| `MATCH (n) WHERE n.key STARTS WITH 'art…' RETURN n.id` | **3.9 – 23.2 ms** |
| `MATCH (n:Artifact) WHERE n.key = 'art…' RETURN n.id` | **2373 – 2478 ms** |
| `MATCH (n:Artifact) WHERE n.key STARTS WITH 'art…' RETURN n.id` | **2234 – 2337 ms** |
| `MATCH (n {id: 10000005}) RETURN n.key` | **2.2 ms** |

**[measured]**

> **Rule for our query layer: never put a label on a node pattern you intend to reach
> through a property.** Use the inline map form, or drop the label. Adding a label costs
> 600×. Combining `STARTS WITH` with any other predicate also loses the seed.

Edge property indexes work but are selectivity-sensitive and `LIMIT` is not pushed:
`MATCH (a)-[r:LINK {id: 500000000}]->(b)` (unique) = **24 ms**;
`MATCH (a)-[r:LINK {w: 3}]->(b) … LIMIT 5` (~47k matches) = **20.6 s** **[measured]**.

### 6.3 CSC generations and `graph-indexer`

A **CSC generation** is an immutable compressed-sparse-column matrix of one edge type at
one base storage sequence `N`, published to the object store behind an atomic pointer
(`architecture.md:481-517`). A query pinned at sequence `M > N` combines the generation
with the visible WAL tail (`architecture.md:308-333`); if the tail is missing or exceeds
`max_wal_tail_files` (4096) the engine falls back to canonical snapshot adjacency rather
than serving stale topology.

**Before a generation exists**, queries are correct but run kernel 1 on raw prefix scans.
Confirmed on the live node: `graph_query_graphblas_artifact_snapshots 0`,
`graph_cache_matrix_artifact_misses 59` before indexing; `artifact_snapshots 7`,
`matrix_artifact_hits 7` after **[measured]**.

**We need `graph-indexer`.** It published all 10 HERB relation types in ~30 s, and it is
worth 8–15× (§3.7). Run it after ingest; see §7.2 for the object-store requirement.

---

## 7. Operations on Apple Silicon

### 7.1 The plan's recipe — verified, it works

`plan/02-SETUP-AND-SOURCES.md` §3 runs **exactly as written** on this M3. Proof:

```
$ docker image inspect ghcr.io/hydra-db/hydradb:latest --format '{{.Architecture}} {{.Os}} {{.Size}} {{.Config.User}}'
arm64 linux 122577374 10001:10001

$ curl -sS http://127.0.0.1:9090/readyz -w '%{http_code}'                → 200
$ curl … --data '{"cell_id":"cell-0","query":"CREATE (a {id: 1})-[:FOLLOWS]->(b {id: 2})"}'
{"query_id":"http-query-1","columns":[],"rows":[],"read_epoch":null,"next_cursor":null,
 "bookmark":"sgk:1:64656661756c74:64656661756c74:63656c6c2d30:1"}   HTTP 200
$ curl … --data '{"cell_id":"cell-0","query":"MATCH (a {id: 1})-[:FOLLOWS]->(b) RETURN b.id AS id"}'
{"query_id":"http-query-2","columns":["id"],"rows":[[{"type":"vertex_id","value":2}]],
 "read_epoch":1,…}                                                   HTTP 200
```

No `--platform` flag needed; `latest` carries a real `linux/arm64` manifest.
`RUST_MIN_STACK=33554432` and `--user "$(id -u):$(id -g)"` (→ `501:20` here) are both
genuinely required. The auth token must be ≥ 32 non-placeholder characters
(`src/bin/graph_node/config.rs:319-327`); `local-development-token-32-bytes` is exactly 32.

### 7.2 But use MinIO, not `CLOUD_PROVIDER=local` — reproducible defect

**On `CLOUD_PROVIDER=local`, once `graph-indexer` publishes a generation for a cell,
every subsequent write to that cell fails permanently.** Reads keep working.

```
HTTP 500 {"error":{"code":"internal","message":"internal query execution error"}}
node log: object store error: Operation `put_opts` with mode `PutMode::Update`
          not yet implemented by LocalFileSystem(file:///data/store).
```

Isolated with a controlled experiment on one node holding four cells **[measured]**:

| cell | previously indexed? | write |
|---|---|---|
| `fresh1` | no | **HTTP 200** |
| `cell-0` | yes | HTTP 500 |
| `herb` | yes | HTTP 500 |
| `herb2` | yes | HTTP 500 |

`fresh1` still accepted writes 45 s later, so this is **not** writer-lease expiry.
The indexer itself also cannot run continuously on `local` — it publishes cycle 1, then
fails every cycle on the same conditional put and loses readiness after 3 failures.

**Verified fix — MinIO.** Both problems disappear: indexer **0 cycle failures**, 11
generations published, and a write *after* indexing returned **HTTP 200** **[measured]**.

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

# start AFTER ingest; it may stay running
docker run -d --name hydradb-indexer --network hydranet --user "$(id -u):$(id -g)" \
  -v "$PWD/hydradb-data:/data" $S3 \
  -e GRAPH_NAMESPACE=default -e GRAPH_ID=default -e GRAPH_CELLS=cell-0 \
  -e GRAPH_DATA_CACHE_DIR=/data/icache -e GRAPH_INDEXER_INTERVAL_MS=5000 \
  -e RUST_MIN_STACK=33554432 \
  --entrypoint /usr/local/bin/graph-indexer ghcr.io/hydra-db/hydradb:latest
```

Verify the indexer, not just the node:

```bash
docker logs hydradb-indexer 2>&1 | grep -c 'index generation published'   # want ≥ 1 per edge type
docker logs hydradb-indexer 2>&1 | grep -c 'index cycle failed'           # want 0
curl -s localhost:9090/metrics | grep graph_query_graphblas_artifact_snapshots
```

Resource cost of the whole stack on the HERB-shaped graph **[measured]**:
graph-node 438 MB, indexer 70 MB, MinIO 534 MB — **~1.0 GB RSS**, 271 MB object store.

### 7.3 Environment corrections

`plan/02-SETUP-AND-SOURCES.md` §3 says "Python 3.14.4, uv 0.6.7". Actual on this
machine: **`/usr/bin/python3` is 3.9.6** and has no `neo4j`. `uv` is at
`~/.local/bin/uv`. Working recipe:
`uv venv --python 3.12 hv && uv pip install --python hv/bin/python neo4j`
(installed `neo4j==6.2.0`) **[measured]**.

### 7.4 Failure modes — the plan's table, corrected and extended

| Symptom | Cause / fix | Status |
|---|---|---|
| aborts with "has overflowed its stack" on first query | `RUST_MIN_STACK` unset → `33554432` | plan correct (README:344) |
| container can't write its store | missing `--user "$(id -u):$(id -g)"`; image runs as UID 10001 | plan correct |
| `invalid environment variable CLOUD_PROVIDER value 'null'` | unset; `local` also needs an **existing** `LOCAL_PATH` dir | plan correct |
| `no matching manifest for linux/arm64` | tag predates multi-arch | **not applicable to `latest` today** |
| **HTTP 500 on every write after the indexer runs** | `CLOUD_PROVIDER=local` cannot do conditional put — use MinIO | **new, §7.2** |
| **indexer loses readiness after 3 cycles** | same cause | **new, §7.2** |
| `docs/runbooks/duration-histograms.md` 404 | the whole `docs/` tree is absent from the public repo | **new, §0.4** |
| `client_query_batch_items … exceeds limit 1024` | UNWIND batch over 1024 rows | **new, §4.1** |
| `result cursor does not belong to this query request` | `query_id` changed between pages — pin it, or use NDJSON | **new, §8** |
| `client_query_runtime_ms … exceeds limit 30000` | `timeout_ms` above the server ceiling is **rejected, not clamped**; raise `GRAPH_MAX_QUERY_RUNTIME_MS` | **new** |

---

## 8. Footguns

Ranked by how much time each will cost us.

1. **A label on a node pattern disables the property index — 600×.** §6.2.
   `MATCH (n:Artifact) WHERE n.key = 'x'` = 2.4 s; `MATCH (n:Artifact {key:'x'})` = 3 ms.
2. **`sourceValues`/`targetValues`/`relTypes` cannot be parameters.** §0.2. Silent design
   killer: the plan's flagship query does not run.
3. **`pathCount: 0` means "minimum-weight only", not "all".** §0.3. Deeper `maxLen` with
   `pathCount: 0` adds no rows and costs real time.
4. **Adding `weightProp` switches enumeration from grouped BFS to per-pair DFS over all
   simple paths.** §3.2 step 8. Exponential; bounded only by a 250k row limit.
   Benchmark weighted variants separately.
5. **Full relationship scans are impossible above 250k edges and `LIMIT` is not pushed
   down.** `MATCH (a)-[:LINK]->(b) RETURN a.id LIMIT 5` on 400k edges → 30 s timeout, and
   with a 120 s deadline → `cypher_edge_rows … 250001 exceeds limit 250000`. There is no
   way to `count(*)` a relation type larger than 250k. **Always anchor an expansion on a
   bound node.**
6. **A read producing > 100 000 rows is rejected outright, before paging**
   (`query_result_rows`). Paging does not help; add `LIMIT` or narrow the query.
7. **HTTP cursor paging requires a stable `query_id`.** The server derives cursor
   ownership from `(principal, scope, query_id)` (`src/client/service.rs:2298-2304`) and
   the HTTP layer auto-generates a *new* `query_id` per request when you omit it
   (`src/client/http.rs:493-498`). Omit it and page two fails with `result cursor does not
   belong to this query request`. **Use NDJSON and sidestep this.**
8. **`EXPLAIN` / `PROFILE` over the wire silently execute the query.** §1.2. There is no
   remote plan inspection at all.
9. **Duplicate `CREATE` makes parallel relationships, which multiply path rows.** Re-running
   an edge load doubles every path result (each parallel relationship is distinct path
   evidence, `architecture.md:279-282`). Use `MERGE` for edges, or a fresh cell.
10. **Path objects are heavy.** Full property maps on every node and relationship;
    64 MB cursor budget is reachable in a few thousand rows.
11. **The native-path result cache hides cold cost.** Keyed on
    `(scope, cell, "{procedure:?}", read_epoch, max_result_bytes)`. A byte-identical
    repeat at the same epoch returns in ~40 ms whatever the original cost. **Benchmark
    with fresh value windows or you will report fantasy numbers.**
12. **`timeout_ms` above the server ceiling is rejected, not clamped** (429).
13. **A 30 s deadline applies to every request, including each NDJSON stream as a whole.**
14. **`GRAPH_CELLS` must contain `GRAPH_CELL_ID`** or the node refuses to start
    (`config.rs:91-93`); adding a cell needs a restart.
15. **`GraphBackpressurePolicy::max_concurrent_graph_writes = 1`** (`config.rs:67-75`) —
    writes serialise. Measured plateau at 2 concurrent HTTP writers.
16. **Bolt has no explicit transactions.** `execute_read` / `execute_write` /
    `begin_transaction` all fail. §5.2.
17. **`MERGE` has no `ON CREATE` / `ON MATCH`; `SET` cannot replace a property map;
    `id` cannot be set or removed.**
18. **Identifiers are `[A-Za-z0-9_.-]+`.** A label or property name with a space fails
    with `InvalidKeyComponent` at write time. HERB product names and roles must be
    normalised before they become labels or property *names* (values are fine).
19. **500 responses hide the real error** — it is only in `docker logs`. Always tail them.
20. **`GRAPH_SPARSE_KERNEL=adjacency` is a capability downgrade, not a slower path.**
    A traversal that succeeds on `suitesparse` can fail outright (`AGENTS.md:427-434`).

---

## 9. Feasibility verdict

### 9.1 Iterative numeric propagation over a claim–source graph (truth discovery)

**No — pull the edges into numpy.** *(Informational only; Stage 0 cut truth discovery.)*

There is no `WITH`-based aggregation-and-rebind, no expression projection, no
multi-statement request, and no way to write a computed value derived from a query in the
same statement. `SET n.score = <literal>` is the only write, one node at a time
(11 ms each **[measured]**). One iteration over 38 600 artifacts would be 38 600
statements. Reading the edge list out is fine — anchored expansions are 3 ms — and numpy
does the arithmetic in milliseconds. **Correct design: export, iterate in numpy, write
back the converged scores as one `UNWIND … MERGE … SET` pass.**

### 9.2 Connected components / transitive closure for entity clustering

**With a workaround — bounded reachability only, computed client-side.**

There is no components procedure and no unbounded traversal (`*` and `*1..` are rejected
at parse). What exists:

- `MATCH (u {id:X})-[:T*1..k]->(v) RETURN DISTINCT v.id` — the k-bounded reachable set.
  7 ms at k=3 (84 rows) and 392 ms at k=6 on 105k nodes **[measured]**; watch the
  100 000-row cap and the 16-hop ceiling.
- `algo.SSpaths(pathCount:0)` — **only minimum-hop** neighbours, not the closure.

For our actual clustering job — "which `Person` nodes named *Hannah Taylor* share a
product team" — this is a **2-hop intersection**, not a components problem:
`MSpaths` from the name-candidate set to the product set at `maxLen: 2`, which measured
**0.09–0.18 s for 50 sources × 683 targets** **[measured]**. That is the flagship demo
and it is comfortably fast. Full transitive closure over the whole graph is not
available and we do not need it.

### 9.3 "Does any path exist between these nodes within k hops" as a fast abstention check

**Yes — this is the strongest capability in the engine, and it is cheap.**

Two primitives, both measured on 105 000 nodes / 420 000 edges, with true negatives
(a well-connected source and a genuinely unreachable target in a disjoint component):

| k | `algo.SPpaths(pathCount:1)` no index | `SPpaths` **with CSC generation** | `MATCH (u{id:X})-[:T*1..k]->(v) WHERE v.id=Y … LIMIT 1` |
|---|---|---|---|
| 2 | 5 ms | 26 ms | 3 ms |
| 3 | 21 ms | **3 ms** | 5 ms |
| 4 | 101 ms | **4 ms** | 13 ms |
| 5 | 445 ms | **7 ms** | 34 ms |
| 6 | 1377 ms | **12 ms** | 111 ms |

**[measured]** Negatives cost the same as positives — the frontier is exhausted either
way — so abstention is not a slow path.

**The 293-question `role → commented-on → document` capability (19.4% of HERB) is a
2-hop check and lands in single-digit milliseconds.** At HERB scale the batched form —
50 people × 683 artifacts, 4 relation types, `maxLen: 2` — ran in **0.11 s**
**[measured]**. This headline capability is not merely alive; it is nearly free.

Use `MSpaths` for the batched many-to-many form and `SPpaths` for single pairs. Publish
the index generations first — without them, k ≥ 5 gets expensive fast.

### 9.4 Ranking retrieved nodes by weighted path score

**Yes, with three constraints.**

- The weight property must live on the **relationship**, not the node
  (`src/shard/path_procedure.rs:1539-1546`).
- Path weight is a **sum**, and **lower ranks first**
  (`select_native_paths`, `:1484-1491`). Store `-log(trust)` or `1/trust`, never `trust`.
- With `weightProp` set, enumeration switches to per-pair DFS over all simple paths (§3.2
  step 8). Keep `maxLen ≤ 3` and set `resultLimit`.
- `pathWeight` and `pathCost` are independent sums over two different properties;
  `maxCost` prunes on `pathCost` only. Verified: `maxCost:2` returned exactly
  `pathCost ∈ {1,2}` **[measured]**.
- **Without `weightProp`/`costProp`, `pathCost` is 0.0 for every row.** The plan's
  `YIELD path, pathCost … RETURN pathCost` ranks nothing until a `costProp` is set.

---

## 10. Reproducing the measurements

Working files for this brief live in the session scratchpad
(`hq.py`, `probe_parser.py`, `probe_unwind.py`, `probe_mspaths.py`, `probe_verdict.py`,
`build_herb_shape.py`, `load_big.py`) and are not committed. The two graphs used were:

- **synthetic**: 105 000 `:Artifact` nodes with a string `key`, 420 000 `:LINK` edges
  with an integer `w`, plus a deliberately disjoint 5 000-node island for true-negative
  abstention tests.
- **HERB-shaped**: 39 485 nodes (30 Product, 38 600 Artifact, 530 Person, 180 Channel,
  90 Release, 120 Customer, 5 DocType) and 166 667 edges across
  `ABOUT_PRODUCT, IN_RELEASE, OF_PRODUCT, IN_CHANNEL, CHANNEL_OF, AUTHORED, MEMBER_OF,
  MENTIONED_IN, REPLY_TO, PARTICIPATED_IN`, matching the counts in
  `plan/context/herb-data-analysis.md`.

Anything not marked **[measured]** above is source reading or explicit inference.
Nothing in this document is an estimate presented as a result.
