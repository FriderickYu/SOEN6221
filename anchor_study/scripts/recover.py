"""Git-based stages (read-only use of Git objects; nothing from the target repositories is executed).

git_sync      fetch the default branch and refs/pull/*/head into the local bare clone
crosscheck    compare default-branch first-parent history in the window with the enumerated PRs;
              unmapped commits are resolved with GET /repos/{o}/{r}/commits/{sha}/pulls (archived)
recover       for PRs whose API diff / file list is incomplete, rebuild the PR diff as
              git diff <merge-base(base.sha, head.sha)> <head.sha> and verify it against the API file list
blobs         archive old/new blobs of screened source files so screening is reproducible offline
"""
from __future__ import annotations

import gzip
import hashlib
import json
import subprocess

from common import (ROOT, STUDY, WINDOW_END, WINDOW_START, CatFile, GitHub, RawArchive, Run, git, in_window,
                    repo_git_dir, sha256_bytes, slug, utcnow, write_atomic, write_text_atomic)
from diffparse import parse_diff
from evidence import RequestIndex, pr_evidence, recovered_meta_path
from screen import harness_path_candidate, load_rules

API = STUDY["github"]["api_base"]
SUBJECT_PR = __import__("re").compile(r"^Merge pull request #(\d+)|\(#(\d+)\)\s*$")


def git_sync(run: Run, repo: str, default_branch: str) -> dict:
    gd = repo_git_dir(repo)
    if not gd.exists():
        raise RuntimeError(f"bare clone missing: {gd}")
    cmd = ["fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{default_branch}:refs/heads/{default_branch}",
           "+refs/pull/*/head:refs/pull/*/head"]
    p = subprocess.run(["git", "-c", "core.longpaths=true", "--git-dir", str(gd), *cmd], capture_output=True)
    head = git(repo, "rev-parse", f"refs/heads/{default_branch}").decode().strip()
    n_pull = len(git(repo, "for-each-ref", "--format=%(refname)", "refs/pull/").splitlines())
    res = {"repository": repo, "command": "git " + " ".join(cmd), "returncode": p.returncode,
           "stderr_tail": p.stderr.decode("utf-8", "replace")[-300:], "default_branch_head": head,
           "pull_head_refs": n_pull, "synced_at_utc": utcnow()}
    run.log("git_sync", "OK" if p.returncode == 0 else "ERROR", f"head={head[:12]} pull_refs={n_pull}", repo)
    d = run.evidence / "git"
    d.mkdir(parents=True, exist_ok=True)
    write_text_atomic(d / f"{slug(repo)}_sync.json", json.dumps(res, indent=1))
    return res


