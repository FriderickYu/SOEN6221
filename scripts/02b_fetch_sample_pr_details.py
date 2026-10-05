"""Stage 1c: fetch PR details (description, merge status, linked issues) for the sampled PRs only.

Works with a token (fast) or without one (GitHub allows 60 unauthenticated requests/hour: the
script sleeps until the rate-limit window resets). Resumable: already-fetched PRs are skipped.

Output: data/raw/sample_pr_details.jsonl
"""
from __future__ import annotations

import json
import re
import time

import pandas as pd
import requests

from common import PROCESSED, RAW, github_token

OUT = RAW / "sample_pr_details.jsonl"
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+(?:([\w.-]+/[\w.-]+))?#(\d+)", re.I)
ISSUE_REF = re.compile(r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/|(?<![\w/])#)(\d+)")


def main() -> None:
    files = [PROCESSED / "sample_prs.csv", PROCESSED / "recall_prs.csv"]
    todo = pd.concat([pd.read_csv(f)[["repo", "pr_number"]] for f in files if f.exists()]).drop_duplicates()
    done = set()
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done.add((r["repo"], r["number"]))
    s = requests.Session()
    s.headers.update({"Accept": "application/vnd.github+json", "User-Agent": "soen6221-pilot"})
    tok = github_token()
    if tok:
        s.headers["Authorization"] = f"Bearer {tok}"
    print(f"{len(todo)} PRs, {len(done)} already fetched, token={'yes' if tok else 'no'}", flush=True)
    with open(OUT, "a", encoding="utf-8") as out:
        for repo, num in todo.itertuples(index=False):
            if (repo, int(num)) in done:
                continue
            while True:
                r = s.get(f"https://api.github.com/repos/{repo}/pulls/{int(num)}", timeout=60)
                if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
                    reset = int(r.headers.get("x-ratelimit-reset", time.time() + 60))
                    wait = max(5, reset - time.time() + 5)
                    print(f"rate limited; sleeping {wait/60:.1f} min", flush=True)
                    time.sleep(wait)
                    continue
                break
            if r.status_code != 200:
                print(f"{repo}#{num}: HTTP {r.status_code}", flush=True)
                continue
            d = r.json()
            body = d.get("body") or ""
            rec = {
                "repo": repo, "number": d["number"], "title": d["title"], "body": body, "url": d["html_url"],
                "state": d["state"], "merged": d.get("merged"), "merged_at": d.get("merged_at"),
                "merge_commit_sha": d.get("merge_commit_sha"), "base_ref": d["base"]["ref"],
                "author": (d.get("user") or {}).get("login"), "labels": [l["name"] for l in d.get("labels", [])],
                "closing_refs": sorted({f"{m.group(1) or repo}#{m.group(2)}" for m in CLOSING.finditer(body)}),
                "issue_refs": sorted({f"{m.group(1) or repo}#{m.group(2)}" for m in ISSUE_REF.finditer(body)})[:10],
                "additions": d.get("additions"), "deletions": d.get("deletions"), "changed_files": d.get("changed_files"),
                "comments": d.get("comments"), "review_comments": d.get("review_comments"),
            }
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
            print(f"{repo}#{num} ok (remaining {r.headers.get('x-ratelimit-remaining')})", flush=True)


if __name__ == "__main__":
    main()
