# Pilot study report: assurance co-change in open-source LLM-agent harnesses

*SOEN 6221 · feasibility pilot · data window 2026-04-01 to 2026-09-30 · mined 2026-10-02*

**Bottom line: the study is feasible, with two changes to the design.**

- Across the four repositories we could detect harness changes, classify them into Tool, Workflow and Prompt, find the automated tests that changed with them, and judge whether those tests correspond. We did this at a cost of about 5 minutes per PR, and only about 1% of the candidate judgements ended up ambiguous.
- **Change 1: report the validated rate, not the same-PR rate.** Same-PR test co-occurrence ("candidate co-change") is about 91% for harness PRs, and practically the same for non-harness PRs (90%). On its own it tells us nothing.
- **Change 2: filter out non-behavioural edits before counting.** About one in three events the path rules flag are not behavioural harness changes. Behavioural here means the edit changes how the agent works.
- After semantic validation, a clear difference shows up:

  | Harness type | Changes accompanied by a corresponding test |
  |---|---|
  | Tool | **98%** |
  | Workflow | **91%** |
  | Runtime prompts | **64%** |

  The difference is significant (χ²=17.6, p<0.001) even at pilot sample size.

> **Status of the labels.** All correspondence labels in this report come from an **LLM first-pass annotator** that followed `annotation/CODEBOOK.md`. Two team members still need to double-label the blind 28-PR subset in `annotation/human/` (brief §28) before any of these numbers are used as findings. Treat them as *feasibility evidence*, not as results.

## Contents

