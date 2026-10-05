"""Stage 5a: population-level (fully automatic) feasibility statistics over ALL PRs in the window.

Outputs:
  data/processed/table_feasibility.csv     Output 1 of the brief (repository feasibility table)
  data/processed/table_rates_auto.csv      candidate co-change rate by repo x type + non-harness baseline
  figures/fig1_pr_funnel.png               where PRs drop out (non-qualifying reasons)
  figures/fig2_events_by_type.png          harness change events by type and repo
  figures/fig3_candidate_rate_vs_baseline.png
  figures/fig4_prompt_detection.png        how prompt events were detected (file / inline regex / AST)
  figures/fig5_monthly_events.png          event volume per month (data availability over time)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

import vizstyle as V
from common import FIGURES, PROCESSED, STUDY

SHORT = STUDY["short_names"]
REPOS = STUDY["repos"]


def wilson(k, n):
    if n == 0:
        return (np.nan, np.nan)
    return proportion_confint(k, n, method="wilson")


def main() -> None:
    V.setup()
    FIGURES.mkdir(exist_ok=True)
    prs = pd.read_csv(PROCESSED / "prs.csv")
    ev = pd.read_csv(PROCESSED / "events_auto.csv")
    prs = prs[prs.repo.isin(REPOS)]
    ev = ev[ev.repo.isin(REPOS)]

    # ---------- Output 1: repository feasibility table ----------
    rows = []
    for repo in REPOS:
        p, e = prs[prs.repo == repo], ev[ev.repo == repo]
        q = p[p.qualifying]
        base = p[(p.nonqualifying_reason == "no_harness_file") & (p.n_non_harness > 0)]
        r = {"repo": repo, "main_line_commits": len(p), "with_pr_number": int(p.pr_number.notna().sum()),
             "pr_from_subject": int((p.pr_source == "subject").sum()),
             "pr_recovered_via_api": int((p.pr_source == "api_merge_commit").sum()),
             "pr_verified_merged": int((p.pr_verified_merged == True).sum()),
             "qualifying_harness_prs": len(q), "events": len(e)}
        for t in V.TYPES:
            r[f"events_{t}"] = int((e.harness_type == t).sum())
        r["candidate_cochange_events"] = int(e.candidate_cochange.sum())
        r["candidate_rate_events"] = round(e.candidate_cochange.mean(), 3)
        r["nonharness_src_prs"] = len(base)
        r["nonharness_test_rate"] = round((base.n_test > 0).mean(), 3)
        r["prompt_events_inline_only"] = int(((e.harness_type == "RUNTIME_PROMPT_INSTRUCTION")
                                              & (e.prompt_detection == "INLINE")).sum())
        r["eval_artifact_prs"] = int((p.n_eval > 0).sum())
        r["eval_artifact_harness_prs"] = int((q.n_eval > 0).sum())
        r["snapshot_change_harness_prs"] = int(q.snapshot_changed.sum())
        r["bot_authored_qualifying_prs"] = int(q.author_is_bot.sum())
        r["tool_integration_events"] = int((e.tool_subtype == "INTEGRATION").sum())
        r["cosmetic_only_events_auto"] = int(e.cosmetic_only.sum())
        r["harness_prs_per_month"] = round(len(q) / 6, 1)
        rows.append(r)
    feas = pd.DataFrame(rows)
    feas.to_csv(PROCESSED / "table_feasibility.csv", index=False)
    print(feas.T.to_string())

    # ---------- rates table ----------
    rr = []
    for repo in REPOS + ["ALL"]:
        e = ev if repo == "ALL" else ev[ev.repo == repo]
        p = prs if repo == "ALL" else prs[prs.repo == repo]
        for t in V.TYPES + ["ANY"]:
            s = e if t == "ANY" else e[e.harness_type == t]
            k, n = int(s.candidate_cochange.sum()), len(s)
            lo, hi = wilson(k, n)
            rr.append({"repo": repo, "group": t, "n": n, "k": k, "rate": k / n if n else np.nan, "lo": lo, "hi": hi})
        base = p[(p.nonqualifying_reason == "no_harness_file") & (p.n_non_harness > 0)]
        k, n = int((base.n_test > 0).sum()), len(base)
        lo, hi = wilson(k, n)
        rr.append({"repo": repo, "group": "NON_HARNESS_BASELINE", "n": n, "k": k, "rate": k / n, "lo": lo, "hi": hi})
    rates = pd.DataFrame(rr)
    rates.to_csv(PROCESSED / "table_rates_auto.csv", index=False)

    # ---------- Fig 1: PR funnel (stacked horizontal bars of PR fate) ----------
    reasons = [("QUALIFYING", "Qualifying harness PR", V.TYPE_COLOR["TOOL"]),
               ("no_harness_file", "No harness file changed", "#c9c8c2"),
               ("dependency_bump", "Dependency bump", "#9e9d97"),
               ("release", "Release / version", "#7b7a75"),
               ("housekeeping_bot", "Housekeeping bot", "#5f5e5a"),
               ("no_pr_number", "No PR number (direct push / rebase-merge)", "#3f3e3b"),
               ("revert", "Revert", "#262624")]
    fig, ax = V.plt.subplots(figsize=(9, 3.4))
    y = np.arange(len(REPOS))[::-1]
    left = np.zeros(len(REPOS))
    for key, label, col in reasons:
        vals = np.array([((prs.repo == r) & (prs.nonqualifying_reason.fillna("QUALIFYING") == key)).sum() for r in REPOS])
        ax.barh(y, vals, left=left, height=0.5, color=col, label=label, edgecolor=V.SURFACE, linewidth=2)
        if key == "QUALIFYING":
            for yi, v, l0 in zip(y, vals, left):
                ax.text(l0 + v / 2, yi, f"{v}", ha="center", va="center", color="white", fontsize=9, fontweight="semibold")
        left += vals
    for yi, tot in zip(y, left):
        ax.text(tot + 25, yi, f"{int(tot):,}", va="center", color=V.TEXT2, fontsize=9)
    ax.set_yticks(y, [SHORT[r] for r in REPOS])
    ax.set_xlabel("Main-line commits (= merged PRs) 2026-04-01 – 2026-09-30")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=4, fontsize=8)
    ax.set_title("Fig. 1  Where merged PRs drop out of the study")
    V.finish(fig, ax, FIGURES / "fig1_pr_funnel.png")

    # ---------- Fig 2: events by type (grouped bars) ----------
    fig, ax = V.plt.subplots(figsize=(8.5, 3.8))
    x = np.arange(len(REPOS)); w = 0.24
    for i, t in enumerate(V.TYPES):
        vals = [int(((ev.repo == r) & (ev.harness_type == t)).sum()) for r in REPOS]
        bars = ax.bar(x + (i - 1) * (w + 0.02), vals, width=w, color=V.TYPE_COLOR[t], label=V.TYPE_LABEL[t])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 4, str(v), ha="center", va="bottom", fontsize=8, color=V.TEXT2)
    ax.set_xticks(x, [SHORT[r] for r in REPOS]); ax.grid(axis="x", visible=False)
    ax.set_ylabel("Harness change events")
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title("Fig. 2  Harness change events per repository and type (automatic detection)")
    V.finish(fig, ax, FIGURES / "fig2_events_by_type.png")

    # ---------- Fig 3: candidate co-change rate vs non-harness baseline (dot plot + CI) ----------
    fig, ax = V.plt.subplots(figsize=(8.5, 4.2))
    groups = V.TYPES + ["NON_HARNESS_BASELINE"]
    offs = {g: o for g, o in zip(groups, [0.24, 0.08, -0.08, -0.24])}
    reps = REPOS + ["ALL"]
    ys = np.arange(len(reps))[::-1]
    for g in groups:
        col = V.TYPE_COLOR.get(g, V.GRAY)
        lab = V.TYPE_LABEL.get(g, "Non-harness source PRs (baseline)")
        for yi, r in zip(ys, reps):
            row = rates[(rates.repo == r) & (rates.group == g)].iloc[0]
            if row.n == 0:
                continue
            ax.plot([row.lo, row.hi], [yi + offs[g]] * 2, color=col, lw=2, solid_capstyle="round")
            ax.plot(row.rate, yi + offs[g], "o", ms=7, color=col, mec=V.SURFACE, mew=2,
                    label=lab if r == reps[0] else None)
    ax.set_yticks(ys, [SHORT.get(r, "All four repos") for r in reps])
    ax.set_xlim(0.5, 1.0)
    ax.xaxis.set_major_formatter(V.plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("Share of events whose PR also changes ≥1 automated test file (95% Wilson CI)")
    ax.axhline(0.5, color=V.GRID, lw=1)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", fontsize=8, ncol=2, bbox_to_anchor=(0, -0.42))
    ax.set_title("Fig. 3  Candidate co-change is near ceiling and barely differs from the non-harness baseline")
    V.finish(fig, ax, FIGURES / "fig3_candidate_rate_vs_baseline.png")

    # ---------- Fig 4: prompt detection method ----------
    pe = ev[ev.harness_type == "RUNTIME_PROMPT_INSTRUCTION"].copy()

    def method(r):
        if r.prompt_detection == "FILE":
            return "Standalone prompt file"
        m = str(r.prompt_inline_methods)
        if r.prompt_detection == "MIXED":
            return "File + inline"
        return "Inline: AST only" if m == "AST" else "Inline: regex (± AST)"
    pe["method"] = pe.apply(method, axis=1)
    cats = ["Standalone prompt file", "File + inline", "Inline: regex (± AST)", "Inline: AST only"]
    cols = V.BLUES[3], V.BLUES[2], V.BLUES[1], V.BLUES[0]
    fig, ax = V.plt.subplots(figsize=(8.5, 3.0))
    left = np.zeros(len(REPOS)); y = np.arange(len(REPOS))[::-1]
    for c, col in zip(cats, cols):
        vals = np.array([((pe.repo == r) & (pe.method == c)).sum() for r in REPOS])
        ax.barh(y, vals, left=left, height=0.5, color=col, label=c, edgecolor=V.SURFACE, linewidth=2)
        left += vals
    for yi, tot in zip(y, left):
        ax.text(tot + 1.5, yi, str(int(tot)), va="center", fontsize=9, color=V.TEXT2)
    ax.set_yticks(y, [SHORT[r] for r in REPOS]); ax.grid(axis="y", visible=False)
    ax.set_xlabel("Runtime prompt / instruction events")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.32), ncol=4, fontsize=8)
    ax.set_title("Fig. 4  Most prompt changes live inside source code, not in prompt files")
    V.finish(fig, ax, FIGURES / "fig4_prompt_detection.png")

    # ---------- Fig 5: monthly event volume, small multiples ----------
    ev["month"] = pd.to_datetime(ev.merged_at, utc=True).dt.strftime("%Y-%m")
    months = sorted(ev.month.unique())
    fig, axes = V.plt.subplots(1, 4, figsize=(11, 2.8), sharey=True)
    for ax, repo in zip(axes, REPOS):
        for t in V.TYPES:
            s = ev[(ev.repo == repo) & (ev.harness_type == t)].groupby("month").size().reindex(months, fill_value=0)
            ax.plot(range(len(months)), s.values, color=V.TYPE_COLOR[t], lw=2, marker="o", ms=4,
                    label=V.TYPE_LABEL[t] if repo == REPOS[0] else None)
        ax.set_title(SHORT[repo], fontsize=10)
        ax.set_xticks(range(len(months)), [m[5:] for m in months], fontsize=8)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Events / month")
    fig.legend(loc="lower center", ncol=3, fontsize=8, bbox_to_anchor=(0.5, -0.08))
    fig.suptitle("Fig. 5  Monthly harness change events (months 04–09 of 2026)", x=0.01, ha="left",
                 fontsize=12, fontweight="semibold")
    fig.tight_layout()
    fig.savefig(FIGURES / "fig5_monthly_events.png", bbox_inches="tight")
    V.plt.close(fig)
    print(rates[rates.repo == "ALL"].to_string())


if __name__ == "__main__":
    main()
