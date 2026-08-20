"""Question type from wording alone — deterministic, no model, no gold labels.

Lives here rather than in the web layer so the evaluation can route the way the
shipped system routes. Routing on HERB's gold `type` field measures a ceiling
the deployable pipeline cannot reach; routing on this measures the pipeline.

Measured against the gold labels over all 815 answerable questions: 795/815 =
97.5% (company/content/pr/url 100%, person 92.3%).
"""
import re


def classify(question: str) -> str:
    q = question.lower()
    # "who reviewed the most PRs" is a person question that happens to say PR,
    # so aggregate-person wording is tested before the PR pattern.
    if re.search(r"\bwho\b", q) and re.search(r"\b(most|highest|maximum|top)\b", q):
        return "person"
    # `prs?` — `\bpr\b` does not match "PRs", which sent 156 of 167 PR questions
    # down the url route and scored 6.6% on the family.
    if re.search(r"\bprs?\b|pull request", q):
        return "pr"
    if "employee id" in q or "who " in q:
        return "person"
    # Grouped: `\burl|link|demo\b` parses as (\burl)|(link)|(demo\b), so bare
    # "link" matched "hyperlink" and any word ending in "demo" slipped through.
    if re.search(r"\b(url|link|demo)\b", q):
        return "url"
    if re.search(r"\bcompan(y|ies)\b", q):
        return "company"
    return "content"
