"""Stage 4: build one Markdown review packet per sampled PR + blank annotation sheets.

annotation/packets/<repo_slug>/PR<NNNN>.md    harness sample (events to label + diffs)
annotation/recall/<repo_slug>/PR<NNNN>.md     recall-check sample (non-harness PRs)
annotation/annotation_sheet_blank.csv         one row per event, label columns empty (for humans)
annotation/recall_sheet_blank.csv
"""
from __future__ import annotations

import json
import subprocess

import pandas as pd

from common import ANNOTATION, PROCESSED, RAW, clone_path, slug

MAX_LINES_HARNESS_FILE = 220
MAX_LINES_TEST_FILE = 160
MAX_LINES_SUPPORT_FILE = 40
MAX_LINES_TOTAL = 2200
LABEL_COLS = ["annotator", "harness_qualifies", "harness_type_correct", "corrected_harness_type",
              "corresponding_test_change", "correspondence_confidence", "test_change_nature",
              "snapshot_only", "ambiguity_reason", "rationale", "minutes_spent"]


def details() -> dict:
    p = RAW / "sample_pr_details.jsonl"
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        out[(r["repo"], r["number"])] = r
    return out


def diff_of(repo: str, sha: str, path: str, max_lines: int) -> str:
    out = subprocess.run(["git", "-C", str(clone_path(repo)), "show", "--diff-merges=first-parent", "--format=",
                          "-U3", "--no-color", sha, "--", path], capture_output=True).stdout.decode("utf-8", "replace")
    lines = out.split("\n")
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... [truncated: {len(out.splitlines()) - max_lines} more diff lines]"]
    return "\n".join(lines)


def commit_body(repo: str, sha: str) -> str:
    return subprocess.run(["git", "-C", str(clone_path(repo)), "log", "-1", "--format=%b", sha],
                          capture_output=True).stdout.decode("utf-8", "replace").strip()


def header(repo, pr, sha, subj, det, merged_at) -> list[str]:
    url = f"https://github.com/{repo}/pull/{pr}"
    L = [f"# {repo} PR #{pr}", "", f"- URL: {url}", f"- Merge commit: `{sha}`  merged/committed at {merged_at}"]
    if det:
        L += [f"- Author: {det.get('author')}  | merged={det.get('merged')} base={det.get('base_ref')}",
              f"- Labels: {', '.join(det.get('labels', [])) or '-'}",
              f"- Closing refs: {', '.join(det.get('closing_refs', [])) or '-'}; other refs: {', '.join(det.get('issue_refs', [])) or '-'}",
              "", f"## Title", "", det.get("title") or subj, "", "## PR description", "",
              (det.get("body") or "_(empty)_")[:6000]]
    else:
        L += ["", "## Title", "", subj, "", "## PR description", "",
              "_(GitHub metadata not fetched; squash-commit body shown instead)_", "",
              (commit_body(repo, sha) or "_(empty)_")[:6000]]
    return L


def excluded_summary(f: pd.DataFrame) -> list[str]:
    ex = f[f.role == "EXCLUDED"]
    if not len(ex):
        return []
    tops = ex.path.str.split("/").str[:2].str.join("/").value_counts().head(8)
    return ["", f"_EXCLUDED files (docs/CI/lockfiles/examples/...): {len(ex)} — "
            + ", ".join(f"`{k}/…` ×{v}" for k, v in tops.items()) + "_"]


