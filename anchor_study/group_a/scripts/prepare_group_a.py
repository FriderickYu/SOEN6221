"""Group A preparation for SOEN 6221 (see GROUP_A_PREPARATION.md).

Selects a development batch of merged PRs from one Anchor run, writes the organizer's
selection record, the development exclusion list, one neutral review packet per PR and two
identical blank reviewer sheets. No LLM is called; no label is filled in.

Usage (from anchor_study/):
    py -3.12 group_a/scripts/prepare_group_a.py               # select + write materials
    py -3.12 group_a/scripts/prepare_group_a.py --check-links # also verify PR links via the GitHub API

Anchor tables and archives are read-only inputs. Everything is written under group_a/.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ANCHOR_ROOT = Path(__file__).resolve().parents[2]          # .../anchor_study
GROUP_A = ANCHOR_ROOT / "group_a"
RUN_ID = "anchor-20261105T0000Z"
ANCHOR_OUT = ANCHOR_ROOT / "output" / RUN_ID

SEED = 6221
MAX_CHANGED_FILES = 40      # preferred upper bound for reviewability (user decision 2026-11-05)
TYPES = ["TOOL", "WORKFLOW", "RUNTIME_PROMPT"]
CODE_EXT = (".py", ".ts", ".tsx", ".js", ".mjs", ".cjs")

REPOS = ["crewAIInc/crewAI", "langchain-ai/deepagents", "OpenHands/software-agent-sdk", "QwenLM/qwen-code"]
# repository: (detected, undetected). The plan's default was 24 PRs (5/1, 5/1, 4/2, 4/2); the study
# owner asked for a larger batch on 2026-11-06, so each repository now takes 7 detected + 3 undetected.
QUOTA = {
    "crewAIInc/crewAI": (7, 3),
    "langchain-ai/deepagents": (7, 3),
    "OpenHands/software-agent-sdk": (7, 3),
    "QwenLM/qwen-code": (7, 3),
}
DEMONSTRATION = [("crewAIInc/crewAI", 6341), ("OpenHands/software-agent-sdk", 1996)]

# Detected-PR slots, filled in this order per repository. Each slot names a harness type that the
# PR must carry (None = any) and a review scenario. Slots 1-3 guarantee every repository, and so
# the whole batch, covers TOOL, WORKFLOW and RUNTIME_PROMPT.
SLOTS = [
    ("TOOL", "TEST_CODE_CHANGED"),
    ("WORKFLOW", "NO_TEST_CODE"),
    ("RUNTIME_PROMPT", "TEST_CODE_CHANGED"),
    (None, "MULTI_TYPE"),
    (None, "SNAPSHOT_CLUE"),
    ("TOOL", "NO_TEST_CODE"),
    ("RUNTIME_PROMPT", "NO_TEST_CODE"),
]
SCENARIO_TEXT = {
    "TEST_CODE_CHANGED": "test code files also changed",
    "NO_TEST_CODE": "no test code file changed",
    "MULTI_TYPE": "several candidate types in one PR",
    "SNAPSHOT_CLUE": "snapshot-like test clue present",
}
TYPE_TEXT = {"TOOL": "tool", "WORKFLOW": "workflow", "RUNTIME_PROMPT": "runtime prompt"}


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Log:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("a", encoding="utf-8")

    def __call__(self, event: str, **kw):
        rec = {"timestamp_utc": utcnow(), "event": event, **kw}
        self.fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.fh.flush()
        print(f"[{rec['timestamp_utc']}] {event} " + " ".join(f"{k}={v}" for k, v in kw.items()))


# ------------------------------------------------------------------------------------------ inputs

def load_inputs():
    inv = pd.read_csv(ANCHOR_OUT / "pr_inventory.csv")
    ev = pd.read_csv(ANCHOR_OUT / "anchor_raw_events.csv")
    tests = pd.read_csv(ANCHOR_OUT / "pr_test_clue_files.csv")
    manifest = pd.read_csv(ANCHOR_OUT / "evidence_manifest.csv",
                           usecols=["evidence_id", "relative_path", "compression", "sha256"])
    assert set(inv.run_id.unique()) == {RUN_ID}, "inventory belongs to another run"
    return inv, ev, tests, manifest


def read_archive(manifest: pd.DataFrame, evidence_id: str) -> bytes:
    row = manifest.loc[manifest.evidence_id == evidence_id].iloc[0]
    data = (ANCHOR_ROOT / row.relative_path).read_bytes()
    return gzip.decompress(data) if row.compression == "gzip" else data


def runtime_code_files(screen_ref: str) -> list[str]:
    """Non-test, non-excluded source files that matched no harness rule (possible missed changes)."""
    p = ANCHOR_ROOT / screen_ref
    if not p.exists():
        return []
    files = json.loads(p.read_text(encoding="utf-8"))["files"]
    out = []
    for f in files:
        path = f["path"]
        name = path.rsplit("/", 1)[-1]
        if f["role"] == "NON_HARNESS" and path.endswith(CODE_EXT) and name not in ("__init__.py", "index.ts"):
            out.append(path)
    return out


def derived_seed(label: str) -> int:
    """Independent, reproducible sub-seed per pool: SHA-256 of '<master seed>|<pool label>'."""
    return int(hashlib.sha256(f"{SEED}|{label}".encode("utf-8")).hexdigest()[:16], 16)


SEEDS_USED: dict[str, int] = {}


def seeded(df: pd.DataFrame, label: str) -> pd.DataFrame:
    """Sort by repository and PR number, then shuffle with the pool's own derived seed."""
    df = df.sort_values(["repository", "pull_request_number"]).reset_index(drop=True)
    order = list(range(len(df)))
    s = derived_seed(label)
    SEEDS_USED[label] = s
    random.Random(s).shuffle(order)
    return df.iloc[order].reset_index(drop=True)


