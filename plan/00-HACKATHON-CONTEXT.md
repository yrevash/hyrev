# Hack Hydra — Complete Competition Context

Everything about the competition itself. If you are an agent picking this up cold, read this first — it defines what we are being judged on and what will get us disqualified.

---

## 1. The event

**Hack Hydra: The HydraDB Open Source Hackathon**

| | |
|---|---|
| Dates | **12–20 August 2026** (9 days) |
| Format | 100% online, free to enter |
| Teams | 1–4 people |
| Prize pool | **$10,000** |
| Submission deadline | **20 Aug 2026, 11:59 PM PT** |
| Winners announced | 24 Aug 2026 |
| Host | HydraDB (Harnoor Singh, Abhirup Vijay Gunakar, akash Bhat) |
| Registrations | ~608 |

**HydraDB positioning (their words):** *"HydraDB is the graph AI runs on. Built on object storage for 10x lower cost and serious speed, it powers ontologies, agent memory, company brains, and context graphs, with live connectors for Slack, Notion, GitHub, and Gmail."* Backed by Sky9 Capital and angels including Jeff Dean, Nikesh Arora, Gokul Rajaram, Wade Foster.

> **Why that matters:** Track 1 *is* HydraDB's own flagship commercial use case. A Track 1 win demonstrates their product thesis. The judges are the engineers who wrote the database.

### Key links

| Resource | URL |
|---|---|
| Hackathon site | https://hackhydra.hydradb.com/ |
| Event page | https://luma.com/h038glzk |
| **HydraDB repo** | https://github.com/hydra-db/hydradb |
| Submission form | https://forms.gle/WEwqEmmN7Bkp4HyJ6 |
| Discord | https://discord.gg/D8cGSa9H9 |
| Benchmarks | https://hydra-db.github.io/benchmark/ |
| Container image | `ghcr.io/hydra-db/hydradb:latest` |

---

## 2. The three tracks

We are building **Track 1**. The others are listed so you understand the competitive field.

### Track 1 — Enterprise Context + Ontology ← **OURS**

Verbatim from the site:

> Build an ontology out of real enterprise applications. You get roughly half a million documents drawn from nine different sources: Slack, Gmail, Linear, Google Drive, HubSpot, Fireflies, GitHub, Jira and Confluence. They arrive with all the noise an actual company has, including misfiled documents, near duplicates and statements that flatly contradict each other.
>
> Your job is to turn that into a clean, queryable ontology in HydraDB and then answer questions ranging from simple lookups to multi-hop reasoning, conflict resolution, and correctly recognizing when the answer just is not in there.
>
> Extraction is the easy part now that LLMs are cheap. The hard part is entity resolution and ontology alignment: deciding that "Sam", "@soham" and "S. Ratnaparkhi" are one person, and figuring out which of two contradictory statements to trust.

**Suggested datasets:** Enterprise RAG Bench, Salesforce HERB.

The four capabilities named, which are what we must demonstrate:
1. Simple lookups
2. Multi-hop reasoning
3. Conflict resolution
4. Correctly recognizing when the answer is not present

Plus the two named "hard parts":
- **Entity resolution**
- **Ontology alignment** ← almost every competing team will ignore this half

> **How the track brief lines up with the measured datasets — read this before promising
> anything (added Stage 2, 17 Aug 2026).**
>
> | The brief says | What is actually in the data |
> |---|---|
> | *"deciding that 'Sam', '@soham' and 'S. Ratnaparkhi' are one person"* | **Not in HERB.** 0 of 1,514 questions name a person; every person reference is already an `eid_*`. The inverted problem *is* there — 530 employees share 98 names — and the honest demo is showing that a name-based matcher would merge ten distinct people. `03-ARCHITECTURE.md` §3 |
> | *"figuring out which of two contradictory statements to trust"* | **Not scored in HERB.** Generations extend rather than contradict, and no question asks which version is right. ERB does ship 20 `conflicting_info` questions. `03-ARCHITECTURE.md` §7 |
> | *"ontology alignment"* | **Real, but only in ERB** — 1,885 field names across nine sources, with a free gold alignment. HERB is 40 leaf fields. `03-ARCHITECTURE.md` §6 |
> | *"correctly recognizing when the answer just is not in there"* | **Real, scored, and 46% of HERB.** This is our strongest capability and it is a graph property, not a confidence score. |
>
> We demonstrate all four named capabilities. We are explicit about *which dataset* each one is
> demonstrated on, and we do not manufacture a contradiction to demo against.

### Track 2 — Repos, Dependencies + Code as Graphs
Path A: supply-chain blast radius over npm/PyPI (the TanStack compromise — 84 malicious artifacts across 42 packages in six minutes). Path B: code graphs for IDE assistants.

### Track 3 — Memory + Context Retrieval
Agent memory across 30–40 sessions, 115k tokens per question. Datasets: LongMemEval, LongMemEval V2, BEAM. **Expect this to be the most crowded track.**

