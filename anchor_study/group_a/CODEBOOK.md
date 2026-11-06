# Group A Annotation Codebook

For file navigation and submission, see the [Group A review manual](manual.md).

## 1. Review unit and evidence

A harness event is **one repository, one PR, and one reviewed harness type**. A PR can have up to three confirmed events. Combine multiple behavioral changes of the same type into one event and list the individual changes in the evidence or reason. Record different types separately when the diff supports distinct runtime effects.

Start with your assigned [Reviewer A sheet](group_a_reviewer_a.csv) or [Reviewer B sheet](group_a_reviewer_b.csv). Keep `review_item_id`, `repository`, `pull_request_number`, `pr_url`, and `packet_path` as supplied. For several confirmed types, copy the PR row in your working sheet, keep the same review ID, and complete one row per type. For a PR with no confirmed event, retain its row and record the behavioral decision and reason.

Read the full PR diff, including source, tests, and relevant supporting files. Use the PR description or linked context to understand intent, then locate evidence in the diff and the code it affects. Detector hits are leads for the organizer. Reviewers submit their own decisions before comparing with the other reviewer, detector, or LLM.

For each proposed event, identify the changed location and write what happened **before** and **after** the PR. For additions or removals, state which capability, step, or instruction becomes available or disappears. If GitHub omits relevant code or tests, ask the organizer for the archived diff. Record the unresolved gap if the archive cannot answer the question.

## 2. Decide whether behavior changed

| `behavior_changed` | Rule |
|---|---|
| `YES` | The evidence establishes a change in an agent-callable tool, the agent's execution flow, or the operational instructions delivered to the model. Identify the affected runtime path and its changed behavior. |
| `NO` | The relevant evidence establishes that no in-scope behavior changed. Examples include formatting, comments, equivalent refactors, developer-only documentation, and logging changes that leave runtime decisions and tool behavior intact. |
| `AMBIGUOUS` | A possible in-scope change remains unresolved after inspecting the available evidence. Record which runtime connection or missing code prevents a decision. |

A cleanup, rename, dependency update, or refactor can qualify if the diff changes runtime behavior. For example, a change to teardown qualifies when the evidence shows that it changes whether a later tool call can run, what it returns, or how the task proceeds. A PR title alone cannot establish that connection.

For a runtime prompt, establish that the changed text or assembly logic affects instructions actually delivered to the model. Evidence that the model received different operative instructions is sufficient. The review does not require an observed change in a model response.

## 3. Assign the harness type

Use `reviewed_harness_type` when the evidence supports a type. Classify the changed behavior by its runtime effect. A single file can contain several types.

| Type | What qualifies | Boundary example |
|---|---|---|
| `TOOL` | A change to which callable capabilities are available or to a tool's registration, accepted arguments, access restrictions, execution, failure behavior, or results. | A file tool starts rejecting paths outside a workspace. Editing its description alone can be a prompt change if the model receives that description. |
| `WORKFLOW` | A change to task execution, such as routing, ordering, approvals, retry decisions, stopping, or handoffs between agents or execution stages. | Requiring approval before continuing a task is a workflow change. A retry confined to the implementation of one tool is normally a tool change. |
| `RUNTIME_PROMPT` | A change to operative instructions delivered to the model, including system or planner instructions, model-visible tool descriptions, and how such instructions are selected, assembled, or injected. | Changing a model-visible tool description qualifies. Editing similar text used only in documentation or logs falls outside this type. |

When one edit appears to fit two types, name the actual runtime effect. Record two events only if you can describe a distinct effect for each. For example, a tool's input validation and an updated instruction explaining when the model should use it support separate events.

Leave the type blank when `behavior_changed` is `NO` or `AMBIGUOUS`. If an in-scope change is clear but its type is still uncertain, retain `behavior_changed = YES`, leave the type blank, and explain the competing interpretations in `reason` for adjudication.

## 4. Decide whether a test change corresponds

An automated test is an executable check with a defined expectation, such as an assertion, an expected exception, or a comparison with expected output. Unit, integration, and end-to-end checks can qualify. To establish correspondence, identify the changed behavior, the changed test or expectation in the **same PR**, and how that check exercises or verifies the behavior.

| `test_correspondence` | Rule |
|---|---|
| `YES` | The PR adds or modifies an automated check for at least one affected behavior. Removing a test also qualifies when the same PR removes the behavior that the test checked. |
| `NO` | Behavior changed and the relevant diff is complete, but no changed test corresponds. This includes unchanged existing tests, edits for an unrelated behavior, and mechanical edits that leave the check unchanged. |
| `AMBIGUOUS` | Behavior changed, but the available evidence cannot establish correspondence. Examples include a missing test diff or a changed test whose link to the affected execution path cannot be traced. |
| `NA` | `behavior_changed` is `NO` or `AMBIGUOUS`. The event has not passed behavioral qualification. |

Apply these rules to common cases:

