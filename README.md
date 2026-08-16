# hyrev

Hack Hydra — Track 1: Enterprise Context + Ontology.

Turning noisy enterprise data into a queryable ontology in [HydraDB](https://github.com/hydra-db/hydradb), and answering questions over it — lookups, multi-hop reasoning, conflict resolution, and correctly refusing when the answer isn't there.

## 👉 Agents and contributors: read [`PROMPT.md`](PROMPT.md) first

It routes you to the right document and states the rules that override everything else.

**Research comes before building.** [`RESEARCH.md`](RESEARCH.md) holds the open questions and flags which parts of the plan are still unvalidated hypothesis.

## The approach

HERB's questions are scoped set-retrieval and aggregation queries. The benchmark authors name **retrieval as the bottleneck** — a median of **52** supporting artifacts per question, where the best agentic RAG scores **32.96**. Vector search returns top-k and cannot rank its way to 52. A graph walks to the complete evidence set.

Consequences:
- **577 of 815** answerable questions are graph queries — zero LLM calls, and a graph query cannot hallucinate an employee ID
- **Abstention is provable** — no path to evidence means we refuse, and show the empty traversal
- **Identity is resolved structurally**, never by name similarity: 530 employees share only 98 names, so "Hannah Taylor" is 10 different people

Full argument: [`plan/01-THESIS.md`](plan/01-THESIS.md).

## Layout

```
PROMPT.md      entry point for agents
plan/          thesis, architecture, phases, research briefs
plan/context/  research output and measured data analysis
```

## Status

Planning complete. Implementation starts at Phase 0 — see [`plan/05-PHASES.md`](plan/05-PHASES.md).

## Attribution

- **HydraDB** — https://github.com/hydra-db/hydradb (AGPL-3.0), used as a database service via Bolt/HTTP.
- **Salesforce HERB** — https://huggingface.co/datasets/Salesforce/HERB (CC-BY-NC-4.0). Choubey et al., *Benchmarking Deep Search over Heterogeneous Enterprise Data*, [arXiv:2506.23139](https://arxiv.org/abs/2506.23139).
- **EnterpriseRAG-Bench** — https://github.com/onyx-dot-app/EnterpriseRAG-Bench, [arXiv:2605.05253](https://arxiv.org/abs/2605.05253).

## License

To be added before submission — MIT or Apache-2.0. *(A missing licence is an automatic disqualifier.)*