# --------------------------------------------------------------------------------------- selection

def build_pool(inv, ev, tests):
    base = inv[(inv.scope_status == "IN_SCOPE") & (inv.evidence_status == "COMPLETE")].copy()
    base["key"] = list(zip(base.repository, base.pull_request_number))
    demo = set(DEMONSTRATION)

    snap = tests[tests.snapshot_like.astype(str).str.upper().isin(["TRUE", "YES", "1"])]
    snap_keys = set(zip(snap.repository, snap.pull_request_number))

    types = ev.groupby(["repository", "pull_request_number"]).candidate_harness_type.apply(set)
    base["type_set"] = [types.get(k, set()) for k in base.key]
    base["n_types"] = base.type_set.apply(len)
    base["has_snapshot_clue"] = base.key.isin(snap_keys)

    base["is_demo"] = base.key.isin(demo)
    base["is_bot"] = base.author_is_bot.astype(str).str.upper().isin(["YES", "TRUE"])
    base["web_complete"] = (base.diff_source == "API_DIFF") & (base.n_patch_missing.fillna(0) == 0)
    base["small"] = base.changed_files <= MAX_CHANGED_FILES
    return base


def scenario_ok(row, scenario) -> bool:
    if scenario == "TEST_CODE_CHANGED":
        return row.n_test_code_files > 0
    if scenario == "NO_TEST_CODE":
        return row.n_test_code_files == 0
    if scenario == "MULTI_TYPE":
        return row.n_types >= 2
    if scenario == "SNAPSHOT_CLUE":
        return bool(row.has_snapshot_clue)
    return True


