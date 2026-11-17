"""Draw Group B (80 PRs) as fixed in formal_study/group_b/GROUP_B_DESIGN.md.

Organizer outputs (contain LLM-derived classes; reviewers must not open before submitting):
  group_b/organizer/flagged_frame.csv, unflagged_frame.csv, group_b_selection.csv, group_b_manifest.json
Reviewer-safe output:
  group_b/review_list.csv  (review_id, repository, pull_request_number, pr_url) in random order

The console prints only totals and check results, never class or cell counts.

Usage (from SOEN6221/):  formal_study/.venv/Scripts/python.exe -I formal_study/scripts/sample_group_b.py [--out DIR]
"""
import collections
import csv
import hashlib
import json
import os
import random
import re
import sys
from datetime import datetime, timezone

FS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANCHOR = os.path.join(os.path.dirname(FS), "anchor_study")
SCRIPT = os.path.abspath(__file__)
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(FS, "group_b")
ORG = os.path.join(OUT, "organizer")
RUN = "anchor-20261105T0000Z"
LLM_RUN = os.path.join(FS, "runs", "formal-v1")
DESIGN = os.path.join(FS, "group_b", "GROUP_B_DESIGN.md")
MASTER = 6221
FLAG_QUOTA = {("A", "rp"): 3, ("A", "no"): 3, ("B", "rp"): 2, ("B", "no"): 2, ("C", "rp"): 3, ("C", "no"): 2}
CELL_ORDER = [("A", "rp"), ("A", "no"), ("B", "rp"), ("B", "no"), ("C", "rp"), ("C", "no")]
RECEIVE_ORDER = [("A", "rp"), ("A", "no"), ("C", "rp"), ("C", "no"), ("B", "rp"), ("B", "no")]
UNF_QUOTA = {"U1": 4, "U0": 1}

CODE = re.compile(r"\.(py|pyi|ts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|rb|sh)$", re.I)
INSTR = re.compile(r"\.(md|mdx|j2|jinja2?|txt|prompt|json|ya?ml|toml)$", re.I)
DOCPATH = re.compile(r"(^|/)(docs?|website|site|examples?|cookbook|\.github|\.vscode|\.changeset|assets?|images?|static)/|(^|/)(README|CHANGELOG|CONTRIBUTING|LICENSE|CODE_OF_CONDUCT|SECURITY|NOTICE)[^/]*$", re.I)
LOCK = re.compile(r"(^|/)(uv\.lock|poetry\.lock|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|Cargo\.lock)$")
MANIFEST = re.compile(r"(^|/)(pyproject\.toml|package\.json|setup\.(py|cfg)|tsconfig[^/]*\.json|_version\.py|version\.(py|ts))$")
SKIP_ROLES = {"TEST_CODE", "TEST_SUPPORT", "CI_CONFIG", "EVAL"}


def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def seed(label):
    return int(hashlib.sha256(f"{MASTER}|{label}".encode()).hexdigest()[:16], 16)


def ranked(keys, label):
    keys = sorted(keys)
    random.Random(seed(label)).shuffle(keys)
    return keys


def allocate(sizes):
    """sizes: {cell: N}. Returns ({cell: n}, [adjustment notes])."""
    n = {c: min(FLAG_QUOTA[c], sizes.get(c, 0)) for c in CELL_ORDER}
    notes = []
    for c in CELL_ORDER:
        deficit = FLAG_QUOTA[c] - n[c]
        if deficit <= 0:
            continue
        sibling = (c[0], "no" if c[1] == "rp" else "rp")
        for r in [sibling] + [x for x in RECEIVE_ORDER if x not in (c, sibling)]:
            if deficit == 0:
                break
            room = sizes.get(r, 0) - n[r]
            take = min(room, deficit)
            if take > 0:
                n[r] += take
                deficit -= take
                notes.append(f"{take} moved from {c[0]}-{c[1]} to {r[0]}-{r[1]}")
        if deficit:
            notes.append(f"{deficit} unfilled from {c[0]}-{c[1]}")
    return n, notes


def potential(path, role):
    if role in SKIP_ROLES or LOCK.search(path) or MANIFEST.search(path) or DOCPATH.search(path):
        return False
    return bool(CODE.search(path) or INSTR.search(path))


