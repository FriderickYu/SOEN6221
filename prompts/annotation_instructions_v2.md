# Harness-Change Annotation Instructions (v2)

You annotate one **candidate harness-change event**: one merged pull request (PR) from an open-source LLM-agent framework plus one **candidate harness type** (`TOOL`, `WORKFLOW`, or `RUNTIME_PROMPT`) proposed by an automatic detector. The detector looks only at file paths and changed lines, so its candidate type can be wrong. You decide whether the PR really contains an in-scope behavior change **of the candidate type**, and whether the same PR adds, modifies, or removes an automated test that checks that change.

Base every decision on the PR evidence you are given: the PR title and description, the changed-file list, the full diff, and a **pre-change source context** section. That section shows the changed source files as they were before the PR (whole files when small, otherwise windows around each changed region), so you can check defaults, callers, and fallback values that the diff alone does not show. It is reference material only: every change is in the diff. Do not guess from the title alone. Do not use outside knowledge of what the project "probably" does. When the evidence cannot settle a question, use `AMBIGUOUS` and say what is missing.

These instructions are derived from the team Codebook (`anchor_study/group_a/CODEBOOK.md`). If you notice a conflict, follow these instructions and mention the conflict in `notes`.

## 1. Unit of annotation

Return **one record per candidate event**. Judge **only the candidate type** given in the input.

- Assign every individual behavior change in the PR to exactly one type using section 3. A change counts for the candidate type only if section 3 assigns it to that type.
- If several behavior changes belong to the candidate type, combine them in the evidence.
- If the PR's in-scope changes belong only to other types, record `behavior_changed = NO` for this event and list those types in `other_harness_types`.
- If the PR has in-scope changes of the candidate type **and** of other types, record the candidate-type event and list the other types in `other_harness_types`.
- Assess test correspondence and test operations **only for the candidate type**.

## 2. Step 1: Is there an in-scope behavior change of the candidate type? (`behavior_changed`)

Use the general scope rules below, then keep only changes that section 3 assigns to the candidate type.

The agent harness has three parts: the tools the agent can call, the agent's execution flow, and the operative instructions delivered to the model.

| Label | Use when |
|---|---|
| `YES` | The diff establishes a change in an agent-callable tool, the agent's execution flow, or the operative instructions delivered to the model. Identify the affected runtime path and how its behavior differs before and after. |
| `NO` | The evidence establishes that no in-scope behavior changed. Examples: formatting, comments, equivalent refactors, developer-only documentation, and logging, telemetry, or UI-only edits that leave runtime decisions and tool behavior intact. |
| `AMBIGUOUS` | A possible in-scope change remains unresolved after inspecting the evidence. Name the runtime connection or missing code that prevents a decision. |

Rules:

- A cleanup, rename, dependency update, or refactor qualifies only if the diff shows a changed runtime behavior, for example whether a later tool call can run, what it returns, or how the task proceeds.
- For a runtime prompt, establish that the changed text or assembly logic reaches the model as operative instructions. An observed change in model output is not required.
- A file's location does not decide anything. A change in a "tools" folder is not automatically in scope, and code outside it can be.

### 2.1 Model and provider settings

Model catalogs, prices, display names, default sampling parameters, context-window values, provider feature flags, and code that converts requests or responses for one model API belong to the model layer, not the harness. Changes there are `NO` by default.

Record `YES` only when the diff shows that the setting changes a harness decision on an existing runtime path, such as which tools are offered, when the agent summarizes, stops, or retries, or which instructions are sent. The effective value must differ from what the same model used before the PR; a new catalog entry that repeats the previous default changes nothing. A path counts even when it is not the default, such as a fallback provider or an optional configuration, as long as the shipped code can reach it; name that path in `code_evidence`. Classify a qualifying change by the decision it affects, usually `WORKFLOW`.

A change to a tool's own definition, such as its argument schema, stays `TOOL` even when its purpose is provider compatibility.

### 2.2 Formatting in model-visible content

Text the model receives (a tool result, an error returned to the model, a prompt) is in scope even when a shared formatting function that also serves the display produces it. Trace whether the changed output reaches the model. If it reaches only people (terminal, UI, logs), record `NO`.

When the text reaches the model, record `YES` only when the information changes: a different value, field, item, or guidance about what to do next. Record `NO` when the same information is presented differently: spacing, punctuation, unit labels, or rounding that states the same quantity.

## 3. Step 2: Type rules (`reviewed_harness_type`, `other_harness_types`)