def crosscheck(run: Run, gh: GitHub, repo: str, default_branch: str, inventory_prs: dict[int, dict]) -> dict:
    """inventory_prs: number -> {'merge_commit_sha', 'scope_status', 'merged_at'}"""
    out = git(repo, "log", "--first-parent", "--format=%H%x09%cI%x09%P", f"refs/heads/{default_branch}",
              f"--since={WINDOW_START}", f"--until={WINDOW_END}").decode()
    commits = []
    for line in out.splitlines():
        h, date, parents = line.split("\t")
        commits.append({"sha": h, "committer_date": date, "n_parents": len(parents.split())})
    fp = {c["sha"] for c in commits}
    by_merge = {v["merge_commit_sha"]: k for k, v in inventory_prs.items() if v.get("merge_commit_sha")}
    unmapped = [c for c in commits if c["sha"] not in by_merge]
    in_scope_not_fp = [k for k, v in inventory_prs.items()
                       if v.get("scope_status") == "IN_SCOPE" and v.get("merge_commit_sha") not in fp]
    resolved, new_prs = [], set()
    for c in unmapped:
        key = f"{repo}:commit_pulls:{c['sha']}"
        rec = gh.get(f"{API}/repos/{repo}/commits/{c['sha']}/pulls", kind="crosscheck_commit_pulls",
                     repository=repo, pr=None, rel_dir=f"{slug(repo)}/commit_pulls", name=c["sha"][:12],
                     ext="json", logical_key=key)
        prs = []
        if rec.get("ok"):
            for p in rec["json"]:
                prs.append({"number": p["number"], "merged_at": p.get("merged_at"),
                            "base_ref": p["base"]["ref"], "merge_commit_sha": p.get("merge_commit_sha")})
                if p.get("merged_at") and in_window(p["merged_at"]) and p["number"] not in inventory_prs:
                    new_prs.add(p["number"])
        # PR number claimed by the commit subject ("Merge pull request #N", "... (#N)"): verified, never assumed
        subj = git(repo, "log", "-1", "--format=%s", c["sha"]).decode("utf-8", "replace").strip()
        m = SUBJECT_PR.search(subj)
        claimed = int(m.group(1) or m.group(2)) if m else None
        claimed_status = None
        if claimed is not None and claimed not in inventory_prs and not prs:
            key2 = f"{repo}#{claimed}:detail"
            r2 = gh.get(f"{API}/repos/{repo}/pulls/{claimed}", kind="crosscheck_claimed_pr", repository=repo,
                        pr=claimed, rel_dir=f"{slug(repo)}/pr/{claimed}", name="detail", ext="json", logical_key=key2)
            claimed_status = r2.get("status")
            if r2.get("ok"):
                d = r2["json"]
                ok_map = d.get("merge_commit_sha") == c["sha"] or (d.get("merged_at") and in_window(d["merged_at"]))
                if ok_map and d.get("merged_at") and in_window(d["merged_at"]):
                    new_prs.add(claimed)
        resolved.append({**c, "http_status": rec.get("status"), "request_id": rec.get("request_id"),
                         "associated_prs": prs, "subject_claimed_pr": claimed,
                         "subject_claimed_pr_detail_status": claimed_status})
    res = {"repository": repo, "default_branch": default_branch, "window": [WINDOW_START, WINDOW_END],
           "first_parent_commits_in_window_by_committer_date": len(commits),
           "commits_matching_pr_merge_commit": len(commits) - len(unmapped),
           "unmapped_commits": resolved, "in_scope_prs_merge_commit_not_on_first_parent": sorted(in_scope_not_fp),
           "prs_found_only_via_commit_mapping": sorted(new_prs), "checked_at_utc": utcnow()}
    d = run.evidence / "crosscheck"
    d.mkdir(parents=True, exist_ok=True)
    write_text_atomic(d / f"{slug(repo)}_first_parent.json", json.dumps(res, indent=1))
    run.log("crosscheck", "OK", f"fp={len(commits)} unmapped={len(unmapped)} not_on_fp={len(in_scope_not_fp)} "
                                f"new={len(new_prs)}", repo)
    return res


def ensure_commit(repo: str, sha: str, n: int) -> bool:
    if subprocess.run(["git", "--git-dir", str(repo_git_dir(repo)), "cat-file", "-e", f"{sha}^{{commit}}"],
                      capture_output=True).returncode == 0:
        return True
    subprocess.run(["git", "--git-dir", str(repo_git_dir(repo)), "fetch", "--quiet", "--no-tags", "origin",
                    f"+refs/pull/{n}/head:refs/pull/{n}/head"], capture_output=True)
    return subprocess.run(["git", "--git-dir", str(repo_git_dir(repo)), "cat-file", "-e", f"{sha}^{{commit}}"],
                          capture_output=True).returncode == 0