1. [What was done](#1-what-was-done)
2. [Repository feasibility (Output 1)](#2-repository-feasibility-output-1)
3. [Can harness changes and tests be detected? (Output 2 summary)](#3-can-harness-changes-and-tests-be-detected)
4. [Manual review of the pilot sample (Output 4)](#4-manual-review-of-the-pilot-sample-output-4)
5. [Answers to the pilot questions Q1–Q7](#5-answers-to-the-pilot-questions-q1q7)
6. [Repository recommendation (Output 5)](#6-repository-recommendation-output-5)
7. [Recommended adjustments for the full study](#7-recommended-adjustments-for-the-full-study)
8. [Threats to validity](#8-threats-to-validity)
9. [Artifacts](#9-artifacts)

---

## 1. What was done

![PR funnel: where merged PRs drop out](figures/fig1_pr_funnel.png)

| Step | Method | Scale |
|---|---|---|
| Repository audit | Git plumbing on full local clones. One structure audit per repository: default branch, package roots, where tests, tools, workflow and prompts live, merge convention. | 4 repos (+ pydantic-ai history mined as a backup) |
| History mining | First-parent history of `main`, 2026-04-01 to 2026-09-30. Each main-line commit is one merged PR (all four repos squash- or rebase-merge). PR numbers come from commit subjects. The GitHub API (`merge_commit_sha`) recovers missing numbers and confirms merged status. | 5,832 commits → **5,832 PR-mapped, 5,700 verified merged** |
| Classification | Per-repo path rules plus two inline-prompt detectors (diff-line regex, and an AST comparison of prompt-bearing strings). PR filters drop dependency bumps, releases, reverts, housekeeping bots and direct pushes. | **1,417 qualifying PRs → 1,789 Harness Change Events** |
| Sampling | Stratified at event level, 25 PRs per repo. Up to 7 PRs with a prompt event, then 8 with a tool event, then workflow. All events of a sampled PR are labelled. Seed 6221. Plus 8 non-harness PRs per repo to check recall. | **100 PRs / 155 events**, + 32 recall PRs |
| Context | PR title, description, labels and closing references from the GitHub REST API, plus diffs from the local clone, assembled into one review packet per PR. | 132 packets |
| Annotation | Codebook v1.1 (`annotation/CODEBOOK.md`). LLM first pass per repo. Blind double-label sheets prepared for humans. | 155 events labelled |

The unit of analysis is the **Harness Change Event = (PR, harness type)**, following brief §25. A PR that changes a tool and a prompt is two events, and each one is judged on its own. Judging them separately mattered in practice: in several PRs the tool test did **not** cover the prompt change in the same PR (e.g. DeepAgents #5009).

---

## 2. Repository feasibility (Output 1)

**Table 1 – Repository feasibility (automatic detection, full 6-month window)**

| Repo | Merged PRs | Qualifying harness PRs | PRs/month | Tool events | Workflow events | Prompt events | Candidate co-change | Non-harness baseline† | Detection difficulty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| OpenHands SDK | 1,132 | 320 | 53 | 104 | 229 | 71 | 92.6% | 91.1% | Medium |
| DeepAgents | 2,792 | 521 | 87 | 216 | 369 | 128 | 90.3% | 90.1% | Medium |
| OpenAI Agents | 1,151 | 337 | 56 | 155 | 215 | **6** | 94.9% | 94.6% | Low (but prompt-poor) |
| CrewAI | 757 | 239 | 40 | 69 | 187 | 40 | 84.8% | 79.3% | High |
| **Total** | **5,832** | **1,417** | | **544** | **1,000** | **245** | **90.9%** | **90.2%** | |

† Share of PRs that change non-harness source code (and no harness file) and also change a test. This is the "testing culture" baseline.

Notes on the table:

- **Detection difficulty** is our own rating. It combines four things: precision of the path rules (Table 4), how many large mixed-role files the repo has, how inline prompts are, and how messy the PR mapping is.
- **CrewAI's PR mapping.** 236 of its 757 main-line commits are rebase-merged single-commit PRs that lost the `(#N)` subject suffix. They were recovered through the API.
- **OpenAI Agents' direct pushes.** 130 commits carry no PR number. The API confirmed they are maintainer direct pushes (docs, chores and CI), not PRs.

**Figure 2 – Events per repository and type.** Workflow dominates everywhere. The prompt category is thin in OpenAI Agents.

![Events by type](figures/fig2_events_by_type.png)

**Figure 3 – Candidate co-change vs. the non-harness baseline.** The two are statistically indistinguishable in every repo. All four projects have strong "every PR has tests" cultures (OpenHands and DeepAgents enforce it in `AGENTS.md`, and many PRs there are agent-authored). Same-PR co-occurrence therefore measures project culture, not assurance of harness changes.

![Candidate rate vs baseline](figures/fig3_candidate_rate_vs_baseline.png)

**Figure 5 – Monthly volume.** Every repo yields harness events every month. Volume is uneven (e.g. OpenAI Agents peaks in 2026-08), so the full study should sample per repo rather than pool raw months.

![Monthly events](figures/fig5_monthly_events.png)

---

## 3. Can harness changes and tests be detected?

The full per-repository rules are in [`DETECTION_RULES.md`](DETECTION_RULES.md); the machine-readable versions are in `config/rules/*.json`.

### 3.1 Automated tests: easy

In all four repos, tests are identifiable by path:
- `tests/**/test_*.py`
- `*_test.py` (crewai-tools)
- `conftest.py`
- `libs/*/tests/{unit_tests,integration_tests}` (DeepAgents)
- `integration_tests/` (OpenAI Agents)

No annotator reported a mis-detected test file. Two refinements were needed:

1. **Some files under `tests/` are not tests.** Snapshot, golden and cassette files are **test support**, recorded as a separate flag (`snapshot_changed`). LLM-behaviour evals that live inside `tests/` (OpenHands `tests/integration/tests/*`, DeepAgents `libs/evals/tests/evals`) are **EVAL**, not tests.
2. **Some test files test repo tooling, not the agent system.** Tests of CI, release scripts or examples are excluded so they don't inflate co-change counts.

### 3.2 Harness detection works, but over-includes

**Figure 8** shows the precision of the automatic detection, measured on the pilot sample. Here "precise" means the event really is a behavioural harness change of some type.

![Detection precision](figures/fig8_detection_precision.png)

**Table 4 – How often an automatically detected event is a real harness change**

| | Tool | Workflow | Prompt | All |
|---|---:|---:|---:|---:|
| Precision (event qualifies) | 74.5% (38/51) | 67.7% (44/65) | 61.5% (24/39) | **68.4%** (106/155; CI 61–75%) |
| Type correct, given it qualifies | 94.7% | 75.0% | 100% | |
| By repo | OpenHands 65% · DeepAgents 73% · OpenAI Agents 79% · CrewAI 58% | | | |

Why 49 of 155 detected events did not qualify:

- **Cosmetic or behaviour-preserving edits.** Docstring or comment-only changes, renames, import moves, constant extraction with unchanged text, and mass "drop comments" refactors.
- **Non-harness hunks inside large mixed-role files.** For example, telemetry or usage counting in `run_loop.py`, session storage in `session_persistence.py`, tracing spans in `local_conversation.py`, and HTTP headers in `acp_agent.py`.
- **Inline-prompt false positives.** Mostly `Field(description=…)` on configuration models, and error-message strings.
- **Type errors.** These are mostly WORKFLOW→TOOL. `agent.py` and executor files often carry tool-exposure or tool-output hunks.

**Recall is high.** Only 1 of 32 non-harness PRs actually contained a harness change: 3.1%, CI 0.6–15.7%. The miss was crewAI #5410, a tool-argument schema sanitizer inside `utilities/`.

**Implication.** Path rules find harness changes, but they cannot tell a behavioural change from an incidental edit. This filtering step is the one that most needs manual or hunk-level work (§7).

### 3.3 Prompts: detectable, but mostly *inside source code*

**Figure 4** shows how prompt events were detected. Only a minority come from standalone prompt files (`.md`, `.j2`, `prompts.py`, crewAI `translations/en.json`). Most are prompt strings embedded in Python: `*_SYSTEM_PROMPT`, `*_TOOL_DESCRIPTION`, `Field(description=…)` on tool schemas, and `@tool` docstrings.

![Prompt detection](figures/fig4_prompt_detection.png)

- **The regex detector.** It looks at changed lines such as `SYSTEM_PROMPT =`. It misses edits in the middle of a multi-line prompt string, and it fires on `description=` in config models (precision 53%, 9/17).
- **The AST detector, v1.** We first compared every string literal of 4 or more words before and after each commit. That gave about 30% precision.
- **The AST detector, v2.** We restricted the comparison to prompt-bearing positions: assignments to prompt-named variables, prompt-like keyword arguments, and `@tool` docstrings. Precision rose to about 64% (7/11) on AST-only hits.

  It still misses some real prompt text, e.g. the OpenAI `runtime_agent_preparation._filesystem_instructions` fallback text and a crewAI `agent_utils` fallback message.

---

## 4. Manual review of the pilot sample (Output 4)

**Table 5 – Manual review summary (155 events / 100 PRs)**

| | Count |
|---|---:|
| Events labelled | 155 |
| Qualifying harness events | 106 |
| … whose PR changed ≥1 test (candidate co-change) | 105 |
| … **validated corresponding test change (YES)** | **92** (86.8% of qualifying; CI 79–92%) |
| … test changed but unrelated or mechanical (NO) | 12 |
| … AMBIGUOUS | **1** (1.0% of candidates; CI 0.2–5.2%) |
| … no test change at all (NA) | 1 |
| Confidence of YES/NO calls | 92 HIGH · 12 MEDIUM · 0 LOW |
| Effort per PR (codebook grades) | 44 EASY (<3 min) · 40 MEDIUM (3–8 min) · 16 HARD (>8 min) → **≈ 4.7 min/PR on average** |

**Figure 6 and Figure 7 – Validated co-change differs by harness type, while candidate co-change does not.**

![Label composition](figures/fig6_label_composition.png)

![Candidate vs validated](figures/fig7_candidate_vs_validated.png)

**Table 6 – Validated co-change rate by harness type (qualifying events, 95% Wilson CI)**

| Harness type | n | Candidate | Validated YES | Rate | 95% CI |
|---|---:|---:|---:|---:|---|
| Tool | 45 | 45 | 44 | **97.8%** | 88.4–99.6% |
| Workflow / orchestration | 33 | 32 | 30 | **90.9%** | 76.4–96.9% |
| Runtime prompt / instruction | 28 | 28 | 18 | **64.3%** | 45.8–79.3% |

Significance tests (exploratory, pooled across repos):
- Across all three types: χ²(2) = 17.6, p = 0.00015.
- Tool vs Prompt: Fisher p = 0.0002.
- Workflow vs Prompt: Fisher p = 0.014.
- Tool vs Workflow: p = 0.31 (not significant).

The prompt rate is lowest in every repository:

| Repo | Prompt validated rate |
|---|---|
| OpenHands | 4/6 |
| DeepAgents | 9/14 |
| OpenAI Agents | 4/5 |
| CrewAI | 1/3 |

Per-repo tables: `data/processed/table_manual_rates.csv`.

### What the "NO" cases look like

**Prompt NOs (9 of the 28 qualifying prompt events).** In 6 of the 9, the change was a **tool description or argument description the model reads**, and no test asserted the new text. Examples: OpenHands #3697 and #2807; OpenAI Agents #4417; crewAI #6692; DeepAgents #5009 and #6129. The other three were subagent and task prompt edits with no assertion (DeepAgents #3406, #4066; crewAI #6131).

**Tool and workflow NOs (3 cases).**
- A hook test that builds the context by hand and never runs the changed code (crewAI #5342).
- Checkpoint/restore logic whose tests were only mechanically updated (crewAI #5241, #5387).

### Prompt assurance is mostly "presence" checks and snapshots

- **Presence checks.** `PROMPT_SEMANTICS` was the most frequent ambiguity note on prompt events (10 events). The tests check that a prompt constant is present (`assert NOTE in result`), or compare the whole prompt against a snapshot. They do not check what the prompt is supposed to make the agent do.
- **Snapshots.** 25% of all prompt events change a snapshot or golden file, compared with 7% of tool events and 4% of workflow events (population figures). Among qualifying prompt events in the sample, the figure is 12 of 28. OpenHands and DeepAgents pin the full system prompt byte-for-byte in `tests/**/snapshots/`.

### RQ3: kind of test change (Figure 9)

![Test change nature](figures/fig9_test_change_nature.png)

- **Most accompanying test changes are new tests:** 79% of candidate events. Extended tests are next (8%), followed by mechanical updates (2%) and removed tests (2%).
- **Test scope:** 73 corresponding tests were unit tests and 19 were integration tests, almost all of them for workflow changes. **No end-to-end tests were observed.**
- **Classification method:** the scope was inferred from the directory (`unit_tests/`, `integration_tests/`) and from the test body. Directory hints exist only in DeepAgents and OpenAI Agents, so for the other repos scope must be judged by reading the test.

### Most common ambiguity and difficulty patterns

| Pattern | Events | Typical case |
|---|---:|---|
| LARGE_PR | 15 | "Sandbox Agents" (OpenAI #2889, 100+ test files), crewAI conversational flows #5896 |
| OTHER (definition boundary) | 13 | Checkpoint/persistence vs workflow state; skills that inject system text; locks and cancellation in tool dispatch |
| PROMPT_SEMANTICS | 10 | The test pins that a prompt is present, not what it means |
| MULTI_COMPONENT | 6 | Several tools and prompts in one PR |
| INDIRECT_TEST | 1 | Behaviour exercised only through a higher-level entry point |

### Can correspondence be automated?

We tried a simple heuristic: "a changed test path mentions the harness file or package name." Against the manual YES/NO labels it scored precision 0.89, recall 0.70 and accuracy 0.65. That is *worse* than always answering YES, because 88% of candidate events are YES. **Correspondence still needs reading the diff.** The two cheap automatic filters behave like this:

- The AST "cosmetic-only" flag is precise (3/3) but catches only 3 of the 34 non-qualifying tool and workflow events.
- The inline-prompt detectors help, but they need a manual check.

---

## 5. Answers to the pilot questions Q1–Q7

| # | Question (brief §16) | Answer | Evidence |
|---|---|---|---|
| Q1 | Enough harness-changing merged PRs? | **Yes.** 40–87 qualifying PRs per month per repo, 1,417 in 6 months. Even after the ~68% precision correction, there are about 1,200 genuine harness events. | Table 1 |
| Q2 | Can Tools / Workflow / Prompts be identified reliably? | **Mostly.** Tools: yes (74.5% qualify, 95% typed correctly). Workflow: the definition is too broad at file level (68% qualify, 75% typed correctly). Prompts: detectable, but mostly inline (62% qualify). No event needed an UNKNOWN type; the noise is "not a behavioural change", not "unknown type". | Table 4, Fig. 8 |
| Q3 | Can automated tests be identified? | **Yes**, by path in all four repos. Snapshots and cassettes need their own label, and evals inside `tests/` must be separated out. | §3.1 |
| Q4 | Do harness and test changes co-occur in the same PR? | **Almost always** (91%), but just as often in non-harness PRs (90%). Co-occurrence alone is uninformative. | Fig. 3 |
| Q5 | Is the manual correspondence cost acceptable? | **Yes.** About 4.7 min per PR. Only 1% of candidates ended AMBIGUOUS, and 88% of YES/NO calls had HIGH confidence. 16% of PRs are "HARD" (large or multi-component). Expect roughly 8 hours per annotator per 100 PRs. | Table 5 |
| Q6 | Enough data in the prompt category? | **Yes in 3 of 4 repos:** OpenHands (~12 prompt events/month), DeepAgents (~21/month), crewAI (~7/month). **No in OpenAI Agents** (6 in 6 months), because that framework's prompts are user-supplied. Its low prompt test rate is a *result* (brief §29), not a reason to drop the category. | Table 1, Table 6 |
| Q7 | Add evaluation cases to the assurance scope? | **Not as a primary artifact.** Eval artifacts change in only 34 of 1,417 harness PRs (2.4%), nearly all in DeepAgents (22) and OpenHands (6). Their form differs per repo (pytest-collected LLM evals, an external benchmarks repo, product features), and they are absent in OpenAI Agents and crewAI. Keep them as an observational variable and a discussion point. | Table 1 |

**Decision tree (brief §34):** keep Tools, keep Workflow (tighter definition), keep Prompts (better inline detection), adopt Automated Tests, use Automated Tests only.

**Success criteria (brief §33):**

| Criterion | Met? |
|---|---|
| Data availability | ✅ |
| Classification feasibility | ✅ (with the qualifying filter) |
| Test detection | ✅ |
| Human effort | ✅ |
| Correspondence decidable | ✅ — pending human κ |

---

## 6. Repository recommendation (Output 5)

| Repository | Recommendation | Reason |
|---|---|---|
| **langchain-ai/deepagents** | **INCLUDE** | Largest volume (521 qualifying PRs) and the most prompt events (128), with all three types well represented. Clean unit/integration test split. Prompt snapshot tests make prompt assurance observable. Eval artifacts are the most common here, which is useful for a discussion of evaluation. *Caveats:* the `libs/cli`→`libs/code` rename during the window (rules cover both); 461 dependency-bump and bot PRs (already filtered); CLI/TUI churn (NON_HARNESS). |
| **OpenHands/software-agent-sdk** | **INCLUDE** | Tests mirror source paths (`tests/tools/<x>` ↔ `tools/<x>`), all three types are present, and PR descriptions are rich. *Caveats:* lower detection precision (65%) from large mixed files (`local_conversation.py`, `acp_agent.py`) and `Field(description)` regex hits. Many PRs are agent-authored under an AGENTS.md "always add tests" rule, which is a confound to report. The system prompt moved from `.j2` files to Python sections mid-window. |
| **openai/openai-agents-python** | **CONDITIONAL** (include for Tool and Workflow; prompt category descriptive only) | The highest detection precision (79%) and the cleanest single-package layout. Tool and workflow events are plentiful. **The prompt category is nearly empty** (6 events in 6 months), because the framework does not own its agents' instructions. Use it in RQ1 and in the RQ2 Tool-vs-Workflow comparison, and report its prompt count descriptively. |
| **crewAIInc/crewAI** | **CONDITIONAL** (include after rule fixes) | Flow/Crew provide many workflow events (187). However: detection precision is the lowest (58%); 31% of PRs need API-based PR mapping (rebase-merges); 29.7k doc-snapshot files need excluding; 7 of 10 sampled prompt events were false positives (`Field(description)` on config models, error strings); and 27 tool events are third-party integration wrappers (sub-label `TOOL_INTEGRATION`). Include it if the §7 filters are adopted. Otherwise it adds noise. |
| pydantic/pydantic-ai (backup) | Not audited | History is mined (1,501 commits in the window, 99.7% PR-tagged). It is the natural replacement if a fourth repo with framework-owned prompts is needed instead of OpenAI Agents for prompt analyses. |

---

## 7. Recommended adjustments for the full study

1. **Make the validated rate the primary RQ1/RQ2 metric, and report the non-harness baseline alongside it.** The candidate rate should appear only as context. A finding like "Tool changes are 98% assured" means little unless it is shown next to the project's 90% baseline for ordinary code.
2. **Add an explicit "behavioural harness change" filter before an event is counted.**
   - Automatic part:
     - the AST cosmetic-only filter (docstrings, comments and formatting);
     - inline prompt detection limited to tool-schema `Field(description)`, prompt-named constants, `@tool` docstrings, and strings that flow into model messages;
     - dropping `description=` matches on non-tool models and inside raise/log calls.
   - Manual part: a quick "qualifies?" check. This is cheap, because it is already part of reading the packet.
3. **Classify by hunk, not by file, for the known mixed files** (listed in `DETECTION_RULES.md` §4), or label them with a manual type review. Workflow's 75% type-correct rate comes almost entirely from these files.
4. **Split the prompt category's assurance evidence into three kinds:**
   - (a) semantic assertion on the prompt,
   - (b) presence or snapshot pinning,
   - (c) none.

   This turns the PROMPT_SEMANTICS ambiguity into data. It also bears directly on Anthony's prompt-regression idea.
5. **Separate tool *descriptions* from tool *behaviour*.** Descriptions the model reads behave like prompts: they are rarely asserted. This was the main source of prompt "NO" labels. Make "Tool description" a visible sub-type, either under Prompt or as its own row in RQ2.
6. **RQ3:** keep ADD / MODIFY / DELETE as the basic labels. Then add the nature labels NEW / EXTENDED / MECHANICAL / REMOVED, which were stable here, and scope labels UNIT vs INTEGRATION only. E2E was never observed, so drop it or merge it into INTEGRATION.
7. **Expect a ceiling effect, and decide whether to fight it.** All four repos test almost everything they change. If RQ1 needs more variance, consider two options:
   - (a) add one or two agent systems with weaker testing cultures (applications rather than frameworks);
   - (b) move to component-level events (e.g. per tool), which break up "test for tool A covers prompt B" situations further.
8. **Sample size.** With the ~68% qualifying rate, plan about 60 detected events per type per repo to get about 40 qualifying events. That gives ±12–15 percentage-point CIs per type per repo; pooled CIs will be much tighter.
9. **Run the human double-label round before scaling** (`annotation/human/`, then `08_agreement.py score`). If κ on `harness_qualifies` or correspondence is below 0.6, refine the codebook first. The main boundary cases are already listed in codebook §7b and in §4 above.
10. **Mapping and filtering.** Map PRs through the GitHub API, using `merge_commit_sha` plus merged verification. Subject parsing alone loses 31% of crewAI PRs. Filter housekeeping bots, but keep agent-authored PRs and report them as a covariate. 17 of DeepAgents' qualifying PRs are bot-authored, and 710 OpenHands commits have OpenHands co-author trailers.

---

## 8. Threats to validity

- **LLM-only labels.** Every correspondence and qualification label is from an LLM first pass. Its rationales cite concrete test functions, and it reported 1% ambiguity, but it has not been checked against humans. Agreement figures are pending.
- **Codebook drift.** Codebook v1.0 was used for OpenHands and DeepAgents; v1.1 (clarifications only) was used for OpenAI Agents and crewAI. The clarifications codify decisions the first two annotations had already taken, but a human re-check of those two repos is advisable.
- **Stratified sample.** Prompt events are over-sampled on purpose. The per-type rates are valid within type, but the pooled "ANY" rate in Table 6 is not a population estimate.
- **File-level harness rules.** These rules miss hunk-level nuance (§3.2). The 3.1% recall miss rate comes from only 32 PRs; its CI reaches 16%.
- **Time window and repo choice.** These are four well-maintained frameworks over six recent months. Results may not carry over to agent *applications* or to older history (e.g. OpenHands' prompt files were restructured mid-window).
- **Repository tests were not run** (brief §22). The study measures whether developers co-changed tests, not whether those tests are effective.

---

## 9. Artifacts

| Output (brief §31) | File |
|---|---|
| 1. Repository feasibility table | Table 1 above; `data/processed/table_feasibility.csv`; `table_rates_auto.csv` |
| 2. Harness detection rules | `DETECTION_RULES.md`; `config/rules/*.json` |
| 3. Pilot dataset | `data/pilot_dataset.csv` (155 events, all brief §23 fields plus annotation fields); full automatic event list in `data/processed/events_auto.csv` (1,789 + backup repo) |
| 4. Manual review report | §4 above; `data/processed/table_manual_*.csv`; `manual_stats.json`; per-event rationales in `annotation/agent_labels/*.jsonl` |
| 5. Repository recommendation | §6 above |
| Scope adjustments | §7 above |
| Pending human step | `annotation/human/double_label_{A,B}.csv` (28 PRs, 43 events, blind); score with `scripts/08_agreement.py score` |

The pipeline is reproducible end to end; see `README.md`.
