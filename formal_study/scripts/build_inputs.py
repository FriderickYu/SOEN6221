"""Build one LLM input per sampled event (formal study), from archived evidence only.

Derived from freeze_v1/prompts/build_inputs_v2.py with three changes:
  * events come from SOEN6221/formal_study/sample/s_events.csv (no Group A list, no diagnostics);
  * pre-change source context is capped at CONTEXT_CAP characters per event;
  * an input-size policy applies tiers in order until the input fits TOTAL_CAP:
      0 full input
      1 omit diff bodies of EXCLUDED files (lock, docs, generated, binary-like) - file list kept
      2 shrink pre-change context to windows of +-WINDOW_SMALL lines
      3 drop pre-change context
      4 keep diff bodies by priority (harness roles, TEST_CODE, TEST_SUPPORT, NON_HARNESS, others)
        until the cap; omitted bodies are marked
Every input records its tier; the manifest lists chars and SHA-256 per input.

Usage (any directory):  python -I formal_study/scripts/build_inputs.py
"""
import csv
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys

FS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # SOEN6221/formal_study
ANCHOR = os.path.join(os.path.dirname(FS), "anchor_study")          # archived evidence and freeze_v1
SCRIPT = os.path.abspath(__file__)
os.chdir(ANCHOR)  # evidence paths in the Anchor manifests are relative to anchor_study/
RUN = "anchor-20261105T0000Z"
TEMPLATE = "freeze_v1/prompts/input_template_v2.md"
SAMPLE = os.path.join(FS, "sample", "s_events.csv")
OUT = os.path.join(FS, "inputs")
WHOLE_MAX_LINES = 4000
CONTEXT_CAP = 150_000
WINDOW = 40
WINDOW_SMALL = 15
TOTAL_CAP = 600_000
SKIP_CONTEXT_ROLES = {"TEST_CODE", "TEST_SUPPORT", "EXCLUDED", "EVAL", "CI_CONFIG"}
HARNESS_ROLES = {"TOOL", "WORKFLOW", "RUNTIME_PROMPT", "SKILL"}
OMIT_NOTE = "[diff body omitted by the input size policy (tier {t}); the file is listed in 'Changed files']"


def split_diff(diff):
    """Return list of (path, text) per file section; path from the b/ side (a/ side for deletions)."""
    parts = re.split(r"(?m)^(?=diff --git )", diff)
    out = []
    for p in parts:
        if not p.startswith("diff --git "):
            if p.strip():
                out.append(("", p))
            continue
        m = re.match(r"diff --git a/(.*?) b/(.*)", p.splitlines()[0])
        out.append((m.group(2) if m else "", p))
    return out


def file_header(section):
    lines = section.splitlines(keepends=True)
    head = []
    for line in lines:
        if line.startswith("@@"):
            break
        head.append(line)
    return "".join(head)


def old_hunks(diff_text):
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


def base_context(files, roles, hunks, repo_git, base_sha, window, cap):
    parts, used = [], 0
    for f in files:
        if f["status"] not in ("modified", "renamed", "changed"):
            continue
        if roles.get(f["filename"], "NON_HARNESS") in SKIP_CONTEXT_ROLES:
            continue
        old = f.get("previous_filename") or f["filename"]
        try:
            text = subprocess.run(["git", "-C", repo_git, "show", f"{base_sha}:{old}"], capture_output=True, check=True).stdout.decode("utf-8", "replace")
        except subprocess.CalledProcessError:
            parts.append(f"### {old}\n\n(base version unavailable)\n")
            continue
        lines = text.splitlines()
        if window is None and len(lines) <= WHOLE_MAX_LINES and used + len(text) <= cap:
            body = "\n".join(f"{n+1:>5}: {l}" for n, l in enumerate(lines))
            head = f"### {old} (whole file, {len(lines)} lines)"
        else:
            w = window or WINDOW
            keep = set()
            for st, ln in hunks.get(old, []):
                keep.update(range(max(1, st - w), min(len(lines), st + ln + w) + 1))
            out, prev = [], 0
            for n in sorted(keep):
                if n != prev + 1:
                    out.append("  ...")
                out.append(f"{n:>5}: {lines[n-1]}")
                prev = n
            body = "\n".join(out)
            head = f"### {old} (windows of ±{w} lines; file has {len(lines)} lines)"
        if used + len(body) > cap:
            parts.append(f"### {old}\n\n(omitted: context size cap reached)\n")
            continue
        used += len(body)
        parts.append(f"{head}\n\n```\n{body}\n```\n")
    return "\n".join(parts) or "(no changed source files with a base version)"


