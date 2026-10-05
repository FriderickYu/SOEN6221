# Detection rules: harness, tests and evaluation artifacts (Output 2)

These rules decide which kind of artifact each file in a pull request is. They are written per repository and kept in `config/rules/<owner>_<repo>.json`. Each rule is a Python `re.search` pattern matched against the file path as it appears in the PR diff (repo-relative, forward slashes). `scripts/03_classify.py` applies them.

The rules came from a structure audit of every repository, done with git plumbing at HEAD on 2026-10-02 and across the history from 2026-04-01 to 2026-09-30. Before use, each pattern was checked against `git ls-tree`. Paths that were renamed or deleted during the window are still covered, because classification always uses the paths from the PR diff, not from HEAD.

## 1. How a file gets its role

1. **Path role.** Every changed file gets exactly one role: the first rule family that matches, in the repo's `order` list. The order differs per repo, for the reasons given in §3:

   `EXCLUDED` · `TEST` · `TEST_SUPPORT` · `EVAL` · `RUNTIME_PROMPT_INSTRUCTION` (prompt file) · `TOOL` · `WORKFLOW_ORCHESTRATION` · `SKILL` (recorded, not harness) · otherwise `NON_HARNESS`.

2. **Inline-prompt overlay.** A source file can carry prompt text the model reads (system prompts, tool descriptions) without being a prompt file. If such a file matches `prompt_inline.file_regex`, it also gets the label `RUNTIME_PROMPT_INSTRUCTION` when either detector fires:
   - **Regex detector:** a `+`/`−` diff line matches `prompt_inline.diff_line_regex`. Examples: `SYSTEM_PROMPT =`, `description=`, `"You are …"`.
   - **AST detector** (`scripts/prompt_ast.py`, `.py` files only). It compares the strings of 4 or more words in prompt-bearing positions before and after the commit, with whitespace normalised. Prompt-bearing positions are:
     - values assigned to prompt-like names (`*PROMPT*`, `*INSTRUCTION*`, `*DESCRIPTION*`, `*PREAMBLE*`, `*SUFFIX*`, …);
     - prompt-like keyword arguments (`description=`, `instructions=`, `system_prompt=`, `backstory=`, `goal=`, `expected_output=`, …);
     - docstrings of `@tool` / `@function_tool` functions.

     `Field(description=…)` counts only inside TOOL files, where it is the JSON schema the model sees. In config models it is documentation for developers.
   - **Why the AST detector exists.** The regex misses edits made in the middle of a multi-line prompt string. The first AST version, which took *all* string literals, was about 30% precise on a 42-hit sample. Restricting it to prompt-bearing positions is the current version (v2).

3. **PR-level qualification** (brief §18). A PR is non-qualifying when any of the following holds:
   - its subject is a dependency bump, release/version bump or revert;
   - it was made by a housekeeping bot (`dependabot`, `github-actions`, `*automated-triage*`, `*auto-merge*`). Agent bots that write real code (`OpenHands Bot`, `open-swe[bot]`, `devin-ai-integration[bot]`) are kept and flagged with `author_is_bot`;
   - no PR number can be recovered (a direct push or a rebase-merge);
   - no file has a harness role.

4. **Events** (brief §25). The unit of analysis is the **Harness Change Event**, defined as (PR, harness type). A PR that touches a tool and a prompt yields two events, and each one is checked for a corresponding test separately.

5. **Test level.** `test_level_hints` gives a first guess of UNIT / INTEGRATION / E2E from the path, for example `tests/unit_tests/`, `tests/integration_tests/` or `integration_tests/`.

## 2. Shared conventions (all repos)

| Family | Shared decisions |
|---|---|
| EXCLUDED | Docs, translated docs, `examples/`, `.github/` (CI), lockfiles, `pyproject.toml`, version files, READMEs. Also any instruction files for coding assistants who **develop** the repo: `AGENTS.md`, `CLAUDE.md`, `.agents/skills`, `.claude/`, `.cursor/`. These follow brief §10: they shape the developer's coding agent, not the agent system under study. |
| TEST | Test code that pytest/vitest collects: `test_*.py`, `*_test.py`, `conftest.py`, `*.test.ts`. Only tests of the agent system count. Tests of CI scripts, release tooling or examples are EXCLUDED. |
| TEST_SUPPORT | Everything else under `tests/`: fixtures, VCR cassettes, **prompt snapshots / golden files**, baselines. It is reported separately (`snapshot_changed`) and is *not* counted as an automated-test change. |
| EVAL | LLM-behaviour evals, benchmarks, datasets and LLM-judge code. Observed only (brief §30). |
| TOOL vs WORKFLOW | The **most specific role wins**. A tool that spawns sub-agents (OpenHands `tools/delegate`, `tools/task`) is TOOL. The delegation control logic in the agent loop is WORKFLOW. |
| NON_HARNESS | LLM provider adapters, model routing/retry inside the LLM client, telemetry/tracing, persistence/session storage, sandbox/workspace backends, REST servers, CLI/TUI, settings/profile configuration, skills (tagged `SKILL`). |

