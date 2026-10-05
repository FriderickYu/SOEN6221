"""Stage 6: inter-rater agreement (brief section 28).

  python 08_agreement.py make     -> annotation/human/double_label_<A|B>.csv  (7 PRs/repo = 28 PRs,
                                     all events of those PRs; LLM labels NOT included -> blind)
  python 08_agreement.py score    -> Cohen's kappa + % agreement for human A vs B, and each human vs
                                     the LLM first pass; writes data/processed/table_agreement.csv

Humans fill the label columns following annotation/CODEBOOK.md (same packets as the LLM).
"""
from __future__ import annotations

import sys

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from common import ANNOTATION, PROCESSED, STUDY

HUMAN = ANNOTATION / "human"
FIELDS = ["harness_qualifies", "final_type", "corresponding_test_change"]
PRS_PER_REPO = 7


def make() -> None:
    sheet = pd.read_csv(ANNOTATION / "annotation_sheet_blank.csv")
    seed = STUDY["sample"]["seed"]
    picks = []
    for i, repo in enumerate(STUDY["repos"]):
        prs = sheet[sheet.repo == repo].pr_number.drop_duplicates().sample(n=PRS_PER_REPO, random_state=seed + 7 + i)
        picks += [(repo, int(p)) for p in prs]
    sub = sheet[sheet.apply(lambda r: (r.repo, int(r.pr_number)) in picks, axis=1)].copy()
    HUMAN.mkdir(parents=True, exist_ok=True)
    for who in ("A", "B"):
        s = sub.copy(); s["annotator"] = who
        s.to_csv(HUMAN / f"double_label_{who}.csv", index=False)
    print(f"{sub.pr_number.nunique()} PRs, {len(sub)} events -> {HUMAN}")


def _final_type(df: pd.DataFrame) -> pd.Series:
    corr = df.get("corrected_harness_type", pd.Series("", index=df.index)).fillna("")
    wrong = df.get("harness_type_correct", pd.Series("", index=df.index)).fillna("").eq("NO")
    t = df.harness_type_auto.where(~wrong | corr.eq(""), corr)
    return t.where(df.harness_qualifies.fillna("").str.upper().eq("YES"), "NOT_QUALIFYING")


def _norm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in ("harness_qualifies", "corresponding_test_change", "harness_type_correct"):
        if c in df:
            df[c] = df[c].fillna("").astype(str).str.strip().str.upper().replace({"": "NA"})
    df["final_type"] = _final_type(df)
    df.loc[df.harness_qualifies.ne("YES"), "corresponding_test_change"] = "NA"
    return df.set_index("event_id")


def score() -> None:
    a = _norm(pd.read_csv(HUMAN / "double_label_A.csv"))
    b = _norm(pd.read_csv(HUMAN / "double_label_B.csv"))
    llm = pd.concat([pd.read_json(p, lines=True) for p in (ANNOTATION / "agent_labels").glob("*.jsonl")
                     if not p.stem.endswith("_recall")])
    llm = llm.merge(pd.read_csv(ANNOTATION / "annotation_sheet_blank.csv")[["event_id", "harness_type_auto"]], on="event_id")
    llm = _norm(llm)
    rows = []
    for name, x, y in [("A_vs_B", a, b), ("A_vs_LLM", a, llm), ("B_vs_LLM", b, llm)]:
        ids = x.index.intersection(y.index)
        ids = [i for i in ids if x.loc[i, "harness_qualifies"] != "NA" and y.loc[i, "harness_qualifies"] != "NA"]
        for f in FIELDS:
            xv, yv = x.loc[ids, f].astype(str), y.loc[ids, f].astype(str)
            if f == "corresponding_test_change":  # only where both say qualifies
                m = (x.loc[ids, "harness_qualifies"] == "YES") & (y.loc[ids, "harness_qualifies"] == "YES")
                xv, yv = xv[m.values], yv[m.values]
            if len(xv) == 0:
                continue
            rows.append({"pair": name, "field": f, "n": len(xv), "pct_agree": (xv.values == yv.values).mean(),
                         "cohen_kappa": cohen_kappa_score(xv, yv) if len(set(xv) | set(yv)) > 1 else 1.0})
        dis = [i for i in ids if x.loc[i, "corresponding_test_change"] != y.loc[i, "corresponding_test_change"]]
        pd.DataFrame({"event_id": dis, "x": [x.loc[i, "corresponding_test_change"] for i in dis],
                      "y": [y.loc[i, "corresponding_test_change"] for i in dis]}).to_csv(
            PROCESSED / f"disagreements_{name}.csv", index=False)
    out = pd.DataFrame(rows)
    out.to_csv(PROCESSED / "table_agreement.csv", index=False)
    print(out.round(3).to_string())
    print("Landis & Koch: <0.20 slight, 0.21-0.40 fair, 0.41-0.60 moderate, 0.61-0.80 substantial, >0.80 almost perfect")


if __name__ == "__main__":
    {"make": make, "score": score}[sys.argv[1] if len(sys.argv) > 1 else "make"]()
