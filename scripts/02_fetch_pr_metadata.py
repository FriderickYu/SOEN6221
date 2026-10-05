"""Stage 1b: fetch merged-PR metadata from the GitHub GraphQL API.

Needs a token (env GITHUB_TOKEN or ~/.github_token; public read-only is enough).
Uses `search(type: ISSUE)` split into 10-day slices so each slice stays under the
1,000-result search cap.

Output: data/raw/<repo_slug>_prs.jsonl  (one row per merged PR in the study window)
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time

import requests

from common import RAW, STUDY, github_token, slug, write_jsonl

API = "https://api.github.com/graphql"
QUERY = """
query($q: String!, $after: String) {
  rateLimit { remaining resetAt }
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title body url mergedAt createdAt baseRefName isDraft
        additions deletions changedFiles
        author { login }
        mergeCommit { oid }
        labels(first: 20) { nodes { name } }
        closingIssuesReferences(first: 5) { nodes { number title url } }
      }
    }
  }
}
"""


def run_query(session: requests.Session, q: str, after: str | None) -> dict:
    for attempt in range(6):
        r = session.post(API, json={"query": QUERY, "variables": {"q": q, "after": after}}, timeout=60)
        if r.status_code == 200 and "errors" not in r.json():
            return r.json()["data"]
        wait = 10 * (attempt + 1)
        print(f"  retry in {wait}s: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
        time.sleep(wait)
    raise RuntimeError(f"GraphQL failed for {q}")


def fetch_repo(session: requests.Session, repo: str, step_days: int = 10) -> list[dict]:
    w = STUDY["window"]
    start = dt.date.fromisoformat(w["since"][:10])
    end = dt.date.fromisoformat(w["until"][:10])
    out: dict[int, dict] = {}
    cur = start
    while cur < end:
        nxt = min(cur + dt.timedelta(days=step_days), end)
        # search ranges are inclusive on both ends; use nxt-1 day
        q = f"repo:{repo} is:pr is:merged merged:{cur.isoformat()}..{(nxt - dt.timedelta(days=1)).isoformat()}"
        after = None
        while True:
            data = run_query(session, q, after)
            s = data["search"]
            if s["issueCount"] >= 1000:
                print(f"  WARNING {q} hits the 1000 cap; reduce step_days", file=sys.stderr)
            for n in s["nodes"]:
                if not n:
                    continue
                out[n["number"]] = {
                    "repo": repo, "number": n["number"], "title": n["title"], "body": n["body"] or "",
                    "url": n["url"], "merged_at": n["mergedAt"], "created_at": n["createdAt"],
                    "base_ref": n["baseRefName"], "author": (n["author"] or {}).get("login"),
                    "merge_commit": (n["mergeCommit"] or {}).get("oid"),
                    "additions": n["additions"], "deletions": n["deletions"], "changed_files": n["changedFiles"],
                    "labels": [l["name"] for l in n["labels"]["nodes"]],
                    "linked_issues": n["closingIssuesReferences"]["nodes"],
                }
            if not s["pageInfo"]["hasNextPage"]:
                break
            after = s["pageInfo"]["endCursor"]
        print(f"  {q}: total so far {len(out)} (rate remaining {data['rateLimit']['remaining']})")
        cur = nxt
    return sorted(out.values(), key=lambda r: r["number"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", nargs="*", default=STUDY["repos"] + STUDY["backup_repos"])
    args = ap.parse_args()
    tok = github_token()
    if not tok:
        sys.exit("No GitHub token: set GITHUB_TOKEN or write it to ~/.github_token")
    s = requests.Session()
    s.headers.update({"Authorization": f"bearer {tok}", "User-Agent": "soen6221-pilot"})
    for repo in args.repos:
        print(repo)
        rows = fetch_repo(s, repo)
        write_jsonl(RAW / f"{slug(repo)}_prs.jsonl", rows)
        print(f"{repo}: {len(rows)} merged PRs")


if __name__ == "__main__":
    main()
