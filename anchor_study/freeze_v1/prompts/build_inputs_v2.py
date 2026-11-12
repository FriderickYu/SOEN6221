"""Build v2 per-event inputs (candidate event + pre-change source context).

Usage: python -I build_inputs_v2.py <anchor_study_dir> <template> <out_dir>
Reads only archived evidence and git objects from the local bare repositories.
"""
import csv
import gzip
import json
import os
import re
import subprocess
import sys

AS, TPL, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
RUN = "anchor-20261105T0000Z"
WHOLE_MAX_LINES = 4000
EVENT_CAP_BYTES = 400_000
WINDOW = 40
SKIP_ROLES = {"TEST_CODE", "TEST_SUPPORT", "EXCLUDED", "EVAL", "CI_CONFIG"}

tpl = open(TPL, encoding="utf-8").read()
inv = {(r["repository"], r["pull_request_number"]): r for r in csv.DictReader(open(f"{AS}/output/{RUN}/pr_inventory.csv", encoding="utf-8"))}
events = list(csv.DictReader(open(f"{AS}/output/{RUN}/anchor_raw_events.csv", encoding="utf-8")))
man = {}
for m in csv.DictReader(open(f"{AS}/output/{RUN}/evidence_manifest.csv", encoding="utf-8")):
    if m["adopted"] == "YES" and m["evidence_kind"] in ("pr_detail", "pr_files", "pr_diff"):
        man.setdefault((m["repository"], m["pull_request_number"]), {}).setdefault(m["evidence_kind"], []).append(m["relative_path"])
sel = list(csv.DictReader(open(f"{AS}/group_a/group_a_selection.csv", encoding="utf-8-sig")))


def old_hunks(diff_text):
    """Map old path -> list of (start, length) of old-side hunk ranges."""
    res, cur = {}, None
    for line in diff_text.splitlines():
        if line.startswith("--- "):
            p = line[4:].strip()
            cur = p[2:] if p.startswith("a/") else None
            if cur:
                res.setdefault(cur, [])
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? ", line)
        if m and cur:
            res[cur].append((int(m.group(1)), int(m.group(2) or 1)))
    return res


manifest_rows = []
DIAG = {"A004": "WORKFLOW", "A020": "WORKFLOW", "A024": "WORKFLOW"}  # detector-negative diagnostics, not scored
for s in sel:
    if s["screen_status"] != "HAS_CANDIDATE" and s["review_item_id"] not in DIAG:
        continue
    k = (s["repository"], s["pull_request_number"])
    i, e = inv[k], man[k]
    repo_git = f"{AS}/repos/{k[0].replace('/', '_')}.git"
    det = json.loads(gzip.open(f"{AS}/{e['pr_detail'][0]}").read())
    files = []
    for p in sorted(e["pr_files"]):
        files += json.loads(gzip.open(f"{AS}/{p}").read())
    diff = gzip.open(f"{AS}/{e['pr_diff'][0]}").read().decode("utf-8", "replace")
    screen = json.load(open(f"{AS}/evidence/{RUN}/screen/{k[0].replace('/', '_')}/PR{k[1]}.json", encoding="utf-8"))
    roles = {f["path"]: f["role"] for f in screen["files"]}
    hunks = old_hunks(diff)
    ctx_parts, used = [], 0
    for f in files:
        if f["status"] not in ("modified", "renamed", "changed"):
            continue
        if roles.get(f["filename"], "NON_HARNESS") in SKIP_ROLES:
            continue
        old = f.get("previous_filename") or f["filename"]
        try:
            text = subprocess.run(["git", "-C", repo_git, "show", f"{i['base_sha']}:{old}"], capture_output=True, check=True).stdout.decode("utf-8", "replace")
        except subprocess.CalledProcessError:
            ctx_parts.append(f"### {old}\n\n(base version unavailable)\n")
            continue
        lines = text.splitlines()
        whole = len(lines) <= WHOLE_MAX_LINES and used + len(text) <= EVENT_CAP_BYTES
        if whole:
            body = "\n".join(f"{n+1:>5}: {l}" for n, l in enumerate(lines))
            head = f"### {old} (whole file, {len(lines)} lines)"
        else:
            keep = set()
            for st, ln in hunks.get(old, []):
                keep.update(range(max(1, st - WINDOW), min(len(lines), st + ln + WINDOW) + 1))
            out, prev = [], 0
            for n in sorted(keep):
                if n != prev + 1:
                    out.append("  ...")
                out.append(f"{n:>5}: {lines[n-1]}")
                prev = n
            body = "\n".join(out)
            head = f"### {old} (windows of ±{WINDOW} lines; file has {len(lines)} lines)"
        if used + len(body) > EVENT_CAP_BYTES:
            ctx_parts.append(f"### {old}\n\n(omitted: context size cap reached)\n")
            continue
        used += len(body)
        ctx_parts.append(f"{head}\n\n```\n{body}\n```\n")
    base_context = "\n".join(ctx_parts) or "(no changed source files with a base version)"
    fr = "\n".join(f"| {f['status']} | {f['filename']}{' (from ' + f['previous_filename'] + ')' if f.get('previous_filename') else ''} | {f['additions']} | {f['deletions']} |" for f in files)
    evs = [x for x in events if (x["repository"], x["pull_request_number"]) == k]
    if s["review_item_id"] in DIAG:
        evs = [{"event_id": f"DIAGNOSTIC|{k[0].replace('/', '_')}|PR{k[1]}|{DIAG[s['review_item_id']]}", "candidate_harness_type": DIAG[s["review_item_id"]]}]
    for ev in evs:
        out = tpl.format(event_id=ev["event_id"], review_item_id=s["review_item_id"], candidate_harness_type=ev["candidate_harness_type"],
                         repository=k[0], pull_request_number=k[1], pr_url=s["pr_url"], merged_at_utc=i["merged_at_utc"],
                         base_sha=i["base_sha"], head_sha=i["head_sha"], changed_files=i["changed_files"], additions=i["additions"],
                         deletions=i["deletions"], title=det.get("title") or "", body=(det.get("body") or "(empty)").strip(),
                         file_rows=fr, diff=diff, base_context=base_context)
        name = f"{s['review_item_id']}_{ev['candidate_harness_type']}"
        open(os.path.join(OUT, name + ".md"), "w", encoding="utf-8").write(out)
        manifest_rows.append((name, ev["event_id"], s["review_item_id"], ev["candidate_harness_type"], len(out), used))

with open(os.path.join(OUT, "_events.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["input_name", "event_id", "review_item_id", "candidate_harness_type", "input_chars", "context_chars"])
    w.writerows(manifest_rows)
print(len(manifest_rows), "events")
for r in manifest_rows:
    print(r[0], r[4] // 1000, "k chars; context", r[5] // 1000, "k")
