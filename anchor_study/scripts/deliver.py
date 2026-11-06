"""Write the deliverable tables, column guide, summary and run manifest; run acceptance checks."""
from __future__ import annotations

import gzip
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from common import (REPOS, ROOT, SHORT, STUDY, WINDOW_END, WINDOW_START, Run, environment_versions, sha256_bytes,
                    slug, utcnow, write_text_atomic)
from export import build, evidence_manifest, figures, write_csv
from screen import DETECTOR_VERSION, HARNESS_TYPES, load_rules

INVENTORY_COLS = [
    "repository", "pull_request_number", "pr_url", "merged_at_utc", "created_at_utc", "base_ref", "default_branch",
    "scope_status", "scope_reason", "evidence_status", "evidence_reason", "diff_source", "screen_status",
    "screen_reason", "candidate_types", "n_candidate_events", "changed_files", "additions", "deletions", "commits",
    "n_files_list", "n_files_diff", "n_binary_files", "n_patch_missing", "n_test_code_files", "n_test_support_files",
    "n_eval_files", "n_ci_config_files", "base_sha", "head_sha", "merge_commit_sha", "merge_commit_on_first_parent",
    "author_login", "author_type", "author_is_bot", "enumeration_sources", "detail_evidence_id", "files_evidence_ids",
    "diff_evidence_id", "recovered_diff_evidence_id", "screen_ref", "rule_version", "run_id"]
EVENT_COLS = [
    "event_id", "repository", "pull_request_number", "candidate_harness_type", "merged_at_utc", "base_ref",
    "merge_commit_sha", "evidence_status", "diff_source", "evidence_ref", "screen_ref", "hit_file_count",
    "hit_line_count", "detection_methods", "rule_ids", "rule_version", "detector_version", "tool_subtype",
    "other_candidate_types_in_pr", "pr_changed_files", "pr_test_code_files", "pr_test_code_added",
    "pr_test_code_modified", "pr_test_code_deleted", "pr_test_code_renamed", "pr_test_support_files",
    "pr_snapshot_like_files", "pr_eval_files", "pr_ci_config_files", "test_levels_changed", "author_is_bot", "run_id"]
HIT_COLS = ["event_id", "repository", "pull_request_number", "candidate_harness_type", "path", "old_path",
            "file_status", "path_role", "methods", "rule_ids", "n_lines", "hunk_indexes", "content_analysis", "screen_ref"]
TEST_COLS = ["repository", "pull_request_number", "role", "path", "old_path", "status", "n_added", "n_deleted",
             "test_level", "snapshot_like", "role_rule_id"]
MANIFEST_COLS = ["evidence_id", "evidence_kind", "repository", "pull_request_number", "logical_key", "relative_path",
                 "source", "accept", "retrieved_at_utc", "http_status", "attempt", "bytes", "stored_bytes", "sha256",
                 "compression", "adopted"]
ISSUE_COLS = ["issue_id", "stage", "repository", "pull_request_number", "date_start_utc", "date_end_utc_exclusive",
              "reason_code", "detail", "recovered", "reference"]
ENUM_COLS = ["repository", "source", "segment_start_utc", "segment_end_utc_exclusive", "query", "status",
             "total_count", "unique_items", "pages", "incomplete_results", "request_ids", "note"]
AUDIT_COLS = ["repository", "directory", "path_role", "n_file_changes", "n_prs", "flag"]

