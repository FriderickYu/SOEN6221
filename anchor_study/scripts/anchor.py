"""Command-line entry point for the Anchor collection.

Stages (run in this order; every stage is resumable with the same --run-id):
  preflight   check credentials, rate limits, default branches; record environment
  enumerate   search segments + full pull-list crawl + boundary probes, per repository
  fetch       PR detail for every enumerated PR; files pages + diff for default-branch PRs in the window
  gitsync     fetch default branch and refs/pull/*/head into the local bare clones (read-only use)
  crosscheck  default-branch first-parent history vs enumerated PRs (commit->PR lookups archived)
  recover     rebuild and verify diffs from Git for PRs whose API evidence is incomplete
  blobs       archive old/new blobs of screened source files (offline reproducibility)
  export      offline: inventory, Anchor CSV, manifests, issues, figures, summary, run manifest
  all         everything above in order

Examples:
  py -3.12 scripts/anchor.py all --smoke
  py -3.12 scripts/anchor.py all --run-id anchor-20261104T2300Z
  py -3.12 scripts/anchor.py export --run-id anchor-20261104T2300Z
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from common import REPOS, WINDOW_END, WINDOW_START, GitHub, RawArchive, Run, in_window, slug, utcnow

STAGES = ["preflight", "enumerate", "fetch", "gitsync", "crosscheck", "recover", "blobs", "export"]
SMOKE_WINDOW = ("2026-04-01T00:00:00Z", "2026-04-03T00:00:00Z")


def inventory_core(run: Run, repo: str, idx) -> dict[int, dict]:
    from evidence import load_json
    p = run.evidence / "enumeration" / f"{slug(repo)}_enumeration.json"
    nums = [u["number"] for u in json.loads(p.read_text(encoding="utf-8"))["union"]]
    pre = json.loads((run.output / "preflight.json").read_text(encoding="utf-8"))
    db = pre["repositories"][repo]["default_branch"]
    out = {}
    for n in nums:
        r = idx.adopted(f"{repo}#{n}:detail")
        if r and r.get("status") == 200:
            d = load_json(r)
            sc = "IN_SCOPE" if d["base"]["ref"] == db and in_window(d.get("merged_at")) else "OTHER"
            out[n] = {"merge_commit_sha": d.get("merge_commit_sha"), "scope_status": sc, "merged_at": d.get("merged_at")}
        else:
            out[n] = {"merge_commit_sha": None, "scope_status": "UNKNOWN", "merged_at": None}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=STAGES + ["all"])
    ap.add_argument("--run-id", help="existing run id to resume; a new one is created when omitted")
    ap.add_argument("--smoke", action="store_true", help="small trial run under smoke/ (2-day window, 2 list pages)")
    ap.add_argument("--repos", nargs="*", default=None, help="subset of owner/name (default: all four)")
    args = ap.parse_args()
    run_id = args.run_id or (("smoke-" if args.smoke else "anchor-") + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%MZ"))
    run = Run(run_id, smoke=args.smoke)
    repos = args.repos or REPOS
    archive = RawArchive(run)
    gh = GitHub(run, archive)
    stages = STAGES if args.stage == "all" else [args.stage]
    start, end = SMOKE_WINDOW if args.smoke else (WINDOW_START, WINDOW_END)
    print(f"run_id={run_id} smoke={args.smoke} stages={stages} repos={repos} authenticated={gh.authenticated}", flush=True)
    run.log("run", "START", f"stages={stages} repos={repos}")
    pre_p = run.output / "preflight.json"

    for stage in stages:
        run.log(stage, "STAGE_START", "")
        if stage == "preflight":
            from collect import preflight
            info = preflight(run, gh, archive)
            if not info["authenticated"] or info.get("rate_limit_core_limit", 0) < 1000:
                run.log("preflight", "ERROR", "no valid authenticated token; full collection would not fit the unauthenticated limit")
                if not args.smoke:
                    sys.exit(2)
            for r, v in info["repositories"].items():
                if v["default_branch"] != v["expected_default_branch"]:
                    run.log("preflight", "WARN", f"default branch {v['default_branch']} != expected {v['expected_default_branch']}", r)
        elif stage == "enumerate":
            from collect import enumerate_repo
            for r in repos:
                enumerate_repo(run, gh, archive, r, start, end, crawl_list=True, list_max_pages=2 if args.smoke else None)
        elif stage == "fetch":
            from collect import fetch_all
            pre = json.loads(pre_p.read_text(encoding="utf-8"))
            for r in repos:
                fetch_all(run, gh, archive, r, pre["repositories"][r]["default_branch"])
        elif stage == "gitsync":
            from recover import git_sync
            pre = json.loads(pre_p.read_text(encoding="utf-8"))
            for r in repos:
                git_sync(run, r, pre["repositories"][r]["default_branch"])
        elif stage == "crosscheck":
            import common
            from collect import fetch_all
            from evidence import RequestIndex
            from recover import crosscheck
            pre = json.loads(pre_p.read_text(encoding="utf-8"))
            if args.smoke:   # restrict the first-parent comparison to the smoke window
                import recover as rc
                rc.WINDOW_START, rc.WINDOW_END = start, end
            for r in repos:
                idx = RequestIndex(run)
                inv = inventory_core(run, r, idx)
                res = crosscheck(run, gh, r, pre["repositories"][r]["default_branch"], inv)
                if res["prs_found_only_via_commit_mapping"]:
                    fetch_all(run, gh, archive, r, pre["repositories"][r]["default_branch"],
                              numbers=res["prs_found_only_via_commit_mapping"])
        elif stage in ("recover", "blobs"):
            from evidence import RequestIndex, pr_evidence
            from recover import materialize_blobs, needs_recovery, recover_pr
            idx = RequestIndex(run)
            for r in repos:
                inv = inventory_core(run, r, idx)
                cc_p = run.evidence / "crosscheck" / f"{slug(r)}_first_parent.json"
                extra = json.loads(cc_p.read_text(encoding="utf-8"))["prs_found_only_via_commit_mapping"] if cc_p.exists() else []
                nums = sorted(set(n for n, v in inv.items() if v["scope_status"] == "IN_SCOPE") | set(extra))
                if stage == "recover":
                    k = 0
                    for n in nums:
                        ev = pr_evidence(run, idx, r, n, load_diff=True)
                        if ev.get("detail") and ev["detail"]["base"]["ref"] == json.loads(pre_p.read_text())["repositories"][r]["default_branch"] \
                                and needs_recovery(ev):
                            recover_pr(run, r, ev)
                            k += 1
                    run.log("recover", "DONE", f"{k} PRs attempted", r)
                else:
                    evs = []
                    for n in nums:
                        ev = pr_evidence(run, idx, r, n, load_diff=True)
                        evs.append({"number": n, "parsed": ev.get("parsed")})
                        if len(evs) >= 200:
                            materialize_blobs(run, r, evs)
                            evs = []
                    if evs:
                        materialize_blobs(run, r, evs)
        elif stage == "export":
            from deliver import deliver
            m = deliver(run, status_override="PARTIAL" if args.smoke else None)
            print(json.dumps({r: {k: v for k, v in c.items() if k not in ("base_refs_seen", "issues_by_reason")}
                              for r, c in m["coverage"].items()}, indent=1))
            print("acceptance:", m["acceptance_status"])
            for c in m["acceptance_checks"]:
                if c["result"] != "PASS":
                    print("  FAIL", c["check"], c["detail"])
        run.log(stage, "STAGE_DONE", "")
    run.log("run", "DONE", "")
    print(f"done run_id={run_id} at {utcnow()}")


if __name__ == "__main__":
    main()
