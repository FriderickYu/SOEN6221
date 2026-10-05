# Annotation guide: human double-labelling

*SOEN 6221 pilot study · assurance co-change in LLM-agent repositories · guide v1.0, matches codebook v1.2*

This guide tells you what each column of the annotation sheet means, which values are allowed, and how to decide them. It is self-contained. [`CODEBOOK.md`](CODEBOOK.md) holds the same rules in short form. If the two ever disagree, this guide wins; tell the team so the codebook can be fixed.

---

## 1. What you are doing and why

Our research question: **when a merged pull request changes how an LLM agent works (its tools, its control flow, or the prompts it sends to the model), does the same PR also change an automated test that checks that change?**

A program has already done two things for you:

1. It found PRs that touch agent "harness" files.
2. It listed which test files changed in the same PR.

What a program cannot do is decide whether a changed test **actually checks** the harness change. An AI model has made a first pass at that judgement. Your labels are used to measure:

- **Agreement between the two human annotators (A vs B).** If two people reading the same diff disagree often, our rules are unclear and must be fixed before the full study.
- **Agreement between humans and the AI first pass.** If it is high, the full study can use AI labels with human spot checks. If it is low, humans must label.

The statistic for both is Cohen's κ. For that number to mean anything, you must label **independently**. See the rules in §2.

---

## 2. Ground rules

1. **Work alone.** Do not look at the other annotator's sheet, and do not discuss specific PRs until both sheets are submitted.
2. **Do not look at the AI labels.** Do not open `annotation/agent_labels/`, `data/pilot_dataset.csv`, or `data/processed/disagreements_*.csv`.
3. **Do not use AI assistants** (ChatGPT, Claude, Copilot…) to decide or phrase labels. We are measuring *human* judgement.
4. **Do not run the tests.** Judge from the diff, the PR title, the PR description and the linked issue.
5. **Do not edit the pre-filled columns.** Do not reorder, add or delete rows, and do not rename the file.
6. **When unsure, use `AMBIGUOUS` and say why.** A forced guess is worse than an honest AMBIGUOUS.

---

## 3. What you receive

| Item | Path | Notes |
|---|---|---|
| Your sheet | `annotation/human/double_label_A.csv` (annotator A) or `double_label_B.csv` (annotator B) | **43 rows = 43 events from 28 PRs**, 7 PRs per repository. Both sheets contain the same rows. |
| Review packets | `annotation/packets/<repo_slug>/PR<number>.md` | One Markdown file per PR. Everything you need is in it (§5). |
| The PR on GitHub | the `pr_url` column | Use it when a packet's diff is truncated or you need the review discussion. |
| Rules in short | `annotation/CODEBOOK.md` | The same rules as this guide, condensed. |

**Time budget:** about 5 minutes per PR on average, so roughly 2.5–3 hours in total. Large PRs can take 10–15 minutes. You do not need to label everything in one sitting.

**Tools:** open the CSV in Excel, LibreOffice or Google Sheets. When saving, choose **CSV UTF-8**, and keep the file name.

---

## 4. Key concepts

### 4.1 Harness change event: the unit you label

One row is one **Harness Change Event**: one PR × one harness type. If PR #1234 changes both a tool and a prompt, the sheet has two rows: `…#1234#TOOL` and `…#1234#RUNTIME_PROMPT_INSTRUCTION`. **Judge each row on its own.** A test that checks the tool change does not automatically make the prompt row YES.

### 4.2 The three harness types

