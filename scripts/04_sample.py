"""Stage 3: draw the pilot sample for manual review.

Design (per repo, seed fixed in config/study.json):
  * Harness sample: 25 qualifying PRs, stratified at event level so that every harness type is
    represented even where it is rare:  up to 7 PRs with a PROMPT event, then up to 8 with a
    TOOL event (CORE tools preferred over third-party integrations, max 3 integration PRs), then
    WORKFLOW PRs, then any qualifying PR, until 25 distinct PRs. All events of a sampled PR are
    annotated (the PR is read once).
  * Recall check: 8 random PRs that the rules call `no_harness_file` but that change source
    code (n_non_harness > 0) -> does the annotator find a harness change the rules missed?

Outputs: data/processed/sample_prs.csv, data/processed/sample_events.csv, data/processed/recall_prs.csv
"""
from __future__ import annotations

import argparse

import pandas as pd

from common import PROCESSED, STUDY

QUOTA = [("RUNTIME_PROMPT_INSTRUCTION", 7), ("TOOL", 8), ("WORKFLOW_ORCHESTRATION", 25)]
MAX_INTEGRATION_TOOL_PRS = 3


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--redraw", nargs="*", default=None,
                    help="only (re)draw these repos; keep the existing sample of all other repos frozen")
    args = ap.parse_args()
    cfg = STUDY["sample"]
    seed, n_target, n_recall = cfg["seed"], cfg["harness_prs_per_repo"], cfg["non_harness_recall_check_per_repo"]
    events = pd.read_csv(PROCESSED / "events_auto.csv")
    prs = pd.read_csv(PROCESSED / "prs.csv")
    chosen, recall = [], []
    frozen_p = frozen_r = None
    if args.redraw is not None and (PROCESSED / "sample_prs.csv").exists():
        frozen_p = pd.read_csv(PROCESSED / "sample_prs.csv")
        frozen_r = pd.read_csv(PROCESSED / "recall_prs.csv")
    for i, repo in enumerate(STUDY["repos"]):
        if frozen_p is not None and repo not in args.redraw:
            chosen += frozen_p[frozen_p.repo == repo][["repo", "pr_number", "sampling_stratum"]].to_dict("records")
            recall += frozen_r[frozen_r.repo == repo][["repo", "pr_number", "sha", "subject"]].to_dict("records")
            continue
        ev = events[events.repo == repo]
        picked: list[int] = []
        strata: dict[int, str] = {}
        for htype, quota in QUOTA:
            pool = ev[ev.harness_type == htype]
            if htype == "TOOL":
                core = pool[pool.tool_subtype != "INTEGRATION"].sample(frac=1, random_state=seed + i)
                integ = pool[pool.tool_subtype == "INTEGRATION"].sample(frac=1, random_state=seed + i)
                pool = pd.concat([core, integ.head(MAX_INTEGRATION_TOOL_PRS)])
                # interleave so integrations are not all at the end when core is short
                pool = pool.sample(frac=1, random_state=seed + i) if len(core) < quota else pool
            else:
                pool = pool.sample(frac=1, random_state=seed + i)
            got = 0
            for pr in pool.pr_number:
                if len(picked) >= n_target or got >= quota:
                    break
                if pr not in picked:
                    picked.append(int(pr)); strata[int(pr)] = htype; got += 1
                elif strata.get(int(pr)):
                    got += 1  # already in sample via another stratum: counts toward this quota too
        for pr in picked:
            chosen.append({"repo": repo, "pr_number": pr, "sampling_stratum": strata[pr]})
        nh = prs[(prs.repo == repo) & (prs.nonqualifying_reason == "no_harness_file") & (prs.n_non_harness > 0)]
        for _, r in nh.sample(n=min(n_recall, len(nh)), random_state=seed + 100 + i).iterrows():
            recall.append({"repo": repo, "pr_number": int(r.pr_number), "sha": r.sha, "subject": r.subject})
    sp = pd.DataFrame(chosen)
    se = events.merge(sp, on=["repo", "pr_number"])
    sp = sp.merge(prs[["repo", "pr_number", "sha", "subject", "merged_at", "n_files"]], on=["repo", "pr_number"])
    sp.to_csv(PROCESSED / "sample_prs.csv", index=False)
    se.to_csv(PROCESSED / "sample_events.csv", index=False)
    pd.DataFrame(recall).to_csv(PROCESSED / "recall_prs.csv", index=False)
    print(sp.groupby("repo").size())
    print(pd.crosstab(se.repo, se.harness_type, margins=True))


if __name__ == "__main__":
    main()