GUIDE = {
 "anchor_raw_events.csv": {
  "_": "One row per repository + pull_request_number + candidate_harness_type (provisional, rule-based). Sorted by repository, PR number, type (TOOL, WORKFLOW, RUNTIME_PROMPT).",
  "event_id": "Unique id '<owner>_<repo>|PR<number>|<TYPE>'.",
  "repository": "GitHub owner/name.",
  "pull_request_number": "PR number; unique only together with repository.",
  "candidate_harness_type": "TOOL, WORKFLOW or RUNTIME_PROMPT. Provisional clue only; not a final label.",
  "merged_at_utc": "merged_at from the PR detail endpoint (ISO-8601 UTC).",
  "base_ref": "Target branch from the PR detail (always the default branch for rows in this table).",
  "merge_commit_sha": "merge_commit_sha from the PR detail.",
  "evidence_status": "COMPLETE or PARTIAL (see pr_inventory.evidence_reason).",
  "diff_source": "API_DIFF (GitHub PR diff), GIT_RECOVERED (verified git diff, see evidence_manifest) or FILES_API_PATCHES.",
  "evidence_ref": "evidence_id of the adopted diff in evidence_manifest.csv (request id or GITDIFF:...).",
  "screen_ref": "Relative path (from anchor_study/) of the per-PR screening record with file roles, signals and hunk indexes.",
  "hit_file_count": "Number of changed files that produced a signal for this type.",
  "hit_line_count": "Changed lines supporting the signal (non-comment, non-logging for TOOL/WORKFLOW; matched prompt lines for inline prompt regex).",
  "detection_methods": "Signal methods: CODE_PY_AST, CODE_TS_TOKENS, CODE_LINES, STRING_LITERAL_ONLY, FILE_ADDED_OR_DELETED, PROMPT_FILE_CONTENT, PROMPT_FILE_LINES, INLINE_REGEX, INLINE_PY_AST, INLINE_TS_TOKENS.",
  "rule_ids": "Rule identifiers '<family>[<index>]' in config/rules/<repo>.json (rule_version).",
  "rule_version": "Version of the repository rule file used.",
  "detector_version": "Version of the screening code.",
  "tool_subtype": "TOOL rows only, where the repository defines tool_integration paths: CORE, INTEGRATION or MIXED; blank otherwise.",
  "other_candidate_types_in_pr": "Other candidate types found in the same PR.",
  "pr_changed_files": "changed_files from the PR detail.",
  "pr_test_code_files": "Changed files classified TEST_CODE in the PR (test-file clue; not correspondence).",
  "pr_test_code_added": "TEST_CODE files added.",
  "pr_test_code_modified": "TEST_CODE files modified.",
  "pr_test_code_deleted": "TEST_CODE files deleted.",
  "pr_test_code_renamed": "TEST_CODE files renamed or copied.",
  "pr_test_support_files": "Changed TEST_SUPPORT files (fixtures, snapshots, helpers).",
  "pr_snapshot_like_files": "TEST_SUPPORT files whose path looks like a snapshot/golden/cassette.",
  "pr_eval_files": "Changed EVAL files.",
  "pr_ci_config_files": "Changed CI_CONFIG files.",
  "test_levels_changed": "Path-based test level hints of changed TEST_CODE files (UNIT, INTEGRATION, E2E, UNSPECIFIED).",
  "author_is_bot": "YES if the PR author is a GitHub Bot account or has a bot-like login.",
  "run_id": "Collection run id."},
 "pr_inventory.csv": {
  "_": "One row per repository + pull_request_number for every merged PR found in the window (all target branches).",
  "pr_url": "GitHub web URL.", "merged_at_utc": "From PR detail (fallback: enumeration source when detail is unavailable).",
  "created_at_utc": "From PR detail.", "base_ref": "Target branch.", "default_branch": "Repository default branch at preflight time.",
  "scope_status": "IN_SCOPE (merged into the default branch inside the window), OUT_OF_SCOPE or UNKNOWN.",
  "scope_reason": "Reason code for scope_status.",
  "evidence_status": "COMPLETE, PARTIAL, UNAVAILABLE for in-scope PRs; NOT_COLLECTED for out-of-scope PRs (metadata only).",
  "evidence_reason": "Semicolon-separated reason codes (e.g. DIFF_HTTP_406, FILES_API_CAP_3000, FILES_COUNT_MISMATCH_...).",
  "diff_source": "Adopted change evidence (API_DIFF, GIT_RECOVERED, FILES_API_PATCHES, NONE).",
  "screen_status": "HAS_CANDIDATE, NO_CANDIDATE (complete evidence, screened, nothing found) or NOT_SCREENED.",
  "screen_reason": "Reason for NOT_SCREENED (OUT_OF_SCOPE, UNKNOWN, EVIDENCE_UNAVAILABLE, PARTIAL_EVIDENCE_NO_CANDIDATE_FOUND, SCREENING_ERROR_*).",
  "candidate_types": "Candidate types found (semicolon-separated).", "n_candidate_events": "Number of Anchor rows for this PR.",
  "changed_files": "From PR detail.", "additions": "From PR detail.", "deletions": "From PR detail.", "commits": "From PR detail.",
  "n_files_list": "Files returned by the paginated files API.", "n_files_diff": "Files in the parsed API diff.",
  "n_binary_files": "Binary files in the parsed API diff.", "n_patch_missing": "Files API entries without a 'patch' field.",
  "n_test_code_files": "TEST_CODE files changed.", "n_test_support_files": "TEST_SUPPORT files changed.",
  "n_eval_files": "EVAL files changed.", "n_ci_config_files": "CI_CONFIG files changed.",
  "base_sha": "base.sha from PR detail.", "head_sha": "head.sha from PR detail.", "merge_commit_sha": "From PR detail.",
  "merge_commit_on_first_parent": "YES if merge_commit_sha is on the default-branch first-parent history in the window.",
  "author_login": "PR author login (source identifier, unchanged).", "author_type": "User or Bot.",
  "author_is_bot": "YES/NO.", "enumeration_sources": "search, pulls_list, commit_pulls (which sources found the PR).",
  "detail_evidence_id": "evidence_id of the adopted PR detail response.",
  "files_evidence_ids": "evidence_ids of the adopted files pages.", "diff_evidence_id": "evidence_id of the API diff response.",
  "recovered_diff_evidence_id": "evidence_id of a verified git-recovered diff, if any.",
  "screen_ref": "Per-PR screening record (relative path).", "rule_version": "Rule file version.", "run_id": "Run id."},
 "candidate_file_hits.csv": {"_": "One row per Anchor event x supporting file. Joins to anchor_raw_events on event_id.",
  "path": "Changed file path (new path).", "old_path": "Previous path for renames/copies.",
  "file_status": "A, M, D, R or C.", "path_role": "Role assigned by the path rules.",
  "methods": "Signal methods for this file.", "rule_ids": "Rules that fired.", "n_lines": "Supporting changed lines.",
  "hunk_indexes": "0-based hunk indexes in the adopted diff for this file.",
  "content_analysis": "PY_AST, TS_TOKENS or NONE (line rules only).", "screen_ref": "Per-PR screening record."},
 "pr_test_clue_files.csv": {"_": "One row per changed TEST_CODE, TEST_SUPPORT, EVAL or CI_CONFIG file in screened in-scope PRs.",
  "role": "TEST_CODE, TEST_SUPPORT, EVAL or CI_CONFIG.", "status": "A, M, D, R or C.",
  "test_level": "Path-based hint for TEST_CODE.", "snapshot_like": "TEST_SUPPORT only.", "role_rule_id": "Rule that assigned the role."},
 "evidence_manifest.csv": {"_": "Every archived response body, verified git-recovered diff and archived blob.",
  "evidence_id": "Request id, GITDIFF:<repo>:<n>:<sha12> or BLOB:<repo>:<sha1>.",
  "evidence_kind": "preflight, enumerate_search, enumerate_pulls_list, pr_detail, pr_files, pr_diff, crosscheck_commit_pulls, git_recovered_diff, git_blob.",
  "logical_key": "Logical request key used for resume/adoption.", "relative_path": "Path from anchor_study/ (gzip).",
  "source": "Request URL with query parameters (no credentials) or git command.", "accept": "Accept header used.",
  "retrieved_at_utc": "Response time.", "http_status": "HTTP status.", "attempt": "Attempt number.",
  "bytes": "Uncompressed body size.", "stored_bytes": "Compressed size on disk.",
  "sha256": "SHA-256 of the uncompressed body.", "compression": "gzip (lossless).",
  "adopted": "YES if this version is the one referenced by the inventory."},
 "collection_issues.csv": {"_": "Known gaps, conflicts and recoveries.", "issue_id": "Sequential id.",
  "stage": "Pipeline stage.", "reason_code": "English reason code.", "detail": "Short English detail.",
  "recovered": "YES, PARTIALLY or NO.", "reference": "Related evidence id, if any."},
 "enumeration_ledger.csv": {"_": "Every enumeration query segment and the pull-list crawl, with counts and request ids."},
 "rule_path_audit.csv": {"_": "Changed-path directories (depth 4) per role in screened PRs; 'flag' marks frequently changed NON_HARNESS directories inside agent-runtime packages for rule review."},
}