---

## 3. Judging

### Two rounds

1. **Round 1 (within track):** projects compete against others in their own track. The top submission from each track advances.
2. **Round 2 (final):** the three track winners are compared **holistically** for Grand Champion, Runner-Up, and Third.

> Strategic consequence: winning Track 1 is not the goal. Winning Round 2 is. A Track 1 winner that nails HydraDB's own thesis is the strongest possible finalist in front of these judges.

### The five criteria

1. Technical execution
2. **Use of HydraDB and graph-native approaches**
3. **Product completeness and usability**
4. Quality of results
5. Originality

Note that #3 is a separate criterion. **A brilliant notebook loses to a decent system with a real UI.**

### What they say strong submissions have
- A functional product or demo
- Real ingestion and retrieval workflows
- A clear use case
- Thoughtful technical implementation

### Best Use of HydraDB ($500, judged separately, any submission eligible)

Judges are looking for:
- A particularly strong graph data model
- A novel retrieval or reasoning approach
- Interesting use of relationships, traversal, or context
- **A use case difficult to achieve with traditional vector/relational approaches**

That last bullet is our entire thesis. See `01-THESIS.md`.

### Prizes

| Award | Amount |
|---|---|
| Grand Champion | $5,000 |
| Overall Runner-Up | $3,000 |
| Third Place | $1,500 |
| Best Use of HydraDB | $500 |

One team may win only one top-three award, but remains eligible for Best Use of HydraDB.

---

## 4. Submission requirements — all three are mandatory

### (a) Submission form
https://forms.gle/WEwqEmmN7Bkp4HyJ6 — asks for project name and description, problem addressed, what was built, deployed link (if any), **how the HydraDB OSS repo was used**, tech stack, team members and individual contributions, GitHub repo link, demo video link.

### (b) Demo video, ≤ 3 minutes
Must cover: the problem, what was built, a working demonstration, **how HydraDB was used and why it matters**. YouTube or unlisted links accepted — no access requests required.

### (c) Public GitHub repository
Must contain:
- Complete source code
- **No participant-authored commits before 12 Aug 2026**
- Clear README
- Setup and run instructions
- An explanation of how HydraDB is used
- Required environment/dependency information
- Attribution for all third-party libraries, APIs, datasets, and code
- **An open-source license**

---

## 5. Rules and disqualifiers

### Rules
- Work starts on or after 12 Aug 2026. Fresh repositories. **Judges review commit history.**
- Existing libraries, frameworks, APIs, datasets and AI assistants are permitted.
- Work must be original; borrowed content must be credited.
- **"HydraDB has to do real work in your project, not just sit in the README."** Be ready to explain where it is used and what functionality would be lost without it.
- One team membership per person. Teams may enter multiple tracks if entries are meaningfully distinct.
- Pre-existing commits from upstream repos/dependencies do not count against you.

### Instant disqualification
- Work started before 12 Aug 2026
- Missing or private GitHub repository
- **No open-source license**
- Missing demo video
- **HydraDB not used meaningfully**
- Late submission
- Code of conduct violation

---

## 6. Our constraints

These are ours, not the competition's, and they shape every decision.

| Constraint | Value |
|---|---|
| Time remaining | Deadline 20 Aug 11:59 PM PT |
| Team | 2 people |
| **API budget** | **~$10–15 total.** No bulk LLM extraction, ever. |
| Hardware | Apple M3, 16 GB RAM, **~362 GiB free disk** (the old "~12 GB" was stale; disk is not a constraint) |
| Python | System `python3` is **3.9.6** with no `neo4j`. Use `uv venv --python 3.12`. |
| Repo | https://github.com/yrevash/hyrev (public, initialised 16 Aug 2026) |

### Licensing notes — handle in the README from day one
- **HydraDB is AGPL-3.0.** We use it as a *service* over Bolt/HTTP; we do not vendor or link its code. Keep it that way.
- **Salesforce HERB is CC-BY-NC-4.0** (non-commercial, attribution required). Our own code needs its own OSS licence (MIT or Apache-2.0). Attribute HERB explicitly — missing dataset attribution is a listed disqualifier.
- HERB was generated with GPT-4o and per its terms "should not be used to develop models that compete with OpenAI." We train no models, so this is fine — but state it.

### Required README attribution block

```markdown
## Attribution
- HydraDB — https://github.com/hydra-db/hydradb (AGPL-3.0), used as a database service via Bolt/HTTP.
- Salesforce HERB — https://huggingface.co/datasets/Salesforce/HERB (CC-BY-NC-4.0).
  Choubey et al., "Benchmarking Deep Search over Heterogeneous Enterprise Data",
  arXiv:2506.23139.
- EnterpriseRAG-Bench — https://github.com/onyx-dot-app/EnterpriseRAG-Bench, arXiv:2605.05253.
```
