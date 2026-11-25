# Group B step 5: LLM and detector evaluation

Reference labels: `group_b/adjudication/group_b_final_reference.xlsx` (post-discussion; all adjudication decisions manually checked and confirmed, as clarified by the project organizer on 2026-11-21). LLM: `runs/formal-v1` (claude-haiku-5-5).

## 1. LLM vs human labels (S events in Group B, unweighted)

Eligible: 71 S events from 60 flagged PRs (the 20 unflagged PRs have no LLM record).

| Metric and eligibility | LLM vs reference | LLM vs reviewer 1 | LLM vs reviewer 2 |
|---|---|---|---|
| behavior_changed, all S events | 59/71 (83.1%), kappa 0.655 | 59/71 (83.1%), kappa 0.655 | 57/71 (80.3%), kappa 0.602 |
| reviewed_harness_type, both behavior YES | 43/43 (100.0%), kappa 1.000 | 43/43 (100.0%), kappa 1.000 | 41/41 (100.0%), kappa 1.000 |
| test_correspondence, both behavior YES | 37/43 (86.0%), kappa 0.677 | 37/43 (86.0%), kappa 0.690 | 36/41 (87.8%), kappa 0.707 |
| test_added, both correspondence YES | 27/27 (100.0%), kappa 1.000 | 26/26 (100.0%), kappa 1.000 | 26/27 (96.3%), kappa 0.649 |
| test_modified, both correspondence YES | 24/27 (88.9%), kappa 0.767 | 23/26 (88.5%), kappa 0.761 | 21/27 (77.8%), kappa 0.512 |
| test_removed, both correspondence YES | 26/27 (96.3%), kappa 0.649 | 25/26 (96.2%), kappa 0.649 | 26/27 (96.3%), kappa 0.000 |

- behavior_changed, candidate TOOL: 16/19 (84.2%), kappa 0.697
- behavior_changed, candidate WORKFLOW: 18/21 (85.7%), kappa 0.700
- behavior_changed, candidate RUNTIME_PROMPT: 25/31 (80.6%), kappa 0.599

### behavior_changed (reference rows, LLM columns)

| Reference \ LLM | YES | NO | AMBIGUOUS |
|---|---|---|---|
| YES | 43 | 1 | 3 |
| NO | 3 | 16 | 5 |
| AMBIGUOUS | 0 | 0 | 0 |

| Class | Reference n | LLM n | Precision | Recall |
|---|---|---|---|---|
| YES | 47 | 46 | 43/46 (93.5%) | 43/47 (91.5%) |
| NO | 24 | 17 | 16/17 (94.1%) | 16/24 (66.7%) |
| AMBIGUOUS | 0 | 8 | 0/8 (0.0%) | NA |

### test_correspondence, both behavior YES

| Reference \ LLM | YES | NO | AMBIGUOUS |
|---|---|---|---|
| YES | 27 | 4 | 1 |
| NO | 1 | 10 | 0 |
| AMBIGUOUS | 0 | 0 | 0 |

| Class | Reference n | LLM n | Precision | Recall |
|---|---|---|---|---|
| YES | 32 | 28 | 27/28 (96.4%) | 27/32 (84.4%) |
| NO | 11 | 14 | 10/14 (71.4%) | 10/11 (90.9%) |
| AMBIGUOUS | 0 | 1 | 0/1 (0.0%) | NA |

Optional weighted behavior disagreement rate (weights 1/(pi_event x pi_B_given_S)): 8.5% (unweighted 16.9%).

## 2. Detector metrics (human reference, design weights)

Flagged sample: 60 PRs, weights 1/(pr_pi_S x pi_B_given_S), sum 1975.7 (frame 1,993 PRs). Unflagged sample: 20 PRs, weights N_layer/n_layer, sum 7595 (frame 7,595 PRs).
A PR is positive when at least one harness type is present (flagged: `pr_types`; unflagged: three event rows). No reference label is AMBIGUOUS, so the sensitivity analysis equals the main analysis.

### 2.1 PR-level precision among flagged PRs

| Scope | Raw positives | Weighted precision | 95% bootstrap CI |
|---|---|---|---|
| All repositories | 46/60 | 70.7% | 58.5% to 82.1% |
| OpenHands/software-agent-sdk | 8/15 | 66.3% | 64.3% to 68.3% |
| QwenLM/qwen-code | 12/15 | 72.6% | 43.7% to 98.0% |
| crewAIInc/crewAI | 13/15 | 88.2% | 87.0% to 89.2% |
| langchain-ai/deepagents | 13/15 | 61.9% | 55.9% to 69.0% |

