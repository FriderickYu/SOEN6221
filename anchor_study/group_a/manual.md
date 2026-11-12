# Group A Review Manual

Group A has **40 pull requests (PRs), 10 from each repository**. Reviewer A and Reviewer B each review the same 40 PRs independently. The team uses disagreements to improve the detector, the Codebook, and the instructions for LLM annotation.

Before the first round, the organizer gives both reviewers the same draft Codebook. Use it to make the decisions described below.

**!!!** **PLEASE READ THIS CAREFULLY AND BEFORE STARTING YOUR WORK**

* **If `behavior_changed` is No, please leave `reviewed_harness_type` empty, `test_correspondence` to `NA`, `test_added`, `test_modified`, `test_removed` empty, `test_evidence` empty.**

* **If you are quiet certain, one row contains multiple harness type, this is completely fine. Just select one.**
* **I fully understand that, this work may be a little bit challenge. Especially you need to examine source code. You can use AI Agents to assist you to complete this work. Nevertheless, don't only use AI tools to directly complete this work without any interventions.**
  * **Here is a good suggestion. If you want to use AI Agent to assist. First, let AI Agent read all materials, including the proposal, `anchor_study/`, specifically `group_a/`, `CODEBOOK.md`, `manual.md`.**
  * **After AI Agents complete its material reading. You can proceed the annotation process. Checking the PR source code first please, if you don not exactly know what is going on, which is alright. In this step, you can ask AI Agents towards one specific row each time, after the AI Agent gives you answer, you need to check it on PR source code based on the evidence.**
  * **Modifying a tool module does not by itself make a change `TOOL`, and code outside a tool can still be `TOOL`. Use the test in Codebook 3.1: if calling the tool alone with the same input would show the change, choose `TOOL`; if the change happens around or between calls (ordering, filtering or storing results, carrying state, continuing or stopping, handing work to a subagent), choose `WORKFLOW`.**
  * **Model and provider settings (model lists, prices, context limits, provider adapters) are `NO` unless the diff shows they change a harness decision, such as when the agent summarizes or stops. See Codebook 2.1.**
  * **A formatting change counts only when the text reaches the model and the information itself changes. The same information shown differently is `NO`. See Codebook 2.2.**
  * **For `test_added`, `test_modified`, and `test_removed`, compare the PR's base with its final state in Files changed. Edits to mocks, helpers, or setup alone are not "modified". See Codebook 5.1.**
  * **In conclusion, AI agents should serve as assistants rather than decision-makers or operators.**



## 1. Open your review sheet

| File | Who uses it | Purpose |
|---|---|---|
| [group_a_reviewer_a.csv](group_a_reviewer_a.csv) | Reviewer A | Record your independent judgments. |
| [group_a_reviewer_b.csv](group_a_reviewer_b.csv) | Reviewer B | Record your independent judgments. |
| [review_packets/](review_packets/) | Both reviewers | Find the PR and its diff. |
| `group_a_selection.csv` and `organizer/` | Organizer | Track selection, detector results, and evidence checks. |
| `development_pr_exclusions.csv` | Organizer | Keep development and demonstration PRs out of later samples. |

Open your assigned CSV in Excel or another spreadsheet editor and save a working copy. The review ID, repository, PR number, PR link, and packet path are already filled in. Keep these fields as supplied. Complete your sheet independently before comparing answers.

## 2. Open the PR diff

1. Find the first review ID in your sheet. For example, `A001` points to [review_packets/A001.md](review_packets/A001.md), the packet for DeepAgents PR #2429.
2. Open the file in `packet_path` and click **Files changed**. You can also open `pr_url` and choose the **Files changed** tab at the top of the PR.
3. Select a file in the left-hand file tree. In the diff, green lines show additions and red lines show deletions. Expand a folded file or click **Load diff** if GitHub offers it. Use **Conversation** to read the PR description when you need context.
4. Review the code or instructions first, then the test changes in the same PR. If a file or diff is missing, give the organizer the review ID and the missing file path so they can provide archived evidence.

[GitHub Files changed example for A001](https://github.com/langchain-ai/deepagents/pull/2429/files)

## 3. Fill in the review row

**Start with the behavior.** Read the changed code and describe what worked differently before and after the PR. Then check whether any test edit addresses that specific change.

| Field | What to enter |
|---|---|
| `behavior_changed` | `YES` if the evidence shows a change in scope, `NO` if it shows no such change, or `AMBIGUOUS` if the evidence is insufficient. |
| `reviewed_harness_type` | For a confirmed change, use `TOOL` for an agent-callable capability, `WORKFLOW` for task execution flow, or `RUNTIME_PROMPT` for instructions sent to the model. |
| `code_evidence` | The file and function or diff lines that show the behavior change or support your judgment. |
| `test_correspondence` | If behavior is `YES`, use `YES` when a changed test verifies at least one affected behavior, `NO` when complete evidence shows no corresponding test change, or `AMBIGUOUS` when evidence is insufficient. If behavior is `NO` or `AMBIGUOUS`, use `NA`. |
| `test_evidence` | For a corresponding test, give the file and test name or assertion. If evidence is missing, identify the gap in `reason`. |
| `test_added`, `test_modified`, `test_removed` | For correspondence `YES`, mark each applicable operation. A test removed with the behavior it checked can count. |
| `reason` | A short English explanation that connects the code change to the test, or explains why the evidence supports another judgment. |

To assess a snapshot or fixture update, find the executable test that uses it and check what it compares. When a PR has multiple harness types, assess each type separately. The suggested spreadsheet convention is one row per reviewed type with the same `review_item_id`. The organizer confirms this convention with the Codebook before the round starts. For a PR with no qualifying event, keep its original row and record your judgment.

## 4. Worked example

CrewAI PR #6341 is a demonstration case. Its `mysql_search_tool.py` diff shows that `add()` now validates table identifiers before submitting a query. In the same PR, the new test `test_mysql_search_tool_rejects_invalid_table_identifiers` checks that invalid input raises `ValueError` before the underlying call.

| Field | Example entry |
|---|---|
| `behavior_changed` | `YES` |
| `reviewed_harness_type` | `TOOL` |
| `test_correspondence` | `YES` |
| `test_added` / `test_modified` / `test_removed` | `YES` / `NO` / `NO` |
| `code_evidence` | `mysql_search_tool.py`, `add()` and `_quote_mysql_table_name()` |
| `test_evidence` | `test_mysql_search_tool.py`, `test_mysql_search_tool_rejects_invalid_table_identifiers` |
| `reason` | The tool now rejects invalid table identifiers. The added test checks that invalid input raises ValueError before the query is submitted. |

[CrewAI PR #6341 code and test diffs](https://github.com/crewAIInc/crewAI/pull/6341/files)

## 5. Submit and compare results

1. **Reviewers** check that every assigned PR has a judgment and that each `YES` has evidence. Save the completed sheet as a UTF-8 CSV and send it to the organizer.
2. **Organizer** saves both independent sheets before discussion. Match records by review ID, then use the type and code evidence to align multiple events within the same PR.
3. **Team** reviews disagreements about behavior, type, and test correspondence. Record the evidence and the rule or instruction to revise. Recheck the same cases in the next round.
4. **Organizer** freezes the detector, Codebook, and LLM instructions after two consecutive rounds require no further revisions. Keep the development PR exclusion list for formal sampling.