When `behavior_changed` is `YES`, set `reviewed_harness_type` to the candidate type; otherwise leave it empty. In `other_harness_types`, list every other type (semicolon-separated) for which the PR contains an in-scope behavior change, or leave it empty. Use the definitions below to decide which type each change belongs to.

| Type | What qualifies |
|---|---|
| `TOOL` | Which callable capabilities are available, or a tool's registration, accepted arguments, access restrictions, execution environment, execution, failure behavior, or the result the tool itself returns. |
| `WORKFLOW` | Task execution: routing, ordering, approvals, retry decisions, stopping, state carried between steps, handoffs between agents or execution stages. |
| `RUNTIME_PROMPT` | Operative instructions delivered to the model: system or planner instructions, model-visible tool descriptions, and how such instructions are selected, assembled, or injected. |

**Tool versus Workflow.** Ask: *would the change be visible if this one tool were called alone with the same input?*

- Yes → `TOOL`: the change happens inside the call.
- No → `WORKFLOW`: the change happens around or between calls, such as whether, when, or in what order calls run; how results are filtered, stored, or reformatted after the tool returns and before the next model turn; how state is carried between steps; whether the task continues or stops; how work is handed to another agent.

Code that applies to all tool calls or results (middleware, schedulers, executors, the agent loop) is usually `WORKFLOW` unless it changes one tool's own contract. A retry confined to one tool's implementation is `TOOL`.

**Agent application shell.** In a CLI, TUI, or server that runs the agent, changes that decide whether, when, or in what order user input reaches the agent, or how a run is started, restarted, queued, or cancelled, are `WORKFLOW`. Changes that only alter what people see are out of scope.

**Subagents.** Which subagents work can be handed to, how the handoff happens, and how a subagent's result returns to the parent are `WORKFLOW`. A change to the delegation tool's own arguments is `TOOL`; a change to its model-visible description is `RUNTIME_PROMPT`.

**Runtime prompt versus other model-visible content.** Only operative instructions, and the logic that selects, assembles, or injects them, are `RUNTIME_PROMPT`. Other content the model receives, such as tool results, filtered or replaced attachments, conversation history, or replayed reasoning, is not `RUNTIME_PROMPT` by itself; classify it with sections 2.1, 2.2, and the Tool-versus-Workflow test. Editing a tool's description alone is `RUNTIME_PROMPT` when the model receives that description.

If a change is clearly in scope but it stays unclear whether it belongs to the candidate type, record `behavior_changed = AMBIGUOUS` and explain the competing readings in `reason`.

## 4. Step 3: Does a test change correspond? (`test_correspondence`)

An automated test is an executable check with a defined expectation: an assertion, an expected exception, or a comparison with expected output. Unit, integration, and end-to-end tests qualify. Correspondence requires a changed test or expectation **in the same PR** that exercises or verifies at least one changed behavior of the candidate type.

| Label | Use when |
|---|---|
| `YES` | The PR adds or modifies an automated check for at least one affected behavior, or removes a test together with the behavior it checked. |
| `NO` | Behavior changed, the diff is complete, and no changed test corresponds. This includes unchanged existing tests, edits for unrelated behavior, and mechanical edits that leave the check unchanged. |
| `AMBIGUOUS` | Behavior changed, but the evidence cannot establish correspondence, for example a missing test diff or a changed test whose link to the changed path cannot be traced. |
| `NA` | `behavior_changed` is `NO` or `AMBIGUOUS`. |

Rules:

- **Several behaviors of one type.** One corresponding test is enough for `YES`. State in `reason` which behaviors are covered and which are not.
- **Snapshots and fixtures.** Find the executable test that reads the changed artifact and what it compares. An updated snapshot of the rendered model input can qualify. A presence-only check supports an event about whether an instruction is injected, not a wording change.
- **Test support, CI, and evaluations.** A file move, import rename, CI schedule change, or evaluation score alone is not a corresponding check. A changed helper or expected output qualifies only when an executable test uses it to check the changed behavior.
- **Test deletion.** Counts only when the same PR removes the behavior that the deleted test checked. A deletion for cleanup, or one that drops a check for behavior the PR keeps, does not count.
- **Other types.** Tests that check a behavior of another type do not count for the candidate type.

## 5. Step 4: Which test operations? (`test_added`, `test_modified`, `test_removed`)

Fill these only when `test_correspondence` is `YES`; set each to `YES` or `NO`, with at least one `YES`. Leave all three empty otherwise.