def rule_audit(audit: list) -> list[dict]:
    agg = defaultdict(lambda: [0, set()])
    for repo, path, role, pr in audit:
        d = "/".join(path.split("/")[:4]) if path.count("/") >= 4 else "/".join(path.split("/")[:-1]) or "."
        agg[(repo, d, role)][0] += 1
        agg[(repo, d, role)][1].add(pr)
    rows = []
    runtime_roots = {"crewAIInc/crewAI": ("lib/crewai/src/crewai",), "langchain-ai/deepagents": ("libs/deepagents/deepagents",),
                     "OpenHands/software-agent-sdk": ("openhands-sdk/openhands/sdk", "openhands-tools/openhands/tools"),
                     "QwenLM/qwen-code": ("packages/core/src",)}
    for (repo, d, role), (cnt, prs) in agg.items():
        flag = ""
        if role == "NON_HARNESS" and len(prs) >= 10 and d.startswith(runtime_roots.get(repo, ("~",))):
            flag = "REVIEW_FREQUENT_NON_HARNESS_IN_RUNTIME"
        rows.append({"repository": repo, "directory": d, "path_role": role, "n_file_changes": cnt, "n_prs": len(prs), "flag": flag})
    rows.sort(key=lambda r: (r["repository"], -r["n_file_changes"], r["directory"], r["path_role"]))
    return rows