### 2.2 Event-level confirmed candidate type (separate from 2.1)

Share of S events in Group B whose candidate type is confirmed (`behavior_changed = YES`), weighted by 1/(pi_event x pi_B_given_S).

| Scope | Raw | Weighted share |
|---|---|---|
| All | 47/71 | 63.5% |
| TOOL | 13/19 | 65.0% |
| WORKFLOW | 14/21 | 63.1% |
| RUNTIME_PROMPT | 20/31 | 63.7% |
| OpenHands/software-agent-sdk | 9/17 | 61.6% |
| QwenLM/qwen-code | 11/16 | 63.1% |
| crewAIInc/crewAI | 12/18 | 79.9% |
| langchain-ai/deepagents | 15/20 | 58.7% |

### 2.3 Missed proportion among unflagged PRs

| Scope | Raw positives | Weighted missed proportion | 95% bootstrap CI | Exact 95% CI on raw count |
|---|---|---|---|---|
| All repositories | 2/20 | 8.5% | 0.0% to 17.1% | 1.2% to 31.7% |
| Layer U1 | 2/16 | 12.5% | 0.0% to 25.1% | 1.6% to 38.3% |
| Layer U0 | 0/4 | 0.0% | 0.0% to 0.0% | 0.0% to 60.2% |
| OpenHands/software-agent-sdk | 0/5 | 0.0% | 0.0% to 0.0% | 0.0% to 52.2% |
| QwenLM/qwen-code | 0/5 | 0.0% | 0.0% to 0.0% | 0.0% to 52.2% |
| crewAIInc/crewAI | 0/5 | 0.0% | 0.0% to 0.0% | 0.0% to 52.2% |
| langchain-ai/deepagents | 2/5 | 28.3% | 0.0% to 56.7% | 5.3% to 85.3% |

Exact intervals treat the raw count in each scope as a simple binomial sample; they ignore weights and are reported per layer as the design asks. With one U0 PR per repository (weights up to 991), a single positive moves the weighted estimate strongly.

### 2.4 Recall

Recall = T_F / (T_F + T_U), with Horvitz-Thompson totals of positive PRs.

| Scope | T_F (flagged positives) | T_U (missed positives) | Recall | 95% bootstrap CI |
|---|---|---|---|---|
| All repositories | 1397 | 648 | 68.3% | 51.3% to 100.0% |
| OpenHands/software-agent-sdk | 286 | 0 | 100.0% | 100.0% to 100.0% |
| QwenLM/qwen-code | 629 | 0 | 100.0% | 100.0% to 100.0% |
| crewAIInc/crewAI | 210 | 0 | 100.0% | 100.0% to 100.0% |
| langchain-ai/deepagents | 272 | 648 | 29.5% | 17.2% to 100.0% |

Note: the missed proportion is not 1 − recall (GROUP_B_DESIGN.md §6).

### 2.5 Which types the missed PRs contain (unflagged positives)

- B004 (langchain-ai/deepagents, U1, weight 324.2): RUNTIME_PROMPT
- B018 (langchain-ai/deepagents, U1, weight 324.2): WORKFLOW

## 3. Caveats

- Reviewer 1 checked the assisted draft; reviewer 2's test operations on the 25 repaired rows and all 31 adjudication decisions were manually checked and confirmed. Human verification was confirmed by the project organizer on 2026-11-21. This corrects the earlier provenance wording; labels and agreement results are unchanged.
- The bootstrap resamples PRs within Group B cells only; it does not re-simulate the sample-S phase, so flagged-PR intervals understate total uncertainty. Cells drawn in full (n = N) or whose 2-5 sampled PRs share one outcome contribute zero bootstrap variance, so per-repository intervals (e.g. 64.3% to 68.3%) are too narrow; read them with the raw counts.
- LLM vs reference equals LLM vs reviewer 1 on behavior because 27 of 31 adjudications adopted reviewer 1.
- Flagged weights sum to 1,975.7 rather than 1,993 because PR-level inclusion in S is approximated by pr_pi_S; shares use Hajek ratios, totals use HT sums.