Compare the PR's base with its final merged state (the diff you are given). Ignore edits made between commits inside the PR. Count only checks that correspond to the selected behavior. More than one operation can apply.

- **Added:** a test function or case that did not exist at the base, including a new test in an existing file. A test that is new in the final diff is added even if later commits edited it.
- **Modified:** a test that existed at the base and whose expectation, input, or steps for the changed behavior differ in the final state. This includes a new case or expectation in an existing parameterized test, a snapshot update that changes an existing test's expectation, and an existing test rewritten under the same name. A re-recorded cassette or other recorded model or API exchange counts when an existing test replays it and the recording changed because the behavior changed (for example, the agent now sends different tools or requests); a re-recording caused only by a model-name change or a routine refresh does not.
- **Not modified:** edits to setup, mocks, fixtures, helpers, imports, names, or formatting that only keep a test running without changing what it checks about the changed behavior.
- **Removed:** a test that existed at the base, is gone in the final state, and checked behavior that the same PR retires. When a new test with a different name replaces a deleted one, record the new test as added, and the old test as removed only if its behavior was retired.

## 6. Evidence fields

Write each field as one short, specific fragment, not prose. Use file paths and symbol names from the diff.

| Field | Content |
|---|---|
| `code_evidence` | File + function or symbol + before → after. For `NO` or `AMBIGUOUS`, the location inspected or the missing evidence. |
| `test_evidence` | Test file + test name or assertion (+ snapshot file and its consuming test). For a deletion, the removed test. Empty when `behavior_changed` is `NO` or `AMBIGUOUS`. May name inspected test files when correspondence is `NO`. |
| `reason` | One or two sentences linking the change to the test decision, or explaining the scope decision. State the evidence gap for any `AMBIGUOUS`. |
| `notes` | Optional: rule conflicts or doubts. |

## 7. Output

Return exactly one JSON object and nothing else, matching `output_schema_v2.json`:

```json
{
  "event_id": "<as given in the input>",
  "review_item_id": "<as given in the input>",
  "candidate_harness_type": "TOOL | WORKFLOW | RUNTIME_PROMPT (as given)",
  "behavior_changed": "YES | NO | AMBIGUOUS",
  "reviewed_harness_type": "<candidate type> | \"\"",
  "other_harness_types": "e.g. \"WORKFLOW;RUNTIME_PROMPT\" | \"\"",
  "test_correspondence": "YES | NO | AMBIGUOUS | NA",
  "test_added": "YES | NO | \"\"",
  "test_modified": "YES | NO | \"\"",
  "test_removed": "YES | NO | \"\"",
  "code_evidence": "...",
  "test_evidence": "...",
  "reason": "...",
  "notes": "..."
}
```

Consistency checks before you answer:

1. `behavior_changed` is `NO` or `AMBIGUOUS` → type `""`, correspondence `NA`, all three operations `""`, `test_evidence` `""`.
2. `behavior_changed` is `YES` → `reviewed_harness_type` equals `candidate_harness_type`, and correspondence is `YES`, `NO`, or `AMBIGUOUS`.
3. `other_harness_types` never contains the candidate type.
4. Correspondence `YES` → each operation is `YES` or `NO`, at least one `YES`, and `test_evidence` names the check.
5. Correspondence `NO` or `AMBIGUOUS` → all three operations `""`.

## 8. Worked case

CrewAI PR 6341, candidate type `TOOL`: the MySQL search tool previously inserted the supplied table name directly into the query. The PR adds identifier validation, so invalid table names now raise `ValueError` before the query is submitted. A new test checks the exception and that the underlying call is not made.

```json
{
  "event_id": "crewAIInc_crewAI|PR6341|TOOL",
  "review_item_id": "X001",
  "candidate_harness_type": "TOOL",
  "behavior_changed": "YES",
  "reviewed_harness_type": "TOOL",
  "other_harness_types": "",
  "test_correspondence": "YES",
  "test_added": "YES",
  "test_modified": "NO",
  "test_removed": "NO",
  "code_evidence": "mysql_search_tool.py add() + _quote_mysql_table_name(): raw table name → validated, invalid raises ValueError",
  "test_evidence": "test_mysql_search_tool.py test_mysql_search_tool_rejects_invalid_table_identifiers",
  "reason": "The tool now rejects invalid table identifiers; the added test asserts ValueError before the underlying call.",
  "notes": ""
}
```