| Type code | Meaning | Typical examples | Not this type |
|---|---|---|---|
| `TOOL` | **What the agent can call, and how a callable capability behaves.** | Tool implementation (terminal, file editor, browser, web search); tool argument schema; tool registry and which tools are exposed; MCP tool wrapping; tool-call execution and argument parsing; the **format of a tool's output** | A tool's *description text* the model reads (that is a prompt, see below) |
| `WORKFLOW_ORCHESTRATION` | **The agent's control flow: what happens next.** | Agent loop and step logic; routing; handoffs; sub-agent delegation; state transitions; stop/termination conditions; retries inside the agent loop; human-in-the-loop interrupts and approvals; context condensation/summarisation; crew/flow execution order | `.github/workflows` (that is CI); LLM-client retries; telemetry |
| `RUNTIME_PROMPT_INSTRUCTION` | **Text the model receives at runtime.** | System prompt; agent instructions; prompt templates (`.j2`, `.md`, `prompts.py`, crewAI `translations/en.json`); planner and router prompts; **tool descriptions and argument descriptions the model reads** (`*_DESCRIPTION` constants, `@tool` docstrings, `Field(description=…)` on a tool's argument schema) | README and docs; developer comments; error messages raised to developers; log text; `Field(description=…)` on configuration models; `AGENTS.md`/`CLAUDE.md` written for the coding assistants that develop the repo |

**Not harness at all:**
- LLM provider adapters;
- telemetry, tracing, logging;
- persistence and session storage;
- REST servers, CLI/TUI;
- configuration and settings;
- skills, plugin and marketplace loading.

### 4.3 Automated test vs test support

| Kind | What it is | Counts as a test change? |
|---|---|---|
| **TEST** | Test code that a test runner collects: `test_*.py`, `*_test.py`, `conftest.py`, `*.test.ts` | **Yes.** These are listed in `test_files`. |
| **TEST_SUPPORT** | Other files under `tests/`: snapshots, golden files, VCR cassettes, fixtures, data files | **No.** Snapshots are recorded separately (`snapshot_only`). |
| **EVAL** | LLM-behaviour evaluations and benchmarks (e.g. OpenHands `tests/integration/tests/*`, DeepAgents `libs/evals/**`) | **No.** Out of scope for this labelling. |

### 4.4 Candidate vs corresponding

- **Candidate co-change** means the PR changed at least one TEST file. The program computed this for you (`candidate_cochange`).
- **Corresponding test change** means a changed or added test **checks the same behaviour, feature or requirement** that this event's harness change affects. This is what you judge.

**The key test: "If this harness change were reverted, would the changed or added test fail or become meaningless?"** If yes, the test corresponds.

---

## 5. Reading a review packet

Each packet `PR<number>.md` has these sections, in this order:

| Section | What it gives you | How to use it |
|---|---|---|
| Header | PR URL, merge commit SHA, author, labels, closing references (linked issues) | Linked issues often state the intended behaviour. |
| **Title** and **PR description** | The author's own explanation | Read first. It tells you the *intent*, e.g. "pure refactor, no behaviour change", which is decisive for `harness_qualifies`. |
| **Changed files (rule-based roles)** | Every non-excluded file, with status (A added / M modified / D deleted / R renamed), lines +/−, the role the rules assigned (`TOOL`, `WORKFLOW_ORCHESTRATION`, `RUNTIME_PROMPT_INSTRUCTION`, `TEST`, `TEST_SUPPORT`, `EVAL`, `NON_HARNESS`, `SKILL`) and the inline-prompt detector result | Gives the overview. **Roles are machine guesses.** Your job includes correcting them. Docs, CI and lockfiles are collapsed into one "EXCLUDED files" line. |
| **Events to label** | The event IDs of this PR with their harness files | These match the rows of your sheet. |
| Inline-prompt detector hits | For source files where the program thinks prompt text changed: the method (`REGEX`, `AST`, `BOTH`) and a sample string | Check whether that string is **really sent to the model**. False positives are common. |
| **Diffs** | Harness files first (tool → workflow → prompt), then TEST files, then TEST_SUPPORT (short) | Long diffs are truncated (`... [truncated: N more diff lines]`). Open the PR on GitHub → *Files changed* when you need the rest. |

---

## 6. Column reference

### 6.1 Pre-filled columns (read only)

| Column | Meaning | Example |
|---|---|---|
| `event_id` | Unique event ID: `<repo_slug>#<pr_number>#<harness_type_auto>` | `OpenHands_software-agent-sdk#3697#TOOL` |
| `repo` | GitHub repository | `OpenHands/software-agent-sdk` |
| `pr_number` | Pull request number. All rows with the same number are the same PR (one packet). | `3697` |
| `pr_url` | Link to the PR on GitHub | |
| `harness_type_auto` | The harness type the **program** assigned to this event. It may be wrong; you check it in `harness_type_correct`. | `TOOL` |
| `harness_files` | The files that make up this event, separated by `;` | `openhands-tools/.../workflow/definition.py` |
| `test_files` | All TEST files changed in this PR, separated by `;`. Empty means no test code changed. This is the same list for every event of the PR; *you* decide which of them (if any) correspond to *this* event. | `tests/tools/workflow/test_workflow_tool.py` |
| `candidate_cochange` | `True` if `test_files` is non-empty | `True` |
| `annotator` | Your annotator ID (`A` or `B`). Leave as is. | `A` |

### 6.2 Columns you fill

Write values **exactly** as listed: upper case, no spaces, no quotes. "Leave empty" means an empty cell. `NA` is a real value, written as the two letters `NA`.

#### `harness_qualifies`: is this a real, behavioural harness change?

| Value | When |
|---|---|
| `YES` | At least one of the event's files has a change that **alters how the agent works at runtime**, as a tool, workflow or prompt (any of the three types, not necessarily the auto type). |
| `NO` | None of the event's changes alters agent behaviour. |

Typical `NO` cases:
- **Cosmetic changes:** formatting, comments, docstrings that are not sent to the model, type hints, renames, moved imports.
- **No behaviour change by the PR's own account:** e.g. "pure refactor, output byte-identical", or deleting dead code that nothing calls.
- **Version bumps:** e.g. bumping a deprecation deadline.
- **The changed hunk is not harness**, even though the file is labelled harness. Examples: telemetry, tracing, usage counters, session storage, HTTP headers, secret decryption or other config plumbing, UI/stream events.
- **Inline-prompt false positives:** the "prompt" string is not model-facing (a developer error message, log text, `Field(description=)` on a config model), or prompt text was moved into a constant with the wording unchanged.
- **Duplicate events:** the event's only change is description text that is already covered by a separate `RUNTIME_PROMPT_INSTRUCTION` row of the same PR (see §8, rule 3).

**If `NO`:** set `harness_type_correct`, `corresponding_test_change`, `test_change_nature` and `snapshot_only` to `NA`. Leave `corrected_harness_type` and `correspondence_confidence` empty. Still fill in `rationale` and (on the PR's first row) `minutes_spent`.

#### `harness_type_correct`: is `harness_type_auto` right?

| Value | When |
|---|---|
| `YES` | The behavioural change in this event's files is of the auto type. |
| `NO` | The behavioural change belongs to a different harness type. You must then fill `corrected_harness_type`. |
| `NA` | `harness_qualifies = NO` |

Judge the **changed hunks**, not the file name. For example, a change in `agent.py` (auto: WORKFLOW) that only alters how tool-call arguments are parsed is `TOOL`.

#### `corrected_harness_type`

Fill only if `harness_type_correct = NO`. The value is one of `TOOL`, `WORKFLOW_ORCHESTRATION`, `RUNTIME_PROMPT_INSTRUCTION`. Otherwise leave empty.

Do not write `NON_HARNESS` here. If the change is not harness at all, that is `harness_qualifies = NO`.

#### `corresponding_test_change`: the core label

| Value | When |
|---|---|
| `YES` | At least one changed or added test **checks this event's behaviour**. Apply the revert test from §4.4. Also YES when a feature is deleted together with its tests (`REMOVED_TEST`). |
| `NO` | Test files changed, but none checks this event's behaviour. Typical cases: tests of another component or another event of the same PR; **mechanical** edits that only keep tests compiling (renamed imports, a new constructor argument, swapped mocks); a test that never executes the changed code. |
| `AMBIGUOUS` | After reading the diff, the description and (if needed) the PR on GitHub, you still cannot decide. You must fill `ambiguity_reason`. |
| `NA` | `candidate_cochange = False` (no test code changed), or `harness_qualifies = NO`. |

Notes:
- If you believe a real test change was missed by the program (e.g. a test file shown as TEST_SUPPORT), judge with it and explain in `rationale`.
- **Snapshots do not count as test code.** Answer this column from test code (`.py`/`.ts` test files) only, and record the snapshot in `snapshot_only`.
- **Prompt tests that check presence only.** If a test checks that a prompt or constant is present (e.g. `assert NOTE in result`, or frontmatter-only checks) but not its content, answer `YES` with `MEDIUM` confidence and `ambiguity_reason = PROMPT_SEMANTICS`.
- One test may correspond to several events of the same PR (e.g. it checks both the new tool and its new description). Then each of those rows is YES.

#### `correspondence_confidence`

| Value | When |
|---|---|
| `HIGH` | A test name or assertion clearly targets the changed behaviour. |
| `MEDIUM` | Plausible but indirect: an integration test that exercises the path, presence-only prompt checks, or a large PR where you checked only part. |
| `LOW` | Mostly a guess. Always use `LOW` with `AMBIGUOUS`. |
| *(empty)* | `corresponding_test_change = NA` |

#### `test_change_nature`: what kind of test change is it?

| Value | When |
|---|---|
| `NEW_TEST` | New test functions or files were added for this change (dominant case). |
| `EXTENDED_TEST` | Existing tests were modified to assert the new behaviour. |
| `REMOVED_TEST` | Tests were deleted together with the harness feature. |
| `MECHANICAL` | The only test edits related to this event just keep tests running (signatures, renames, fixture plumbing). This usually goes with `corresponding_test_change = NO`. |
| `NA` | No test change, the event does not qualify, or the changed tests are unrelated to this event (NO without a mechanical link). |

With `YES`, describe the **corresponding** tests. If both new and extended tests correspond, pick the one that carries most of the checking.

#### `snapshot_only`

| Value | When |
|---|---|
| `YES` | A TEST_SUPPORT file (snapshot, golden file, cassette) was regenerated in a way that **pins this event's change** (e.g. the system-prompt snapshot now contains the new prompt text), **and** no test code checks the change. |
| `NO` | No such snapshot, or test code also checks the change. |
| `NA` | `harness_qualifies = NO` |

This column records "assured only by a snapshot". It does not change `corresponding_test_change`, which is about test code.

#### `ambiguity_reason`

Required when `corresponding_test_change = AMBIGUOUS`. Optional for a YES or NO that was hard to call. Use one or more codes, separated by `;` (e.g. `LARGE_PR;PROMPT_SEMANTICS`):

| Code | Meaning |
|---|---|
| `LARGE_PR` | The diff is too big to trace with confidence. |
| `MULTI_COMPONENT` | Several components changed and it is unclear which test checks which. |
| `INDIRECT_TEST` | The test reaches the behaviour only through a higher-level entry point. |
| `PROMPT_SEMANTICS` | The test pins a prompt's presence or wording, but not its meaning. |
| `MISSING_CONTEXT` | The description is empty and the intent cannot be inferred. |
| `OTHER` | Anything else; explain in `rationale`. |

#### `rationale` (required on every row)

One or two sentences. Name the evidence: the test function or file, the assertion, or the reason the change does not qualify.

> Good: "New test `test_executor_expands_secrets_in_action_data` asserts the MCP tool expands `$SECRET` refs, which is exactly the changed executor code."
>
> Bad: "tests changed" / "looks fine".

#### `minutes_spent`

Whole minutes you spent on the **PR**, including reading the packet and opening GitHub. Write it **only on the first row of each PR** and leave it empty on the PR's other rows.

---

## 7. Step-by-step procedure

For each PR (group the sheet rows by `pr_number`):

```
1. Open annotation/packets/<repo_slug>/PR<number>.md and note the start time.
2. Read Title + PR description            -> what was the intent?
3. Skim "Changed files" and "Events to label"
4. For EACH row (event) of this PR:
   a. Read the diff of this event's harness_files.
      Q1  Does any hunk change how the agent works at runtime?
            no  -> harness_qualifies = NO, fill the NA columns, write rationale, next row
            yes -> harness_qualifies = YES
      Q2  Is the behavioural change of type harness_type_auto?
            -> harness_type_correct (+ corrected_harness_type)
   b. If candidate_cochange = False -> corresponding_test_change = NA,
         test_change_nature = NA, decide snapshot_only, write rationale, next row.
   c. Read the TEST diffs.
      Q3  Revert test: would a changed/added test fail or become meaningless
          without this harness change?
            yes -> YES      only mechanical/unrelated -> NO      can't tell -> AMBIGUOUS
      Q4  correspondence_confidence     Q5  test_change_nature
      Q6  snapshot_only                 Q7  ambiguity_reason (if needed)
   d. Write the rationale.
5. Diff truncated or unclear? Open pr_url -> "Files changed" (and linked issue).
6. Write minutes_spent on the PR's first row.
```

---

## 8. Decision rules for frequent edge cases

1. **Large mixed files:** label by the changed hunk, not by the file name. Files like `agent.py`, `run_loop.py`, `local_conversation.py`, `acp_agent.py`, crewAI `agent_utils.py` and `crew_agent_executor.py` mix tool, workflow, telemetry and storage code. Only the hunks that change tool, control-flow or prompt behaviour qualify.
2. **Tool description vs tool behaviour:** text the model reads about a tool (descriptions, argument descriptions, `@tool` docstrings) is `RUNTIME_PROMPT_INSTRUCTION`. What the tool does and what it returns is `TOOL`. A hint appended to a tool's **output** ("no matches; try a broader pattern") is `TOOL`, because it is the tool's output format.
3. **Description-only edits in a TOOL or WORKFLOW row:** if the row's only change is description text, set `harness_type_correct = NO` and correct it to `RUNTIME_PROMPT_INSTRUCTION`. If the same PR already has a separate `RUNTIME_PROMPT_INSTRUCTION` row covering that text, set this row to `harness_qualifies = NO` (duplicate) and label the prompt row instead.
4. **Stream, UI or telemetry events emitted from workflow code:** these count as NON_HARNESS (`harness_qualifies = NO`), unless the change also alters a branch, an approval or stop decision, a retry, or a state transition.
5. **Auxiliary LLM calls:** conversation-title generation and commit-message helpers are NON_HARNESS. A router, classifier or planner prompt that decides what the agent does next is `RUNTIME_PROMPT_INSTRUCTION`.
6. **Skills, plugins and marketplaces:** loading these is NON_HARNESS, unless the change alters which tools are exposed (then it is `TOOL`).
7. **Checkpoints and persistence:** saving and restoring state is NON_HARNESS. Logic that decides what the agent executes after a restore (e.g. skipping completed tasks) is `WORKFLOW_ORCHESTRATION`.
8. **Whole feature deleted together with its tests:** `YES` + `REMOVED_TEST`.
9. **Refactors the PR says preserve behaviour** (e.g. swapping a serialisation API with identical output): `harness_qualifies = NO`.
10. **A test that builds its inputs by hand and never runs the changed code:** `NO`.

---

## 9. Worked examples

These PRs are from the pilot sample but **not** in your sheet. The labels shown are the reference decisions under this guide.

Examples 8 and 9 were labelled differently in the AI first pass, which used codebook v1.0: #4570 as AMBIGUOUS, and #5009 as a qualifying prompt-type event pinned only by a snapshot. The decisions below apply the v1.1 rules (presence-only prompt tests → YES/MEDIUM; duplicate description-only rows → NO). They show exactly what those rules change.

| # | Event | Situation | Labels |
|---|---|---|---|
| 1 | OpenHands #3278, `TOOL` | The MCP tool executor now expands `$SECRET` references in tool arguments and masks secrets in the output. A new file `test_mcp_secret_expansion.py` has `test_executor_expands_secrets_in_action_data` and masking tests. | qualifies `YES` · type_correct `YES` · corresponding `YES` · `HIGH` · `NEW_TEST` · snapshot `NO` |
| 2 | OpenHands #2807, `RUNTIME_PROMPT_INSTRUCTION` | The terminal tool's description (read by the model) now lists the special keys it supports. The changed test `test_send_keys.py` checks key parsing, not the description text. | qualifies `YES` · type_correct `YES` · corresponding `NO` · `HIGH` · nature `NA` · snapshot `NO` · rationale: "description text is never asserted; test covers key dispatch only" |
| 3 | OpenHands #2633, `WORKFLOW_ORCHESTRATION` | The `agent.py` hunk stops removing a real `summary` argument when parsing tool calls. That is tool-call execution, not control flow. New tests `test_extract_summary_preserves_mcp_tool_summary_param` and others target it. | qualifies `YES` · type_correct `NO` → corrected `TOOL` · corresponding `YES` · `HIGH` · `NEW_TEST` · snapshot `NO` |
| 4 | OpenHands #3456, `TOOL` | Deletes `ToolDefinition.acall`, which the PR says is dead code that nothing calls. | qualifies `NO` · type_correct `NA` · corresponding `NA` · nature `NA` · snapshot `NA` · rationale: "dead code removal, no runtime behaviour change" |
| 5 | OpenHands #3825, `RUNTIME_PROMPT_INSTRUCTION` | The inline detector flagged `Field(description=…)` on a **configuration** field (`registered_marketplaces`). The model never sees it. | qualifies `NO` · the rest `NA` · rationale: "config-model field description, not model-facing" |
| 6 | crewAI #5241, `WORKFLOW_ORCHESTRATION` | Adds checkpoint resume that skips completed tasks. The test edits only swap mocks for real objects in executor tests; there is no test of resume or skipping. | qualifies `YES` · type_correct `YES` · corresponding `NO` · `MEDIUM` · `MECHANICAL` · snapshot `NO` |
| 7 | DeepAgents #3387, `TOOL` | The whole REPL tool package is deleted, and its tests (`test_interpreter.py`, end-to-end tests) are deleted with it. | qualifies `YES` · type_correct `YES` · corresponding `YES` · `HIGH` · `REMOVED_TEST` · snapshot `NO` |
| 8 | DeepAgents #4570, `RUNTIME_PROMPT_INSTRUCTION` | A grep truncation note (read by the model) is reworded. The test asserts that `GREP_TRUNCATION_NOTE` appears in capped results (presence via the constant, not the wording). | qualifies `YES` · type_correct `YES` · corresponding `YES` · `MEDIUM` · `EXTENDED_TEST` · snapshot `NO` · ambiguity `PROMPT_SEMANTICS` |
| 9 | DeepAgents #5009, `WORKFLOW_ORCHESTRATION` | `subagents.py` only trims the task tool's **description** text. The PR also has a separate prompt row covering the description edits. | qualifies `NO` (duplicate, rule 3) · the rest `NA` · rationale: "description-only edit, labelled on the PR's prompt row" |

---

## 10. Checklist before you submit

- [ ] Every row has `harness_qualifies` and `rationale`.
- [ ] `harness_qualifies = NO` rows have `NA` in `harness_type_correct`, `corresponding_test_change`, `test_change_nature` and `snapshot_only`, and empty `corrected_harness_type` and `correspondence_confidence`.
- [ ] `harness_type_correct = NO` rows have a `corrected_harness_type`.
- [ ] `candidate_cochange = False` rows have `corresponding_test_change = NA`, unless you found a missed test and explained it.
- [ ] `YES` and `NO` rows have a confidence. `AMBIGUOUS` rows have `LOW` and an `ambiguity_reason`.
- [ ] Every PR has `minutes_spent` on its first row only.
- [ ] Values use the exact codes (no lower case, no `N/A`, no trailing spaces).
- [ ] The file was saved as CSV UTF-8 under its original name, with no rows added, removed or reordered.

Then tell the coordinator you are done. Do not share your file with the other annotator.

---

## 11. What happens after you submit

1. The coordinator runs `python scripts/08_agreement.py score`. It reports, for `harness_qualifies`, the final harness type and `corresponding_test_change`:
   - percentage agreement and Cohen's κ for **A vs B**, **A vs AI** and **B vs AI**;
   - the disagreements, written to `data/processed/disagreements_*.csv`.
2. **How to read κ:**

   | κ | Reading | Consequence |
   |---|---|---|
   | ≤ 0.20 | slight | |
   | 0.21–0.40 | fair | |
   | 0.41–0.60 | moderate | Below target: we revise the rules before the full study |
   | 0.61–0.80 | substantial | Our target |
   | > 0.80 | almost perfect | |

3. **Adjudication:** A and B meet, go through each disagreement, and agree on a final label. Any rule that caused a disagreement is written into the codebook and this guide (with a new version number).

---

## Appendix: recall sheet (optional task)

`annotation/recall_sheet_blank.csv` lists 32 PRs that the rules classified as **not** touching any harness file. The packets are in `annotation/recall/<repo_slug>/PR<number>.md`. The task checks whether the rules missed harness changes.

| Column | Pre-filled? | Meaning / values |
|---|---|---|
| `repo`, `pr_number`, `pr_url`, `subject` | yes | PR identity and title |
| `annotator` | fill | your ID |
| `missed_harness` | fill | `YES` if any changed source file actually changes tool, workflow or prompt behaviour (§4.2); otherwise `NO` |
| `missed_harness_type` | fill if YES | `TOOL` / `WORKFLOW_ORCHESTRATION` / `RUNTIME_PROMPT_INSTRUCTION` |
| `missed_files` | fill if YES | the file path(s), separated by `;` |
| `rationale` | fill | one sentence |
