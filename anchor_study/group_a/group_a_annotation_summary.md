# Group A Annotation and Agreement Summary

## Status and scope

Group A contains 40 development PRs, with 10 from each of four repositories. Each reviewer submitted one row per PR. This report summarizes V1 and V2 agreement, records the remaining evidence-based adjudications, and accompanies group_a_reviewer_final.xlsx.

The final workbook is a user-authorized adjudicated working dataset prepared with AI assistance. Its labels were selected from the evidence and the current Codebook. A separate third-reviewer sign-off is not recorded. Reviewer independence and whether discussion occurred between versions require participant confirmation.

Agreement statistics below compare the saved reviewer submissions before this adjudication. The final consolidated workbook does not provide a new pair of independent ratings, so no post-adjudication kappa is reported.

The audit covered all submitted rows and archived changed-file lists. Code and assertions were traced for disputed or suspect cases. The target repositories' test suites were not executed.

## Source submissions and protocol

| Submission | Source | SHA-256 |
|---|---|---|
| V1 Reviewer A | [group_a_reviewer_a.xlsx](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/group_a_reviewer_a.xlsx) | 0f1b6203fda63db099f5c2f12bedfa122a1c4afda2104da4287148fa65c22eb3 |
| V1 Reviewer B | [group_a_reviewer_b.xlsx](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/group_a_reviewer_b.xlsx) | bb23040c52a3c7b97b5769956acbca20ee6c55e38af06750fc373b7d22b0c3fa |
| V2 Reviewer A | [group_a_reviewer_a_v2.xlsx](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/group_a_reviewer_a_v2.xlsx) | a63fd939e67898893e1be9b8f7a0e54b0f95e4808fc181bfe1fc10d8164952df |
| V2 Reviewer B | [group_a_reviewer_b_v2.xlsx](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/group_a_reviewer_b_v2.xlsx) | a6f06be8c46054e5003fab1ee9459a1724b110449bd787811cb64c9135dff62f |
| Protocol | [CODEBOOK.md](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/CODEBOOK.md) | 4acfc9b2f3fac242c0a600f9bb639bc85bb1596a79ca486db40fe644d1c97b20 |
| Protocol | [manual.md](C:/Users/Fredr/Documents/GitHub/SOEN6221/anchor_study/group_a/manual.md) | 581e93ead121d81b9ba503fc63cfe88bb882d58c1170293af3b53b63de045455 |

The operational convention is one row per PR with at most one selected harness type. Test correspondence and operations apply to the selected type. Codebook 2.1 governs model/provider settings, 2.2 governs formatting, 3.1 distinguishes TOOL from WORKFLOW, and 5.1 classifies checks against the final PR diff.

The Codebook opening still mentions up to three events, and the manual still describes one row per type later in the document. The one-row convention explicitly authorized for this round was used. These residual passages and the AI-assistance instructions should be aligned before protocol freezing.

## Submission validation

| Check | Reviewer A V2 | Reviewer B V2 |
|---|---|---|
| Expected IDs A001 through A040 | 40/40 | 40/40 |
| Duplicate or missing IDs | 0 | 0 |
| Repositories | 10 PRs per repository | 10 PRs per repository |
| Supplied identifying fields | All match the template | All match the template |
| Categorical values and label dependencies | Valid | Valid |
| Nonempty code evidence and reason | 40/40 | 40/40 |
| Manual blank-field requirement | A038 and A040 test_evidence need clearing | Pass |

A038 and A040 test_evidence are blank in the final workbook. The original submissions remain preserved.

## Agreement calculation

For nominal categories, observed agreement is p_o = matching ratings / eligible pairs. Expected agreement is p_e = sum over categories of p_A(c) * p_B(c). Cohen's kappa is (p_o - p_e) / (1 - p_e). A result with p_e equal to 1 is reported as NA.

| Metric and eligibility | V1 | V2 |
|---|---|---|
| behavior_changed, all 40 PRs | 37/40 (92.50%), kappa 0.818 | 38/40 (95.00%), kappa 0.886 |
| reviewed_harness_type, both behavior_changed YES | 20/27 (74.07%), kappa 0.609 | 24/26 (92.31%), kappa 0.885 |
| test_correspondence, both behavior_changed YES and same type | 20/20 (100.00%), kappa 1.000 | 24/24 (100.00%), kappa 1.000 |
| Exact match across all six label fields | 25/40 (62.50%) | 33/40 (82.50%) |
| PRs with at least one label disagreement | 15 | 7 |

