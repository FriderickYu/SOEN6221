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
| Group A: development | Use old pilot cases only. Review 24 PRs initially, then new batches of 12; typically 48, maximum 60. |
| Formal sample S: 240 PRs | Per repository: 48 detector-positive and 12 negative. Positive strata are mutually exclusive: any Prompt; otherwise Tool; otherwise Workflow. Initially allocate 16 per positive stratum. Take all cases in sparse strata and reallocate unused places. |
| Validation B: 80 PRs from S | Per repository: 12 positive and 8 negative. Randomly select across types and oversample predicted NO/AMBIGUOUS or disputed cases. Record selection probabilities. |

Execute in this order:

1. Label the complete development pool with the LLM; randomly select cases for independent human checks.
2. Revise rules and relabel the pool when needed. Freeze after two new 12-PR rounds require no rule revisions and each has at most one substantive qualification, type, or correspondence error.
3. Exclude previously inspected pilot cases from S. Freeze the detector, codebook, model settings, sampling procedure, and analysis plan.
4. Annotate all S with the LLM, including negative PRs. Select B after predictions are locked.
5. Complete independent validation, adjudication, and analysis. Do not use B to tune the method.

## 4. Validation and analysis

Two researchers independently review the **same 80 PRs**, blinded to predictions and each other's labels. Check all three types. Save labels and calculate agreement before discussion. A third researcher reviews unresolved cases. Preserve original labels and adjudication evidence.

Evaluate the detector with weighted PR-level precision/recall from human labels in positive and negative strata. The missed-change proportion among negative PRs is not 1 minus recall. Evaluate LLM qualification, type, correspondence, and test operation separately. Report agreement, Cohen's kappa, confusion matrices, class-specific precision/recall, and uncertainty. Undefined kappa is NA.

Use inverse selection weights, including audit-selection probabilities for B. Events inherit PR weights. Report 95% confidence intervals accounting for sampling and PR clustering. Separate LLM and human-reference estimates.

- **RQ1:** Calculate YES / determinate qualifying events. Recalculate with ambiguous correspondence treated as all NO and all YES; also examine qualification uncertainty.
- **RQ2:** Compare weighted rates by type and repository. Use type + repository logistic regression only when counts and convergence support it. Report percentage-point differences.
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

Save formal outputs under `formal_study/`. Check that development and S do not overlap, B is a subset of S, selection is reproducible, and every YES has an assertion link.

## 6. Task allocation: five people

| Task | People | Responsibility |
|---|---:|---|
| Data and pipeline | 1 | PR mapping, detector, complete evidence packets, LLM runner, and logs. |
| Codebook and independent annotation | 2 | Refine rules in A; independently review the same A/B cases; document evidence and disagreements. |
| Sampling and statistics | 1 | Select S/B, hide predictions, calculate weights, agreement, and RQ results. |
| Adjudication and integration | 1 | Review unresolved cases, maintain reference labels, select evidence cases, and integrate findings. |

All five discuss interpretation. Keep the annotation pair fixed; adjudication follows both independent reviews.
