"""Draw the formal-study event sample S (Proposal §V-A).

Stratified simple random sampling without replacement of candidate events:
strata = repository x detector-assigned harness type; n_h = min(40, N_h).
Every frame event gets a reproducible random rank inside its stratum; S is
the first n_h ranks, so a stratum can later be cut to its first k ranks (or
extended) and remain a simple random sample.

Seeds follow the Group A derivation (organizer/seeds.json):
    seed = int(sha256(f"{master_seed}|{pool_label}").hexdigest()[:16], 16)
with master_seed = 6221 and pool_label = "S|<repository>|<type>".

Usage (any directory):  python -I formal_study/scripts/sample_s.py [--out DIR]
Outputs go to formal_study/sample unless --out is given (use --out to verify reproducibility).
"""
import collections
import csv
import hashlib
import json
import math
import os
import random
import sys
from datetime import datetime, timezone

FS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # SOEN6221/formal_study
ANCHOR = os.path.join(os.path.dirname(FS), "anchor_study")          # archived evidence and freeze_v1
SCRIPT = os.path.abspath(__file__)
os.chdir(ANCHOR)  # evidence paths in the Anchor manifests are relative to anchor_study/
RUN = "anchor-20261105T0000Z"
FRAME = f"output/{RUN}/anchor_raw_events.csv"
EXCL = "freeze_v1/reference/development_pr_exclusions.csv"
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(FS, "sample")
MASTER_SEED = 6221
N_PER_STRATUM = 40


def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def seed_for(label):
    return int(hashlib.sha256(f"{MASTER_SEED}|{label}".encode()).hexdigest()[:16], 16)


def main():
    os.makedirs(OUT, exist_ok=True)
    excl = {(r["repository"], r["pull_request_number"]) for r in csv.DictReader(open(EXCL, encoding="utf-8"))}
    events = [e for e in csv.DictReader(open(FRAME, encoding="utf-8"))
              if (e["repository"], e["pull_request_number"]) not in excl]
    strata = collections.defaultdict(list)
    for e in events:
        strata[(e["repository"], e["candidate_harness_type"])].append(e)

    ranked, seeds = [], {}
    for h in sorted(strata):
        label = f"S|{h[0]}|{h[1]}"
        seeds[label] = seed_for(label)
        pool = sorted(strata[h], key=lambda e: e["event_id"])
        order = list(range(len(pool)))
        random.Random(seeds[label]).shuffle(order)
        n_h = min(N_PER_STRATUM, len(pool))
        for rank, idx in enumerate(order, start=1):
            e = pool[idx]
            ranked.append({
                "event_id": e["event_id"], "repository": h[0], "pull_request_number": e["pull_request_number"],
                "candidate_harness_type": h[1], "stratum": f"{h[0]}|{h[1]}", "stratum_rank": rank,
                "N_h": len(pool), "n_h": n_h, "in_S": "YES" if rank <= n_h else "NO",
            })

    # Inclusion probability and weight per sampled event; PR inclusion probability.
    pr_strata = collections.defaultdict(set)
    for r in ranked:
        pr_strata[(r["repository"], r["pull_request_number"])].add(r["stratum"])
    frac = {r["stratum"]: r["n_h"] / r["N_h"] for r in ranked}
    pr_pi = {k: 1 - math.prod(1 - frac[s] for s in ss) for k, ss in pr_strata.items()}
    in_s = [r for r in ranked if r["in_S"] == "YES"]
    n_in_s_by_pr = collections.Counter((r["repository"], r["pull_request_number"]) for r in in_s)
    for r in ranked:
        k = (r["repository"], r["pull_request_number"])
        r["pi_event"] = f"{r['n_h'] / r['N_h']:.10f}"
        r["weight"] = f"{r['N_h'] / r['n_h']:.10f}"
        r["pr_key"] = f"{r['repository']}#{r['pull_request_number']}"
        r["pr_pi_S"] = f"{pr_pi[k]:.10f}"
        r["pr_events_in_frame"] = len(pr_strata[k])
        r["pr_events_in_S"] = n_in_s_by_pr.get(k, 0)

    cols = ["event_id", "repository", "pull_request_number", "candidate_harness_type", "stratum", "stratum_rank",
            "N_h", "n_h", "in_S", "pi_event", "weight", "pr_key", "pr_pi_S", "pr_events_in_frame", "pr_events_in_S"]
    with open(f"{OUT}/frame_ranked.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(sorted(ranked, key=lambda r: (r["stratum"], r["stratum_rank"])))
    with open(f"{OUT}/s_events.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(sorted(in_s, key=lambda r: (r["stratum"], r["stratum_rank"])))
    s_prs = sorted(n_in_s_by_pr)
    with open(f"{OUT}/s_prs.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pr_key", "repository", "pull_request_number", "pr_pi_S", "pr_events_in_frame", "pr_events_in_S", "strata_in_S"])
        for k in s_prs:
            ss = sorted(r["stratum"] for r in in_s if (r["repository"], r["pull_request_number"]) == k)
            w.writerow([f"{k[0]}#{k[1]}", k[0], k[1], f"{pr_pi[k]:.10f}", len(pr_strata[k]), n_in_s_by_pr[k], ";".join(ss)])

    # Checks
    checks = {}
    by_h = collections.Counter(r["stratum"] for r in in_s)
    checks["n_h_correct"] = all(by_h[s] == min(N_PER_STRATUM, len(strata[tuple(s.split("|"))])) for s in by_h)
    checks["no_excluded_pr"] = not any((r["repository"], r["pull_request_number"]) in excl for r in in_s)
    checks["weights_sum_to_frame"] = abs(sum(float(r["weight"]) for r in in_s) - len(events)) < 1e-6
    checks["event_ids_unique"] = len({r["event_id"] for r in in_s}) == len(in_s)
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "design": "stratified SRS without replacement; strata = repository x candidate_harness_type; n_h = min(40, N_h)",
        "master_seed": MASTER_SEED, "seed_derivation": "int(sha256(f'{master_seed}|{pool_label}').hexdigest()[:16], 16)",
        "pool_seeds": {k: str(v) for k, v in seeds.items()},
        "frame_file": FRAME, "frame_sha256": sha256_file(FRAME), "exclusions_file": EXCL, "exclusions_sha256": sha256_file(EXCL),
        "script_sha256": sha256_file(SCRIPT),
        "frame_events": len(events), "sample_events": len(in_s), "sample_prs": len(s_prs),
        "expected_sample_prs": round(sum(pr_pi.values()), 2),
        "strata": {s: {"N_h": len(strata[tuple(s.split("|"))]), "n_h": by_h[s]} for s in sorted(by_h)},
        "checks": checks,
    }
    json.dump(manifest, open(f"{OUT}/sample_manifest.json", "w", encoding="utf-8"), indent=2)
    print(json.dumps({k: manifest[k] for k in ("frame_events", "sample_events", "sample_prs", "expected_sample_prs", "checks")}, indent=1))
    if not all(checks.values()):
        sys.exit("CHECK FAILED")


if __name__ == "__main__":
    main()
