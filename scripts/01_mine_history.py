"""Stage 1a: mine the first-parent history of each repo's default branch in the study window.

One record per commit on the main line (each squash-merged PR is one commit), with the
changed files (status A/M/D/R) and added/deleted line counts, diffed against the first parent.

Output: data/raw/<repo_slug>_commits.jsonl
Usage:  python scripts/01_mine_history.py [--clone]
"""
from __future__ import annotations

import argparse
import subprocess

from common import RAW, STUDY, clone_path, git, parse_pr_number, slug, write_jsonl

SEP_REC, SEP_FLD = "\x1e", "\x1f"


def ensure_clone(repo: str) -> None:
    path = clone_path(repo)
    if path.exists():
        subprocess.run(["git", "-C", str(path), "fetch", "--quiet", "origin"], check=False)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # --no-checkout: history is all we need (and Windows chokes on some paths)
    subprocess.run(["git", "clone", "--quiet", "--no-checkout", "--no-tags",
                    f"https://github.com/{repo}.git", str(path)], check=True)


def default_branch(repo: str) -> str:
    ref = git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
    return ref.split("/", 1)[1]


def mine(repo: str) -> list[dict]:
    branch = default_branch(repo)
    w = STUDY["window"]
    common = ["--first-parent", f"origin/{branch}", f"--since={w['since']}", f"--until={w['until']}",
              "--diff-merges=first-parent", "-M"]
    fmt = f"--format={SEP_REC}%H{SEP_FLD}%P{SEP_FLD}%aI{SEP_FLD}%cI{SEP_FLD}%an{SEP_FLD}%s"
    status_log = git(repo, "log", *common, fmt, "--name-status")
    numstat_log = git(repo, "log", *common, f"--format={SEP_REC}%H", "--numstat")

    numstat: dict[str, dict[str, tuple[int, int]]] = {}
    for block in numstat_log.split(SEP_REC)[1:]:
        lines = block.strip("\n").split("\n")
        sha, stats = lines[0].strip(), {}
        for ln in lines[1:]:
            parts = ln.split("\t")
            if len(parts) != 3:
                continue
            a, d, p = parts
            if " => " in p:  # rename: "dir/{old => new}/f" or "old => new"
                p = _rename_target(p)
            stats[p] = (int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0)
        numstat[sha] = stats

    rows = []
    for block in status_log.split(SEP_REC)[1:]:
        lines = block.strip("\n").split("\n")
        sha, parents, adate, cdate, author, subject = lines[0].split(SEP_FLD)
        files = []
        for ln in lines[1:]:
            if not ln.strip():
                continue
            parts = ln.split("\t")
            st = parts[0][0]
            path = parts[-1]
            old = parts[1] if st in "RC" and len(parts) == 3 else None
            add, dele = numstat.get(sha, {}).get(path, (0, 0))
            files.append({"path": path, "status": st, "old_path": old, "added": add, "deleted": dele})
        rows.append({
            "repo": repo, "branch": branch, "sha": sha, "parents": parents.split(),
            "authored_at": adate, "committed_at": cdate, "author": author, "subject": subject,
            "pr_number": parse_pr_number(subject), "files": files,
        })
    return rows


def _rename_target(p: str) -> str:
    if "{" in p:
        pre, rest = p.split("{", 1)
        mid, post = rest.split("}", 1)
        new = mid.split(" => ")[1]
        return (pre + new + post).replace("//", "/")
    return p.split(" => ")[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", action="store_true", help="clone/fetch repos first")
    ap.add_argument("--repos", nargs="*", default=STUDY["repos"] + STUDY["backup_repos"])
    args = ap.parse_args()
    for repo in args.repos:
        if args.clone:
            ensure_clone(repo)
        rows = mine(repo)
        write_jsonl(RAW / f"{slug(repo)}_commits.jsonl", rows)
        with_pr = sum(r["pr_number"] is not None for r in rows)
        print(f"{repo:32s} commits={len(rows):5d}  with_pr_number={with_pr:5d}")


if __name__ == "__main__":
    main()
