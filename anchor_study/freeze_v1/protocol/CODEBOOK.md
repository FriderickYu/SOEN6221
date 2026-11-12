# Group A Annotation Codebook

For file navigation and submission, see the [Group A review manual](manual.md).

## 1. Review unit and evidence

A harness event is **one repository, one PR, and one harness type**. A PR can have up to three events. Combine multiple behavioral changes of the same type into one event and list the individual changes in the **evidence or reason**. Assign each individual behavior change to exactly one type using §3.

**Event rows (formal study).** Each row is one candidate event: the detector supplies the PR and a candidate type, and the reviewer judges **only that type**. Record `behavior_changed = YES` only when the PR contains an in-scope behavior change of the candidate type; `reviewed_harness_type` then equals the candidate type. If the PR's in-scope changes belong only to other types, record `NO` for this row and list those types in `other_harness_types`. Assess test correspondence and test operations only for the candidate type. A reviewer who checks a whole PR for missed changes, such as a detector-negative PR in validation, adds one row for each type they confirm.

**Group A rows.** Group A recorded one row per PR with the type that best captures the PR's main behavior change (§3). Each Group A row is therefore one event of that type; other types in the same PR were not labeled.

Start with your assigned [Reviewer A sheet](group_a_reviewer_a.csv) or [Reviewer B sheet](group_a_reviewer_b.csv). Keep `review_item_id`, `repository`, `pull_request_number`, `pr_url`, and `packet_path` as supplied. Keep the original row for each PR. For a PR with no confirmed behavior change, record the behavioral decision and reason in that row.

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

### 2.1 Model and provider settings

Model catalogs, prices, display names, default sampling parameters, context-window values, provider feature flags, and code that converts requests or responses for one model API belong to the model layer, not the harness. Changes there are `NO` by default.

Record `YES` only when the diff shows that the setting changes a harness decision on an existing runtime path, such as which tools are offered, when the agent summarizes, stops, or retries, or which instructions are sent. The effective value must differ from what the same model used before the PR. A new catalog entry that repeats the previous default changes nothing. A path counts even when it is not the default, such as a fallback provider or an optional configuration, as long as the shipped code can reach it; name that path in `code_evidence`. Classify a qualifying change by the decision it affects, usually `WORKFLOW`.

A change to a tool's own definition, such as its argument schema, stays `TOOL` even when its purpose is provider compatibility.

| Scenario | Decision |
|---|---|
| A model's price per token is updated. | `NO` |
| The default temperature for one model changes from 0.7 to 0.2. | `NO` |
| Replies from one provider are now converted to the shared message format with a renamed field. | `NO` |
| The default maximum number of agent steps changes from 30 to 50 for all agents. | `YES`, `WORKFLOW` |

### 2.2 Formatting in model-visible content

Text the model receives, such as a tool result, an error returned to the model, or a prompt, is in scope even when a shared formatting function that also serves the display produces it. Trace whether the changed output reaches the model. If it reaches only people, such as the terminal, user interface, or logs, record `NO`.

When the text reaches the model, record `YES` only when the information changes: a different value, field, item, or guidance about what to do next. Record `NO` when the same information is presented differently, such as spacing, punctuation, unit labels, or rounding that states the same quantity. Classify a qualifying change by where the text appears: the tool's own result is `TOOL`, an instruction is `RUNTIME_PROMPT`, and content added by a shared layer between calls is `WORKFLOW` (see §3.1).

| Scenario | Decision |
|---|---|
| A date in a tool result changes from "2026-01-05" to "Jan 5, 2026". | `NO` |
| A tool's error message now tells the model which argument to fix. | `YES`, `TOOL` |
| A progress bar shown only in the terminal changes style. | `NO` |

## 3. Assign the harness type

Use `reviewed_harness_type` when the evidence supports a type. Classify the changed behavior by its runtime effect. A single file can contain several types.

| Type | What qualifies | Boundary example |
|---|---|---|
| `TOOL` | A change to which callable capabilities are available or to a tool's registration, accepted arguments, access restrictions, execution, failure behavior, or results. | A file tool starts rejecting paths outside a workspace. Editing its description alone can be a prompt change if the model receives that description. |
| `WORKFLOW` | A change to task execution, such as routing, ordering, approvals, retry decisions, stopping, or handoffs between agents or execution stages. | Requiring approval before continuing a task is a workflow change. A retry confined to the implementation of one tool is normally a tool change. |
| `RUNTIME_PROMPT` | A change to operative instructions delivered to the model, including system or planner instructions, model-visible tool descriptions, and how such instructions are selected, assembled, or injected. | Changing a model-visible tool description qualifies. Editing similar text used only in documentation or logs falls outside this type. |

