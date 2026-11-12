"""Compare LLM trial outputs with the adjudicated Group A labels.

Usage: python -I compare.py <outputs_dir> <final_xlsx> <out_dir>
"""
import collections
import csv
import json
import os
import sys

import openpyxl

out_dir_llm, final_xlsx, out_dir = sys.argv[1:4]
os.makedirs(out_dir, exist_ok=True)
LABELS = ["behavior_changed", "reviewed_harness_type", "test_correspondence",
          "test_added", "test_modified", "test_removed"]
TEXT = ["code_evidence", "test_evidence", "reason", "notes"]

ws = openpyxl.load_workbook(final_xlsx)["Review"]
rows = list(ws.iter_rows(values_only=True))
hdr = rows[0]
ref = {}
for r in rows[1:]:
    d = {k: ("" if v is None else str(v).strip()) for k, v in zip(hdr, r)}
    if d.get("review_item_id"):
        ref[d["review_item_id"]] = d
ids = sorted(ref)

llm, problems = {}, []
for i in ids:
    p = os.path.join(out_dir_llm, i + ".json")
    if not os.path.exists(p):
        problems.append((i, "missing output"))
        continue
    raw = open(p, encoding="utf-8").read().strip()
    try:
        d = json.loads(raw)
    except json.JSONDecodeError as e:
        problems.append((i, f"invalid JSON: {e}"))
        continue
    d = {k: ("" if d.get(k) is None else str(d.get(k)).strip()) for k in LABELS + TEXT}
    bc, c = d["behavior_changed"], d["test_correspondence"]
    ops = [d["test_added"], d["test_modified"], d["test_removed"]]
    if bc in ("NO", "AMBIGUOUS") and (d["reviewed_harness_type"] or c != "NA" or any(ops) or d["test_evidence"]):
        problems.append((i, "dependency rule broken for behavior " + bc))
    if bc == "YES" and c == "YES" and ("YES" not in ops or "" in ops):
        problems.append((i, "correspondence YES with incomplete operations"))
    if c in ("NO", "AMBIGUOUS") and any(ops):
        problems.append((i, "operations filled with correspondence " + c))
    llm[i] = d


def kappa(x, y):
    n = len(x)
    if n == 0:
        return None, None
    po = sum(a == b for a, b in zip(x, y)) / n
    cats = set(x) | set(y)
    pe = sum((x.count(c) / n) * (y.count(c) / n) for c in cats)
    k = None if pe == 1 else (po - pe) / (1 - pe)
    return po, k


def fmt(po, k, n, m):
    ks = "NA" if k is None else f"{k:.3f}"
    return f"{m}/{n} ({po:.1%}), kappa {ks}" if n else "n=0"


both = [i for i in ids if i in llm]
lines = []
res = []


def metric(name, elig, field):
    x = [ref[i][field] for i in elig]
    y = [llm[i][field] for i in elig]
    po, k = kappa(x, y)
    m = sum(a == b for a, b in zip(x, y))
    res.append((name, fmt(po, k, len(elig), m) if elig else "n=0"))
    conf = collections.Counter(zip(x, y))
    return conf


conf_b = metric("behavior_changed (all PRs)", both, "behavior_changed")
ey = [i for i in both if ref[i]["behavior_changed"] == "YES" and llm[i]["behavior_changed"] == "YES"]
conf_t = metric("reviewed_harness_type (both YES)", ey, "reviewed_harness_type")
et = [i for i in ey if ref[i]["reviewed_harness_type"] == llm[i]["reviewed_harness_type"]]
conf_c = metric("test_correspondence (both YES, same type)", et, "test_correspondence")
eo = [i for i in et if ref[i]["test_correspondence"] == "YES" and llm[i]["test_correspondence"] == "YES"]
for f in ["test_added", "test_modified", "test_removed"]:
    metric(f + " (both correspondence YES)", eo, f)
exact = [i for i in both if all(ref[i][f] == llm[i][f] for f in LABELS)]
res.append(("exact match, all six label fields", f"{len(exact)}/{len(both)} ({len(exact)/max(len(both),1):.1%})"))

with open(os.path.join(out_dir, "llm_predictions_v1.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["review_item_id", "repository", "pull_request_number"] + LABELS + TEXT)
    for i in both:
        w.writerow([i, ref[i]["repository"], ref[i]["pull_request_number"]] + [llm[i][k] for k in LABELS + TEXT])

with open(os.path.join(out_dir, "llm_vs_final_v1.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["review_item_id", "repository", "field", "final", "llm"])
    for i in both:
        for f in LABELS:
            if ref[i][f] != llm[i][f]:
                w.writerow([i, ref[i]["repository"], f, ref[i][f], llm[i][f]])

print("PROBLEMS", problems)
for n, v in res:
    print(f"{n}: {v}")
print("behavior confusion (final, llm):", dict(conf_b))
print("type confusion (final, llm):", dict(conf_t))
print("correspondence confusion (final, llm):", dict(conf_c))
print("\nROW DIFFERENCES (final -> llm)")
for i in both:
    diffs = [(f, ref[i][f], llm[i][f]) for f in LABELS if ref[i][f] != llm[i][f]]
    if diffs:
        print(i, ref[i]["repository"].split("/")[1], diffs)