- **Several behaviors of one type.** One corresponding test is enough for event-level `YES`. In `reason`, state which changed behaviors have evidence and which remain uncovered or unresolved. Record partial correspondence in the reason while keeping the primary label `YES`.
- **Several types in the same PR.** Judge correspondence for each type. A single changed test can support two events if the evidence shows how it checks each distinct behavior.
- **Snapshots and fixtures.** Find the executable test that reads the changed artifact and identify its expectation. An updated snapshot of the changed model input can qualify. A presence-only check can support an event about whether the instruction is injected. It does not establish that revised wording is checked.
- **Test support, CI, and evaluations.** A file move, import rename, CI schedule change, or evaluation score by itself supplies no corresponding check. A changed test helper or expected output can qualify when an executable test uses it to check the changed behavior.
- **Test deletion.** Record the removed check and the matching removed behavior. A deletion for general cleanup, or one that drops a check for behavior the PR retains, does not establish correspondence.

Evidence for one affected behavior can establish `YES` even if another subchange is unclear. Use `NO` only when the evidence is complete enough to rule out corresponding changes for the event.

## 5. Complete the evidence and test operation fields

| Field | What to enter |
|---|---|
| `code_evidence` | File path and function, diff hunk, or GitHub line link. Identify the before/after change. For a `NO` or `AMBIGUOUS` decision, cite the relevant location or explain which evidence is missing. |
| `test_evidence` | File path and test name, assertion, or line link that shows the check. For a deletion, cite the removed check. For a snapshot, cite the artifact and the consuming test. For `NO` or `AMBIGUOUS`, record any test locations inspected when useful. |
| `test_added`, `test_modified`, `test_removed` | When correspondence is `YES`, set each applicable operation to `YES` and the other operations to `NO`. Leave all three blank for other correspondence labels. |
| `reason` | In concise English, explain the before/after behavior and why the test change corresponds, fails to correspond, or cannot be assessed. State the evidence gap when a decision is ambiguous. |

Classify operations at the level of the corresponding check. A new test in an existing file is added. A new case or expectation in an existing parameterized test is modified. A snapshot update that changes an existing test's expectation is modified. A removed test for retired behavior is removed. More than one operation can apply to one event.

## 6. Worked cases

### CrewAI PR 6341

The MySQL search tool previously inserted the supplied table name directly into the query. The PR adds identifier validation in `add()` through `_quote_mysql_table_name()`. Invalid table names now raise `ValueError` before the underlying query submission. The new test `test_mysql_search_tool_rejects_invalid_table_identifiers` checks both the exception and the absence of the underlying call. Another new test checks how valid identifiers are quoted. [CrewAI PR 6341 diff](https://github.com/crewAIInc/crewAI/pull/6341/files)

| Field | Example entry |
|---|---|
| `behavior_changed` | `YES` |
| `reviewed_harness_type` | `TOOL` |
| `test_correspondence` | `YES` |
| `test_added`, `test_modified`, `test_removed` | `YES`, `NO`, `NO` |
| `code_evidence` | `mysql_search_tool.py`, `add()` and `_quote_mysql_table_name()` |
| `test_evidence` | `test_mysql_search_tool.py`, `test_mysql_search_tool_rejects_invalid_table_identifiers` |
| `reason` | The tool now rejects invalid table identifiers. The added test checks that invalid input raises ValueError before the underlying call. |

### OpenHands SDK PR 1996

The browser tool's `close()` now clears the shared executor reference when it points to the executor being closed. The diff establishes a cleanup change. For qualification, trace what reads or reuses that reference and whether the change affects subsequent tool execution or task termination. If the available evidence leaves the in-scope effect unresolved, record `behavior_changed = AMBIGUOUS`, leave the reviewed type blank, and set `test_correspondence = NA`. Record the cleanup location and the missing runtime connection. This is a conditional example for the cleanup hunk. [OpenHands SDK PR 1996 diff](https://github.com/OpenHands/software-agent-sdk/pull/1996/files)

Both PRs above are demonstration cases. The following short examples illustrate other decisions.

| Scenario | Decision with the stated evidence |
|---|---|
| A task now waits for approval before proceeding. A changed integration test asserts the new waiting state. | `WORKFLOW` and correspondence `YES`. |
| A prompt template changes an instruction that is sent to the model. A changed snapshot is compared against the rendered model input. | `RUNTIME_PROMPT` and correspondence `YES` when the comparison includes the changed instruction. |
| An existing test still covers the affected tool behavior, and the PR changes no corresponding checks or expectations. | Behavior `YES` and correspondence `NO`. |
| The only edit is a log message, with sufficient evidence that execution is unchanged. | Behavior `NO` and correspondence `NA`. |

## 7. Check and submit

1. Check that every assigned review ID has a recorded decision. For a PR with multiple confirmed types, keep one row per type under the same ID.
2. Check that each `YES` has the supporting evidence, each ambiguity names what could not be established, and each correspondence `YES` has at least one test operation marked `YES`.
3. Submit your own completed sheet to the organizer. The organizer preserves both independent submissions before discussion and records any changes to the codebook for the next round.
