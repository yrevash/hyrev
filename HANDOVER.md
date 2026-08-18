# Handover — what is left, and it is only what a human can do

Deadline **20 Aug 2026, 11:59 PM PT**. Everything buildable is built, committed, and
measured. Three items remain and none of them can be automated.

---

## 1. Record the demo video (≤ 3 min) — MANDATORY

A missing video is an instant disqualifier. `DEMO.md` is a timed shot list; it can be
shot in one or two takes and includes a **"do not say"** section — read that part, it
stops you claiming things the evidence does not support.

```bash
just up && just index && just dev     # then open http://localhost:8000
```

If the graph is empty, `just ingest` first (~20 s).

Upload unlisted to YouTube and **open the link in a private window** to confirm it does
not ask for access. An access-gated video counts as missing.

## 2. Submit the form — MANDATORY

https://forms.gle/WEwqEmmN7Bkp4HyJ6

It asks how the HydraDB OSS repo was used. The README's *"How HydraDB is used, and what
breaks without it"* table is written to be pasted into that field.

## 3. Push, and confirm the repo is public

```bash
git push origin main        # 8 commits are local-only
```

Then load https://github.com/yrevash/hyrev while logged out. A private repo is an
instant disqualifier.

---

## Disqualifier check — status

| Requirement | Status |
|---|---|
| No commits before 12 Aug 2026 | **OK** — earliest is 16 Aug 2026 |
| Open-source licence | **OK** — MIT, `LICENSE` |
| Clear README, setup + run instructions | **OK** |
| Explanation of how HydraDB is used | **OK** — README table |
| Attribution for datasets and libraries | **OK** — README, HERB CC-BY-NC-4.0 noted |
| HydraDB does real work | **OK** — retrieval is one in-database `algo.MSpaths` call |
| Public GitHub repo | **needs push** (item 3) |
| Demo video | **needs recording** (item 1) |
| Submitted on time | **needs submitting** (item 2) |

---

## Where the project actually stands

**Passing, measured, reproducible via `just eval`:**

- Retrieval **recall 1.000** vs a BM25 baseline of **0.550** on a frozen 200-question
  dev subset. Traversal p50 ~400 ms. The Phase 3 go/no-go gate passes.
- End-to-end answer **F1 0.352**, **zero LLM calls, $0.00 spent**.
- Structural abstention **TP=10 FP=0 TN=20 FN=0** across all 30 products, 30/30 gold
  URLs recovered.
- ER ablation: name matching alone **18.9%**, adding the `MEMBER_OF` edge **76.8%**
  (4.1×), positional 100%.
- Ontology alignment: 311 SSSOM mappings across 36 source pairs.

**Known weaknesses — all stated in the README, none hidden:**

- Retrieval precision is **0.058**. Recall is perfect because the traversal returns the
  whole product (~1,300 artifacts) and the narrowing happens at the routing stage. `pr`
  scores 0.240 against an oracle of 0.932, so most remaining loss is retrieval breadth,
  not answer logic. **This is the first thing to work on if there is any time left.**
- The **238 `content` questions are now answered** by a local model via ollama
  (`qwen2.5:7b`), so all five question families work end to end and total spend is
  still **$0.00**. The score (52.2/100 on 58 dev questions) is
  **indicative only** — same local model generates and judges, so it is self-evaluation
  and is not comparable to the paper's gpt-4o judge. Do not quote it as a result.
- `OF_RELEASE` is absent for all 33,632 Slack messages. The channel id carries a
  *mangled* codename (`ch-orcex-` against a real `onforcex`); only 15/302 match exactly,
  so a fuzzy rule would inject silent errors into exactly the "previous release"
  questions. Left unbuilt deliberately.

**Two claims to avoid, because they are not supported:**

1. Do **not** say we beat a published retrieval number. HERB publishes none — `citations`
   is never scored anywhere in its code, and 32.96 is an *answer* score. Say "beats our
   BM25 baseline", and name the subset.
2. Do **not** call the alignment result state-of-the-art. The paper it builds on does not
   hold up (isolated gain from stable matching is +0.0197 F1, not +0.65) and the README
   says so.