def deliver(run: Run, status_override: str | None = None) -> dict:
    B = build(run)
    inv = sorted(B["inventory"], key=lambda r: (r["repository"], r["pull_request_number"]))
    order = {t: i for i, t in enumerate(HARNESS_TYPES)}
    ev = sorted(B["events"], key=lambda r: (r["repository"], r["pull_request_number"], order[r["candidate_harness_type"]]))
    hits = sorted(B["hits"], key=lambda r: (r["event_id"], r["path"]))
    tests = sorted(B["test_files"], key=lambda r: (r["repository"], r["pull_request_number"], r["role"], r["path"]))
    issues = B["issues"]
    for i, it in enumerate(issues, 1):
        it["issue_id"] = f"ISS{i:05d}"
    out = run.output
    write_csv(out / "pr_inventory.csv", inv, INVENTORY_COLS)
    write_csv(out / "anchor_raw_events.csv", ev, EVENT_COLS)
    write_csv(out / "candidate_file_hits.csv", hits, HIT_COLS)
    write_csv(out / "pr_test_clue_files.csv", tests, TEST_COLS)
    man = evidence_manifest(run, B["idx"], inv)
    write_csv(out / "evidence_manifest.csv", man, MANIFEST_COLS)
    write_csv(out / "collection_issues.csv", issues, ISSUE_COLS)
    write_csv(out / "enumeration_ledger.csv", B["enum_rows"], ENUM_COLS)
    write_csv(out / "rule_path_audit.csv", rule_audit(B["audit"]), AUDIT_COLS)
    guide_rows = []
    cols_by_file = {"anchor_raw_events.csv": EVENT_COLS, "pr_inventory.csv": INVENTORY_COLS,
                    "candidate_file_hits.csv": HIT_COLS, "pr_test_clue_files.csv": TEST_COLS,
                    "evidence_manifest.csv": MANIFEST_COLS, "collection_issues.csv": ISSUE_COLS,
                    "enumeration_ledger.csv": ENUM_COLS, "rule_path_audit.csv": AUDIT_COLS}
    for fn, cols in cols_by_file.items():
        g = GUIDE.get(fn, {})
        guide_rows.append({"file": fn, "position": 0, "column_name": "(table)", "description": g.get("_", "")})
        for i, c in enumerate(cols, 1):
            desc = g.get(c) or GUIDE["anchor_raw_events.csv"].get(c) or GUIDE["pr_inventory.csv"].get(c) or ""
            guide_rows.append({"file": fn, "position": i, "column_name": c, "description": desc})
    write_csv(out / "column_guide.csv", guide_rows, ["file", "position", "column_name", "description"])
    figs = figures(run, inv, ev, B["per_repo"])
    summary = summarize(run, inv, ev, issues, B, figs)
    checks = validate(run, inv, ev, man, figs)
    status = "COMPLETE" if all(c["result"] == "PASS" for c in checks if c["blocking"]) and all(
        B["per_repo"].get(r, {}).get("enumeration_complete") for r in REPOS) else "PARTIAL"
    if status_override:
        status = status_override
    write_summary(run, summary, checks, status)
    manifest = {
        "run_id": run.run_id, "smoke": run.smoke, "generated_at_utc": utcnow(), "acceptance_status": status,
        "window": {"start_utc": WINDOW_START, "end_utc_exclusive": WINDOW_END}, "repositories": REPOS,
        "default_branches": {r: B["preflight"]["repositories"][r]["default_branch"] for r in REPOS},
        "detector_version": DETECTOR_VERSION,
        "rule_versions": {r: load_rules(r)["version"] for r in REPOS},
        "rule_file_sha256": {r: sha256_bytes((ROOT / "config" / "rules" / f"{slug(r)}.json").read_bytes()) for r in REPOS},
        "config_sha256": sha256_bytes((ROOT / "config" / "study.json").read_bytes()),
        "script_sha256": {p.name: sha256_bytes(p.read_bytes()) for p in sorted((ROOT / "scripts").glob("*.py"))},
        "environment": environment_versions(), "preflight": B["preflight"],
        "coverage": summary["per_repo"], "acceptance_checks": checks,
        "data_snapshot": {"raw_dir": run.rel(run.raw), "evidence_dir": run.rel(run.evidence),
                          "n_archived_responses": sum(1 for m in man if m["evidence_kind"] not in ("git_recovered_diff", "git_blob")),
                          "n_recovered_diffs": sum(1 for m in man if m["evidence_kind"] == "git_recovered_diff"),
                          "n_blobs": sum(1 for m in man if m["evidence_kind"] == "git_blob"),
                          "requests_log": run.rel(run.raw / "requests.jsonl")},
        "rebuild_command": f"py -3.12 scripts/anchor.py export --run-id {run.run_id}" + (" --smoke" if run.smoke else ""),
    }
    write_text_atomic(out / "run_manifest.json", json.dumps(manifest, indent=1, default=str))
    return manifest