Blank and NA fields are excluded from conditional type, correspondence, and operation calculations. Exact six-field matching includes the required blank/NA structure. The conditional correspondence result describes the eligible subset, not all 40 PRs. Eligibility changes between versions.

### Test operation agreement

Eligible pairs have behavior_changed YES, the same selected type, and test_correspondence YES in both submissions.

| Operation | V1 | V2 |
|---|---|---|
| test_added | 13/13 (100.00%), kappa 1.000 | 15/16 (93.75%), kappa 0.636 |
| test_modified | 8/13 (61.54%), kappa 0.316 | 14/16 (87.50%), kappa 0.750 |
| test_removed | 12/13 (92.31%), kappa 0.000 | 15/16 (93.75%), kappa 0.000 |

For V2 test_removed, Reviewer B records NO for all 16 eligible PRs. Reviewer A records YES only for A012. Observed agreement is 15/16, but expected agreement is also 15/16, giving kappa 0.000. The sparse positive class is essential to interpreting this result.

### V2 confusion counts

| Field | Reviewer A | Reviewer B | Count |
|---|---|---|---|
| behavior | YES | YES | 26 |
| behavior | NO | NO | 12 |
| behavior | YES | NO | 1 |
| behavior | NO | YES | 1 |
| type | RUNTIME_PROMPT | RUNTIME_PROMPT | 7 |
| type | TOOL | TOOL | 9 |
| type | WORKFLOW | WORKFLOW | 8 |
| type | WORKFLOW | RUNTIME_PROMPT | 2 |
| correspondence | YES | YES | 16 |
| correspondence | NO | NO | 8 |

## V2 adjudication record

The label order below is behavior_changed / reviewed_harness_type / test_correspondence / test_added / test_modified / test_removed.

| Review ID | Reviewer A V2 | Reviewer B V2 | Final | Decision basis |
|---|---|---|---|---|
| A004 | YES / WORKFLOW / NO / blank / blank / blank | NO / blank / NA / blank / blank / blank | YES / WORKFLOW / NO / blank / blank / blank | WORKFLOW covers the forced LiteLLM summarization path. Its effective budget changes from 6,963 to 891,289 tokens. Native Gemini already defaults to 1M tokens, so the native-only context check does not verify the selected change. |
| A006 | YES / RUNTIME_PROMPT / YES / YES / YES / NO | YES / RUNTIME_PROMPT / YES / NO / YES / NO | YES / RUNTIME_PROMPT / YES / YES / YES / NO | Two independent it() checks are newly added in the final diff. Existing prompt snapshots also change. Record both added and modified. |
| A012 | YES / RUNTIME_PROMPT / YES / YES / NO / YES | YES / RUNTIME_PROMPT / YES / YES / YES / NO | YES / RUNTIME_PROMPT / YES / YES / NO / YES | The old tests directly checked task-description mutation, a behavior the PR removes. New named tests inspect LLM messages. Record added and removed, with modified NO for this selected check set. |
| A030 | YES / WORKFLOW / YES / YES / NO / NO | YES / WORKFLOW / YES / YES / YES / NO | YES / WORKFLOW / YES / YES / NO / NO | The selected effect is the batch execution boundary. Its corresponding checks are added. Existing reminder-text expectations address a separate prompt effect, so they do not establish modified for this WORKFLOW row. |
| A033 | NO / blank / NA / blank / blank / blank | YES / RUNTIME_PROMPT / NO / blank / blank / blank | NO / blank / NA / blank / blank / blank | Apply Codebook 2.1. The changed reasoning serialization is provider compatibility. The available evidence establishes neither a changed harness decision nor revised operative instructions. Select NO. |
| A035 | YES / WORKFLOW / YES / YES / YES / YES | YES / RUNTIME_PROMPT / YES / YES / YES / YES | YES / WORKFLOW / YES / YES / YES / YES | Both skill-context assembly and execution-flow effects exist. Select WORKFLOW to represent successful profile startup and non-streaming fallback. Corresponding checks include new resolution tests, modified discovery/fallback expectations, and removal of the retired 422-path test. |
| A037 | YES / WORKFLOW / YES / YES / NO / NO | YES / RUNTIME_PROMPT / YES / YES / YES / YES | YES / WORKFLOW / YES / YES / NO / NO | Apply Codebook 3.1. A shared middleware filters results and user content after runtime model selection. Select WORKFLOW. New model-switch checks qualify. Removed private-helper tests check preserved behavior, so they do not establish removed. |

