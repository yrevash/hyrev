"""Sweep conversation-selection depth against END-TO-END F1, not retrieval precision.

Retrieval precision is not the objective — answer quality is. A narrowing that
raises precision but costs recall can easily make answers worse, which is exactly
what happened with the artifact-kind and release-window filters. So this sweeps the
one free parameter (how many conversations to keep) and scores the thing we ship.

Runs entirely off the HERB files so it is fast to iterate; the winning setting is
then wired into the graph path. Zero LLM calls.

Run from the repo root:  PYTHONPATH=src hv/bin/python scripts/stage0/sweep_end_to_end.py
"""
import glob
import json
import os
import re
import sys
from collections import defaultdict

from hyrev.eval.answers import f1_score_sets
from hyrev.query.answer import (AGGREGATE_Q, answer_company, answer_person,
                                answer_pr, answer_url, load_customers, load_employees)
from hyrev.query.conversations import Conversations, content_words
from hyrev.query.scope import Gazetteer

HERB = os.environ.get("HERB_DIR", ".research/repos/HERB")


def run(top_n, use_pr_edge=True):
    gaz = Gazetteer()
    employees = load_employees()
    customers = load_customers()
    scores = defaultdict(list)

    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))
        convs = Conversations.get(product)
        bynum = {p["number"]: p for p in d["prs"] if "/salesforce/" in p.get("link", "")}
        non_slack = {}
        for k in ("documents", "meeting_transcripts", "meeting_chats", "urls", "prs"):
            for x in d.get(k, []):
                non_slack[x["id"]] = x

        for q in d["answerable_questions"]:
            if q["type"] == "content":
                continue
            scope = gaz.resolve(q.get("question", ""))
            qtext = q["question"]
            qwords = content_words(qtext)
            qroles = set(scope.roles)
            qdocs = {x["id"] for x in d["documents"] if x["type"].lower() in qtext.lower()}

            ranked = convs.score(qwords, qroles, qdocs, employees)
            evidence = convs.top_ids(ranked, top_n) if top_n else set()
            if top_n == 0:                       # product-scope baseline
                evidence = set(non_slack) | {i for c in convs.by_key.values() for i in c["ids"]}
            else:
                evidence |= qdocs

            if q["type"] == "person":
                got = answer_person(product, evidence, scope.roles, employees,
                                    aggregate=bool(AGGREGATE_Q.search(qtext)))
            elif q["type"] == "url":
                got = answer_url(product, evidence | {x["id"] for x in d["urls"]},
                                 external_only=bool(re.search(r"competitor", qtext, re.I)))
            elif q["type"] == "pr":
                if use_pr_edge and top_n:
                    nums = convs.top_prs(ranked, top_n)
                    got = sorted({bynum[x]["link"] for x in nums if x in bynum})
                else:
                    got = answer_pr(product, evidence | set(bynum))
            elif q["type"] == "company":
                agg = "max" if re.search(r"\bmaximum|most|highest\b", qtext, re.I) else None
                got = answer_company(product, evidence, customers, aggregate=agg)
            else:
                continue
            scores[q["type"]].append(f1_score_sets(got, q["ground_truth"]))

    tot = sum(sum(v) for v in scores.values())
    n = sum(len(v) for v in scores.values())
    per = "  ".join(f"{t}={sum(v)/len(v):.3f}" for t, v in sorted(scores.items()))
    label = "product-scope" if not top_n else f"top_n={top_n}"
    print(f"  {label:<16} ALL={tot/n:.3f}   {per}")
    return tot / n


def hybrid(pr_top_n=10):
    """Route by question type. Conversation narrowing helps `pr` and hurts the
    rest, because `pr` is the only family whose answer is identified by an
    explicit in-conversation reference (PR#n) rather than by who spoke or what
    was named. One global setting cannot serve both."""
    gaz = Gazetteer()
    employees = load_employees()
    customers = load_customers()
    scores = defaultdict(list)

    for path in sorted(glob.glob(f"{HERB}/data/products/*.json")):
        product = os.path.basename(path)[:-5]
        d = json.load(open(path))
        convs = Conversations.get(product)
        bynum = {p["number"]: p for p in d["prs"] if "/salesforce/" in p.get("link", "")}
        all_ids = {i for c in convs.by_key.values() for i in c["ids"]}
        non_slack = set()
        for k in ("documents", "meeting_transcripts", "meeting_chats", "urls", "prs"):
            non_slack |= {x["id"] for x in d.get(k, [])}

        for q in d["answerable_questions"]:
            if q["type"] == "content":
                continue
            qtext = q["question"]
            scope = gaz.resolve(qtext)
            if q["type"] == "pr":
                qdocs = {x["id"] for x in d["documents"] if x["type"].lower() in qtext.lower()}
                ranked = convs.score(content_words(qtext), set(scope.roles), qdocs, employees)
                nums = convs.top_prs(ranked, pr_top_n)
                got = sorted({bynum[x]["link"] for x in nums if x in bynum})
            else:
                evidence = all_ids | non_slack
                if q["type"] == "person":
                    got = answer_person(product, evidence, scope.roles, employees,
                                        aggregate=bool(AGGREGATE_Q.search(qtext)))
                elif q["type"] == "url":
                    got = answer_url(product, evidence,
                                     external_only=bool(re.search(r"competitor", qtext, re.I)))
                else:
                    agg = "max" if re.search(r"\bmaximum|most|highest\b", qtext, re.I) else None
                    got = answer_company(product, evidence, customers, aggregate=agg)
            scores[q["type"]].append(f1_score_sets(got, q["ground_truth"]))

    tot = sum(sum(v) for v in scores.values()); n = sum(len(v) for v in scores.values())
    per = "  ".join(f"{t}={sum(v)/len(v):.3f}" for t, v in sorted(scores.items()))
    print(f"  HYBRID pr_top_n={pr_top_n:<3} ALL={tot/n:.3f}   {per}")
    return tot / n


if __name__ == "__main__":
    print("END-TO-END F1 by conversation-selection depth (815 answerable minus content):")
    run(0)
    for t in (8, 14):
        run(t)
    print()
    print("Routing by question type instead of one global depth:")
    for t in (6, 8, 10, 14):
        hybrid(t)