def pick_detected(pool: pd.DataFrame, repo: str, n: int, log: Log) -> list[dict]:
    cand = pool[(pool.repository == repo) & (pool.screen_status == "HAS_CANDIDATE")
                & ~pool.is_demo & ~pool.is_bot & pool.web_complete]
    tiers = [("<=%d files" % MAX_CHANGED_FILES, seeded(cand[cand.small], f"detected|{repo}|small")),
             ("any size", seeded(cand[~cand.small], f"detected|{repo}|large"))]
    chosen, taken = [], set()

    def fits(row, t_req, s_req):
        return (row.key not in taken and (not t_req or t_req in row.type_set)
                and (not s_req or scenario_ok(row, s_req)))

    for want_type, scenario in SLOTS[:n]:
        got = None
        # relaxation order: (type + scenario) -> (type only) -> (scenario only) -> (anything)
        attempts = [(want_type, scenario), (want_type, None), (None, scenario), (None, None)]
        for t_req, s_req in attempts:
            for tier_name, df in tiers:
                eligible = [row for row in df.itertuples() if fits(row, t_req, s_req)]
                if eligible:
                    # the shuffled order makes the first eligible PR a uniform random draw
                    got = (eligible[0], t_req, s_req, tier_name, len(eligible))
                    break
            if got:
                break
        if not got:
            log("SHORTFALL", repository=repo, category="DETECTED", slot=f"{want_type}/{scenario}")
            continue
        row, t_req, s_req, tier_name, pool_size = got
        taken.add(row.key)
        parts = []
        if t_req:
            parts.append(f"Covers {TYPE_TEXT[t_req]} candidates")
        else:
            parts.append("Detected PR")
        if s_req:
            parts.append(SCENARIO_TEXT[s_req])
        reason = "; ".join(parts)
        relaxed = (t_req, s_req) != (want_type, scenario)
        if relaxed:
            reason += f" (slot {want_type or 'ANY'}/{scenario} relaxed: no eligible PR matched)"
        if tier_name != "<=%d files" % MAX_CHANGED_FILES:
            reason += f" (larger than {MAX_CHANGED_FILES} files: no smaller PR matched)"
        chosen.append({"row": row, "selection_reason": reason, "slot": f"{want_type or 'ANY'}/{scenario}",
                       "relaxed": relaxed, "pool_size": pool_size})
        log("SELECTED", repository=repo, pr=row.pull_request_number, category="DETECTED", reason=reason,
            drawn_from=pool_size)
    return chosen


def pick_undetected(pool: pd.DataFrame, repo: str, n: int, log: Log) -> list[dict]:
    cand = pool[(pool.repository == repo) & (pool.screen_status == "NO_CANDIDATE")
                & ~pool.is_demo & ~pool.is_bot & pool.web_complete & pool.small]
    cand = seeded(cand, f"undetected|{repo}")
    # eligible = undetected PRs that change runtime source matching no harness rule
    eligible = [(row, rc) for row in cand.itertuples() if (rc := runtime_code_files(row.screen_ref))]
    chosen, dirs_used = [], set()
    for row, rc in eligible:
        if len(chosen) >= n:
            break
        top_dir = rc[0].rsplit("/", 1)[0]
        if top_dir in dirs_used:  # spread picks across runtime areas when a repo takes several
            continue
        dirs_used.add(top_dir)
        reason = "Undetected PR with runtime code changes"
        chosen.append({"row": row, "selection_reason": reason, "slot": "UNDETECTED/RUNTIME_CODE",
                       "relaxed": False, "runtime_files": rc, "pool_size": len(eligible)})
        log("SELECTED", repository=repo, pr=row.pull_request_number, category="UNDETECTED",
            reason=reason, runtime_files=len(rc), drawn_from=len(eligible))
    if len(chosen) < n:
        log("SHORTFALL", repository=repo, category="UNDETECTED", got=len(chosen), wanted=n)
    return chosen


# ---------------------------------------------------------------------------------------- outputs

def pr_title(manifest, row) -> str:
    try:
        detail = json.loads(read_archive(manifest, row.detail_evidence_id))
        return detail.get("title") or ""
    except Exception:  # noqa: BLE001 - title is optional context
        return ""


