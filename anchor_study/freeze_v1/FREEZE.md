# Method Freeze v1

Fingerprints (SHA-256) of every frozen file are listed in [`_hashes.txt`](_hashes.txt).

## Frozen components

| Component | Frozen version | Location |
|---|---|---|
| Detector | `anchor-detector-1.0`, rule files `anchor-r1.0-<repo>` | `detector_rules/` (copies); screening code `../scripts/screen.py`, `../scripts/diffparse.py`, `../scripts/common.py` (fingerprinted, not copied) |
| Candidate events | Anchor run `anchor-20261105T0000Z` | `../output/anchor-20261105T0000Z/anchor_raw_events.csv` |
| Codebook and manual | Group A final text, including §1 event rows, §2.1, §2.2, §3.1, and §5.1 | `protocol/` |
| LLM instructions | v2: one record per candidate event; input includes pre-change source context | `prompts/` (instructions, input template, output schema, input builder) |
| Group A reference labels | `group_a_reviewer_final_v2.xlsx` | `reference/` |
| Exclusions | 40 Group A PRs and 2 demonstration PRs (CrewAI 6341, OpenHands SDK 1996) | `reference/development_pr_exclusions.csv` |

## Decisions recorded at freeze

- **Unit of analysis:** one candidate event, meaning one PR plus one detector-assigned type (plan A). The annotator judges only the candidate type and lists other in-scope types in `other_harness_types`.
- **Detector:** not revised after the Group A check. Of the 28 flagged PRs, 24 had a real harness change. Of the 12 unflagged PRs, 2 were missed (A020, A024). Missed changes are a stated limitation. Group B's unflagged sample estimates them (Proposal §V-D, §V-E).
- **Codebook 2.1 wording is kept:** "Record `YES` only when the diff shows…". A004 is therefore labeled NO.
- **Group A results** guide development only. They are not validation evidence (Proposal §V-C).

## Not yet frozen

These must be settled and appended here before the full-study LLM annotation starts.

| Item | Status |
|---|---|
| LLM runner and model settings | Open: either an API runner with a fixed model, version, and settings plus per-call logs, or the subagent runner used in the Group A trials with its limitations documented. |
| Sample size and sampling procedure | Open: the Proposal (§V-A) gives up to 40 events per repository × detected type, about 479 events. The Experiment Plan gives 240 PRs. Also needed: the random seed and the weight file. |
| Group B review manual | Not written. It needs event rows and a three-type check for unflagged PRs. |
