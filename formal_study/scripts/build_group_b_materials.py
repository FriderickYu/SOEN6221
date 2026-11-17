"""Build Group B reviewer materials: one packet per PR and two identical blank review workbooks.

Reads the organizer selection only to know which S events belong to each flagged PR.
Writes nothing that reveals LLM output, class, stratum, quota, probability, or selection reason,
and checks this before finishing.

Usage (from SOEN6221/):  formal_study/.venv/Scripts/python.exe -I formal_study/scripts/build_group_b_materials.py
"""
import csv
import gzip
import json
import os
import re
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

FS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANCHOR = os.path.join(os.path.dirname(FS), "anchor_study")
GB = os.path.join(FS, "group_b")
PACK = os.path.join(GB, "review_packets")
RUN = "anchor-20261105T0000Z"
TYPES = ["TOOL", "WORKFLOW", "RUNTIME_PROMPT"]

EVENT_COLS = ["review_id", "event_row_id", "repository", "pull_request_number", "pr_url", "packet_path", "candidate_harness_type",
              "behavior_changed", "reviewed_harness_type", "test_correspondence", "test_added", "test_modified", "test_removed",
              "code_evidence", "test_evidence", "reason"]
TYPE_COLS = ["review_id", "repository", "pull_request_number", "pr_url", "packet_path", "harness_type", "present", "code_evidence", "notes"]
ANSWER_EVENT = EVENT_COLS[7:]
ANSWER_TYPE = TYPE_COLS[6:]


