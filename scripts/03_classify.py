"""Stage 2: rule-based classification of changed files and construction of harness change events.

For every commit/PR mined in stage 1:
  * each changed file gets a role: EXCLUDED | TEST | TEST_SUPPORT | EVAL | TOOL |
    WORKFLOW_ORCHESTRATION | RUNTIME_PROMPT_INSTRUCTION | SKILL | NON_HARNESS
    (rules in config/rules/<repo>.json; order: exclude > test > test_support > eval >
    prompt_file > tool > workflow > skill; inline prompt detection may ADD the prompt
    category to a source file whose diff edits prompt text)
  * PR-level filters drop non-qualifying PRs (docs/deps/release/CI-only, no harness file)
  * one Harness Change Event per (PR, harness_type)  -- see REPORT.md section "Unit of analysis"

Outputs:
  data/processed/files.csv           file-level classification
  data/processed/prs.csv             PR-level summary (all PRs in window)
  data/processed/events_auto.csv     automatically detected harness change events
"""
from __future__ import annotations

import re
from collections import defaultdict

import pandas as pd

from common import PROCESSED, RAW, STUDY, clone_path, git, load_rules, read_jsonl, slug
from prompt_ast import CatFile, changed_prompt_strings, is_cosmetic_change

HARNESS = ["TOOL", "WORKFLOW_ORCHESTRATION", "RUNTIME_PROMPT_INSTRUCTION"]
RULE_KEYS = [("exclude", "EXCLUDED"), ("test", "TEST"), ("test_support", "TEST_SUPPORT"), ("eval", "EVAL"),
             ("prompt_file", "RUNTIME_PROMPT_INSTRUCTION"), ("tool", "TOOL"),
             ("workflow", "WORKFLOW_ORCHESTRATION"), ("skill_paths", "SKILL")]

SNAPSHOT_RX = re.compile(r"snapshot|golden|baseline|expected|cassette|__snapshots__|\.ambr$", re.I)

# PR-level non-qualifying heuristics (brief section 18). Applied to the subject line.
NONQUAL_SUBJECT = [
    (r"^(chore|build)\(deps[^)]*\)|^bump |dependabot|^chore: bump|update .*lock", "dependency_bump"),
    (r"^(chore|release)[:(].*(release|version)|^release[: ]|bump versions? to|^v?\d+\.\d+\.\d+$|prepare release",
     "release"),
    (r"^revert ", "revert"),
]
# Housekeeping bots (dependency bumps, release-please, translations, triage). Agent bots that write
# real code (OpenHands Bot, open-swe[bot], devin-ai-integration[bot]) are KEPT but flagged.
HOUSEKEEPING_BOTS = re.compile(r"dependabot|github-actions|automated-triage|auto-merge|renovate|pre-commit-ci", re.I)
BOT = re.compile(r"\[bot\]|bot", re.I)


def compile_rules(rules: dict) -> dict:
    c = {k: [re.compile(p) for p in rules.get(k, [])] for k, _ in RULE_KEYS}
    role_of = dict(RULE_KEYS)
    c["order"] = [(k, role_of[k]) for k in rules.get("order", [k for k, _ in RULE_KEYS])]
    pi = rules.get("prompt_inline", {})
    c["prompt_inline_files"] = [re.compile(p) for p in pi.get("file_regex", [])]
    c["prompt_inline_lines"] = [re.compile(p) for p in pi.get("diff_line_regex", [])]
    c["tool_integration"] = [re.compile(p) for p in rules.get("tool_integration", [])]
    c["test_level"] = {lvl: [re.compile(p) for p in pats]
                       for lvl, pats in rules.get("test_level_hints", {}).items()}
    return c


def file_role(path: str, c: dict) -> str:
    for key, role in c["order"]:
        if any(p.search(path) for p in c[key]):
            return role
    return "NON_HARNESS"


def test_level(path: str, c: dict) -> str:
    for lvl in ("e2e", "integration", "unit"):
        if any(p.search(path) for p in c["test_level"].get(lvl, [])):
            return lvl.upper()
    return "UNSPECIFIED"


def inline_prompt_hits(repo: str, sha: str, paths: list[str], c: dict) -> dict[str, list[str]]:
    """Return {path: [matching changed lines]} for source files whose diff edits prompt text."""
    if not paths or not c["prompt_inline_lines"]:
        return {}
    diff = git(repo, "show", "--diff-merges=first-parent", "--format=", "-U0", "--no-color", sha, "--", *paths)
    hits: dict[str, list[str]] = defaultdict(list)
    cur = None
    for ln in diff.split("\n"):
        if ln.startswith("+++ b/"):
            cur = ln[6:]
        elif ln.startswith("--- "):
            continue
        elif cur and ln[:1] in "+-" and not ln.startswith(("+++", "---")):
            body = ln[1:]
            if any(p.search(ln) or p.search(body) for p in c["prompt_inline_lines"]):
                hits[cur].append(ln[:160])
    return hits


