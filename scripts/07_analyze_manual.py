"""Stage 5b: analysis of the manually (LLM first-pass, later human) validated pilot sample.

Inputs : data/processed/sample_events.csv, annotation/agent_labels/*.jsonl (+ *_recall.jsonl)
Outputs: data/pilot_dataset.csv  (Output 3 of the brief: one row per sampled harness change event,
                                  brief section 23 fields + annotation fields)
         data/processed/table_manual_*.csv
         figures/fig6..fig9
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact, chi2_contingency
from statsmodels.stats.proportion import proportion_confint

import vizstyle as V
from common import ANNOTATION, DATA, PROCESSED, RAW, STUDY, slug

SHORT = STUDY["short_names"]
REPOS = STUDY["repos"]
GENERIC = {"__init__", "base", "utils", "util", "core", "types", "models", "main", "common", "helpers", "impl",
           "definition", "constants", "config", "_utils", "_state", "runtime", "__main__", "schema", "agent"}


def load_labels(suffix: str = "") -> pd.DataFrame:
    rows = []
    for p in sorted((ANNOTATION / "agent_labels").glob(f"*{suffix}.jsonl")):
        if not suffix and p.stem.endswith("_recall"):
            continue
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return pd.DataFrame(rows)


def name_tokens(path: str) -> set[str]:
    parts = path.split("/")
    stem = re.sub(r"\.(py|ts|js|md|j2|jinja2?|json|txt)$", "", parts[-1]).lstrip("_")
    toks = set()
    if stem and stem not in GENERIC:
        toks.add(stem)
    if len(parts) >= 2 and (not toks or stem in GENERIC):
        parent = parts[-2].lstrip("_")
        if parent not in GENERIC | {"src", "tools", "agents", "sdk", "middleware", "tests", "lib"}:
            toks.add(parent)
    return {t.lower() for t in toks if len(t) >= 3}


def heuristic_match(harness_files: str, test_files: str) -> bool:
    """Automatable proxy for correspondence: a changed test path mentions a harness file stem / package name."""
    if not isinstance(test_files, str) or not test_files:
        return False
    tests = [t.lower() for t in test_files.split(";")]
    for h in str(harness_files).split(";"):
        for tok in name_tokens(h):
            variants = {tok, tok.replace("_", ""), tok.rstrip("s")}
            if any(v and v in t for v in variants for t in tests):
                return True
    return False


def wilson(k, n):
    return proportion_confint(k, n, method="wilson") if n else (np.nan, np.nan)


def main() -> None:
    V.setup()
    se = pd.read_csv(PROCESSED / "sample_events.csv")
    se["event_id"] = se.apply(lambda r: f"{slug(r.repo)}#{r.pr_number}#{r.harness_type}", axis=1)
    lab = load_labels()
    if lab.empty:
        raise SystemExit("no labels yet")
    d = se.merge(lab, on="event_id", how="left", suffixes=("", "_lab"))
    d["labelled"] = d.harness_qualifies.notna()
    d = d[d.labelled].copy()
    print(f"labelled events: {len(d)} / {len(se)}  repos: {d.repo.nunique()}")

    # PR metadata for the dataset (Output 3)
    det = {}
    p = RAW / "sample_pr_details.jsonl"
    if p.exists():
        for l in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(l); det[(r["repo"], r["number"])] = r
    d["pr_url"] = d.apply(lambda r: f"https://github.com/{r.repo}/pull/{r.pr_number}", axis=1)
    d["pr_description"] = d.apply(lambda r: (det.get((r.repo, r.pr_number)) or {}).get("body", ""), axis=1)
    d["linked_issues"] = d.apply(lambda r: ";".join((det.get((r.repo, r.pr_number)) or {}).get("closing_refs", [])), axis=1)
    d["final_harness_type"] = np.where(d.harness_type_correct.eq("NO") & d.corrected_harness_type.isin(V.TYPES),
                                       d.corrected_harness_type, d.harness_type)
    d["qualifies"] = d.harness_qualifies.eq("YES") & d.final_harness_type.isin(V.TYPES)
    d["heuristic_match"] = d.apply(lambda r: heuristic_match(r.harness_files, r.test_files), axis=1)
    d["prompt_method"] = np.where(d.harness_type != "RUNTIME_PROMPT_INSTRUCTION", "",
                                  np.where(d.prompt_detection == "FILE", "FILE",
                                           np.where(d.prompt_detection == "MIXED", "FILE+INLINE",
                                                    np.where(d.prompt_inline_methods.fillna("").eq("AST"),
                                                             "INLINE_AST_ONLY", "INLINE_REGEX"))))
    cols = ["event_id", "repo", "pr_number", "pr_url", "merged_at", "sampling_stratum", "harness_type",
            "final_harness_type", "harness_files", "harness_change_type", "tool_subtype", "prompt_method",
            "test_changed", "test_files", "test_change_type", "test_levels", "candidate_cochange",
            "harness_qualifies", "harness_type_correct", "corrected_harness_type", "corresponding_test_change",
            "correspondence_confidence", "test_change_nature", "snapshot_only", "snapshot_changed", "test_level",
            "ambiguity_reason", "effort", "heuristic_match", "eval_artifact_changed", "eval_files",
            "other_harness_types_in_pr", "author", "author_is_bot", "pr_title", "pr_description", "linked_issues",
            "harness_change_summary", "rationale", "annotator"]
    d[[c for c in cols if c in d.columns]].to_csv(DATA / "pilot_dataset.csv", index=False)

    # ---------- detection precision ----------
    prec = []
    for key, g in [("type", "harness_type"), ("prompt_method", "prompt_method")]:
        for val, s in d.groupby(g):
            if val == "":
                continue
            k = int(s.harness_qualifies.eq("YES").sum()); n = len(s)
            tc = int((s.harness_qualifies.eq("YES") & s.harness_type_correct.eq("YES")).sum())
            lo, hi = wilson(k, n)
            prec.append({"by": key, "value": val, "n": n, "qualifies": k, "precision": k / n, "lo": lo, "hi": hi,
                         "type_correct_given_qualifies": tc / k if k else np.nan})
    prec = pd.DataFrame(prec)
    prec.to_csv(PROCESSED / "table_manual_detection_precision.csv", index=False)

    # ---------- correspondence ----------
    q = d[d.qualifies].copy()
    q["label"] = q.corresponding_test_change.fillna("NA").replace("", "NA")
    comp = pd.crosstab([q.repo, q.final_harness_type], q.label)
    comp.to_csv(PROCESSED / "table_manual_label_composition.csv")
    rates = []
    for repo in REPOS + ["ALL"]:
        for t in V.TYPES + ["ANY"]:
            s = q if repo == "ALL" else q[q.repo == repo]
            s = s if t == "ANY" else s[s.final_harness_type == t]
            n = len(s)
            if n == 0:
                continue
            yes = int(s.label.eq("YES").sum()); cand = int(s.candidate_cochange.sum())
            amb = int(s.label.eq("AMBIGUOUS").sum())
            lo, hi = wilson(yes, n)
            rates.append({"repo": repo, "type": t, "n_qualifying": n, "candidate": cand, "candidate_rate": cand / n,
                          "validated_yes": yes, "validated_rate": yes / n, "lo": lo, "hi": hi,
                          "no": int(s.label.eq("NO").sum()), "ambiguous": amb,
                          "yes_given_candidate": yes / cand if cand else np.nan,
                          "ambiguous_share_of_candidates": amb / cand if cand else np.nan,
                          "validated_rate_upper_if_amb_yes": (yes + amb) / n})
    rates = pd.DataFrame(rates)
    rates.to_csv(PROCESSED / "table_manual_rates.csv", index=False)

    # exploratory test of type differences (pooled, AMBIGUOUS counted as not-YES)
    ct = pd.crosstab(q.final_harness_type, q.label.eq("YES"))
    tests = {}
    if ct.shape == (3, 2):
        chi2, pval, dof, _ = chi2_contingency(ct)
        tests["chi2_types_validated"] = {"chi2": chi2, "p": pval, "dof": dof, "table": ct.to_dict()}
    for a, b in [("TOOL", "RUNTIME_PROMPT_INSTRUCTION"), ("WORKFLOW_ORCHESTRATION", "RUNTIME_PROMPT_INSTRUCTION"),
                 ("TOOL", "WORKFLOW_ORCHESTRATION")]:
        sub = ct.loc[[a, b]] if a in ct.index and b in ct.index else None
        if sub is not None and sub.shape == (2, 2):
            orr, pval = fisher_exact(sub.values)
            tests[f"fisher_{a}_vs_{b}"] = {"odds_ratio": orr, "p": pval}

    # cosmetic-only AST flag vs manual "does not qualify"
    cz = d[d.harness_type != "RUNTIME_PROMPT_INSTRUCTION"]
    flag = cz.cosmetic_only.fillna(False).astype(bool); nq = cz.harness_qualifies.eq("NO")
    tests["cosmetic_flag_vs_manual_nonqualifying"] = {
        "flagged": int(flag.sum()), "flagged_and_nonqualifying": int((flag & nq).sum()),
        "nonqualifying_total": int(nq.sum()),
        "precision": float((flag & nq).sum() / flag.sum()) if flag.sum() else None,
        "recall": float((flag & nq).sum() / nq.sum()) if nq.sum() else None}
    # per-repo detection precision (event qualifies)
    tests["detection_precision_by_repo"] = d.groupby("repo").harness_qualifies.apply(
        lambda s: round(float(s.eq("YES").mean()), 3)).to_dict()
    # validated rate by tool subtype (crewAI integration tools)
    tests["tool_subtype_validated"] = q[q.final_harness_type == "TOOL"].groupby(q.tool_subtype.fillna("CORE")).label.apply(
        lambda s: f"{int(s.eq('YES').sum())}/{len(s)}").to_dict()

    # heuristic vs manual (on candidate events with YES/NO)
    h = q[q.candidate_cochange & q.label.isin(["YES", "NO"])]
    tp = int((h.heuristic_match & h.label.eq("YES")).sum()); fp = int((h.heuristic_match & h.label.eq("NO")).sum())
    fn = int((~h.heuristic_match & h.label.eq("YES")).sum()); tn = int((~h.heuristic_match & h.label.eq("NO")).sum())
    tests["heuristic_vs_manual"] = {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                                    "precision": tp / (tp + fp) if tp + fp else None,
                                    "recall": tp / (tp + fn) if tp + fn else None,
                                    "accuracy": (tp + tn) / len(h) if len(h) else None}
    # other distributions
    dist = {
        "test_change_nature": q[q.candidate_cochange].test_change_nature.value_counts().to_dict(),
        "test_level_of_corresponding": q[q.label.eq("YES")].test_level.value_counts().to_dict(),
        "snapshot_only": q.snapshot_only.value_counts().to_dict(),
        "confidence_of_yes_no": q[q.label.isin(["YES", "NO"])].correspondence_confidence.value_counts().to_dict(),
        "effort_per_pr": d.drop_duplicates(["repo", "pr_number"]).effort.value_counts().to_dict(),
        "ambiguity_reasons": q.ambiguity_reason.fillna("").str.split(";").explode().str.strip()
        .replace("", np.nan).dropna().value_counts().to_dict(),
        "nonqualifying_by_type": d[~d.qualifies].groupby("harness_type").size().to_dict(),
    }
    rec = load_labels("_recall")
    if not rec.empty:
        dist["recall_check"] = {"n": len(rec), "missed_harness_yes": int(rec.missed_harness.eq("YES").sum()),
                                "by_repo": rec.groupby("repo").missed_harness.apply(lambda s: int(s.eq("YES").sum())).to_dict(),
                                "missed_types": rec[rec.missed_harness.eq("YES")].missed_harness_type.value_counts().to_dict()}
        rec.to_csv(PROCESSED / "table_manual_recall.csv", index=False)
    out = {"tests": tests, "distributions": dist}
    (PROCESSED / "manual_stats.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(json.dumps(out, indent=1, default=str)[:4000])
    print(rates[rates.repo == "ALL"].round(3).to_string())
    print(prec.round(3).to_string())

    # ---------- Fig 6: label composition by type (100% stacked bars) ----------
    lab_order = [("YES", "Corresponding test change", V.TYPE_COLOR["TOOL"]),
                 ("AMBIGUOUS", "Ambiguous", "#86b6ef"),
                 ("NO", "Test changed, but unrelated / mechanical", "#c9c8c2"),
                 ("NA", "No test change in PR", "#7b7a75")]
    fig, ax = V.plt.subplots(figsize=(8.5, 3.0))
    ys = np.arange(3)[::-1]
    for yi, t in zip(ys, V.TYPES):
        s = q[q.final_harness_type == t]; n = len(s); left = 0
        for key, label, col in lab_order:
            v = s.label.eq(key).sum() / n if n else 0
            ax.barh(yi, v, left=left, height=0.5, color=col, edgecolor=V.SURFACE, linewidth=2,
                    label=label if t == V.TYPES[0] else None)
            if v >= 0.07:
                ax.text(left + v / 2, yi, f"{v:.0%}", ha="center", va="center", fontsize=8,
                        color="white" if key in ("YES", "NA") else V.TEXT)
            left += v
        ax.text(1.01, yi, f"n={n}", va="center", fontsize=9, color=V.TEXT2)
    ax.set_yticks(ys, [V.TYPE_LABEL[t] for t in V.TYPES]); ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(V.plt.FuncFormatter(lambda v, _: f"{v:.0%}")); ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=4, fontsize=8)
    ax.set_title("Fig. 6  Manual correspondence labels of qualifying harness events (pilot sample)")
    V.finish(fig, ax, PROCESSED.parent.parent / "figures" / "fig6_label_composition.png")

    # ---------- Fig 7: candidate vs validated rate (dumbbell), per type, pooled + per repo ----------
    fig, ax = V.plt.subplots(figsize=(8.5, 4.6))
    reps = REPOS + ["ALL"]
    ys = np.arange(len(reps))[::-1]
    offs = dict(zip(V.TYPES, [0.22, 0, -0.22]))
    for t in V.TYPES:
        for yi, r in zip(ys, reps):
            row = rates[(rates.repo == r) & (rates.type == t)]
            if row.empty:
                continue
            row = row.iloc[0]; y = yi + offs[t]; col = V.TYPE_COLOR[t]
            ax.plot([row.validated_rate, row.candidate_rate], [y, y], color=col, lw=2, alpha=0.35)
            ax.plot(row.candidate_rate, y, "o", ms=7, mfc=V.SURFACE, mec=col, mew=2)
            ax.plot(row.validated_rate, y, "o", ms=7, color=col, mec=V.SURFACE, mew=2,
                    label=V.TYPE_LABEL[t] if r == reps[-1] else None)
            ax.text(row.validated_rate - 0.015, y, f"{row.validated_rate:.0%}", ha="right", va="center", fontsize=7,
                    color=V.TEXT2)
    ax.plot([], [], "o", mfc=V.SURFACE, mec=V.TEXT2, mew=2, label="Candidate (same-PR) rate")
    ax.set_yticks(ys, [SHORT.get(r, "All four repos") for r in reps]); ax.set_xlim(0, 1.02)
    ax.xaxis.set_major_formatter(V.plt.FuncFormatter(lambda v, _: f"{v:.0%}")); ax.grid(axis="y", visible=False)
    ax.set_xlabel("Share of qualifying events  (filled = validated corresponding test change, hollow = candidate)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=4, fontsize=8)
    ax.set_title("Fig. 7  Semantic validation separates the harness types that same-PR co-occurrence hides")
    V.finish(fig, ax, PROCESSED.parent.parent / "figures" / "fig7_candidate_vs_validated.png")

    # ---------- Fig 8: detection precision ----------
    pm = prec.copy()
    pm["label"] = pm.apply(lambda r: V.TYPE_LABEL.get(r.value, {"FILE": "Prompt: standalone file",
                                                                "FILE+INLINE": "Prompt: file + inline",
                                                                "INLINE_REGEX": "Prompt: inline (regex)",
                                                                "INLINE_AST_ONLY": "Prompt: inline (AST only)"}.get(r.value, r.value)), axis=1)
    fig, ax = V.plt.subplots(figsize=(8.5, 3.4))
    ys = np.arange(len(pm))[::-1]
    for yi, (_, r) in zip(ys, pm.iterrows()):
        col = V.TYPE_COLOR.get(r.value, V.TYPE_COLOR["RUNTIME_PROMPT_INSTRUCTION"])
        ax.plot([r.lo, r.hi], [yi, yi], color=col, lw=2, solid_capstyle="round")
        ax.plot(r.precision, yi, "o", ms=8, color=col, mec=V.SURFACE, mew=2)
        ax.text(1.02, yi, f"{r.qualifies}/{r.n}", va="center", fontsize=8, color=V.TEXT2)
    ax.set_yticks(ys, pm.label); ax.set_xlim(0, 1.0)
    ax.xaxis.set_major_formatter(V.plt.FuncFormatter(lambda v, _: f"{v:.0%}")); ax.grid(axis="y", visible=False)
    ax.set_xlabel("Precision of rule-based harness detection (event really qualifies; 95% Wilson CI)")
    ax.set_title("Fig. 8  About one in three rule-detected events is not a behavioural harness change")
    V.finish(fig, ax, PROCESSED.parent.parent / "figures" / "fig8_detection_precision.png")

    # ---------- Fig 9: nature of the test changes accompanying harness changes (RQ3) ----------
    nat_order = ["NEW_TEST", "EXTENDED_TEST", "MECHANICAL", "REMOVED_TEST"]
    nat_lab = {"NEW_TEST": "New test", "EXTENDED_TEST": "Extended existing test", "MECHANICAL": "Mechanical update",
               "REMOVED_TEST": "Removed test"}
    nat_col = dict(zip(nat_order, [V.BLUES[3], V.BLUES[1], "#c9c8c2", "#7b7a75"]))
    fig, ax = V.plt.subplots(figsize=(8.5, 2.8))
    ys = np.arange(3)[::-1]
    for yi, t in zip(ys, V.TYPES):
        s = q[(q.final_harness_type == t) & q.candidate_cochange & q.test_change_nature.isin(nat_order)]
        n = len(s); left = 0
        for k in nat_order:
            v = s.test_change_nature.eq(k).sum() / n if n else 0
            ax.barh(yi, v, left=left, height=0.5, color=nat_col[k], edgecolor=V.SURFACE, linewidth=2,
                    label=nat_lab[k] if t == V.TYPES[0] else None)
            if v >= 0.07:
                ax.text(left + v / 2, yi, f"{v:.0%}", ha="center", va="center", fontsize=8,
                        color="white" if k in ("NEW_TEST", "REMOVED_TEST") else V.TEXT)
            left += v
        ax.text(1.01, yi, f"n={n}", va="center", fontsize=9, color=V.TEXT2)
    ax.set_yticks(ys, [V.TYPE_LABEL[t] for t in V.TYPES]); ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(V.plt.FuncFormatter(lambda v, _: f"{v:.0%}")); ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=4, fontsize=8)
    ax.set_title("Fig. 9  What kind of test change accompanies the harness change (candidate events)")
    V.finish(fig, ax, PROCESSED.parent.parent / "figures" / "fig9_test_change_nature.png")


if __name__ == "__main__":
    main()