def main():
    os.makedirs(PACK, exist_ok=True)
    sel = list(csv.DictReader(open(os.path.join(GB, "organizer", "group_b_selection.csv"), encoding="utf-8")))
    inv = {(r["repository"], r["pull_request_number"]): r for r in csv.DictReader(open(os.path.join(ANCHOR, f"output/{RUN}/pr_inventory.csv"), encoding="utf-8"))}
    man = {}
    for m in csv.DictReader(open(os.path.join(ANCHOR, f"output/{RUN}/evidence_manifest.csv"), encoding="utf-8")):
        if m["adopted"] == "YES" and m["evidence_kind"] == "pr_detail":
            man[(m["repository"], m["pull_request_number"])] = m["relative_path"]

    event_rows, type_rows = [], []
    for s in sorted(sel, key=lambda x: x["review_id"]):
        k = (s["repository"], s["pull_request_number"])
        i = inv[k]
        det = json.loads(gzip.open(os.path.join(ANCHOR, man[k])).read())
        rid, repo, num = s["review_id"], s["repository"], s["pull_request_number"]
        packet = f"review_packets/{rid}.md"
        flagged = s["part"] == "FLAGGED"
        cands = sorted({e.rsplit("|", 1)[1] for e in s["s_event_ids"].split(";")}, key=TYPES.index) if flagged else TYPES
        lines = [
            f"# Group B review item {rid}", "",
            "| Field | Value |", "|---|---|",
            f"| Review item | `{rid}` |", f"| Repository | `{repo}` |", f"| Pull request | #{num} |",
            f"| Title | {(det.get('title') or '').replace('|', '/')} |", f"| Merged at (UTC) | {i['merged_at_utc']} |",
            f"| Target branch | `{i['base_ref']}` |", f"| Changed files | {i['changed_files']} (+{i['additions']} / -{i['deletions']}) |",
            f"| Base commit | `{i['base_sha']}` |", f"| Head commit | `{i['head_sha']}` |", "",
            "## Evidence", "",
            f"- Pull request page: {i['pr_url']}",
            f"- **Files changed** (full diff): {i['pr_url']}/files",
            f"- Code before the PR (base commit): https://github.com/{repo}/tree/{i['base_sha']}",
            f"- Code after the PR (head commit): https://github.com/{repo}/tree/{i['head_sha']}",
            "- If GitHub folds or omits a file, ask the organizer for the archived diff of this item.", "",
            "## What to record", "",
        ]
        if flagged:
            lines += [f"- **Events sheet:** {len(cands)} row(s) for this item, one per candidate type: " + ", ".join(f"`{t}`" for t in cands) + ". Judge only that type in each row.",
                      "- **PR-types sheet:** three rows (`TOOL`, `WORKFLOW`, `RUNTIME_PROMPT`). Mark whether the PR contains an in-scope change of each type and give code evidence for every YES or AMBIGUOUS."]
        else:
            lines += ["- **Events sheet:** three rows (`TOOL`, `WORKFLOW`, `RUNTIME_PROMPT`). Check every type and label each row in full.",
                      "- **PR-types sheet:** no rows for this item."]
        lines += ["", "Follow `formal_study/group_b/GROUP_B_MANUAL.md` and the frozen Codebook (`anchor_study/freeze_v1/protocol/CODEBOOK.md`)."]
        with open(os.path.join(GB, packet), "w", encoding="utf-8", newline="") as fh:
            fh.write("\n".join(lines) + "\n")
        for j, t in enumerate(cands, start=1):
            event_rows.append([rid, f"{rid}-E{j}", repo, num, i["pr_url"], packet, t] + [""] * len(ANSWER_EVENT))
        if flagged:
            for t in TYPES:
                type_rows.append([rid, repo, num, i["pr_url"], packet, t] + [""] * len(ANSWER_TYPE))

    def sheet(wb, title, cols, rows, lists, wide):
        ws = wb.create_sheet(title)
        ws.append(cols)
        for r in rows:
            ws.append(r)
        hdr = PatternFill("solid", fgColor="DDDDDD")
        ans = PatternFill("solid", fgColor="FFF7D6")
        for c in ws[1]:
            c.font, c.fill = Font(bold=True), hdr
        for idx, name in enumerate(cols, start=1):
            letter = ws.cell(1, idx).column_letter
            ws.column_dimensions[letter].width = 60 if name in wide else 22
            if name in lists:
                dv = DataValidation(type="list", formula1=f'"{",".join(lists[name])}"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{letter}2:{letter}{len(rows) + 1}")
            if name in ANSWER_EVENT + ANSWER_TYPE:
                for row in ws.iter_rows(min_row=2, min_col=idx, max_col=idx):
                    row[0].fill = ans
                    row[0].alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "C2"
        return ws

    yn = ["YES", "NO"]
    event_lists = {"behavior_changed": ["YES", "NO", "AMBIGUOUS"], "reviewed_harness_type": TYPES,
                   "test_correspondence": ["YES", "NO", "AMBIGUOUS", "NA"], "test_added": yn, "test_modified": yn, "test_removed": yn}
    for who in ("reviewer_1", "reviewer_2"):
        wb = Workbook()
        wb.remove(wb.active)
        sheet(wb, "events", EVENT_COLS, event_rows, event_lists, {"code_evidence", "test_evidence", "reason"})
        sheet(wb, "pr_types", TYPE_COLS, type_rows, {"present": ["YES", "NO", "AMBIGUOUS"]}, {"code_evidence", "notes"})
        wb.save(os.path.join(GB, f"group_b_{who}.xlsx"))

    # ---- blind checks on everything a reviewer receives
    forbidden = re.compile(r"\b(A|B|C)-(rp|no)\b|pi_B|weight|pr_pi_S|stratum|U0|U1|FLAGGED|UNFLAGGED|class|quota|LLM output|behavior_changed\": ", re.I)
    leaks = []
    for f in os.listdir(PACK):
        txt = "\n".join(l for l in open(os.path.join(PACK, f), encoding="utf-8").read().splitlines() if not l.startswith("| Title |"))
        if forbidden.search(txt):
            leaks.append(f)
    from openpyxl import load_workbook
    for who in ("reviewer_1", "reviewer_2"):
        wb = load_workbook(os.path.join(GB, f"group_b_{who}.xlsx"))
        for ws, cols, answers in ((wb["events"], EVENT_COLS, ANSWER_EVENT), (wb["pr_types"], TYPE_COLS, ANSWER_TYPE)):
            hdr = [c.value for c in ws[1]]
            if hdr != cols:
                leaks.append(f"{who}:{ws.title} header")
            for row in ws.iter_rows(min_row=2, values_only=True):
                if any(v not in (None, "") for v, h in zip(row, hdr) if h in answers):
                    leaks.append(f"{who}:{ws.title} prefilled answer")
                    break
    ids = [r[0] for r in event_rows]
    checks = {"packets": len(os.listdir(PACK)) == len(sel), "event_rows": len(event_rows), "pr_type_rows": len(type_rows),
              "rows_in_review_id_order": ids == sorted(ids), "no_leaks": not leaks}
    print(json.dumps(checks, indent=1))
    if leaks or not checks["packets"]:
        sys.exit(f"BLIND CHECK FAILED: {leaks[:5]}")


if __name__ == "__main__":
    main()
