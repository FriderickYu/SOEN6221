# Annotation codebook: assurance co-change pilot (v1.2)

> The full, column-by-column instructions, with worked examples, are in [ANNOTATION_GUIDE.md](ANNOTATION_GUIDE.md). This codebook is the short form.

This codebook applies to every annotator: the LLM first-pass labeler and both human labelers. Each row of `annotation_sheet_blank.csv` is one **Harness Change Event**, defined as (PR, harness type). To label an event:

1. Open the packet `packets/<repo>/PR<N>.md`.
2. If the packet is truncated or unclear, open the PR URL.
3. Fill in the columns below.

Base every judgement on the PR diff, title, description, and linked issue. Do **not** run the tests.

## 1. `harness_qualifies`: YES / NO

Answer **YES** if at least one listed harness file has a change that affects how the agent works at runtime. Use the type definitions in section 2.

Answer **NO** in these cases:
- The change to the harness files is cosmetic only: formatting, comments, docstrings that are not sent to the model, type hints, renames with no behavioural effect, or import reshuffles.
- The change is a pure refactor with no intended behaviour change, **and** the PR says so.
- The file is not really harness. Examples: a "tool" path that is actually CLI/UI code, or a "workflow" file where only logging or telemetry changed.
- For RUNTIME_PROMPT_INSTRUCTION events detected **inline** (prompt text inside source code): the changed string is not model-facing. Examples are error messages raised to developers, log text, or `Field(description=)` on a config model that the model never sees.

When the answer is NO, write the reason in `rationale` and leave the correspondence columns empty (`NA`).

## 2. `harness_type_correct`: YES / NO (+ `corrected_harness_type`)

| Type | It is this type if the change alters... |
|---|---|
| TOOL | What the agent can call or how a callable capability behaves. This covers the tool implementation, schema/arguments, tool registry or exposure, MCP tool wrapping, tool-call execution, and tool output format. |
| WORKFLOW_ORCHESTRATION | Control flow. This covers the agent loop/step, routing, handoffs, sub-agent delegation, state transitions, stop/termination conditions, retries in the agent loop, human-in-the-loop interrupts, context condensation, and crew/flow execution order. |
| RUNTIME_PROMPT_INSTRUCTION | Text the model receives at runtime. This covers system prompts, instructions, prompt templates, and planner/router prompts. A tool description string also counts here **when the edit is to the text the model reads**. |

Deciding between types:
- If the event's files really alter a different type, answer NO and put the right type in `corrected_harness_type`.
- If a file mixes types, judge the **changed hunk**, not the file as a whole.

## 3. `corresponding_test_change`: YES / NO / AMBIGUOUS / NA

Only judge this when `harness_qualifies = YES`.

| Value | Meaning |
|---|---|
| NA | The PR changes no automated test file (`candidate_cochange = False`). |
| YES | At least one test change in the PR checks **the same behaviour, feature or requirement** that this event's harness change affects. Examples: a new or edited assertion on the tool's new behaviour, a test of the new routing branch, or a snapshot/assertion that pins the changed prompt text. |
| NO | Test files changed, but none of them check this event's harness behaviour. Examples: tests of another component in the same PR, purely mechanical updates such as renamed imports or fixture plumbing, or tests that belong to a different event in the same PR. |
| AMBIGUOUS | You cannot decide after reading the diff and the PR text. Fill in `ambiguity_reason`. |

Cases to watch:
- **Same PR ≠ correspondence.** Ask yourself: "If this harness change were reverted, would the changed or added test fail or become meaningless?" If yes, the answer is YES.
- **Mechanical updates.** If a test only changed because an API signature changed (e.g. a constructor argument was renamed) and it does not check the new behaviour, answer **NO** and set `test_change_nature = MECHANICAL`.
- **Snapshot-only.** If the only test-side evidence is an updated snapshot/golden/cassette file in TEST_SUPPORT (not a test `.py` file), answer `corresponding_test_change` from the test-code changes only, and set `snapshot_only = YES`.
- **One test for several events.** A test may correspond to more than one event in the same PR (e.g. tool + prompt). In that case, answer YES for each of those events.

## 4. `correspondence_confidence`: HIGH / MEDIUM / LOW

| Value | Use when |
|---|---|
| HIGH | The test name or assertion clearly targets the changed behaviour. |
| MEDIUM | The link is plausible but indirect (e.g. an integration test that exercises the path). |
| LOW | It's a guess. |

## 5. `test_change_nature`

Choose the dominant kind of test change for this event:

| Value | Meaning |
|---|---|
| NEW_TEST | New test functions/files were added for the change. |
| EXTENDED_TEST | Existing tests were modified to assert the new behaviour. |
| MECHANICAL | Edits that only keep tests compiling or passing (signature changes, renames, fixture plumbing). |
| REMOVED_TEST | Tests were deleted together with the harness feature. |
| NA | No test change. |

## 6. `ambiguity_reason` (only when AMBIGUOUS, or when a NO/YES was hard)

Pick one or more:

| Value | Meaning |
|---|---|
| LARGE_PR | The diff is too large to trace. |
| MULTI_COMPONENT | Several harness components were changed and it is unclear which test checks which. |
| INDIRECT_TEST | The test exercises the behaviour only through a higher-level entry point. |
| PROMPT_SEMANTICS | It is unclear whether the test pins the prompt *meaning* or only its presence. |
| MISSING_CONTEXT | The PR description is empty and the intent is unclear. |
| OTHER | Anything else (explain in `rationale`). |

## 7. `rationale`, `minutes_spent`

- `rationale`: one or two sentences that cite the test function or assertion.
- `minutes_spent`: wall-clock minutes for this PR. Record it on the **first** event of the PR only. The LLM labeler records an effort grade instead (`EASY` = under 3 minutes for a human, `MEDIUM` = 3–8, `HARD` = over 8).

## 7b. Clarifications added in v1.1

These came out of the first-pass labelling of OpenHands and DeepAgents.

- **Stream, UI or telemetry events emitted from inside workflow middleware.** These count as **NON_HARNESS** unless the change also alters control flow: a branch, approval/stop decision, retry or state transition.
- **Model-directed guidance in tool results.** An example is a hint appended to a tool's output telling the model what to try next. This counts as **TOOL**, because it is the tool's output format. A *named* prompt constant reused across components counts as **RUNTIME_PROMPT_INSTRUCTION**.
- **Edits only to description strings** (`*_DESCRIPTION`, `@tool` docstrings, `Field(description=)` on tool argument schemas) count as **RUNTIME_PROMPT_INSTRUCTION**, even when the file's path role is TOOL or WORKFLOW. Mark the TOOL/WORKFLOW event `harness_type_correct = NO` with corrected type RUNTIME_PROMPT_INSTRUCTION. If the PR already has a separate prompt event covering the same text, mark the TOOL/WORKFLOW event `harness_qualifies = NO`.
- **Auxiliary LLM calls.** Conversation-title generation and commit-message helpers count as **NON_HARNESS**. A router, classifier or planner prompt that decides what the agent does next counts as **RUNTIME_PROMPT_INSTRUCTION**.
- **Loading plugins, skills or marketplace content at startup** counts as NON_HARNESS (it falls under Skills, which are out of scope). The exception is when the change alters which tools are exposed: then it is **TOOL**.
- **Deleting a whole feature together with its tests** counts as `corresponding_test_change = YES` with `test_change_nature = REMOVED_TEST`.
- **Tests that pin a prompt only by name or presence** (e.g. `assert NOTE in result`, or frontmatter-only checks) count as **YES with MEDIUM confidence**, plus `ambiguity_reason = PROMPT_SEMANTICS`.
- **Behaviour-preserving refactors** (the PR says the output is unchanged, e.g. a serialisation API swap) count as `harness_qualifies = NO`.

## 7c. Filling conventions (added in v1.2)

These remove the gaps in v1.1 about which value goes where.

- **`harness_qualifies = NO`:**
  - Write `NA` in `harness_type_correct`, `corresponding_test_change`, `test_change_nature` and `snapshot_only`.
  - Leave `corrected_harness_type` and `correspondence_confidence` empty.
- **`corrected_harness_type`:** use only `TOOL`, `WORKFLOW_ORCHESTRATION` or `RUNTIME_PROMPT_INSTRUCTION`. Never `NON_HARNESS`, because a change that is not harness at all is `harness_qualifies = NO`.
- **`AMBIGUOUS`:** always pair it with confidence `LOW` and an `ambiguity_reason`.
- **`test_change_nature` with `corresponding_test_change = NO`:**
  - If the only related test edits are mechanical, write `MECHANICAL`.
  - If the changed tests are unrelated to this event, write `NA`.

## 8. Recall sheet (`recall_sheet_blank.csv`)

These PRs were classified as **not** touching harness files. Read the changed non-harness source files and answer:

- `missed_harness`: YES if any of these files really is a TOOL, WORKFLOW or PROMPT artifact under the definitions above, otherwise NO.
- `missed_harness_type` and `missed_files`: fill in when the answer is YES.
