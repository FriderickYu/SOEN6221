# pr_test_clue_files.csv

One row per changed file that screening classified as test code, test support, evaluation, or CI configuration. Filter by `repository` and `pull_request_number`, then inspect the relevant files in the PR diff.

| Column | Meaning | Use |
|---|---|---|
| `repository` | GitHub repository in `owner/name` format. | Find the repository and join PR records. |
| `pull_request_number` | PR number within the repository. | Match the file to its PR. |
| `role` | `TEST_CODE`, `TEST_SUPPORT`, `EVAL`, or `CI_CONFIG`. | Start with test code and trace support files to the tests that use them. |
| `path` | Changed file path in the diff. | Find the file in GitHub's Files changed tab. |
| `old_path` | Previous file path for a rename or copy. | Trace the file before the change. |
| `status` | `A` added, `M` modified, `D` deleted, `R` renamed, or `C` copied. | Identify the file operation. |
| `n_added` | Added lines counted in this file's diff. | Gauge the size of the change. |
| `n_deleted` | Deleted lines counted in this file's diff. | Gauge the size of the change. |
| `test_level` | Path-based test level hint for `TEST_CODE` files. | Find likely unit, integration, or end-to-end tests. |
| `snapshot_like` | Whether a `TEST_SUPPORT` path resembles a snapshot, golden file, or cassette. | Locate fixtures that may be used by an executable comparison. |
| `role_rule_id` | Identifier of the path rule that assigned the role. | Check why the file was classified this way. |

A file entry is a lead for review. To label correspondence, identify the executable check and the changed behavior it verifies.
