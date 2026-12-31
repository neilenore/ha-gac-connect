"""List what is new around the GAC projects: forks, branches, pull requests, issues, related repositories.

    python .github/upstream/news.py --since 2026-12-24T00:00:00Z

Standard library only. It reads GitHub's API and runs nothing it reads. Everything it
prints was written by other people, so text is shown as code (no mentions, links or
formatting), and links go through redirect.github.com so that this report does not
leave a reference on their issues.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

OURS = "neilenore/ha-gac-connect"
FOLLOWED = [
    "wattferry/ha-gac-connect", "wattferry/gac-connect",
    "VRmagician/aion-cockpit-pwa-releases", "VRmagician/aion-cockpit-releases",
]
RELATED = ["Wachenanggo/aion-ph-cockpit", "devbadrian-tech/ha-gac-connect-hardened"]
SEARCHES = ["gac-connect", "gac aion", "aion cockpit"]
WEB = "https://redirect.github.com/"
problems: list[str] = []


def get(path: str, **query: object) -> list | dict:
    url = f"https://api.github.com/{path}?{urllib.parse.urlencode({'per_page': 100, **query})}"
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as reply:
            return json.load(reply)
    except (urllib.error.URLError, TimeoutError, ValueError) as err:
        problems.append(f"{path}: {err}")
        return []


def items(found: list | dict) -> list[dict]:
    return found if isinstance(found, list) else found.get("items", [])


def text(value: str | None, limit: int = 110) -> str:
    """Someone else's words as inert inline code."""
    flat = " ".join((value or "").replace("`", "'").split())
    return f"`{flat[:limit] or '(empty)'}`"


def all_forks(repo: str, seen: set[str]) -> list[dict]:
    found = []
    for fork in items(get(f"repos/{repo}/forks", sort="newest")):
        name = fork["full_name"]
        if name in seen:
            continue
        seen.add(name)
        found.append(fork)
        if fork.get("forks_count"):
            found += all_forks(name, seen)
    return found


def discussions(repo: str, since: str) -> list[str]:
    lines = []
    for item in items(get(f"repos/{repo}/issues", state="all", since=since, sort="updated")):
        kind = "Pull request" if "pull_request" in item else "Issue"
        if item["created_at"] >= since:
            what = "new"
        elif item.get("closed_at") and item["closed_at"] >= since:
            what = "merged" if (item.get("pull_request") or {}).get("merged_at") else "closed"
        else:
            what = "updated"
        path = f"{repo}/{'pull' if 'pull_request' in item else 'issues'}/{item['number']}"
        lines.append(f"- {kind} [#{item['number']}]({WEB}{path}) {what}: {text(item['title'])} "
                     f"by {text(item['user']['login'])}, {item['comments']} comments")
    return lines


def commits(repo: str, since: str, known: set[str]) -> list[str]:
    """New commits on every branch, each listed once."""
    lines = []
    for branch in items(get(f"repos/{repo}/branches")):
        for commit in items(get(f"repos/{repo}/commits", sha=branch["name"], since=since)):
            sha = commit["sha"]
            if sha in known:
                continue
            known.add(sha)
            title = commit["commit"]["message"].split("\n")[0]
            lines.append(f"- {commit['commit']['committer']['date'][:10]} on {text(branch['name'], 60)}: "
                         f"[{sha[:7]}]({WEB}{repo}/commit/{sha}) {text(title)}")
    return lines


def report(since: str) -> str:
    sections: list[tuple[str, list[str]]] = []
    known: set[str] = set()
    seen = {OURS, *FOLLOWED, *RELATED}
    for branch in items(get(f"repos/{OURS}/branches")):     # what we already have is not news
        known |= {c["sha"] for c in items(get(f"repos/{OURS}/commits", sha=branch["name"], since=since))}
    forks = [fork for repo in FOLLOWED for fork in all_forks(repo, seen)]
    active = {fork["full_name"] for fork in forks if (fork.get("pushed_at") or "") >= since}
    created = {fork["full_name"] for fork in forks if fork["created_at"] >= since}
    for repo in [*FOLLOWED, *RELATED, *(fork["full_name"] for fork in forks)]:
        lines = discussions(repo, since)
        if repo in FOLLOWED or repo in RELATED or repo in active:
            lines += commits(repo, since, known)
        if repo in created:
            lines.insert(0, "- New fork")
        if lines:
            sections.append((repo, lines))
    related = {}
    for words in SEARCHES:
        for repo in items(get("search/repositories", q=f"{words} created:>={since[:10]}")):
            if repo["full_name"] not in seen:
                related[repo["full_name"]] = f"- [{repo['full_name']}]({WEB}{repo['full_name']}): " \
                                             f"{text(repo['description'])}"
    if related:
        sections.append(("New repositories that may be related", list(related.values())))
    if problems:
        sections.append(("Could not read", [f"- {text(problem, 200)}" for problem in problems[:10]]))
    parts = []
    for name, lines in sections:
        title = f"[{name}]({WEB}{name})" if "/" in name else name
        more = [f"- and {len(lines) - 25} more"] if len(lines) > 25 else []
        parts.append(f"### {title}\n" + "\n".join(lines[:25] + more))
    return "\n\n".join(parts)[:60000]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", required=True)
    print(report(parser.parse_args().since))
