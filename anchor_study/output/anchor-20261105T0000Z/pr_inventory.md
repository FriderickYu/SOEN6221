# pr_inventory.csv

One row per discovered merged PR. Use this table to select Group A PRs and open their GitHub diffs. Filter `scope_status` to `IN_SCOPE` and `evidence_status` to `COMPLETE`, then use `screen_status` to find PRs with and without candidates. Join other PR-level tables on `repository` and `pull_request_number`.

| Column | Meaning | Use |
|---|---|---|
| `repository` | GitHub repository in `owner/name` format. | Identify the repository and join PR records. |
| `pull_request_number` | PR number within the repository. | Identify the PR together with `repository`. |
| `pr_url` | GitHub link to the PR. | Open the PR and its Files changed tab. |
| `merged_at_utc` | PR merge time in UTC. | Check the study window. |
| `created_at_utc` | PR creation time in UTC. | Check when the PR was opened. |
| `base_ref` | Branch the PR targeted. | Check where the PR was merged. |
| `default_branch` | Repository default branch recorded during preflight. | Check the branch used to define the study scope. |
| `scope_status` | `IN_SCOPE`, `OUT_OF_SCOPE`, or `UNKNOWN`. | Filter eligible PRs. |
| `scope_reason` | Reason for the scope status. | Explain an exclusion or uncertain scope. |
| `evidence_status` | `COMPLETE`, `PARTIAL`, `UNAVAILABLE`, or `NOT_COLLECTED`. | Check whether the collection process found usable change evidence. |
| `evidence_reason` | Reason codes for evidence gaps or recovery. | Find issues that may affect review. |
| `diff_source` | Source used for the diff, such as `API_DIFF`, `GIT_RECOVERED`, or `FILES_API_PATCHES`. | Choose the evidence to open. |
| `screen_status` | `HAS_CANDIDATE`, `NO_CANDIDATE`, or `NOT_SCREENED`. | Select detected and undetected PRs for review. |
| `screen_reason` | Reason screening could not produce a complete result. | Identify why a PR was skipped or could not be classified. |
| `candidate_types` | Provisional harness types found in the PR. | See which candidate events to inspect. |
| `n_candidate_events` | Number of provisional harness types found. | Find PRs with one or several candidate events. |
| `changed_files` | GitHub's count of changed files. | Estimate review size and check file coverage. |
| `additions` | GitHub's count of added lines. | Estimate the size of the change. |
| `deletions` | GitHub's count of deleted lines. | Estimate the size of the change. |
| `commits` | Number of commits reported for the PR. | Identify PRs with multiple commits. |
| `n_files_list` | Files retrieved from the paginated GitHub files API. | Compare with `changed_files` when checking coverage. |
| `n_files_diff` | Files parsed from the GitHub API diff. | Check whether the diff covers the expected files. |
| `n_binary_files` | Binary files identified in the GitHub API diff. | Identify changes that may have limited text evidence. |
| `n_patch_missing` | Files API entries without a `patch` field. | Check whether the adopted diff supplies the missing patch. |
| `n_test_code_files` | Changed files classified as `TEST_CODE`. | Estimate how many test code files to inspect. |
| `n_test_support_files` | Changed files classified as `TEST_SUPPORT`. | Find PRs with fixture or snapshot changes. |
| `n_eval_files` | Changed files classified as `EVAL`. | Distinguish evaluation files during review. |
| `n_ci_config_files` | Changed files classified as `CI_CONFIG`. | Distinguish CI configuration during review. |
| `base_sha` | Base commit SHA from the PR detail response. | Locate the base Git revision. |
| `head_sha` | Head commit SHA from the PR detail response. | Locate the PR's Git revision. |
| `merge_commit_sha` | Merge commit SHA reported by GitHub. | Cross-check the merge against Git history. |
| `merge_commit_on_first_parent` | Whether the merge SHA was found in the default branch's first-parent history for the window. | Investigate a PR-to-commit discrepancy. |
| `author_login` | GitHub login of the PR author. | Identify the author in the source record. |
| `author_type` | GitHub account type, such as `User` or `Bot`. | Check the author account type. |
| `author_is_bot` | `YES` or `NO` based on account type or login pattern. | Filter or summarize likely bot-authored PRs. |
| `enumeration_sources` | Collection methods that found the PR. | Trace how the PR entered the inventory. |
| `detail_evidence_id` | ID of the archived PR detail response. | Look up the raw metadata in the evidence manifest. |
| `files_evidence_ids` | IDs of archived files API pages. | Look up the original file list in the evidence manifest. |
| `diff_evidence_id` | ID of the archived GitHub diff, when available. | Open the GitHub diff snapshot via the manifest. |
| `recovered_diff_evidence_id` | ID of the verified Git-recovered diff, when available. | Open recovered evidence when it was adopted. |
| `screen_ref` | Path to the PR's screening JSON, relative to `anchor_study/`. | Inspect path roles, rules, and detected changes. |
| `rule_version` | Version of the repository screening rules. | Reproduce or compare screening results. |
| `run_id` | Collection run identifier. | Match the row to its archive and configuration. |

`NO_CANDIDATE` records the detector's result. A reviewer can still find a missed event. File counts describe the PR as a whole.