def classify_repo(repo: str) -> tuple[list[dict], list[dict], list[dict]]:
    c = compile_rules(load_rules(repo))
    commits = read_jsonl(RAW / f"{slug(repo)}_commits.jsonl")
    cat = CatFile(clone_path(repo))
    # GitHub API cross-check (02_fetch_pr_metadata.py): recover PR numbers of rebase-merged / untagged
    # commits via merge_commit_sha, and verify that subject-parsed numbers are merged PRs.
    api = RAW / f"{slug(repo)}_prs.jsonl"
    sha2pr, merged_numbers = {}, None
    if api.exists():
        meta = read_jsonl(api)
        sha2pr = {m["merge_commit"]: m["number"] for m in meta if m.get("merge_commit")}
        merged_numbers = {m["number"] for m in meta}
    for cm in commits:
        cm["pr_source"] = "subject" if cm["pr_number"] is not None else ""
        if cm["pr_number"] is None and cm["sha"] in sha2pr:
            cm["pr_number"], cm["pr_source"] = sha2pr[cm["sha"]], "api_merge_commit"
        cm["pr_verified_merged"] = (cm["pr_number"] in merged_numbers) if merged_numbers is not None else None
    file_rows, pr_rows, events = [], [], []
    for cm in commits:
        roles = {}
        for f in cm["files"]:
            roles[f["path"]] = file_role(f["path"], c)
        # inline prompt detection: only source files that are not already excluded/test
        inline_candidates = [p for p, r in roles.items()
                             if r not in ("EXCLUDED", "TEST", "TEST_SUPPORT", "EVAL")
                             and any(rx.search(p) for rx in c["prompt_inline_files"])]
        inline = inline_prompt_hits(repo, cm["sha"], inline_candidates, c)
        inline_method = {p: "REGEX" for p in inline}
        olds = {f["path"]: f.get("old_path") for f in cm["files"]}
        for p in inline_candidates:
            if not p.endswith(".py") or status_of(cm, p) == "D" or not cm["parents"]:
                continue
            changed, n, sample = changed_prompt_strings(cat, cm["sha"], cm["parents"][0], p, olds.get(p),
                                                        allow_field_description=roles[p] == "TOOL")
            if changed:
                inline_method[p] = "BOTH" if p in inline else "AST"
                if p not in inline:
                    inline[p] = ["[AST] " + sample]

        cosmetic = {}
        for f in cm["files"]:
            if roles[f["path"]] in HARNESS and f["status"] in "MR" and cm["parents"]:
                cosmetic[f["path"]] = is_cosmetic_change(cat, cm["sha"], cm["parents"][0], f["path"], f.get("old_path"))

        types_files: dict[str, list[str]] = defaultdict(list)
        test_files, test_support, eval_files = [], [], []
        status = {}
        for f in cm["files"]:
            p, r = f["path"], roles[f["path"]]
            status[p] = f["status"]
            extra = []
            if p in inline and r != "RUNTIME_PROMPT_INSTRUCTION":
                extra = ["RUNTIME_PROMPT_INSTRUCTION"]
            for t in ([r] if r in HARNESS else []) + extra:
                types_files[t].append(p)
            if r == "TEST":
                test_files.append(p)
            elif r == "TEST_SUPPORT":
                test_support.append(p)
            elif r == "EVAL":
                eval_files.append(p)
            file_rows.append({"repo": repo, "pr_number": cm["pr_number"], "sha": cm["sha"], "path": p,
                              "status": f["status"], "added": f["added"], "deleted": f["deleted"], "role": r,
                              "inline_prompt": p in inline, "inline_method": inline_method.get(p, ""),
                              "cosmetic_only": cosmetic.get(p),
                              "inline_prompt_lines": " | ".join(inline.get(p, [])[:5]),
                              "test_level": test_level(p, c) if r == "TEST" else ""})

        subj = cm["subject"]
        nonqual = next((tag for rx, tag in NONQUAL_SUBJECT if re.search(rx, subj, re.I)), "")
        if not nonqual and HOUSEKEEPING_BOTS.search(cm["author"]):
            nonqual = "housekeeping_bot"
        if not nonqual and cm["pr_number"] is None:
            nonqual = "no_pr_number"
        if not nonqual and not types_files:
            nonqual = "no_harness_file"
        qualifying = not nonqual

        def change_type(paths: list[str]) -> str:
            sts = {status[p] for p in paths}
            sts = {"A": "ADD", "D": "DELETE"}.get(next(iter(sts)), "MODIFY") if len(sts) == 1 else (
                "MIXED" if len(sts) > 1 else "")
            return sts

        pr_rows.append({
            "repo": repo, "pr_number": cm["pr_number"], "sha": cm["sha"], "merged_at": cm["committed_at"],
            "subject": subj, "pr_source": cm["pr_source"], "pr_verified_merged": cm["pr_verified_merged"],
            "author": cm["author"], "author_is_bot": bool(BOT.search(cm["author"])), "n_files": len(cm["files"]),
            "n_tool": len(types_files.get("TOOL", [])), "n_workflow": len(types_files.get("WORKFLOW_ORCHESTRATION", [])),
            "n_prompt": len(types_files.get("RUNTIME_PROMPT_INSTRUCTION", [])),
            "n_prompt_inline": sum(1 for p in types_files.get("RUNTIME_PROMPT_INSTRUCTION", []) if p in inline),
            "n_test": len(test_files), "n_test_support": len(test_support),
            "snapshot_changed": any(SNAPSHOT_RX.search(p) for p in test_support), "n_eval": len(eval_files),
            "n_excluded": sum(r == "EXCLUDED" for r in roles.values()),
            "n_non_harness": sum(r == "NON_HARNESS" for r in roles.values()),
            "n_skill": sum(r == "SKILL" for r in roles.values()),
            "qualifying": qualifying, "nonqualifying_reason": nonqual,
            "harness_types": ";".join(t for t in HARNESS if t in types_files),
        })
        if qualifying:
            for t in HARNESS:
                if t in types_files:
                    events.append({
                        "repo": repo, "pr_number": cm["pr_number"], "sha": cm["sha"], "merged_at": cm["committed_at"],
                        "pr_title": subj, "author": cm["author"], "author_is_bot": bool(BOT.search(cm["author"])),
                        "harness_type": t,
                        "harness_files": ";".join(types_files[t]),
                        "harness_change_type": change_type(types_files[t]),
                        "tool_subtype": ("INTEGRATION" if all(any(rx.search(p) for rx in c["tool_integration"])
                                                              for p in types_files[t]) and c["tool_integration"]
                                         else "CORE") if t == "TOOL" else "",
                        "prompt_inline_methods": ";".join(sorted({inline_method[p] for p in types_files[t] if p in inline_method}))
                        if t == "RUNTIME_PROMPT_INSTRUCTION" else "",
                        "prompt_detection": ("INLINE" if all(p in inline for p in types_files[t]) else
                                             "MIXED" if any(p in inline for p in types_files[t]) else "FILE")
                        if t == "RUNTIME_PROMPT_INSTRUCTION" else "",
                        "cosmetic_only": all(cosmetic.get(p) is True for p in types_files[t]) and t != "RUNTIME_PROMPT_INSTRUCTION",
                        "test_changed": bool(test_files),
                        "test_files": ";".join(test_files),
                        "test_change_type": change_type(test_files) if test_files else "",
                        "test_levels": ";".join(sorted({test_level(p, c) for p in test_files})),
                        "test_support_files": ";".join(test_support),
                        "snapshot_changed": any(SNAPSHOT_RX.search(p) for p in test_support),
                        "candidate_cochange": bool(test_files),
                        "eval_artifact_changed": "YES" if eval_files else "NO",
                        "eval_files": ";".join(eval_files),
                        "other_harness_types_in_pr": ";".join(x for x in HARNESS if x in types_files and x != t),
                    })
    cat.close()
    return file_rows, pr_rows, events


def status_of(cm: dict, path: str) -> str:
    return next((f["status"] for f in cm["files"] if f["path"] == path), "")


def main() -> None:
    all_f, all_p, all_e = [], [], []
    for repo in STUDY["repos"] + STUDY["backup_repos"]:
        try:
            f, p, e = classify_repo(repo)
        except FileNotFoundError as ex:
            print(f"skip {repo}: {ex}")
            continue
        all_f += f; all_p += p; all_e += e
        dp = pd.DataFrame(p)
        print(f"{repo:32s} PRs={len(dp):5d} qualifying={int(dp.qualifying.sum()):5d} events={len(e):5d}")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(all_f).to_csv(PROCESSED / "files.csv", index=False)
    pd.DataFrame(all_p).to_csv(PROCESSED / "prs.csv", index=False)
    pd.DataFrame(all_e).to_csv(PROCESSED / "events_auto.csv", index=False)


if __name__ == "__main__":
    main()