def main():
    os.makedirs(OUT, exist_ok=True)
    tpl = open(TEMPLATE, encoding="utf-8").read()
    inv = {(r["repository"], r["pull_request_number"]): r for r in csv.DictReader(open(f"output/{RUN}/pr_inventory.csv", encoding="utf-8"))}
    man = {}
    for m in csv.DictReader(open(f"output/{RUN}/evidence_manifest.csv", encoding="utf-8")):
        if m["adopted"] == "YES" and m["evidence_kind"] in ("pr_detail", "pr_files", "pr_diff", "git_recovered_diff"):
            man.setdefault((m["repository"], m["pull_request_number"]), {}).setdefault(m["evidence_kind"], []).append(m["relative_path"])
    sample = list(csv.DictReader(open(SAMPLE, encoding="utf-8")))
    rows, cache = [], {}
    for s in sample:
        k = (s["repository"], s["pull_request_number"])
        if k not in cache:
            i, e = inv[k], man[k]
            det = json.loads(gzip.open(e["pr_detail"][0]).read())
            files = []
            for p in sorted(e.get("pr_files", [])):
                files += json.loads(gzip.open(p).read())
            dsrc = "pr_diff" if i["diff_source"] == "API_DIFF" else "git_recovered_diff"
            diff = gzip.open(e[dsrc][0]).read().decode("utf-8", "replace")
            screen = json.load(open(f"evidence/{RUN}/screen/{k[0].replace('/', '_')}/PR{k[1]}.json", encoding="utf-8"))
            roles = {f["path"]: f["role"] for f in screen["files"]}
            repo_git = f"repos/{k[0].replace('/', '_')}.git"
            hunks = old_hunks(diff)
            fr = "\n".join(f"| {f['status']} | {f['filename']}{' (from ' + f['previous_filename'] + ')' if f.get('previous_filename') else ''} | {f['additions']} | {f['deletions']} |" for f in files)
            sections = split_diff(diff)

            def render(tier, ctx, diff_text):
                return tpl.format(event_id="{event_id}", review_item_id="{review_item_id}", candidate_harness_type="{candidate_harness_type}",
                                  repository=k[0], pull_request_number=k[1], pr_url=i["pr_url"], merged_at_utc=i["merged_at_utc"],
                                  base_sha=i["base_sha"], head_sha=i["head_sha"], changed_files=i["changed_files"], additions=i["additions"],
                                  deletions=i["deletions"], title=det.get("title") or "", body=(det.get("body") or "(empty)").strip(),
                                  file_rows=fr, diff=diff_text, base_context=ctx)

            ctx_full = base_context(files, roles, hunks, repo_git, i["base_sha"], None, CONTEXT_CAP)
            tier, ctx, dtext = 0, ctx_full, diff
            text = render(0, ctx, dtext)
            if len(text) > TOTAL_CAP:
                tier = 1
                dtext = "".join(file_header(sec) + OMIT_NOTE.format(t=1) + "\n" if roles.get(p) == "EXCLUDED" else sec for p, sec in sections)
                text = render(1, ctx, dtext)
            if len(text) > TOTAL_CAP:
                tier = 2
                ctx = base_context(files, roles, hunks, repo_git, i["base_sha"], WINDOW_SMALL, CONTEXT_CAP)
                text = render(2, ctx, dtext)
            if len(text) > TOTAL_CAP:
                tier = 3
                ctx = "(omitted by the input size policy, tier 3)"
                text = render(3, ctx, dtext)
            if len(text) > TOTAL_CAP:
                tier = 4
                prio = lambda p: 0 if roles.get(p) in HARNESS_ROLES else 1 if roles.get(p) == "TEST_CODE" else 2 if roles.get(p) == "TEST_SUPPORT" else 3 if roles.get(p, "NON_HARNESS") == "NON_HARNESS" else 4
                skeleton = render(4, ctx, "")
                budget = TOTAL_CAP - len(skeleton)
                keep = set()
                for idx in sorted(range(len(sections)), key=lambda j: (prio(sections[j][0]), len(sections[j][1]))):
                    p, sec = sections[idx]
                    if roles.get(p) == "EXCLUDED":
                        continue
                    if len(sec) <= budget:
                        keep.add(idx)
                        budget -= len(sec)
                omitted = [p for idx, (p, sec) in enumerate(sections) if idx not in keep]
                parts = [sec for idx, (p, sec) in enumerate(sections) if idx in keep]
                parts.append(f"[{len(omitted)} file diffs omitted by the input size policy (tier 4); every file is listed in 'Changed files']\n")
                dtext = "".join(parts)
                text = render(4, ctx, dtext)
                if len(text) > TOTAL_CAP:
                    kept_rows = [f for f in files if roles.get(f["filename"], "NON_HARNESS") != "EXCLUDED"]
                    fr = "\n".join(f"| {f['status']} | {f['filename']}{' (from ' + f['previous_filename'] + ')' if f.get('previous_filename') else ''} | {f['additions']} | {f['deletions']} |" for f in kept_rows)
                    fr += f"\n| (note) | {len(files) - len(kept_rows)} lock, documentation, generated, or binary files not listed (input size policy, tier 4) | | |"
                    text = render(4, ctx, dtext)
            cache[k] = (tier, text, len(diff), len(ctx_full))
        tier, text, dlen, clen = cache[k]
        name = f"{s['stratum'].replace('/', '_').replace('|', '__')}__r{int(s['stratum_rank']):03d}"
        final = text.replace("{event_id}", s["event_id"]).replace("{review_item_id}", name).replace("{candidate_harness_type}", s["candidate_harness_type"])
        with open(os.path.join(OUT, name + ".md"), "w", encoding="utf-8", newline="") as fh:
            fh.write(final)
        rows.append([name, s["event_id"], s["candidate_harness_type"], s["pr_key"], tier, len(final), dlen, clen,
                     hashlib.sha256(final.encode("utf-8")).hexdigest()])
    with open(os.path.join(OUT, "_inputs_manifest.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["input_name", "event_id", "candidate_harness_type", "pr_key", "size_tier", "input_chars", "raw_diff_chars", "full_context_chars", "input_sha256"])
        w.writerows(rows)
    tiers = {}
    for r in rows:
        tiers[r[4]] = tiers.get(r[4], 0) + 1
    sizes = sorted(r[5] for r in rows)
    print(f"{len(rows)} inputs; tiers {dict(sorted(tiers.items()))}; chars median {sizes[len(sizes)//2]}, p90 {sizes[int(.9*(len(sizes)-1))]}, max {sizes[-1]}, total {sum(sizes)}")


if __name__ == "__main__":
    main()
