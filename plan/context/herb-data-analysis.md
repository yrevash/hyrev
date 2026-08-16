# HERB — First-Hand Data Analysis

Source: `.research/repos/HERB` (Salesforce/HERB, CC-BY-NC-4.0).
Paper: [Benchmarking Deep Search over Heterogeneous Enterprise Data](https://arxiv.org/abs/2506.23139), Choubey et al.
Every number below was computed directly from the data files, not taken from the paper.

---

## 1. The headline finding, from the paper's own abstract

> "even the best-performing agentic RAG methods achieve an average performance score of **32.96** on our benchmark. With further analysis, we highlight **retrieval as the main bottleneck**: existing methods struggle to conduct deep searches and retrieve all necessary evidence. Consequently, they often reason over partial context, leading to significant performance degradation."

The benchmark authors state that retrieval, not generation, is what's broken. Our architecture attacks exactly that.

---

## 2. Corpus shape (verified by counting)

| Artifact type | Count |
|---|---|
| slack | 33,632 |
| prs | 3,562 |
| urls | 635 |
| documents | 400 |
| meeting_transcripts | 321 |
| meeting_chats | 50 |
| **total** | **38,600** |

- 30 products, one JSON file each (`data/products/*.json`), ~850 KB–1.2 MB per file
- 530 employees (`data/metadata/employee.json`), 120 customers (`customers_data.json`), org tree (`salesforce_team.json`)
- Total on disk: 28.9 MB

Per product: `team` (list of eids), `customers` (list of CUST-ids), plus the six artifact arrays and the two question arrays.

---

## 3. Questions

**815 answerable + 699 unanswerable = 1,514.**

| Type | n | Ground-truth shape |
|---|---|---|
| person | 260 | list of `eid_*` |
| content | 238 | list / prose items |
| pr | 167 | list of PR URLs |
| company | 130 | list of company names |
| url | 20 | list of URLs |

**Ground truth is exact sets**, not free prose: 260 `list_of_eid`, 347 `list_other`, 208 `scalar_str`.
→ Answers are scoreable by set comparison. **No LLM judge required for the majority of scoring.**

### Citations = retrieval ground truth
Every answerable question carries a `citations` list of artifact IDs.

| | citations per question |
|---|---|
| min | 11 |
| **median** | **52** |
| max | 683 |

**This single number explains the 32.96.** A system must retrieve a *median of 52* supporting artifacts. Vector RAG with top-k = 10–20 cannot reach that recall no matter how good the embeddings are. The ceiling is structural.

### Representative questions
```
person:  "Find employee IDs of Marketing Research Analysts who worked on the
          previous release of TrendForce?"          → ['eid_9a9cf08a','eid_3bd7cd36']
company: "Find the name of company that has the maximum number of resolved
          bugs in PitchForce"                        → ['ComputeWorks']     (233 citations)
pr:      "links to the PRs for the NLP enhancements in SearchFlow that need
          to be merged?"                             → 2 PR URLs
url:     "demo URLs shared by team members for the previous version of
          LeadForce?"                                → 4 URLs
unans:   "What are the unique features of TrendForce's competitor products?"
```

**These are set-retrieval and aggregation queries scoped to a product and often to a release.** `"maximum number of resolved bugs"` is a GROUP BY + MAX. That is a database query wearing a natural-language costume — not a text-generation task.

Recurring scoping dimensions: **product** (always), **release/version** ("previous release", "latest version" — codenames like `dprox`, `daix`, `ortAIX`), **role** ("Product Managers", "Technical Architects"), **company/customer**, **status** ("unresolved", "need to be merged").

---

## 4. Entity resolution: the real problem is NOT string matching

The hackathon brief frames ER as *"deciding that 'Sam', '@soham' and 'S. Ratnaparkhi' are one person."* **HERB's actual difficulty is the exact opposite, and much harder.**

```
530 employees  →  only  98 distinct names
first-name pool: 10   (Hannah 63, Charlie 62, David 61, Julia 56, Alice 56, Emma 50)
last-name  pool: 10   (Taylor 69, Miller 69, Davis 66, Garcia 59, Smith 56, Jones 56)

92 names are shared by 2+ employees.
524 of 530 employees (98.9%) share their name with someone else.
"Hannah Taylor" = 10 different people.  "Charlie Brown" = 10.  "Charlie Miller" = 8.
```

**Consequences:**

1. **String/fuzzy matching on names is worse than useless — it will catastrophically over-merge.** Splink on name fields alone, or an LLM asked "are these the same person," will collapse 10 distinct Hannah Taylors into one entity. Every team that reaches for LLM name-matching will produce a badly wrong graph and won't notice.
2. Identity must be resolved **structurally** — by product team membership, channel, thread co-occurrence, and role — not lexically. This is *collective / graph-based entity resolution*, a genuinely different and stronger technique.
3. Where names appear in prose (meeting transcripts list attendees as "Ian Smith, Julia Taylor, …" while `participants` holds eids), name→eid linking is **one-to-many ambiguous** and must be disambiguated by the meeting's product context.

### ID namespaces do not line up
| Space | Example | Count | Mapped? |
|---|---|---|---|
| employee | `eid_9b023657` | 530 | canonical |
| customer | `CUST-0001` | 120 | canonical |
| slack user | `slack_admin_bot`, `@'eid_...'` in text | — | eids embedded in message text |
| GitHub login | `EMP_944940130` | **4,590** | **no mapping exists anywhere in metadata** |

Verified: the string `EMP_` appears nowhere in `employee.json`, `salesforce_team.json`, or `customers_data.json`.

4,590 GitHub logins vs 530 employees, and PR links point at `github.com/apache/kafka/pull/...` — these are anonymized real Apache Kafka PRs. **Inference (flagged as inference):** the GitHub population is largely distinct background noise rather than the employee population. `pr`-type questions sample as content questions about PRs (*"links to the PRs for the NLP enhancements in SearchFlow"*), not identity-linking questions. Worth confirming before investing in EMP_→eid resolution.

---

## 5. Artifact schemas (verbatim field lists)

```jsonc
// slack  (33,632)
{ "Channel": {"name": "planning-dAIX", "channelID": "ch--daix-b73085"},
  "Message": {"User": {"userId": "...", "timestamp": "2026-03-12T01:32:00",
                       "text": "...", "utterranceID": "20260312-0-8c5c5"},
              "Reactions": []},
  "ThreadReplies": [], "id": "20260312-0-8c5c5" }

// documents  (400)
{ "content": "...", "date": "2025-02-23T01:35:00", "author": "eid_3bd7cd36",
  "document_link": "...", "type": "Market Research Report",
  "id": "dprox_market_research_report_final" }

// meeting_transcripts  (321)
{ "transcript": "Attendees\nIan Smith, Julia Taylor, ...", "date": "...",
  "document_type": "product-planning", "participants": "['eid_82e9fcef', ...]",
  "id": "product_dev_dAIX_1" }

// prs  (3,562)
{ "title": "...", "summary": "...", "link": "https://github.com/...",
  "mergeable": "True", "merged": "True", "number": "5101", "state": "closed",
  "user": "{'login': 'EMP_944940130'}", "created_at": "...",
  "reviews": "[{'state':'APPROVED','user':{'login':'EMP_428804904'}, ...}]",
  "id": "github_com_apache_kafka_pull_5101" }

// urls (635): {"link","description","id"}
```

**Note:** `participants`, `user`, and `reviews` are **stringified Python literals**, not JSON. They need `ast.literal_eval`, not `json.loads`.

Artifact ID conventions:
- slack: `YYYYMMDD-<seq>-<hash5>` — date is recoverable from the ID
- documents: semantic slug carrying release codename (`dprox_..._final`, `latest_daix_...`)
- transcripts: `product_dev_<codename>_<n>`
- prs: `github_com_<org>_<repo>_pull_<n>`

---

## 6. Why a graph wins here — the argument in one place

| What HERB demands | Why vector RAG fails | What the graph does |
|---|---|---|
| median **52** evidence artifacts per question | top-k truncates at 10–20; recall ceiling is structural | traverse to the *complete* connected evidence set |
| answers scoped to product + release | similarity has no notion of scope | product/release nodes bound the traversal exactly |
| aggregation ("max resolved bugs by company") | cannot enumerate or count via similarity | GROUP BY + MAX over typed edges |
| person identity among 10 identical names | text gives no signal whatsoever | identity from team/channel/thread structure |
| 699 unanswerable (46%) | always returns top-k → hallucinates | no path to evidence ⇒ provable abstention |

**Scope reduction is the mechanism:** 38,600 artifacts → ~1,287 per product (30×) → release/channel/role scoping → ~52. Vector search has to find 52 needles in 38,600; the graph walks to them.

---

## 7. Evaluation we can run for $0

- **Retrieval recall / precision / F1** against `citations` — pure set comparison, no model needed. This is the metric the paper says is the bottleneck, so it is also the metric worth winning.
- **Answer exact-set match** for `person`, `pr`, `url`, `company` types (577 of 815 answerable) — no LLM judge needed.
- **Abstention accuracy** on the 699 unanswerable — pure classification.
- Only `content` (238) genuinely needs a judge model.

→ We can iterate on ~70% of the benchmark with **zero API spend**, and reserve the $10–15 for `content` scoring and final answer generation.

---

## 8. Open questions to resolve

1. Do `pr`-type questions ever require `EMP_*` → `eid_*` linking? (Sampling says no; confirm across all 167.)
2. Where do "near duplicates" and "flatly contradictory statements" actually live? The hackathon brief promises them; locate concrete instances in HERB or accept that contradiction handling must be demonstrated on EnterpriseRAG-Bench instead.
3. How does `code/evaluate.py` score answers — exact match, F1, or LLM judge? Read it before building our harness so our numbers are comparable to the paper's.
4. Release codenames (`dprox`, `daix`, `ortAIX`) — is there a canonical list, or must "previous release" vs "latest" be inferred from document slugs and dates?
