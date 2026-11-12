"""Compare v2 (event-level) LLM outputs with the adjudicated Group A labels.

Usage: python -I compare_v2.py <inputs_v2_dir> <outputs_v2_dir> <final_xlsx> <out_dir>

Event categories
  MAIN        final behavior YES and candidate type == final type  -> all labels compared
  FP_PR       final behavior NO (detector false positive)          -> reference behavior NO
  SECONDARY   final behavior YES, candidate type != final type     -> no human reference
  DIAGNOSTIC  detector-negative PR run on purpose                  -> reported, not scored
"""
import collections
import csv
import json
import os
import sys

import openpyxl

IN, OUTJ, FINAL, OUTD = sys.argv[1:5]
os.makedirs(OUTD, exist_ok=True)
LABELS = ["behavior_changed", "reviewed_harness_type", "test_correspondence", "test_added", "test_modified", "test_removed"]
ALL = ["event_id", "review_item_id", "candidate_harness_type", "behavior_changed", "reviewed_harness_type", "other_harness_types",
       "test_correspondence", "test_added", "test_modified", "test_removed", "code_evidence", "test_evidence", "reason", "notes"]

ws = openpyxl.load_workbook(FINAL)["Review"]
rows = list(ws.iter_rows(values_only=True))
ref = {r[0]: {k: ("" if v is None else str(v).strip()) for k, v in zip(rows[0], r)} for r in rows[1:] if r[0]}
events = list(csv.DictReader(open(os.path.join(IN, "_events.csv"), encoding="utf-8")))

llm, problems = {}, []
for e in events:
    n = e["input_name"]
    p = os.path.join(OUTJ, n + ".json")
    if not os.path.exists(p):
        problems.append((n, "missing output"))
        continue
    try:
        d = json.load(open(p, encoding="utf-8"))
    except json.JSONDecodeError as ex:
        problems.append((n, f"invalid JSON {ex}"))
        continue
    d = {k: ("" if d.get(k) is None else str(d.get(k)).strip()) for k in ALL}
    cand, bc, c = e["candidate_harness_type"], d["behavior_changed"], d["test_correspondence"]
    ops = [d["test_added"], d["test_modified"], d["test_removed"]]
    if d["candidate_harness_type"] != cand:
        problems.append((n, "candidate type not echoed"))
    if bc == "YES" and d["reviewed_harness_type"] != cand:
        problems.append((n, "YES but reviewed type != candidate"))
    if bc in ("NO", "AMBIGUOUS") and (d["reviewed_harness_type"] or c != "NA" or any(ops) or d["test_evidence"]):
        problems.append((n, "dependency rule broken"))
    if cand in d["other_harness_types"].split(";"):
        problems.append((n, "candidate listed in other types"))
    if c == "YES" and ("YES" not in ops or "" in ops):
        problems.append((n, "correspondence YES, operations incomplete"))
    if c in ("NO", "AMBIGUOUS") and any(ops):
        problems.append((n, "operations with correspondence " + c))
    llm[n] = d


def category(e):
    if e["event_id"].startswith("DIAGNOSTIC"):
        return "DIAGNOSTIC"
    f = ref[e["review_item_id"]]
    if f["behavior_changed"] != "YES":
        return "FP_PR"
    return "MAIN" if e["candidate_harness_type"] == f["reviewed_harness_type"] else "SECONDARY"


def kappa(x, y):
    n = len(x)
    if not n:
        return "n=0"
    po = sum(a == b for a, b in zip(x, y)) / n
    cats = set(x) | set(y)
    pe = sum((x.count(c) / n) * (y.count(c) / n) for c in cats)
    k = "NA" if pe == 1 else f"{(po - pe) / (1 - pe):.3f}"
    return f"{sum(a == b for a, b in zip(x, y))}/{n} ({po:.1%}), kappa {k}"


