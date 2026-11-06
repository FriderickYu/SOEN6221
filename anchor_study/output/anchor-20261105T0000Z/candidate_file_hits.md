# candidate_file_hits.csv

One row per candidate event and supporting changed file. Filter by `event_id` to find the files that triggered a candidate, then open those files in the PR diff.

| Column | Meaning | Use |
|---|---|---|
| `event_id` | ID of the candidate supported by this file. | Join to `anchor_raw_events.csv`. |
| `repository` | GitHub repository in `owner/name` format. | Find the repository for the PR. |
| `pull_request_number` | PR number within the repository. | Find the PR in `pr_inventory.csv`. |
| `candidate_harness_type` | Provisional event type supported by this file. | See which type this hit contributed to. |
| `path` | Changed file path in the diff. | Find the file in GitHub's Files changed tab. |
| `old_path` | Previous file path for a rename or copy. | Trace the file before the change. |
| `file_status` | `A` added, `M` modified, `D` deleted, `R` renamed, or `C` copied. | Interpret what happened to the file. |
| `path_role` | Role assigned by the file path rules. | Compare the path role with the candidate type, especially for inline prompts. |
| `methods` | Screening methods that produced the signal in this file. | Understand what triggered the hit. |
| `rule_ids` | Identifiers of rules that fired for this file. | Find the relevant rule in the repository configuration. |
| `n_lines` | Number of changed lines counted as support for the hit. | Gauge the size of the detected change. |
| `hunk_indexes` | Zero-based indexes of supporting diff blocks within this file. | Find the relevant blocks in the archived diff. |
| `content_analysis` | Source comparison method, such as `PY_AST`, `TS_TOKENS`, or `NONE`. | See whether the detector compared source structure or relied on other clues. |
| `screen_ref` | Path to the PR's screening JSON, relative to `anchor_study/`. | Inspect the full file-level detection record. |

A hit is a location to inspect. Use the actual diff to decide whether the candidate changed harness behavior.