def recover_pr(run: Run, repo: str, ev: dict) -> dict:
    n = ev["number"]
    det = ev["detail"]
    base_sha, head_sha = det["base"]["sha"], det["head"]["sha"]
    meta = {"repository": repo, "number": n, "base_sha": base_sha, "head_sha": head_sha,
            "merge_commit_sha": det.get("merge_commit_sha"), "created_at_utc": utcnow(), "problems": [],
            "verified": False, "trigger_reasons": ev["reasons"]}
    if not (ensure_commit(repo, head_sha, n) and ensure_commit(repo, base_sha, n)):
        meta["problems"].append("COMMIT_OBJECTS_UNAVAILABLE")
    else:
        mb = git(repo, "merge-base", base_sha, head_sha, check=False).decode().strip()
        if not mb:
            meta["problems"].append("NO_MERGE_BASE")
        else:
            args = ["diff", "--no-color", "--no-ext-diff", "--full-index", "-M", mb, head_sha]
            diff = git(repo, *args)
            digest = sha256_bytes(diff)
            path = run.evidence / "git_recovered" / slug(repo) / f"PR{n}.{digest[:12]}.diff.gz"
            if not path.exists():
                write_atomic(path, gzip.compress(diff, mtime=0))
            parsed = parse_diff(diff.decode("utf-8", "replace"))
            rec_paths = {f["path"] for f in parsed}
            api_paths = {f["filename"] for f in ev.get("files_list", [])}
            meta.update({"merge_base_sha": mb, "command": "git " + " ".join(args), "compare_method":
                         "merge-base(base.sha, head.sha)..head.sha (GitHub three-dot PR comparison)",
                         "stored_path": run.rel(path), "sha256": digest, "bytes": len(diff),
                         "evidence_id": f"GITDIFF:{slug(repo)}:{n}:{digest[:12]}", "n_files_recovered": len(parsed),
                         "changed_files_api": det.get("changed_files"), "n_files_list_api": len(api_paths)})
            if det.get("changed_files") is not None and len(parsed) != det["changed_files"]:
                meta["problems"].append(f"FILE_COUNT_{len(parsed)}_VS_{det['changed_files']}")
            if api_paths and not api_paths <= rec_paths:
                meta["problems"].append(f"API_FILES_MISSING_IN_RECOVERED_{len(api_paths - rec_paths)}")
            if det.get("commits", 1) > 1 and det.get("merge_commit_sha"):
                meta["note"] = "multi-commit PR: diff taken over the full PR range, not the single merge commit"
            meta["verified"] = not meta["problems"]
    p = recovered_meta_path(run, repo, n)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(p, json.dumps(meta, indent=1))
    run.log("recover", "OK" if meta["verified"] else "UNVERIFIED", ";".join(meta["problems"]), repo, n)
    return meta


def needs_recovery(ev: dict) -> bool:
    if ev.get("detail") is None:
        return False
    return not (ev.get("api_diff_ok") and ev.get("files_ok"))


# ------------------------------------------------------------------------------------------------- blobs

def blob_path(run: Run, repo: str, sha: str):
    return run.evidence / "blobs" / slug(repo) / sha[:2] / f"{sha}.gz"


def materialize_blobs(run: Run, repo: str, evs: list[dict]) -> dict:
    """Archive old/new blobs of harness-candidate source files referenced by the adopted diffs."""
    c = load_rules(repo)
    cat = CatFile(repo)
    index_p = run.evidence / "blobs" / f"{slug(repo)}_index.jsonl"
    known = {}
    if index_p.exists():
        for line in index_p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["status"] == "OK":
                known[r["abbrev"]] = r   # MISSING entries are retried (objects may arrive with a later git_sync)
    stats = {"requested": 0, "stored": 0, "missing": 0, "already": 0}
    new_lines = []
    for ev in evs:
        for f in ev.get("parsed") or []:
            path = f["path"] or f["old_path"]
            if f["binary"] or not path or not path.endswith((".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".jsx",
                                                               ".mts", ".cts")):
                continue
            if not (harness_path_candidate(path, c) or (f.get("old_path") and harness_path_candidate(f["old_path"], c))):
                continue
            for ab in (f.get("old_blob"), f.get("new_blob")):
                if not ab:
                    continue
                stats["requested"] += 1
                if ab in known:
                    stats["already"] += 1
                    continue
                data = cat.get(ab)
                if data is None:
                    stats["missing"] += 1
                    rec = {"abbrev": ab, "status": "MISSING", "pr": ev["number"]}
                else:
                    full = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
                    bp = blob_path(run, repo, full)
                    if not bp.exists():
                        write_atomic(bp, gzip.compress(data, mtime=0))
                    stats["stored"] += 1
                    rec = {"abbrev": ab, "status": "OK", "sha": full, "bytes": len(data),
                           "sha256": sha256_bytes(data), "stored_path": run.rel(bp), "pr": ev["number"]}
                known[ab] = rec
                new_lines.append(json.dumps(rec))
    cat.close()
    if new_lines:
        with open(index_p, "a", encoding="utf-8") as fh:
            fh.write("\n".join(new_lines) + "\n")
    run.log("blobs", "OK", json.dumps(stats), repo)
    return stats


class BlobStore:
    """Offline reader of archived blobs (by abbreviated id as written in the diff)."""

    def __init__(self, run: Run, repo: str):
        self.map = {}
        p = run.evidence / "blobs" / f"{slug(repo)}_index.jsonl"
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r["status"] == "OK":
                    self.map[r["abbrev"]] = r["stored_path"]

    def get(self, abbrev: str):
        sp = self.map.get(abbrev)
        if not sp:
            return None
        with gzip.open(ROOT / sp, "rb") as fh:
            return fh.read()
