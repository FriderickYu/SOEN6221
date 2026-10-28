# SOEN 6221: Formal Experiment Plan

## 1. Objective and research questions

Study whether harness changes receive corresponding test updates in the same pull request (PR). Examine DeepAgents, OpenHands Software Agent SDK, OpenAI Agents Python, and CrewAI; use PRs merged from 1 April to 30 September 2026.

- **RQ1:** How often do behavioral harness changes receive corresponding test updates?
- **RQ2:** How does this rate differ across Tool, Workflow, and Runtime Prompt changes?
- **RQ3:** Are corresponding tests added, modified, or deleted, and what do they check?

## 2. Definitions and annotation rules

| Type | Qualifying change |
|---|---|
| Tool | Available actions, argument constraints, permissions, implementation, or structured input/output. |
| Workflow | Execution order, routing, handoffs, retries, termination, approval, or execution state. |
| Runtime Prompt | Operational instructions supplied to the model, including tool-description text. |

State the requirement **before and after** the change. Classify by requirement, not filename. Exclude formatting, equivalent refactors, and UI/telemetry-only edits. A prompt edit does not prove changed model behavior.

An event is **one PR + one confirmed harness type**: at most three per PR. List its behavioral subchanges.

- **YES:** A changed test checks a changed requirement. Record the source location, test name, assertion, and reason for correspondence.
- **NO:** No test changed, or the edits are unrelated or mechanical. Retain these events in the denominator.
- **AMBIGUOUS:** Correspondence cannot be established from the available evidence. Record uncertain event qualification separately.

Fixtures/snapshots require a traceable consuming test and assertion. Test deletion qualifies when its feature retires. Count each event once; mark **PARTIAL** if only some subchanges have correspondence. Distinguish representation, program-logic, and real-model checks; these are not quality rankings.

## 3. Sampling and execution

| Set | Selection and purpose |
|---|---|
| Group A: development | Use the pilot cases. Review the same initial 24 PRs repeatedly, refining the detector, codebook, and LLM instructions until two consecutive rounds require no further changes.|
| Formal sample S: Use 240 PRs as an initial review-workload target, approximately 60 per repository (48 detector-positive and 12 detector-negative). The formal sampling unit is the candidate harness-change event. Use stratified random sampling by repository × detected harness type (Tool, Workflow, Runtime Prompt), initially targeting approximately 16 events per type per repository where available. Oversample less common types and record sampling proportions. A PR may contribute multiple events across types. Final event counts depend on available candidates and annotation capacity. Detector-negative PRs are reviewed separately to evaluate missed changes. |
| Validation B: Target 80 PRs, approximately 20 per repository, with an initial allocation of 12 detector-positive and 8 detector-negative PRs per repository. Final size and allocation depend on available cases and human review capacity. Use stratified random sampling across repositories, detected harness types, and LLM-predicted outcomes. Oversample less common types and predicted NO/AMBIGUOUS outcomes where available. Group B must not overlap Group A and is not required to be entirely contained in S. Record selection proportions. |

Execute in this order:

1. Label the complete development pool with the LLM; randomly select cases for independent human checks.
2. Revise the detector, codebook, and LLM instructions and relabel the same pilot cases when needed. Freeze after two consecutive review rounds require no further changes. Record agreement results after each round.
3. Exclude previously inspected pilot cases from S. Freeze the detector, codebook, model settings, sampling procedure, and analysis plan.
4. Annotate all selected candidate harness-change events in S with the LLM using the frozen rules. Select B for independent validation, including detector-negative PRs to identify missed events.
5. Complete independent validation, adjudication, and analysis. Do not use B to tune the method.

## 4. Validation and analysis

Two researchers independently review the **same 80 PRs**, blinded to predictions and each other's labels. Check all three types. Save labels and calculate agreement before discussion. A third researcher reviews unresolved cases. Preserve original labels and adjudication evidence.

Calculate percentage agreement and Cohen's kappa for Researcher 1 versus Researcher 2, LLM versus Researcher 1, and LLM versus Researcher 2, separately for behavioral qualification, harness type, and test correspondence.

Evaluate detector errors through independent human review of detector-positive and detector-negative PRs, including missed harness changes and incorrect type assignments. Report detector errors separately from LLM annotation errors. The missed-change proportion among negative PRs is not 1 minus recall. Evaluate LLM qualification, type, correspondence, and test operation separately. Report agreement, Cohen's kappa, confusion matrices, class-specific precision/recall, and uncertainty. Undefined kappa is NA. 

Use event-level sampling weights based on repository × detected harness type. For each stratum, divide the total number of candidate events by the number of sampled events. Account for events within the same PR when calculating confidence intervals. Report 95% confidence intervals accounting for sampling and PR clustering. Separate LLM and human-reference estimates.

- **RQ1:** Calculate YES / determinate qualifying events. Recalculate with ambiguous correspondence treated as all NO and all YES; also examine qualification uncertainty.
- **RQ2:** Compare weighted rates by type and repository. Use weighted logistic regression with test correspondence (YES/NO) as the outcome, harness type as the main predictor, and repository as a categorical covariate. Report 95% confidence intervals and percentage-point differences.
- **RQ3:** Report event-level ADD/MODIFY/DELETE proportions. Multiple operations may sum above 100%.

**H1:** Prompt correspondence is lower than Tool and Workflow correspondence. **H2:** Among events with added/modified checks, Prompt more often has representation-only checks. These expectations come from the pilot. Use two-sided tests with Holm adjustment for the three contrasts. Repeat key estimates using complete correspondence, test-code-only evidence, and exclusion of deletion-only maintenance.

Limit claims to detector-positive PRs; audit negatives for omissions. Maintenance does not prove coverage or test effectiveness. If labels are unreliable, report human-reference descriptions and errors. Wide intervals are inconclusive; significance is not required. Explain six to eight cases, including counterexamples.

## 5. Extending the pilot

| Existing asset | Required change |
|---|---|
| Data and rules | Archive the pilot; list development exclusions; verify PR/merge mapping; freeze revised rules. |
| `04_sample.py` | Replace overlapping quotas with exclusive PR strata; save probabilities, weights, and S/B membership. |
| `05_build_packets.py` | Recover truncated evidence; remove prediction hints from blind packets; add subchange-to-test links. |
| `07_analyze_manual.py`, `08_agreement.py` | Implement weighted analysis, PR clustering, uncertainty scenarios, independent agreement, and separate adjudication records. |

Save formal outputs under `formal_study/`. Check that development and S do not overlap, Group A and Group B do not overlap, all events from the same PR stay together for validation, selection is reproducible, and every YES has an assertion link.

## 6. Task allocation: five people

| Task | People | Responsibility |
|---|---:|---|
| Data and pipeline | 1 | PR mapping, detector, complete evidence packets, LLM runner, and logs. |
| Codebook and independent annotation | 2 | Refine rules in A; independently review the same A/B cases; document evidence and disagreements. |
| Sampling and statistics | 1 | Select S/B, hide predictions, calculate weights, agreement, and RQ results. |
| Adjudication and integration | 1 | Review unresolved cases, maintain reference labels, select evidence cases, and integrate findings. |

All five discuss interpretation. Keep the annotation pair fixed; adjudication follows both independent reviews.