## 3. Per-repository rules (summary; the JSON is authoritative)

### OpenHands/software-agent-sdk (`main`; 1,827 files; uv monorepo)

- **Order:** exclude → eval → test → test_support → prompt → tool → workflow
- **TOOL:**
  - `openhands-tools/openhands/tools/**` (except `preset/subagents/*.md`)
  - `openhands-sdk/.../sdk/tool/**`
  - `openhands-sdk/.../sdk/mcp/**`
- **WORKFLOW:**
  - `sdk/agent/**`
  - `sdk/conversation/{base,conversation,state,stuck_detector,cancellation}.py`
  - `conversation/impl/local_conversation.py`
  - `conversation/goal/**`
  - `context/condenser/**`
  - `context/view/**`
  - `subagent/**`
  - `critic/**`
  - `hooks/**`
  - `security/confirmation_policy.py`
- **PROMPT (file):**
  - `*.j2` / `*.jinja`
  - `**/prompts/**`
  - `**/prompts.py`
  - `tools/preset/subagents/*.md`
  - `llm/mixins/fn_call_{converter,examples}.py`
  - `terminal/descriptions.py`
  - *Note:* the system prompt moved from `agent/prompts/*.j2` to `context/prompts/sections/*.py` in #3796 (2026-06-26).
- **PROMPT (inline):**
  - tool `definition.py` / `impl.py` (the `TOOL_DESCRIPTION` constants)
  - `agent/base.py`
  - condenser
  - goal
  - security analyzers
- **TEST:** `tests/**/test_*.py`, `clients/typescript/**/*.test.ts`. Tests mirror source paths (`tests/tools/<x>` ↔ `tools/<x>`).
- **TEST_SUPPORT:**
  - `tests/sdk/context/prompts/snapshots/*.txt` (byte-exact system-prompt oracles)
  - `tests/fixtures/**`
  - `persisted_settings_baselines/**`
- **EVAL:**
  - `tests/integration/tests/{a,b,c,t}NN_*.py`: these run real LLMs and are not collected by pytest
  - `tests/integration/utils/llm_judge.py`
  - `.github/run-eval/**`
  - The real benchmarks live in the external `OpenHands/benchmarks` repo.

### langchain-ai/deepagents (`main`; 1,782 files; monorepo `libs/*`)

- **Order:** eval → test → test_support → prompt → exclude → tool → workflow. Prompt is checked before exclude because exclude has a blanket `\.md$` rule.
- **TOOL:**
  - `deepagents/_tools.py`
  - `middleware/{filesystem,_blob_offload,_video,_tool_exclusion,permissions}.py`
  - `code|cli/{tools,mcp_tools,mcp_middleware,goal_tools,ask_user,...}.py`
  - talon `archive/clock/messaging/mcp/cron/tools`
  - `partners/quickjs/{middleware,_ptc,_repl,...}`
- **WORKFLOW:**
  - `deepagents/graph.py` (`create_deep_agent`)
  - `middleware/{subagents,async_subagents,summarization,rubric,patch_tool_calls,_fs_interrupt,...}.py`
  - harness profiles
  - `code|cli/{agent,server_graph,subagents,model_retry,offload_middleware,auto_mode,...}.py`
  - talon `runtime/background/subagents`
  - `acp/server.py`
- **PROMPT (file):**
  - `code|cli/{system_prompt,default_agent_prompt,todo_list_prompt}.md`
  - `deepagents/base_prompt.md` (deleted 2026-04-02)
  - talon `defaults/**/AGENTS.md` (read by the Talon runtime, so it *is* harness)
  - `profiles/harness/_anthropic_*.py`
  - quickjs `_prompt.py`
- **PROMPT (inline):**
  - `graph.py` (`BASE_AGENT_PROMPT`)
  - `middleware/*.py` (`*_TOOL_DESCRIPTION`, `TASK_TOOL_DESCRIPTION`, `MEMORY_SYSTEM_PROMPT`, …)
  - talon runtime
  - CLI agent modules
- **TEST:** `libs/**/test_*.py`, `conftest.py`. Unit and integration tests are split by directory (`tests/unit_tests`, `tests/integration_tests`).
- **TEST_SUPPORT:** `tests/**` non-test files, including `unit_tests/smoke_tests/snapshots/*.md` (system-prompt snapshots), plus `_testing_models.py` / `_fake_models.py`.
- **EVAL:**
  - `libs/evals/**` (except `tests/unit_tests`)
  - `.github/scripts/evals/**`
  - eval workflows (`evals.yml`, `harbor.yml`, …)
  - LLM-behaviour evals under `libs/evals/tests/evals` run inside pytest, but count as EVAL.
- **Package churn:** `libs/cli` → `libs/code` (2026-04-29 to 2026-08-24) and `libs/repl` (deleted 2026-05-12). Both old and new paths are covered.

### openai/openai-agents-python (`main`; 1,668 files; single package `src/agents`)