def summarize(run, inv, ev, issues, B, figs) -> dict:
    per = {}
    for r in REPOS:
        rows = [x for x in inv if x["repository"] == r]
        ins = [x for x in rows if x.get("scope_status") == "IN_SCOPE"]
        per[r] = {
            "discovered_prs": len(rows), "in_scope": len(ins),
            "out_of_scope": sum(1 for x in rows if x.get("scope_status") == "OUT_OF_SCOPE"),
            "unknown_scope": sum(1 for x in rows if x.get("scope_status") == "UNKNOWN"),
            "evidence_complete": sum(1 for x in ins if x.get("evidence_status") == "COMPLETE"),
            "evidence_partial": sum(1 for x in ins if x.get("evidence_status") == "PARTIAL"),
            "evidence_unavailable": sum(1 for x in ins if x.get("evidence_status") == "UNAVAILABLE"),
            "screened": sum(1 for x in ins if x.get("screen_status") in ("HAS_CANDIDATE", "NO_CANDIDATE")),
            "not_screened_in_scope": sum(1 for x in ins if x.get("screen_status") == "NOT_SCREENED"),
            "prs_with_candidate": sum(1 for x in ins if x.get("screen_status") == "HAS_CANDIDATE"),
            "candidate_events": sum(1 for e in ev if e["repository"] == r),
            "events_by_type": {t: sum(1 for e in ev if e["repository"] == r and e["candidate_harness_type"] == t)
                               for t in HARNESS_TYPES},
            "base_refs_seen": dict(Counter(x.get("base_ref") for x in rows)),
            "enumeration_complete": B["per_repo"].get(r, {}).get("enumeration_complete", False),
            "open_issues": sum(1 for i in issues if i["repository"] == r and i["recovered"] != "YES"),
            "issues_by_reason": dict(Counter(i["reason_code"] for i in issues if i["repository"] == r)),
        }
    return {"per_repo": per}