def main():
    os.makedirs(ORG, exist_ok=True)
    excl = {(r["repository"], r["pull_request_number"]) for r in csv.DictReader(open(os.path.join(ANCHOR, "freeze_v1/reference/development_pr_exclusions.csv"), encoding="utf-8"))}
    s_events = list(csv.DictReader(open(os.path.join(FS, "sample", "s_events.csv"), encoding="utf-8")))
    s_prs = {r["pr_key"]: r for r in csv.DictReader(open(os.path.join(FS, "sample", "s_prs.csv"), encoding="utf-8"))}
    name_of = {r["event_id"]: r["input_name"] for r in csv.DictReader(open(os.path.join(LLM_RUN, "inputs_manifest.csv"), encoding="utf-8"))}
    inv = {(r["repository"], r["pull_request_number"]): r for r in csv.DictReader(open(os.path.join(ANCHOR, f"output/{RUN}/pr_inventory.csv"), encoding="utf-8"))}

    # ---- flagged frame: class and RP flag per S PR
    ev_by_pr = collections.defaultdict(list)
    for e in s_events:
        ev_by_pr[e["pr_key"]].append(e)
    flagged = []
    for pk, evs in ev_by_pr.items():
        recs = [json.load(open(os.path.join(LLM_RUN, "outputs", name_of[e["event_id"]] + ".json"), encoding="utf-8")) for e in evs]
        if any(r["behavior_changed"] == "AMBIGUOUS" or r["test_correspondence"] in ("AMBIGUOUS", "NO") for r in recs):
            cls = "A"
        elif any(r["behavior_changed"] == "NO" for r in recs):
            cls = "B"
        else:
            cls = "C"
        rp = "rp" if any(e["candidate_harness_type"] == "RUNTIME_PROMPT" for e in evs) else "no"
        flagged.append({"pr_key": pk, "repository": evs[0]["repository"], "pull_request_number": evs[0]["pull_request_number"],
                        "class": cls, "rp_flag": rp, "pr_pi_S": s_prs[pk]["pr_pi_S"], "s_event_ids": ";".join(sorted(e["event_id"] for e in evs))})
    alloc_notes, sel = {}, []
    for repo in sorted({f["repository"] for f in flagged}):
        cells = collections.defaultdict(list)
        for f in flagged:
            if f["repository"] == repo:
                cells[(f["class"], f["rp_flag"])].append(f)
        sizes = {c: len(v) for c, v in cells.items()}
        n, notes = allocate(sizes)
        alloc_notes[repo] = {"sizes": {f"{c[0]}-{c[1]}": sizes.get(c, 0) for c in CELL_ORDER}, "n": {f"{c[0]}-{c[1]}": n[c] for c in CELL_ORDER}, "adjustments": notes}
        for c in CELL_ORDER:
            members = {f["pr_key"]: f for f in cells.get(c, [])}
            order = ranked(members, f"B-F|{repo}|{c[0]}|{c[1]}")
            for rank, pk in enumerate(order, start=1):
                f = members[pk]
                f.update({"cell": f"{c[0]}-{c[1]}", "N_cell": len(order), "n_cell": n[c], "cell_rank": rank,
                          "selected": "YES" if rank <= n[c] else "NO"})
                pi_c = n[c] / len(order)
                f["pi_B_given_S"] = f"{pi_c:.10f}"
                f["pi_B_flagged"] = f"{float(f['pr_pi_S']) * pi_c:.10f}"
                f["weight_B_flagged"] = f"{1 / (float(f['pr_pi_S']) * pi_c):.10f}" if pi_c > 0 else ""
                if f["selected"] == "YES":
                    sel.append({"part": "FLAGGED", "pr_key": pk, "repository": repo, "pull_request_number": f["pull_request_number"],
                                "stratum": f"{c[0]}-{c[1]}", "N_stratum": len(order), "n_stratum": n[c], "pr_pi_S": f["pr_pi_S"],
                                "pi_B_given_S": f["pi_B_given_S"], "pi_B": f["pi_B_flagged"], "weight_B": f["weight_B_flagged"],
                                "s_event_ids": f["s_event_ids"]})

    # ---- unflagged frame: layer per NO_CANDIDATE PR
    unflagged = []
    for k, r in inv.items():
        if r["scope_status"] != "IN_SCOPE" or r["screen_status"] != "NO_CANDIDATE" or k in excl:
            continue
        sc = json.load(open(os.path.join(ANCHOR, f"evidence/{RUN}/screen/{k[0].replace('/', '_')}/PR{k[1]}.json"), encoding="utf-8"))
        layer = "U1" if any(potential(f["path"], f["role"]) for f in sc["files"]) else "U0"
        unflagged.append({"pr_key": f"{k[0]}#{k[1]}", "repository": k[0], "pull_request_number": k[1], "layer": layer})
    unf_alloc = {}
    for repo in sorted({u["repository"] for u in unflagged}):
        layers = {L: [u for u in unflagged if u["repository"] == repo and u["layer"] == L] for L in ("U1", "U0")}
        n = {L: min(UNF_QUOTA[L], len(layers[L])) for L in layers}
        for L, other in (("U1", "U0"), ("U0", "U1")):
            short = UNF_QUOTA[L] - n[L]
            if short > 0:
                n[other] += min(short, len(layers[other]) - n[other])
        unf_alloc[repo] = {L: {"N": len(layers[L]), "n": n[L]} for L in layers}
        for L in ("U1", "U0"):
            members = {u["pr_key"]: u for u in layers[L]}
            order = ranked(members, f"B-U|{repo}|{L}")
            for rank, pk in enumerate(order, start=1):
                u = members[pk]
                pi = n[L] / len(order)
                u.update({"N_layer": len(order), "n_layer": n[L], "layer_rank": rank, "selected": "YES" if rank <= n[L] else "NO",
                          "pi_B": f"{pi:.10f}", "weight_B": f"{1 / pi:.10f}" if pi > 0 else ""})
                if u["selected"] == "YES":
                    sel.append({"part": "UNFLAGGED", "pr_key": pk, "repository": repo, "pull_request_number": u["pull_request_number"],
                                "stratum": L, "N_stratum": len(order), "n_stratum": n[L], "pr_pi_S": "", "pi_B_given_S": "",
                                "pi_B": u["pi_B"], "weight_B": u["weight_B"], "s_event_ids": ""})

    # ---- random review order
    order = ranked([s["pr_key"] for s in sel], "B-order")
    rid = {pk: f"B{i:03d}" for i, pk in enumerate(order, start=1)}
    for s in sel:
        s["review_id"] = rid[s["pr_key"]]
        s["pr_url"] = inv[(s["repository"], s["pull_request_number"])]["pr_url"]
    sel.sort(key=lambda s: s["review_id"])

    def write(path, rows, cols):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    write(os.path.join(ORG, "flagged_frame.csv"), sorted(flagged, key=lambda f: (f["repository"], f["cell"], f["cell_rank"])),
          ["pr_key", "repository", "pull_request_number", "class", "rp_flag", "cell", "N_cell", "n_cell", "cell_rank", "selected",
           "pr_pi_S", "pi_B_given_S", "pi_B_flagged", "weight_B_flagged", "s_event_ids"])
    write(os.path.join(ORG, "unflagged_frame.csv"), sorted(unflagged, key=lambda u: (u["repository"], u["layer"], u["layer_rank"])),
          ["pr_key", "repository", "pull_request_number", "layer", "N_layer", "n_layer", "layer_rank", "selected", "pi_B", "weight_B"])
    write(os.path.join(ORG, "group_b_selection.csv"), sel,
          ["review_id", "part", "pr_key", "repository", "pull_request_number", "pr_url", "stratum", "N_stratum", "n_stratum",
           "pr_pi_S", "pi_B_given_S", "pi_B", "weight_B", "s_event_ids"])
    write(os.path.join(OUT, "review_list.csv"), sel, ["review_id", "repository", "pull_request_number", "pr_url"])

    # ---- checks
    per_repo = collections.Counter((s["repository"], s["part"]) for s in sel)
    checks = {
        "total_80": len(sel) == 80,
        "15_flagged_5_unflagged_per_repo": all(per_repo[(r, "FLAGGED")] == 15 and per_repo[(r, "UNFLAGGED")] == 5 for r in {s["repository"] for s in sel}),
        "no_duplicate_pr": len({s["pr_key"] for s in sel}) == len(sel),
        "no_group_a_or_demo_pr": not any((s["repository"], s["pull_request_number"]) in excl for s in sel),
        "flagged_from_S": all(s["pr_key"] in s_prs for s in sel if s["part"] == "FLAGGED"),
        "unflagged_not_candidate": all(inv[(s["repository"], s["pull_request_number"])]["screen_status"] == "NO_CANDIDATE" for s in sel if s["part"] == "UNFLAGGED"),
        "review_list_has_no_strata": open(os.path.join(OUT, "review_list.csv"), encoding="utf-8").readline().strip() == "review_id,repository,pull_request_number,pr_url",
    }
    manifest = {"created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "master_seed": MASTER,
                "design_file_sha256": sha_file(DESIGN), "script_sha256": sha_file(SCRIPT),
                "inputs": {"s_events_sha256": sha_file(os.path.join(FS, "sample", "s_events.csv")),
                           "llm_run_manifest_sha256": sha_file(os.path.join(LLM_RUN, "run_manifest.json")),
                           "pr_inventory_sha256": sha_file(os.path.join(ANCHOR, f"output/{RUN}/pr_inventory.csv"))},
                "flagged_allocation": alloc_notes, "unflagged_allocation": unf_alloc, "checks": checks}
    json.dump(manifest, open(os.path.join(ORG, "group_b_manifest.json"), "w", encoding="utf-8"), indent=2)
    with open(os.path.join(ORG, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write("ORGANIZER ONLY. These files contain LLM-derived classes and selection probabilities.\n"
                 "Reviewers must not open this folder until both independent Group B submissions are saved.\n")
    any_adjust = any(v["adjustments"] for v in alloc_notes.values())
    print(json.dumps({"selected": len(sel), "flagged_quota_adjustments_needed": any_adjust, "checks": checks}, indent=1))
    if not all(checks.values()):
        sys.exit("CHECK FAILED")


if __name__ == "__main__":
    main()