def build() -> None:
    files = pd.read_csv(PROCESSED / "files.csv")
    det = details()
    sp = pd.read_csv(PROCESSED / "sample_prs.csv")
    se = pd.read_csv(PROCESSED / "sample_events.csv")
    se["event_id"] = se.apply(lambda r: f"{slug(r.repo)}#{r.pr_number}#{r.harness_type}", axis=1)
    sheet = []
    for _, pr in sp.iterrows():
        repo, n, sha = pr.repo, int(pr.pr_number), pr.sha
        f = files[(files.repo == repo) & (files.sha == sha)]
        ev = se[(se.repo == repo) & (se.pr_number == n)]
        L = header(repo, n, sha, pr.subject, det.get((repo, n)), pr.merged_at)
        L += ["", "## Changed files (rule-based roles)", "", "| path | status | +/- | role | inline-prompt |", "|---|---|---|---|---|"]
        for _, x in f[f.role != "EXCLUDED"].iterrows():
            ip = x.inline_method if isinstance(x.inline_method, str) and x.inline_method else ""
            L.append(f"| `{x.path}` | {x.status} | +{x.added}/-{x.deleted} | {x.role} | {ip} |")
        L += excluded_summary(f)
        L += ["", "## Events to label", ""]
        for _, e in ev.iterrows():
            L.append(f"- **{e.event_id}**: {e.harness_type} ({e.harness_change_type}) files: "
                     + ", ".join(f"`{p}`" for p in str(e.harness_files).split(";")))
            sheet.append({"event_id": e.event_id, "repo": repo, "pr_number": n, "pr_url": f"https://github.com/{repo}/pull/{n}",
                          "harness_type_auto": e.harness_type, "harness_files": e.harness_files,
                          "test_files": e.test_files if isinstance(e.test_files, str) else "",
                          "candidate_cochange": e.candidate_cochange, **{c: "" for c in LABEL_COLS}})
        hints = f[f.inline_prompt == True]
        if len(hints):
            L += ["", "## Inline-prompt detector hits", ""]
            for _, x in hints.iterrows():
                L.append(f"- `{x.path}` [{x.inline_method}]: {str(x.inline_prompt_lines)[:300]}")
        L += ["", "## Diffs", ""]
        budget = MAX_LINES_TOTAL
        order = [("TOOL", MAX_LINES_HARNESS_FILE), ("WORKFLOW_ORCHESTRATION", MAX_LINES_HARNESS_FILE),
                 ("RUNTIME_PROMPT_INSTRUCTION", MAX_LINES_HARNESS_FILE), ("NON_HARNESS_INLINE", MAX_LINES_HARNESS_FILE),
                 ("TEST", MAX_LINES_TEST_FILE), ("TEST_SUPPORT", MAX_LINES_SUPPORT_FILE)]
        shown = set()
        for role, cap in order:
            if role == "NON_HARNESS_INLINE":
                sel = f[(f.role == "NON_HARNESS") & (f.inline_prompt == True)]
            else:
                sel = f[f.role == role]
            for _, x in sel.iterrows():
                if x.path in shown or budget <= 0:
                    continue
                d = diff_of(repo, sha, x.path, min(cap, budget))
                budget -= d.count("\n") + 1
                shown.add(x.path)
                L += [f"### [{x.role}] {x.path}", "", "```diff", d, "```", ""]
        omitted = [p for p in f.path if p not in shown and f[f.path == p].role.iloc[0] not in ("EXCLUDED",)]
        if omitted:
            L += ["", f"_Diffs not shown (budget/role): {len(omitted)} files — see the PR URL._"]
        out = ANNOTATION / "packets" / slug(repo) / f"PR{n}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(L), encoding="utf-8")
    pd.DataFrame(sheet).to_csv(ANNOTATION / "annotation_sheet_blank.csv", index=False)

    rp = pd.read_csv(PROCESSED / "recall_prs.csv")
    rsheet = []
    for _, pr in rp.iterrows():
        repo, n, sha = pr.repo, int(pr.pr_number), pr.sha
        f = files[(files.repo == repo) & (files.sha == sha)]
        L = header(repo, n, sha, pr.subject, det.get((repo, n)), "")
        L += ["", "## Changed files (rule-based roles)", "", "| path | status | +/- | role |", "|---|---|---|---|"]
        L += [f"| `{x.path}` | {x.status} | +{x.added}/-{x.deleted} | {x.role} |" for _, x in f[f.role != "EXCLUDED"].iterrows()]
        L += excluded_summary(f)
        L += ["", "## Diffs of NON_HARNESS source files", ""]
        budget = 1200
        for _, x in f[f.role == "NON_HARNESS"].iterrows():
            if budget <= 0:
                break
            d = diff_of(repo, sha, x.path, min(160, budget)); budget -= d.count("\n") + 1
            L += [f"### {x.path}", "", "```diff", d, "```", ""]
        out = ANNOTATION / "recall" / slug(repo) / f"PR{n}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(L), encoding="utf-8")
        rsheet.append({"repo": repo, "pr_number": n, "pr_url": f"https://github.com/{repo}/pull/{n}", "subject": pr.subject,
                       "annotator": "", "missed_harness": "", "missed_harness_type": "", "missed_files": "", "rationale": ""})
    pd.DataFrame(rsheet).to_csv(ANNOTATION / "recall_sheet_blank.csv", index=False)
    print(f"packets: {len(sp)} harness PRs ({len(sheet)} events), {len(rp)} recall PRs; details available for {len(det)}")


if __name__ == "__main__":
    build()