The final selections match Reviewer A V2's six label fields for all 40 PRs after evidence review. Evidence and reasons were refined in selected rows, and the two required blank cells were cleared. Agreement with one reviewer's labels follows these decisions and does not establish that reviewer's accuracy.

### Evidence links for disputed decisions

- [A004, crewAIInc/crewAI PR 7284](https://github.com/crewAIInc/crewAI/pull/7284/files) uses archived merged commit b9629cfb8ff9845d8c4ab992eb213a83c6113240.
- [A006, QwenLM/qwen-code PR 5433](https://github.com/QwenLM/qwen-code/pull/5433/files) uses archived merged commit 21998ee09df16066fdda74ff67061465ea25d77b.
- [A012, crewAIInc/crewAI PR 6850](https://github.com/crewAIInc/crewAI/pull/6850/files) uses archived merged commit 6c19669d630f7bb3862ce3b1d9551aa497069fed.
- [A030, QwenLM/qwen-code PR 7248](https://github.com/QwenLM/qwen-code/pull/7248/files) uses archived merged commit 2a9f6785215c0959937415d2326e87fafdfd7fc5.
- [A033, OpenHands/software-agent-sdk PR 2894](https://github.com/OpenHands/software-agent-sdk/pull/2894/files) uses archived merged commit 6b0090a96229eb6a8c872062c6efc2cf14fab103.
- [A035, OpenHands/software-agent-sdk PR 4018](https://github.com/OpenHands/software-agent-sdk/pull/4018/files) uses archived merged commit 1877912ae1ac79c99f9278f1676daf4d21267095.
- [A037, langchain-ai/deepagents PR 6366](https://github.com/langchain-ai/deepagents/pull/6366/files) uses archived merged commit 737621ba73c39ac822c78c144612336bd02de6fb.

## Additional evidence corrections

| Review ID | Final record treatment |
|---|---|
| A019 | Describe session-subagent preservation as availability for later handoffs, consistent with WORKFLOW. |
| A021 | Keep TOOL/YES based on executable inequality support. State that indexed assignment has compilation coverage but STORE_INDEX is omitted from VM dispatch. |
| A034 | Acknowledge that formatted size text reaches the model through the shell notice. Apply NO because the represented quantity stays equivalent under Codebook 2.2. |
| A038 and A040 | Clear test_evidence as required for behavior_changed NO. |

Earlier V1 problems resolved in V2 include B A016 counting a newly added test as modified, B A025's missing-diff assessment, B A023 counting mock setup as a modified check, and B A027's unsupported snapshot claim. Some V2 rows retained inaccurate explanations despite matching labels, which is why evidence was reviewed separately from agreement.

## Final workbook profile

| Measure | Count |
|---|---|
| behavior_changed = YES | 27 |
| behavior_changed = NO | 13 |
| reviewed_harness_type = RUNTIME_PROMPT | 7 |
| reviewed_harness_type = blank | 13 |
| reviewed_harness_type = WORKFLOW | 11 |
| reviewed_harness_type = TOOL | 9 |
| test_correspondence = YES | 18 |
| test_correspondence = NA | 13 |
| test_correspondence = NO | 9 |
| test_added = YES | 17 |
| test_modified = YES | 7 |
| test_removed = YES | 2 |

The final workbook contains 27 qualifying PRs and 13 nonqualifying PRs. Of the qualifying PRs, 18 have corresponding changed tests and 9 do not. These are descriptive counts for the selected Group A development cases. They do not estimate a population correspondence rate. Test operation counts may overlap.
