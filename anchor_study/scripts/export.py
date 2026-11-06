"""Offline export: inventory, Anchor CSV, manifests, issues, figures, summary, run manifest.

Reads only the run's archived raw responses, archived evidence (recovered diffs, blobs, enumeration/crosscheck
records) and the configuration. Re-running it on the same snapshot reproduces the same CSVs and figure data.
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from common import (REPOS, ROOT, SHORT, STUDY, WINDOW_END, WINDOW_START, Run, in_window, read_jsonl, sha256_bytes,
                    slug, utcnow, write_text_atomic, environment_versions)
from evidence import RequestIndex, pr_evidence
from recover import BlobStore
from screen import DETECTOR_VERSION, HARNESS_TYPES, load_rules, screen_pr

BOT_RX = re.compile(r"\[bot\]$|^dependabot|^renovate|-bot$|^github-actions", re.I)


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="raise", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in columns})
    tmp.replace(path)


def yn(b) -> str:
    return "" if b is None else ("YES" if b else "NO")


# ============================================================================================ build

def build(run: Run) -> dict:
    idx = RequestIndex(run)
    preflight = json.loads((run.output / "preflight.json").read_text(encoding="utf-8"))
    inventory, events, hits, test_files, issues = [], [], [], [], []
    enum_rows, audit = [], []
    per_repo = {}

    def issue(stage, repo, reason, pr=None, start="", end="", recovered="NO", ref="", detail=""):
        issues.append({"stage": stage, "repository": repo, "pull_request_number": pr, "date_start_utc": start,
                       "date_end_utc_exclusive": end, "reason_code": reason, "detail": detail,
                       "recovered": recovered, "reference": ref})

    for repo in REPOS:
        s = slug(repo)
        default_branch = preflight["repositories"][repo]["default_branch"]
        enum_p = run.evidence / "enumeration" / f"{s}_enumeration.json"
        if not enum_p.exists():
            issue("enumerate", repo, "ENUMERATION_NOT_RUN", start=WINDOW_START, end=WINDOW_END)
            per_repo[repo] = {"enumeration_complete": False}
            continue
        en = json.loads(enum_p.read_text(encoding="utf-8"))
        cc_p = run.evidence / "crosscheck" / f"{s}_first_parent.json"
        cc = json.loads(cc_p.read_text(encoding="utf-8")) if cc_p.exists() else None
        sources = {u["number"]: set(u["sources"]) for u in en["union"]}
        en_union = {u["number"]: u for u in en["union"]}
        if cc:
            for n in cc["prs_found_only_via_commit_mapping"]:
                sources.setdefault(n, set()).add("commit_pulls")
        # ---- enumeration ledger and coverage
        incomplete_segments = []
        for row in en["search_ledger"]:
            enum_rows.append({"repository": repo, "source": "search", "segment_start_utc": row["segment_start_utc"],
                              "segment_end_utc_exclusive": row["segment_end_utc_exclusive"], "query": row["query"],
                              "status": row["status"], "total_count": row["total_count"],
                              "unique_items": row["unique_items"], "pages": row["pages"],
                              "incomplete_results": yn(row["incomplete_results"]),
                              "request_ids": ";".join(row["request_ids"]), "note": row.get("reason", "")})
            if row["status"] not in ("COMPLETE", "SUPERSEDED_BY_SPLIT"):
                incomplete_segments.append((row["segment_start_utc"], row["segment_end_utc_exclusive"]))
                issue("enumerate", repo, f"SEARCH_SEGMENT_{row['status']}", start=row["segment_start_utc"],
                      end=row["segment_end_utc_exclusive"], detail=row.get("reason", ""))
        pl = en.get("pulls_list")
        if pl:
            enum_rows.append({"repository": repo, "source": "pulls_list", "segment_start_utc": "",
                              "segment_end_utc_exclusive": "", "query": "GET /repos/{o}/{r}/pulls?state=closed&sort=created&direction=desc",
                              "status": pl["status"], "total_count": "", "unique_items": pl["closed_prs_seen"],
                              "pages": pl["pages"], "incomplete_results": "", "request_ids": ";".join(pl["request_ids"]),
                              "note": pl.get("reason", "")})
            if pl["status"] != "COMPLETE":
                issue("enumerate", repo, f"PULLS_LIST_{pl['status']}", detail=pl.get("reason", ""))
        for pr_ in en["boundary_probe"]:
            enum_rows.append({"repository": repo, "source": f"search_{pr_['label']}",
                              "segment_start_utc": pr_["segment_start_utc"],
                              "segment_end_utc_exclusive": pr_["segment_end_utc_exclusive"], "query": pr_["query"],
                              "status": pr_["status"], "total_count": pr_["total_count"],
                              "unique_items": pr_["unique_items"], "pages": pr_["pages"],
                              "incomplete_results": yn(pr_["incomplete_results"]),
                              "request_ids": ";".join(pr_["request_ids"]),
                              "note": "boundary probe outside the window; not part of the inventory"})
        search_only = sorted(n for n, v in sources.items() if v == {"search"})
        list_only = sorted(n for n, v in sources.items() if v == {"pulls_list"})
        for n in search_only + list_only:
            issue("enumerate", repo, "ENUMERATION_SOURCE_DISAGREEMENT", pr=n, recovered="YES",
                  detail=f"found only by {'search' if n in search_only else 'pulls_list'}; resolved by PR detail")
        enumeration_complete = not incomplete_segments and bool(pl) and pl["status"] == "COMPLETE"

        # ---- per PR
        blobs = BlobStore(run, repo)
        fp_set = None
        if cc:
            not_fp = set(cc["in_scope_prs_merge_commit_not_on_first_parent"])
        merged_month = Counter()
        for n in sorted(sources):
            ev = pr_evidence(run, idx, repo, n, load_diff=True)
            det = ev.get("detail")
            row = {"repository": repo, "pull_request_number": n, "default_branch": default_branch,
                   "enumeration_sources": ";".join(sorted(sources[n])), "run_id": run.run_id,
                   "rule_version": load_rules(repo)["version"]}
            if det is None:
                row.update(scope_status="UNKNOWN", scope_reason="DETAIL_UNAVAILABLE",
                           evidence_status="UNAVAILABLE", evidence_reason=";".join(ev["reasons"]),
                           screen_status="NOT_SCREENED", screen_reason="SCOPE_UNKNOWN",
                           merged_at_utc=en_union.get(n, {}).get("merged_at_search") or en_union.get(n, {}).get("merged_at_list"),
                           pr_url=f"https://github.com/{repo}/pull/{n}")
                issue("fetch", repo, "PR_DETAIL_UNAVAILABLE", pr=n, detail=";".join(ev["reasons"]))
                inventory.append(row)
                continue
            u = en_union.get(n, {})
            for k in ("merged_at_search", "merged_at_list"):
                if u.get(k) and u[k] != det.get("merged_at"):
                    issue("fetch", repo, "MERGED_AT_CONFLICT", pr=n, recovered="YES",
                          detail=f"{k}={u[k]} detail={det.get('merged_at')}; detail adopted")
            if u.get("base_ref_list") and u["base_ref_list"] != det["base"]["ref"]:
                issue("fetch", repo, "BASE_REF_CONFLICT", pr=n, detail=f"list={u['base_ref_list']} detail={det['base']['ref']}")
            author = (det.get("user") or {})
            row.update({
                "pr_url": det.get("html_url"), "merged_at_utc": det.get("merged_at"), "created_at_utc": det.get("created_at"),
                "base_ref": det["base"]["ref"], "base_sha": det["base"]["sha"], "head_sha": det["head"]["sha"],
                "merge_commit_sha": det.get("merge_commit_sha"), "commits": det.get("commits"),
                "changed_files": det.get("changed_files"), "additions": det.get("additions"), "deletions": det.get("deletions"),
                "author_login": author.get("login"), "author_type": author.get("type"),
                "author_is_bot": yn(author.get("type") == "Bot" or bool(BOT_RX.search(author.get("login") or ""))),
                "detail_evidence_id": ev["evidence_ids"].get("detail"),
            })
            # scope
            if not det.get("merged_at"):
                row.update(scope_status="UNKNOWN", scope_reason="DETAIL_SAYS_NOT_MERGED")
            elif not in_window(det["merged_at"]):
                row.update(scope_status="OUT_OF_SCOPE", scope_reason="MERGED_AT_OUTSIDE_WINDOW_PER_DETAIL")
            elif det["base"]["ref"] == default_branch:
                row.update(scope_status="IN_SCOPE", scope_reason="BASE_IS_DEFAULT_BRANCH")
            elif det["base"]["ref"] in ("main", "master"):
                row.update(scope_status="UNKNOWN", scope_reason="POSSIBLE_DEFAULT_BRANCH_ALIAS")
                issue("scope", repo, "POSSIBLE_DEFAULT_BRANCH_ALIAS", pr=n, detail=f"base_ref={det['base']['ref']}")
            else:
                row.update(scope_status="OUT_OF_SCOPE", scope_reason="BASE_NOT_DEFAULT_BRANCH")
            if cc and row["scope_status"] == "IN_SCOPE":
                row["merge_commit_on_first_parent"] = yn(n not in not_fp)
            if row["scope_status"] != "IN_SCOPE":
                row.update(evidence_status="NOT_COLLECTED" if row["scope_status"] == "OUT_OF_SCOPE" else "UNAVAILABLE",
                           evidence_reason="METADATA_ONLY_FOR_NON_IN_SCOPE_PR",
                           screen_status="NOT_SCREENED", screen_reason=row["scope_status"])
                inventory.append(row)
                continue
            merged_month[det["merged_at"][:7]] += 1
            row.update({"evidence_status": ev["evidence_status"], "evidence_reason": ";".join(ev["reasons"]),
                        "diff_source": ev["diff_source"], "n_files_list": ev.get("n_files_list"),
                        "n_files_diff": ev.get("n_files_diff"), "n_binary_files": ev.get("n_binary_diff"),
                        "n_patch_missing": ev.get("n_patch_missing"),
                        "files_evidence_ids": ";".join(ev.get("files_request_ids", [])),
                        "diff_evidence_id": ev["evidence_ids"].get("diff"),
                        "recovered_diff_evidence_id": ev["evidence_ids"].get("git_recovered_diff")})
            if ev["evidence_status"] != "COMPLETE":
                issue("evidence", repo, f"EVIDENCE_{ev['evidence_status']}", pr=n,
                      detail=";".join(ev["reasons"]),
                      recovered="PARTIALLY" if ev["diff_source"] in ("API_DIFF", "FILES_API_PATCHES") else "NO")
            elif ev["diff_source"] == "GIT_RECOVERED":
                issue("evidence", repo, "API_EVIDENCE_GAP_RECOVERED_FROM_GIT", pr=n, recovered="YES",
                      detail=";".join(ev["reasons"]), ref=ev["evidence_ids"].get("git_recovered_diff", ""))
            if ev.get("n_patch_missing_text"):
                issue("evidence", repo, "FILES_API_PATCH_MISSING", pr=n, recovered="YES" if ev["evidence_status"] == "COMPLETE" else "NO",
                      detail=f"{ev['n_patch_missing_text']} text files without 'patch' in files API; covered by adopted diff"
                      if ev["evidence_status"] == "COMPLETE" else f"{ev['n_patch_missing_text']} files without patch")
            # ---- screening
            parsed = ev.get("parsed")
            if parsed is None:
                row.update(screen_status="NOT_SCREENED", screen_reason="EVIDENCE_UNAVAILABLE")
                inventory.append(row)
                continue
            try:
                res = screen_pr(repo, parsed, blobs.get)
            except Exception as e:  # rule failure: keep the PR, mark it
                row.update(screen_status="NOT_SCREENED", screen_reason=f"SCREENING_ERROR_{type(e).__name__}")
                issue("screen", repo, "SCREENING_ERROR", pr=n, detail=str(e)[:200])
                inventory.append(row)
                continue
            screen_ref = run.evidence / "screen" / s / f"PR{n}.json"
            screen_doc = {"repository": repo, "pull_request_number": n, "rule_version": res["rule_version"],
                          "detector_version": res["detector_version"], "diff_source": ev["diff_source"],
                          "diff_evidence_id": ev["evidence_ids"].get("git_recovered_diff") if ev["diff_source"] == "GIT_RECOVERED" else ev["evidence_ids"].get("diff"),
                          "files": res["files"]}
            screen_ref.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(screen_ref, json.dumps(screen_doc, indent=1, sort_keys=True))
            row["screen_ref"] = run.rel(screen_ref)
            tests = res["tests"]
            tc = tests["TEST_CODE"]
            row.update({"n_test_code_files": len(tc), "n_test_support_files": len(tests["TEST_SUPPORT"]),
                        "n_eval_files": len(tests["EVAL"]), "n_ci_config_files": len(tests["CI_CONFIG"])})
            for role, lst in tests.items():
                for r in lst:
                    test_files.append({"repository": repo, "pull_request_number": n, "role": role, "path": r["path"],
                                       "old_path": r.get("old_path"), "status": r["status"], "n_added": r["n_added"],
                                       "n_deleted": r["n_deleted"], "test_level": r.get("test_level", ""),
                                       "snapshot_like": yn(r.get("snapshot_like")) if role == "TEST_SUPPORT" else "",
                                       "role_rule_id": r["role_rule_id"]})
            for r in res["files"]:
                if "BINARY_HARNESS_PATH" in r["notes"]:
                    issue("screen", repo, "BINARY_FILE_ON_HARNESS_PATH", pr=n, detail=r["path"])
                ca = r.get("content_analysis") or {}
                if ca.get("reason") in ("blob_unavailable", "parse_failed") and (r["role"] in HARNESS_TYPES):
                    issue("screen", repo, f"CONTENT_ANALYSIS_{ca['reason'].upper()}", pr=n, recovered="PARTIALLY",
                          detail=f"{r['path']}: fell back to changed-line rules")
            types = res["candidate_types"]
            if types:
                row.update(screen_status="HAS_CANDIDATE", screen_reason="")
            elif ev["evidence_status"] == "COMPLETE":
                row.update(screen_status="NO_CANDIDATE", screen_reason="")
            else:
                row.update(screen_status="NOT_SCREENED", screen_reason="PARTIAL_EVIDENCE_NO_CANDIDATE_FOUND")
            row["candidate_types"] = ";".join(types)
            row["n_candidate_events"] = len(types)
            st = Counter(r["status"] for r in tc)
            levels = sorted({r.get("test_level", "") for r in tc} - {""})
            for t in types:
                pairs = res["by_type"][t]
                eid = f"{s}|PR{n}|{t}"
                methods = sorted({m for _, sg in pairs for m in sg["methods"]})
                rids = sorted({x for _, sg in pairs for x in sg["rule_ids"]})
                subtypes = sorted({sg.get("tool_subtype") for _, sg in pairs if sg.get("tool_subtype")})
                events.append({
                    "event_id": eid, "repository": repo, "pull_request_number": n, "candidate_harness_type": t,
                    "merged_at_utc": det["merged_at"], "base_ref": det["base"]["ref"],
                    "merge_commit_sha": det.get("merge_commit_sha"), "evidence_status": ev["evidence_status"],
                    "diff_source": ev["diff_source"], "evidence_ref": screen_doc["diff_evidence_id"] or ";".join(ev.get("files_request_ids", [])),
                    "screen_ref": run.rel(screen_ref), "hit_file_count": len({r["path"] for r, _ in pairs}),
                    "hit_line_count": sum(sg["n_lines"] for _, sg in pairs), "detection_methods": ";".join(methods),
                    "rule_ids": ";".join(rids), "rule_version": res["rule_version"], "detector_version": DETECTOR_VERSION,
                    "tool_subtype": ("MIXED" if len(subtypes) > 1 else (subtypes[0] if subtypes else "")) if t == "TOOL" else "",
                    "other_candidate_types_in_pr": ";".join(x for x in types if x != t),
                    "pr_changed_files": det.get("changed_files"), "pr_test_code_files": len(tc),
                    "pr_test_code_added": st.get("A", 0), "pr_test_code_modified": st.get("M", 0),
                    "pr_test_code_deleted": st.get("D", 0), "pr_test_code_renamed": st.get("R", 0) + st.get("C", 0),
                    "pr_test_support_files": len(tests["TEST_SUPPORT"]),
                    "pr_snapshot_like_files": sum(1 for r in tests["TEST_SUPPORT"] if r.get("snapshot_like")),
                    "pr_eval_files": len(tests["EVAL"]), "pr_ci_config_files": len(tests["CI_CONFIG"]),
                    "test_levels_changed": ";".join(levels), "author_is_bot": row["author_is_bot"], "run_id": run.run_id})
                for r, sg in pairs:
                    hits.append({"event_id": eid, "repository": repo, "pull_request_number": n,
                                 "candidate_harness_type": t, "path": r["path"], "old_path": r.get("old_path"),
                                 "file_status": r["status"], "path_role": r["role"], "methods": ";".join(sg["methods"]),
                                 "rule_ids": ";".join(sg["rule_ids"]), "n_lines": sg["n_lines"],
                                 "hunk_indexes": ";".join(str(h) for h in sg["hunks"]),
                                 "content_analysis": (r.get("content_analysis") or {}).get("method", ""),
                                 "screen_ref": run.rel(screen_ref)})
            for r in res["files"]:
                audit.append((repo, r["path"], r["role"], n))
            inventory.append(row)
        per_repo[repo] = {"enumeration_complete": enumeration_complete, "incomplete_segments": incomplete_segments,
                          "merged_month": dict(merged_month), "crosscheck": cc}
        if cc:
            for c in cc["unmapped_commits"]:
                assoc = [p for p in c["associated_prs"] if p.get("merged_at")]
                claimed = c.get("subject_claimed_pr")
                if assoc:
                    code, rec_ = "FIRST_PARENT_COMMIT_MAPPED_VIA_COMMIT_PULLS", "YES"
                elif claimed is not None and claimed in sources:
                    code, rec_ = "FIRST_PARENT_COMMIT_MAPPED_VIA_SUBJECT_PR_VERIFIED", "YES"
                elif claimed is not None:
                    code, rec_ = "FIRST_PARENT_COMMIT_SUBJECT_PR_NOT_ACCESSIBLE", "NO"
                else:
                    code, rec_ = "FIRST_PARENT_COMMIT_WITHOUT_PR", "NO"
                issue("crosscheck", repo, code, recovered=rec_, pr=claimed if claimed is not None else None,
                      start=c["committer_date"],
                      detail=f"commit {c['sha'][:12]} parents={c['n_parents']} commit_pulls={[p['number'] for p in assoc]} "
                             f"claimed_pr={claimed} claimed_pr_http={c.get('subject_claimed_pr_detail_status')}",
                      ref=c.get("request_id") or "")
            for n in cc["in_scope_prs_merge_commit_not_on_first_parent"]:
                issue("crosscheck", repo, "MERGE_COMMIT_NOT_ON_FIRST_PARENT", pr=n, recovered="NO",
                      detail="merge_commit_sha not found on default-branch first-parent history in window")
    return {"inventory": inventory, "events": events, "hits": hits, "test_files": test_files, "issues": issues,
            "enum_rows": enum_rows, "audit": audit, "per_repo": per_repo, "idx": idx, "preflight": preflight}


# ============================================================================================ manifest

def evidence_manifest(run: Run, idx: RequestIndex, inventory: list[dict]) -> list[dict]:
    adopted = set()
    for r in inventory:
        for k in ("detail_evidence_id", "diff_evidence_id"):
            if r.get(k):
                adopted.add(r[k])
        for x in (r.get("files_evidence_ids") or "").split(";"):
            if x:
                adopted.add(x)
    rows = []
    for rec in idx.all:
        if not rec.get("stored_path"):
            continue
        p = ROOT / rec["stored_path"]
        rows.append({"evidence_id": rec["request_id"], "evidence_kind": rec["kind"], "repository": rec["repository"],
                     "pull_request_number": rec.get("pull_request_number"), "logical_key": rec.get("logical_key"),
                     "relative_path": rec["stored_path"], "source": rec["url"] + (
                         "?" + "&".join(f"{k}={v}" for k, v in rec["params"].items()) if rec.get("params") else ""),
                     "accept": rec.get("accept"), "retrieved_at_utc": rec.get("received_at_utc"),
                     "http_status": rec.get("status"), "attempt": rec.get("attempt"), "bytes": rec.get("body_bytes"),
                     "stored_bytes": p.stat().st_size if p.exists() else None, "sha256": rec.get("body_sha256"),
                     "compression": "gzip", "adopted": yn(rec["request_id"] in adopted)})
    for mp in sorted((run.evidence / "git_recovered").glob("*/PR*.meta.json")):
        m = json.loads(mp.read_text(encoding="utf-8"))
        if not m.get("stored_path"):
            continue
        p = ROOT / m["stored_path"]
        rows.append({"evidence_id": m["evidence_id"], "evidence_kind": "git_recovered_diff", "repository": m["repository"],
                     "pull_request_number": m["number"], "logical_key": f"{m['repository']}#{m['number']}:git_diff",
                     "relative_path": m["stored_path"], "source": m["command"], "accept": "",
                     "retrieved_at_utc": m["created_at_utc"], "http_status": "", "attempt": "", "bytes": m["bytes"],
                     "stored_bytes": p.stat().st_size, "sha256": m["sha256"], "compression": "gzip",
                     "adopted": yn(m.get("verified"))})
    for ip in sorted((run.evidence / "blobs").glob("*_index.jsonl")):
        repo = next(r for r in REPOS if slug(r) == ip.name[:-len("_index.jsonl")])
        seen = set()
        for line in ip.read_text(encoding="utf-8").splitlines():
            b = json.loads(line)
            if b["status"] != "OK" or b["sha"] in seen:
                continue
            seen.add(b["sha"])
            p = ROOT / b["stored_path"]
            rows.append({"evidence_id": f"BLOB:{slug(repo)}:{b['sha']}", "evidence_kind": "git_blob",
                         "repository": repo, "pull_request_number": b["pr"], "logical_key": f"{repo}:blob:{b['abbrev']}",
                         "relative_path": b["stored_path"], "source": f"git cat-file blob {b['sha']}", "accept": "",
                         "retrieved_at_utc": "", "http_status": "", "attempt": "", "bytes": b["bytes"],
                         "stored_bytes": p.stat().st_size, "sha256": b["sha256"], "compression": "gzip",
                         "adopted": "YES"})
    return rows


# ============================================================================================ figures

COL = {"text": "#0b0b0b", "text2": "#52514e", "muted": "#8a8984", "grid": "#e4e3df", "surface": "#fcfcfb"}
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]


def _style(ax, fig):
    fig.patch.set_facecolor(COL["surface"])
    ax.set_facecolor(COL["surface"])
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(COL["muted"])
    ax.tick_params(colors=COL["text2"], labelsize=9)
    ax.yaxis.grid(True, color=COL["grid"], linewidth=0.8)
    ax.set_axisbelow(True)


def figures(run: Run, inventory: list[dict], events: list[dict], per_repo: dict) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    figdir, datadir = run.output / "figures", run.output / "figure_data"
    figdir.mkdir(parents=True, exist_ok=True)
    datadir.mkdir(parents=True, exist_ok=True)
    months = []
    d = dt.date(2026, 4, 1)
    while d < dt.date(2026, 10, 1):
        months.append(d.strftime("%Y-%m"))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    names = [SHORT[r] for r in REPOS]
    out = {}

    # ---- 1. monthly volume
    rows = []
    for r in REPOS:
        inc = per_repo.get(r, {}).get("incomplete_segments", [])
        for m in months:
            n = sum(1 for x in inventory if x["repository"] == r and x.get("scope_status") == "IN_SCOPE"
                    and (x.get("merged_at_utc") or "").startswith(m))
            ms, me = f"{m}-01T00:00:00Z", None
            complete = per_repo.get(r, {}).get("enumeration_complete", False) and not any(
                a < (dt.datetime.strptime(m + "-01", "%Y-%m-%d") + dt.timedelta(days=32)).strftime("%Y-%m-01T00:00:00Z")
                and b > ms for a, b in inc)
            rows.append({"repository": SHORT[r], "month": m, "in_scope_merged_prs": n,
                         "enumeration_complete": yn(complete)})
    write_csv(datadir / "pr_volume_by_month.csv", rows, ["repository", "month", "in_scope_merged_prs", "enumeration_complete"])
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
    _style(ax, fig)
    w = 0.2
    any_incomplete = False
    for i, name in enumerate(names):
        vals = [next(x for x in rows if x["repository"] == name and x["month"] == m) for m in months]
        xs = [j + (i - 1.5) * w for j in range(len(months))]
        bars = ax.bar(xs, [v["in_scope_merged_prs"] for v in vals], width=w - 0.02, color=SERIES[i], label=name,
                      edgecolor=COL["surface"], linewidth=1)
        for b, v in zip(bars, vals):
            if v["enumeration_complete"] != "YES":
                any_incomplete = True
                b.set_hatch("///")
                b.set_alpha(0.55)
            ax.annotate(str(v["in_scope_merged_prs"]), (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=6.5, color=COL["text2"], xytext=(0, 1.5),
                        textcoords="offset points")
    ax.set_ylim(0, max([x["in_scope_merged_prs"] for x in rows] + [1]) * 1.1)
    ax.set_xticks(range(len(months)))
    ax.set_xticklabels(months)
    ax.set_ylabel("Merged PRs into default branch", color=COL["text2"], fontsize=9.5)
    ax.set_title("In-scope merged PRs per month (Apr–Sep 2026, UTC)", color=COL["text"], fontsize=12, loc="left")
    handles, labels = ax.get_legend_handles_labels()
    if any_incomplete:
        handles.append(Patch(facecolor="white", edgecolor=COL["muted"], hatch="///"))
        labels.append("Enumeration incomplete")
    ax.legend(handles, labels, frameon=False, fontsize=9, ncol=5, loc="upper left", bbox_to_anchor=(0, -0.08))
    note = "Hatched bars: enumeration not fully verified for that month." if any_incomplete else \
        "All months enumerated and reconciled (search segments + full pull-list crawl)."
    fig.text(0.01, 0.01, note, fontsize=8, color=COL["muted"])
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figdir / "pr_volume_by_month.png", facecolor=COL["surface"])
    plt.close(fig)
    out["pr_volume_by_month"] = rows

    # ---- 2. evidence coverage
    statuses = ["COMPLETE", "PARTIAL", "UNAVAILABLE"]
    rows = []
    for r in REPOS:
        ins = [x for x in inventory if x["repository"] == r and x.get("scope_status") == "IN_SCOPE"]
        for s_ in statuses:
            rows.append({"repository": SHORT[r], "evidence_status": s_,
                         "n_prs": sum(1 for x in ins if x.get("evidence_status") == s_), "denominator_in_scope_prs": len(ins)})
    write_csv(datadir / "evidence_coverage_by_repository.csv", rows,
              ["repository", "evidence_status", "n_prs", "denominator_in_scope_prs"])
    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    _style(ax, fig)
    bottoms = [0] * len(names)
    for k, s_ in enumerate(statuses):
        vals = [next(x["n_prs"] for x in rows if x["repository"] == nm and x["evidence_status"] == s_) for nm in names]
        bars = ax.bar(names, vals, bottom=bottoms, color=SERIES[k], label=s_.title(), width=0.55,
                      edgecolor=COL["surface"], linewidth=2)
        for b, v, bt in zip(bars, vals, bottoms):
            if v:
                ax.annotate(f"{v}", (b.get_x() + b.get_width() + 0.02, bt + v / 2), va="center", ha="left",
                            fontsize=8, color=COL["text2"])
        bottoms = [a + b for a, b in zip(bottoms, vals)]
    for i, nm in enumerate(names):
        den = next(x["denominator_in_scope_prs"] for x in rows if x["repository"] == nm)
        ax.annotate(f"n = {den}", (i, bottoms[i]), ha="center", va="bottom", fontsize=9, color=COL["text"],
                    xytext=(0, 3), textcoords="offset points")
    ax.set_ylim(0, max(max(bottoms), 1) * 1.12)
    ax.set_ylabel("In-scope merged PRs", color=COL["text2"], fontsize=9.5)
    ax.set_title("Change-evidence coverage by repository", color=COL["text"], fontsize=12, loc="left")
    ax.legend(frameon=False, fontsize=9, ncol=3, loc="upper left", bbox_to_anchor=(0, -0.07))
    fig.text(0.01, 0.01, "Denominator n = in-scope PRs (merged into the default branch inside the window).",
             fontsize=8, color=COL["muted"])
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figdir / "evidence_coverage_by_repository.png", facecolor=COL["surface"])
    plt.close(fig)
    out["evidence_coverage_by_repository"] = rows

    # ---- 3. provisional candidates
    rows = []
    for r in REPOS:
        screened = sum(1 for x in inventory if x["repository"] == r and x.get("screen_status") in ("HAS_CANDIDATE", "NO_CANDIDATE"))
        has_cand = sum(1 for x in inventory if x["repository"] == r and x.get("screen_status") == "HAS_CANDIDATE")
        for t in HARNESS_TYPES:
            rows.append({"repository": SHORT[r], "candidate_harness_type": t,
                         "n_candidate_events": sum(1 for e in events if e["repository"] == r and e["candidate_harness_type"] == t),
                         "screened_prs": screened, "prs_with_candidate": has_cand})
    write_csv(datadir / "provisional_candidates_by_type.csv", rows,
              ["repository", "candidate_harness_type", "n_candidate_events", "screened_prs", "prs_with_candidate"])
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=150)
    _style(ax, fig)
    w = 0.26
    labels_t = {"TOOL": "Tool", "WORKFLOW": "Workflow", "RUNTIME_PROMPT": "Runtime Prompt"}
    for k, t in enumerate(HARNESS_TYPES):
        vals = [next(x["n_candidate_events"] for x in rows if x["repository"] == nm and x["candidate_harness_type"] == t)
                for nm in names]
        xs = [i + (k - 1) * w for i in range(len(names))]
        bars = ax.bar(xs, vals, width=w - 0.03, color=SERIES[k], label=labels_t[t], edgecolor=COL["surface"], linewidth=1)
        for b, v in zip(bars, vals):
            ax.annotate(str(v), (b.get_x() + b.get_width() / 2, b.get_height()), ha="center", va="bottom",
                        fontsize=8, color=COL["text2"], xytext=(0, 2), textcoords="offset points")
    ax.set_ylim(0, max([x["n_candidate_events"] for x in rows] + [1]) * 1.1)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels([f"{nm}\n(screened PRs = {next(x['screened_prs'] for x in rows if x['repository'] == nm)})"
                        for nm in names])
    ax.set_ylabel("Candidate events (PR × type)", color=COL["text2"], fontsize=9.5)
    ax.set_title("Provisional Candidates by harness type (rule-based, not validated)", color=COL["text"],
                 fontsize=12, loc="left")
    ax.legend(frameon=False, fontsize=9, ncol=3, loc="upper left", bbox_to_anchor=(0, -0.13))
    fig.text(0.01, 0.01, "Counts use only in-scope PRs whose screening completed (HAS_CANDIDATE or NO_CANDIDATE); "
                         "NOT_SCREENED PRs are excluded.", fontsize=8, color=COL["muted"])
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figdir / "provisional_candidates_by_type.png", facecolor=COL["surface"])
    plt.close(fig)
    out["provisional_candidates_by_type"] = rows
    return out
