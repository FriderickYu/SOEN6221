# anchor_raw_events.csv

One row per repository, PR, and provisional harness type. Use this table to find candidate events for review. Join to the PR inventory on `repository` and `pull_request_number`, or to the file hits on `event_id`.

| Column | Meaning | Use |
|---|---|---|
| `event_id` | Unique candidate event ID for a repository, PR, and type. | Join to file hits and record the candidate under review. |
| `repository` | GitHub repository in `owner/name` format. | Find the repository and filter by project. |
| `pull_request_number` | PR number within the repository. | Find the PR in the inventory. |
| `candidate_harness_type` | Detector's proposed `TOOL`, `WORKFLOW`, or `RUNTIME_PROMPT` type. | Choose which behavior to investigate. |
| `merged_at_utc` | PR merge time in UTC. | Check the study window or filter by date. |
| `base_ref` | Branch the PR targeted. | Confirm the merge branch. |
| `merge_commit_sha` | Merge commit SHA reported by GitHub. | Trace the PR in Git history. |
| `evidence_status` | Completeness of the collected change evidence. | Check whether more evidence may be needed. |
| `diff_source` | Origin of the diff or file patches used for screening. | Choose the evidence to open. |
| `evidence_ref` | Evidence ID or list of IDs for the adopted diff or file pages. | Find the archived files through the evidence manifest. |
| `screen_ref` | Path to the PR's screening JSON, relative to `anchor_study/`. | See what rules detected and where. |
| `hit_file_count` | Changed files that produced a signal for this candidate type. | Estimate how many candidate files to inspect. |
| `hit_line_count` | Supporting changed lines counted by the detector. | Estimate the size of the signal. |
| `detection_methods` | Methods that found the candidate, such as Python AST, TypeScript tokens, or changed-line rules. | Understand how the candidate was generated. |
| `rule_ids` | Identifiers of the repository rules that fired. | Trace the candidate to its rule configuration. |
| `rule_version` | Version of the repository screening rules. | Compare runs or reproduce the result. |
| `detector_version` | Version of the screening code. | Identify the detector used for this row. |
| `tool_subtype` | `CORE`, `INTEGRATION`, or `MIXED` when Tool subtype rules apply. | Distinguish tool candidates where a subtype was assigned. |
| `other_candidate_types_in_pr` | Other provisional types detected in the same PR. | Find PRs that need separate judgments by type. |
| `pr_changed_files` | GitHub's count of all changed files in the PR. | Estimate PR review size. |
| `pr_test_code_files` | Changed files classified as `TEST_CODE` anywhere in the PR. | Locate test-file leads. |
| `pr_test_code_added` | Added `TEST_CODE` files in the PR. | Find candidate new test files. |
| `pr_test_code_modified` | Modified `TEST_CODE` files in the PR. | Find candidate changes to existing test files. |
| `pr_test_code_deleted` | Deleted `TEST_CODE` files in the PR. | Find candidate removed test files. |
| `pr_test_code_renamed` | Renamed or copied `TEST_CODE` files in the PR. | Recognize moves and copies during review. |
| `pr_test_support_files` | Changed fixture, snapshot, or other test support files in the PR. | Locate potential supporting evidence. |
| `pr_snapshot_like_files` | Changed test support files with snapshot-like paths. | Find snapshots to trace to their consuming tests. |
| `pr_eval_files` | Changed files classified as `EVAL` in the PR. | Distinguish evaluation files during review. |
| `pr_ci_config_files` | Changed files classified as `CI_CONFIG` in the PR. | Distinguish CI configuration changes. |
| `test_levels_changed` | Path-based test level hints, such as `UNIT`, `INTEGRATION`, `E2E`, or `UNSPECIFIED`. | Prioritize test files for review. |
| `author_is_bot` | `YES` or `NO` based on account type or login pattern. | Identify likely bot-authored PRs. |
| `run_id` | Collection run identifier. | Match the event to its archive and configuration. |

The `pr_*` counts apply to the whole PR and can repeat across events. Test-file counts measure file changes. Determine test correspondence separately for each event by reading the code and tests.