Only operative instructions, and the logic that selects, assembles, or injects them, are `RUNTIME_PROMPT`. Other content the model receives, such as tool results, filtered or replaced attachments, conversation history, or replayed reasoning, is not `RUNTIME_PROMPT` by itself; classify it with §2.1, §2.2, and §3.1.

For a Group A row (one row per PR), if more than one harness type qualifies, select the type that best captures the PR's main behavior change, based on the runtime effect shown in the diff. For an event row, judge only the candidate type (§1).

Leave the type blank when `behavior_changed` is `NO` or `AMBIGUOUS`. For a Group A row, if an in-scope change is clear but its type is still uncertain, retain `behavior_changed = YES`, leave the type blank, and explain the competing interpretations in `reason` for adjudication. For an event row, if it stays unclear whether an in-scope change belongs to the candidate type, record `AMBIGUOUS` and explain the competing interpretations in `reason`.

### 3.1 Tool versus Workflow

Ask: *would the change be visible if this one tool were called alone with the same input?*

- **Yes → `TOOL`.** The change happens inside the call: whether the tool is offered, its accepted arguments, its execution environment or permissions, its execution, its failure behavior, or the result the tool itself returns.
- **No → `WORKFLOW`.** The change happens around or between calls: whether, when, or in what order calls run; how results are filtered, stored, or reformatted after the tool returns and before the next model turn; how state is carried between steps; whether the task continues or stops; or how work is handed to another agent.

Code that applies to all tool calls or results, such as middleware, schedulers, executors, or the agent loop, is usually `WORKFLOW` unless it changes one tool's own contract. The file location does not decide the type.

**Agent application shell.** In a CLI, TUI, or server that runs the agent, changes that decide whether, when, or in what order user input reaches the agent, or how a run is started, restarted, queued, or cancelled, are `WORKFLOW`. Changes that only alter what people see are `NO`.

**Subagents.** Changes to which subagents work can be handed to, how the handoff happens, or how a subagent's result returns to the parent are `WORKFLOW`. A change to the delegation tool's own arguments is `TOOL`. A change to its model-visible description is `RUNTIME_PROMPT`.

| Scenario | Type |
|---|---|
| A search tool now returns at most 20 results instead of 10. | `TOOL` |
| A file-reading tool now refuses files larger than 5 MB. | `TOOL` |
| Commands run by the shell tool now time out after 60 seconds instead of 120. | `TOOL` |
| A shared layer now adds a timestamp to every tool result before the next model turn. | `WORKFLOW` |
| The agent now stops the task after three failed tool calls in a row. | `WORKFLOW` |
| The parent agent now waits for all subagents to finish before it writes the final answer. | `WORKFLOW` |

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
- **Several types in the same PR.** Assess test correspondence and test operations only for the selected harness type.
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

### 5.1 Classifying test operations

Classify operations at the level of the corresponding check. Compare the PR's base with its final merged state, as shown in **Files changed**, and ignore edits made between commits inside the PR. Count only checks that correspond to the selected behavior. More than one operation can apply to one event.

- **Added:** a test function or test case that did not exist at the base, including a new test in an existing file. A test that is new in the final diff is added even if later commits in the PR edited it.
- **Modified:** a test that existed at the base and whose expectation, input, or steps for the changed behavior differ in the final state. This includes a new case or expectation in an existing parameterized test, a snapshot update that changes an existing test's expectation, and an existing test rewritten under the same name to check the new behavior. A re-recorded cassette or other recorded model or API exchange counts when an existing test replays it and the recording changed because the behavior changed, for example because the agent now sends different tools or requests. A re-recording caused only by a model-name change or a routine refresh does not count.
- **Not modified:** edits to setup, mocks, fixtures, helpers, imports, names, or formatting that only keep a test running without changing what it checks about the changed behavior. A changed helper or expected output counts only when an existing test uses it to check the changed behavior (see 4).
- **Removed:** a test that existed at the base, is gone in the final state, and checked behavior that the same PR retires. When a new test with a different name replaces a deleted one, record the new test as added and the old test as removed only if its behavior was retired.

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

1. Check that every assigned review ID appears exactly once and has a recorded decision.
2. Check that each `YES` has the supporting evidence, each ambiguity names what could not be established, and each correspondence `YES` has at least one test operation marked `YES`.
3. Submit your own completed sheet to the organizer. The organizer preserves both independent submissions before discussion and records any changes to the codebook for the next round.