def write_packet(path: Path, item_id: str, row, title: str):
    url = row.pr_url
    lines = [
        f"# Review item {item_id}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Review item | `{item_id}` |",
        f"| Repository | `{row.repository}` |",
        f"| Pull request | #{int(row.pull_request_number)} |",
        f"| Title | {title.replace('|', '/')} |",
        f"| Merged at (UTC) | {row.merged_at_utc} |",
        f"| Target branch | `{row.base_ref}` |",
        f"| Changed files | {int(row.changed_files)} (+{int(row.additions)} / -{int(row.deletions)}) |",
        "",
        "## Evidence",
        "",
        f"- Pull request page: {url}",
        f"- **Files changed** (full diff): {url}/files",
        "",
        "## How to view the change",
        "",
        "1. Open the **Files changed** link above. Every changed file of this PR is shown there;",
        "   use the file tree on the left to move between files. Expand collapsed or large files",
        "   with *Load diff* if GitHub folds them.",
        "2. Read the PR title and description on the pull request page when you need context.",
        "3. Review the complete set of changed files, both source and test files.",
        "",
        "Record your answers in your own reviewer sheet, in the row for this review item.",
        "Labels and their definitions follow the team Codebook.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def check_links(selection: pd.DataFrame, inv: pd.DataFrame, log: Log) -> pd.DataFrame:
    import requests
    sys.path.insert(0, str(ANCHOR_ROOT / "scripts"))
    from common import load_token  # never logs the token value
    token, source = load_token()
    hdr = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "soen6221-group-a-prep"}
    if token:
        hdr["Authorization"] = f"Bearer {token}"
    log("LINK_CHECK_START", token_source=source)
    out = []
    for r in selection.itertuples():
        inv_row = inv[(inv.repository == r.repository) & (inv.pull_request_number == r.pull_request_number)].iloc[0]
        api = f"https://api.github.com/repos/{r.repository}/pulls/{int(r.pull_request_number)}"
        rec = {"review_item_id": r.review_item_id, "repository": r.repository,
               "pull_request_number": r.pull_request_number, "checked_at_utc": utcnow()}
        try:
            resp = requests.get(api, headers=hdr, timeout=30)
            rec["http_status"] = resp.status_code
            if resp.ok:
                d = resp.json()
                rec["merged"] = bool(d.get("merged_at"))
                rec["html_url_matches"] = d.get("html_url") == r.pr_url
                rec["head_sha_matches_anchor"] = d["head"]["sha"] == inv_row.head_sha
                rec["changed_files_now"] = d.get("changed_files")
                rec["changed_files_matches_anchor"] = d.get("changed_files") == inv_row.changed_files
        except requests.RequestException as e:
            rec["http_status"] = None
            rec["error"] = type(e).__name__
        rec["link_ok"] = bool(rec.get("http_status") == 200 and rec.get("merged") and rec.get("html_url_matches")
                              and rec.get("head_sha_matches_anchor") and rec.get("changed_files_matches_anchor"))
        out.append(rec)
        log("LINK_CHECK", item=r.review_item_id, ok=rec["link_ok"], status=rec.get("http_status"))
        time.sleep(0.3)
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-links", action="store_true")
    args = ap.parse_args()

    log = Log(GROUP_A / "logs" / "prepare_group_a.jsonl")
    log("START", anchor_run_id=RUN_ID, seed=SEED, max_changed_files=MAX_CHANGED_FILES)
    inv, ev, tests, manifest = load_inputs()
    pool = build_pool(inv, ev, tests)

    picked = []
    for repo in REPOS:
        n_det, n_undet = QUOTA[repo]
        for c in pick_detected(pool, repo, n_det, log):
            picked.append(("DETECTED", c))
        for c in pick_undetected(pool, repo, n_undet, log):
            picked.append(("UNDETECTED", c))

    # Neutral IDs: shuffle the batch with the seed so IDs reveal neither repository nor category.
    picked.sort(key=lambda x: (x[1]["row"].repository, x[1]["row"].pull_request_number))
    SEEDS_USED["review_ids"] = derived_seed("review_ids")
    random.Random(SEEDS_USED["review_ids"]).shuffle(picked)

    sel_rows, org_rows = [], []
    packets = GROUP_A / "review_packets"
    packets.mkdir(parents=True, exist_ok=True)
    for i, (cat, c) in enumerate(picked, start=1):
        row = c["row"]
        item = f"A{i:03d}"
        ctypes = ";".join(t for t in TYPES if t in row.type_set)
        sel_rows.append({
            "review_item_id": item, "repository": row.repository,
            "pull_request_number": int(row.pull_request_number), "pr_url": row.pr_url,
            "screen_status": row.screen_status, "candidate_types": ctypes,
            "selection_reason": c["selection_reason"],
        })
        diff_id = row.recovered_diff_evidence_id if row.diff_source == "GIT_RECOVERED" else row.diff_evidence_id
        rel = manifest.loc[manifest.evidence_id == diff_id, "relative_path"]
        org_rows.append({
            "review_item_id": item, "repository": row.repository,
            "pull_request_number": int(row.pull_request_number), "category": cat, "slot": c["slot"],
            "slot_relaxed": c["relaxed"], "slot_pool_size": c["pool_size"],
            "changed_files": int(row.changed_files), "merged_at_utc": row.merged_at_utc,
            "n_test_code_files": int(row.n_test_code_files), "has_snapshot_clue": bool(row.has_snapshot_clue),
            "author_is_bot": row.author_is_bot, "diff_source": row.diff_source,
            "diff_evidence_id": diff_id, "archived_diff_relative_path": rel.iloc[0] if len(rel) else "",
            "runtime_code_files_unmatched": ";".join(c.get("runtime_files", [])),
            "packet_path": f"review_packets/{item}.md",
        })
        write_packet(packets / f"{item}.md", item, row, pr_title(manifest, row))

    sel = pd.DataFrame(sel_rows)
    sel.to_csv(GROUP_A / "group_a_selection.csv", index=False, lineterminator="\n")
    org = pd.DataFrame(org_rows)
    (GROUP_A / "organizer").mkdir(exist_ok=True)
    org.to_csv(GROUP_A / "organizer" / "group_a_selection_details.csv", index=False, lineterminator="\n")

    excl = [{"repository": r["repository"], "pull_request_number": r["pull_request_number"],
             "reason": "GROUP_A_DEVELOPMENT"} for r in sel_rows]
    excl += [{"repository": r, "pull_request_number": n, "reason": "DEMONSTRATION"} for r, n in DEMONSTRATION]
    excl = pd.DataFrame(excl).drop_duplicates(["repository", "pull_request_number"])
    excl.sort_values(["repository", "pull_request_number"]).to_csv(
        GROUP_A / "development_pr_exclusions.csv", index=False, lineterminator="\n")

    header = ["review_item_id", "repository", "pull_request_number", "pr_url", "packet_path",
              "behavior_changed", "reviewed_harness_type", "test_correspondence", "test_added",
              "test_modified", "test_removed", "code_evidence", "test_evidence", "reason"]
    blank = pd.DataFrame([{**{h: "" for h in header},
                           "review_item_id": r["review_item_id"], "repository": r["repository"],
                           "pull_request_number": r["pull_request_number"], "pr_url": r["pr_url"],
                           "packet_path": f"review_packets/{r['review_item_id']}.md"} for r in sel_rows],
                         columns=header)
    for who in ("a", "b"):
        blank.to_csv(GROUP_A / f"group_a_reviewer_{who}.csv", index=False, lineterminator="\n")

    if args.check_links:
        lc = check_links(sel, inv, log)
        lc.to_csv(GROUP_A / "organizer" / "link_check.csv", index=False, lineterminator="\n")

    (GROUP_A / "organizer" / "seeds.json").write_text(json.dumps(
        {"master_seed": SEED, "derivation": "int(sha256(f'{master_seed}|{pool_label}').hexdigest()[:16], 16)",
         "pool_seeds": SEEDS_USED}, indent=1), encoding="utf-8")
    log("DONE", selected=len(sel_rows), pools=len(SEEDS_USED))


if __name__ == "__main__":
    main()