cat = {e["input_name"]: category(e) for e in events}
scored = [e for e in events if e["input_name"] in llm and cat[e["input_name"]] in ("MAIN", "FP_PR")]
main = [e for e in scored if cat[e["input_name"]] == "MAIN"]
print("PROBLEMS", problems)
print("events by category:", dict(collections.Counter(cat.values())))
print("behavior_changed, MAIN + FP_PR:", kappa([ref[e["review_item_id"]]["behavior_changed"] for e in scored], [llm[e["input_name"]]["behavior_changed"] for e in scored]))
print("  FP_PR events judged NO by LLM:", sum(llm[e["input_name"]]["behavior_changed"] == "NO" for e in scored if cat[e["input_name"]] == "FP_PR"), "of", sum(cat[e["input_name"]] == "FP_PR" for e in scored))
print("  MAIN events confirmed (behavior YES):", sum(llm[e["input_name"]]["behavior_changed"] == "YES" for e in main), "of", len(main))
both = [e for e in main if llm[e["input_name"]]["behavior_changed"] == "YES"]
print("test_correspondence, MAIN both YES:", kappa([ref[e["review_item_id"]]["test_correspondence"] for e in both], [llm[e["input_name"]]["test_correspondence"] for e in both]))
cy = [e for e in both if ref[e["review_item_id"]]["test_correspondence"] == "YES" == llm[e["input_name"]]["test_correspondence"]]
for f in ["test_added", "test_modified", "test_removed"]:
    print(f + ", both correspondence YES:", kappa([ref[e["review_item_id"]][f] for e in cy], [llm[e["input_name"]][f] for e in cy]))
ex = [e for e in scored if all(ref[e["review_item_id"]][f] == llm[e["input_name"]][f] for f in LABELS)]
print(f"exact six-label match, MAIN + FP_PR: {len(ex)}/{len(scored)}")

print("\nDIFFERENCES (scored events)")
for e in scored:
    d = [(f, ref[e["review_item_id"]][f], llm[e["input_name"]][f]) for f in LABELS if ref[e["review_item_id"]][f] != llm[e["input_name"]][f]]
    if d:
        print(" ", e["input_name"], cat[e["input_name"]], d, "| other:", llm[e["input_name"]]["other_harness_types"])

print("\nSECONDARY events (no human reference)")
for e in events:
    n = e["input_name"]
    if cat[n] == "SECONDARY" and n in llm:
        d = llm[n]
        mainname = f"{e['review_item_id']}_{ref[e['review_item_id']]['reviewed_harness_type']}"
        mo = llm.get(mainname, {}).get("other_harness_types", "?")
        coherent = (d["behavior_changed"] == "YES") == (e["candidate_harness_type"] in mo.split(";"))
        print(f"  {n}: {d['behavior_changed']} corr={d['test_correspondence']} | main-event other types: {mo} | coherent={coherent}")

print("\nDIAGNOSTIC events (detector-negative, not scored)")
for e in events:
    n = e["input_name"]
    if cat[n] == "DIAGNOSTIC" and n in llm:
        f = ref[e["review_item_id"]]
        d = llm[n]
        print(f"  {n}: final={tuple(f[k] for k in LABELS)} llm={tuple(d[k] for k in LABELS)} other={d['other_harness_types']}")

with open(os.path.join(OUTD, "llm_predictions_v2.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["input_name", "category"] + ALL)
    for e in events:
        if e["input_name"] in llm:
            w.writerow([e["input_name"], cat[e["input_name"]]] + [llm[e["input_name"]][k] for k in ALL])
with open(os.path.join(OUTD, "llm_vs_final_v2.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["input_name", "category", "field", "final", "llm"])
    for e in scored:
        for f in LABELS:
            if ref[e["review_item_id"]][f] != llm[e["input_name"]][f]:
                w.writerow([e["input_name"], cat[e["input_name"]], f, ref[e["review_item_id"]][f], llm[e["input_name"]][f]])