- **Order:** eval → exclude → test → test_support → prompt → tool → workflow. Eval comes first because the only evals are under `examples/`.
- **TOOL:**
  - `src/agents/{tool,tool_context,function_schema,strict_schema,computer,editor,apply_diff,...}.py`
  - `mcp/**`
  - `run_internal/tool_{execution,actions,caller}.py`
  - `extensions/experimental/codex/**`
  - `sandbox/apply_patch.py`
  - `sandbox/capabilities/{tools/**,shell,filesystem,...}`
  - realtime tool filtering
- **WORKFLOW:**
  - `src/agents/{agent,run,run_config,run_context,run_state,result,lifecycle,guardrail,tool_guardrails,...}.py`
  - `run_internal/**` (except model retry and provider lifecycle)
  - `handoffs/**`
  - `extensions/handoff_filters.py`
  - realtime `agent/runner/session/handoffs`
  - `sandbox/{sandbox_agent,runtime,runtime_agent_preparation}.py`
  - *Note:* guardrails count as WORKFLOW because a tripwire halts the run.
- **PROMPT (file):**
  - `prompts.py`
  - `extensions/handoff_prompt.py`
  - `sandbox/instructions/**`
  - `sandbox/memory/prompts/**`
  - `remote_mount_policy.py`
  - *Note:* most agent `instructions` in this framework are **user-supplied**, so the framework ships few prompts of its own.
- **TEST:** `tests/**/test_*.py`, `integration_tests/**/test_*.py`. Tests are mostly flat and named by feature (`test_agent_runner.py`), not mirrored.
- **TEST_SUPPORT:** `tests/fixtures/run_state/**` (generated snapshot corpus), `released_api_contract*.json`.
- **EVAL:** `examples/sandbox/tutorials/*/evals.py` only.
- **Direct pushes:** 127 commits by one maintainer carry no `(#N)`. All are docs, chores or CI except one, so they are correctly non-qualifying.

### crewAIInc/crewAI (`main`; 31,866 files, 29,665 of them `docs/` snapshots; uv workspace `lib/*`)

- **Order:** exclude → test_support → test → eval → skill → prompt → tool → workflow
- **TOOL:**
  - `lib/crewai/src/crewai/tools/**`, including the agent tools `delegate_work_tool` and `ask_question_tool`
  - `mcp/**`
  - `agents/{tools_handler.py,cache/}`
  - tool adapters
  - `lib/crewai-tools/src/crewai_tools/{tools,aws,adapters,security,utilities}/**`
  - *Note:* the 83 third-party integration tools are sub-labelled `TOOL_INTEGRATION`.
- **WORKFLOW:**
  - `crew.py`, `task.py`, `process.py`, `lite_agent.py`
  - `agent/**`
  - `agents/{crew_agent_executor,step_executor,planner_observer,parser}.py`
  - `flow/**` (except visualization/templates/skill)
  - `hooks/**`
  - guardrails
  - planning/reasoning handlers
  - `experimental/agent_executor.py`
  - a2a delegation
- **PROMPT (file):**
  - `translations/*.json`: the prompt "slices" live in `en.json`
  - `utilities/prompts.py`
  - `a2a/templates.py`
  - `a2a/extensions/a2ui/prompt.py`
- **PROMPT (inline):** any `crewai` / `crewai_tools` `.py` file, run through the AST v2 detector (this matters for `role=`, `goal=`, `backstory=`, `expected_output=` defaults).
- **TEST:** `lib/*/tests/**/*.py`, root `conftest.py`.
- **TEST_SUPPORT:** `tests/cassettes/**` (VCR), fixtures, data files.
- **EVAL:**
  - `experimental/evaluation/**`
  - `utilities/evaluators/**`
  - `crewai test` / `evaluate` CLI
  - These are product features. The repo itself has no benchmarks or datasets.
- **Rebase-merges:** 174 commits were rebase-merged single-commit PRs, which lose the `(#N)` suffix. They can be recovered with `GET /repos/{o}/{r}/commits/{sha}/pulls` (needs a token). Until then they are excluded as `no_pr_number`.

## 4. Known limitations of the rules

- **File-level granularity.** Large mixed files can hold tool, loop and prompt code together, and they get a single path role. Examples: crewAI `agent_utils.py` (2.1k LOC), `flow/runtime/__init__.py` (4k LOC); OpenAI `run_context.py`; DeepAgents `talon/runtime.py`.
- **Snapshot tests.** OpenHands and DeepAgents pin the full system prompt in snapshot files. A prompt change therefore *forces* a snapshot update, which inflates candidate co-change for prompts. The `snapshot_changed` flag and the `snapshot_only` label keep this visible.
- **Excluded harness-adjacent code.** Config, profiles and settings can change the default tool set or the default condenser (OpenHands `settings/model.py`, `profiles/*`), but they are classified NON_HARNESS. The recall check (`annotation/recall_*`) estimates how much harness change this misses.
- **The AST detector is Python-only.** It does not run on TypeScript/JS sources (the regex detector still does). All four primary repos are Python-first, so this matters little here.