def write_summary(run: Run, summary: dict, checks: list, status: str) -> None:
    L = [f"# Anchor collection summary — run `{run.run_id}`", "",
         f"Acceptance status: **{status}**" + (" (smoke run; not a deliverable)" if run.smoke else ""), "",
         f"Window: merged_at in [{WINDOW_START}, {WINDOW_END}) UTC. Scope: PRs merged into each repository's default branch. "
         "Candidates are provisional rule-based clues (no LLM, no labels, no sampling).", "",
         "## Per-repository counts", "",
         "| Repository | Discovered | In scope | Out of scope | Unknown | Evidence complete | Partial | Unavailable | Screened | Not screened (in scope) | PRs with candidate | Candidate events | Tool | Workflow | Runtime Prompt | Enumeration verified |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r, p in summary["per_repo"].items():
        t = p["events_by_type"]
        L.append(f"| {r} | {p['discovered_prs']} | {p['in_scope']} | {p['out_of_scope']} | {p['unknown_scope']} | "
                 f"{p['evidence_complete']} | {p['evidence_partial']} | {p['evidence_unavailable']} | {p['screened']} | "
                 f"{p['not_screened_in_scope']} | {p['prs_with_candidate']} | {p['candidate_events']} | {t['TOOL']} | "
                 f"{t['WORKFLOW']} | {t['RUNTIME_PROMPT']} | {'YES' if p['enumeration_complete'] else 'NO'} |")
    L += ["", "## Target branches observed", ""]
    for r, p in summary["per_repo"].items():
        L.append(f"- {r}: " + ", ".join(f"`{k}` {v}" for k, v in sorted(p["base_refs_seen"].items(), key=lambda kv: -kv[1])))
    L += ["", "## Issues by reason (see collection_issues.csv)", ""]
    for r, p in summary["per_repo"].items():
        L.append(f"- {r} (unrecovered: {p['open_issues']}): " + (", ".join(f"{k} {v}" for k, v in sorted(p["issues_by_reason"].items())) or "none"))
    L += ["", "## Acceptance checks", "", "| Check | Result | Detail |", "|---|---|---|"]
    for c in checks:
        L.append(f"| {c['check']} | {c['result']} | {c['detail']} |")
    L += ["", "## Rebuild", "", f"`py -3.12 scripts/anchor.py export --run-id {run.run_id}{' --smoke' if run.smoke else ''}` "
          "rebuilds every CSV, figure and figure-data table offline from this run's archive."]
    write_text_atomic(run.output / "collection_summary.md", "\n".join(L) + "\n")


def validate(run: Run, inv, ev, man, figs) -> list[dict]:
    checks = []

    def add(name, ok, detail, blocking=True):
        checks.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail, "blocking": blocking})

    repos = {r["repository"] for r in inv}
    add("only_target_repositories", repos <= set(REPOS), f"{sorted(repos)}")
    oow = [r for r in inv if r.get("scope_status") == "IN_SCOPE" and not (WINDOW_START <= (r.get("merged_at_utc") or "") < WINDOW_END)]
    add("in_scope_rows_inside_window", not oow, f"{len(oow)} violations")
    keys = [(r["repository"], r["pull_request_number"]) for r in inv]
    add("inventory_pr_key_unique", len(keys) == len(set(keys)), f"{len(keys)} rows")
    eids = [e["event_id"] for e in ev]
    add("event_id_unique", len(eids) == len(set(eids)), f"{len(eids)} events")
    ins = {(r["repository"], r["pull_request_number"]) for r in inv if r.get("scope_status") == "IN_SCOPE"}
    bad = [e["event_id"] for e in ev if (e["repository"], e["pull_request_number"]) not in ins]
    add("events_join_in_scope_prs", not bad, f"{len(bad)} orphan events")
    man_ids = {m["evidence_id"]: m for m in man}
    missing_ref = [e["event_id"] for e in ev if any(x not in man_ids for x in e["evidence_ref"].split(";"))]
    add("event_evidence_ref_in_manifest", not missing_ref, f"{len(missing_ref)} missing")
    missing_screen = [e["event_id"] for e in ev if not (ROOT / e["screen_ref"]).exists()]
    add("event_screen_ref_exists", not missing_screen, f"{len(missing_screen)} missing")
    # hash verification of every archived file
    bad_hash, missing_files = [], []
    for m in man:
        p = ROOT / m["relative_path"]
        if not p.exists():
            missing_files.append(m["evidence_id"])
            continue
        with gzip.open(p, "rb") as f:
            if sha256_bytes(f.read()) != m["sha256"]:
                bad_hash.append(m["evidence_id"])
    add("archive_files_present", not missing_files, f"{len(missing_files)} missing of {len(man)}")
    add("archive_sha256_verified", not bad_hash, f"{len(bad_hash)} mismatches of {len(man)}")
    # status vocabularies and partition
    add("scope_partition", all(r.get("scope_status") in ("IN_SCOPE", "OUT_OF_SCOPE", "UNKNOWN") for r in inv),
        "every PR has exactly one scope status")
    add("screen_status_values", all(r.get("screen_status") in ("HAS_CANDIDATE", "NO_CANDIDATE", "NOT_SCREENED") for r in inv), "")
    add("no_illustrative_rows", not any("ILLUSTRATIVE" in json.dumps(e) for e in ev), "")
    # figures vs CSV
    for fn in ("pr_volume_by_month", "evidence_coverage_by_repository", "provisional_candidates_by_type"):
        add(f"figure_{fn}_exists", (run.output / "figures" / f"{fn}.png").exists() and (run.output / "figure_data" / f"{fn}.csv").exists(), "")
    vol = sum(r["in_scope_merged_prs"] for r in figs["pr_volume_by_month"])
    add("figure_volume_matches_inventory", vol == len(ins), f"{vol} vs {len(ins)}")
    cov = sum(r["n_prs"] for r in figs["evidence_coverage_by_repository"])
    add("figure_coverage_matches_inventory", cov == len(ins), f"{cov} vs {len(ins)}")
    cand = sum(r["n_candidate_events"] for r in figs["provisional_candidates_by_type"])
    add("figure_candidates_match_anchor_csv", cand == len(ev), f"{cand} vs {len(ev)}")
    # spot checks: one normal, one multi-type, one no-candidate, one gap
    rnd = random.Random(6221)
    picks = {}
    multi = [r for r in inv if (r.get("n_candidate_events") or 0) >= 2]
    single = [r for r in inv if r.get("n_candidate_events") == 1]
    nocand = [r for r in inv if r.get("screen_status") == "NO_CANDIDATE"]
    gaps = [r for r in inv if r.get("scope_status") == "IN_SCOPE" and r.get("evidence_status") != "COMPLETE"]
    for name, pool in (("single_type", single), ("multi_type", multi), ("no_candidate", nocand), ("gap", gaps)):
        if pool:
            picks[name] = rnd.choice(pool)
    for name, r in picks.items():
        ids = [x for x in [r.get("detail_evidence_id"), r.get("diff_evidence_id"), r.get("recovered_diff_evidence_id")] if x]
        ok = all(i in man_ids and (ROOT / man_ids[i]["relative_path"]).exists() for i in ids) and bool(ids)
        add(f"spot_check_{name}", ok, f"{r['repository']}#{r['pull_request_number']} evidence={len(ids)} "
                                        f"status={r.get('evidence_status')}", blocking=False)
    return checks
