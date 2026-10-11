# Adding Skills as a harness category

The pilot studied three harness types: Tool, Workflow and Prompt. This note sets out what it would take to add **Skills as a fourth**.

**Short answer:** it is moderately easy. Detection is mostly in place already. The hard parts are drawing the boundary with the other three types and having enough data.

## What the pilot data already show

- **Skill paths are already detected.** Every rule file in `config/rules/*.json` has a `skill_paths` list. Matching files are tagged `SKILL`, but they are counted as NON_HARNESS. Codebook §7b states that skills are out of scope.
- **129 PRs** in the 6-month window touch a skill path and pass the PR filters:

  | Repo | PRs |
  |---|---:|
  | OpenHands | 55 |
  | DeepAgents | 44 |
  | crewAI | 21 |
  | OpenAI Agents | 9 |

  72 of these PRs also change a Tool, Workflow or Prompt file.
- **Almost all skill-tagged files are mechanism code.** Of the 323 files, nearly all are `.py`: loaders, plugins, middleware and the agent-server skills router.
- **Skill content shipped with a framework is rare.** In practice that means `SKILL.md` files under DeepAgents' `built_in_skills/` and `defaults/skills/`, about 7 PRs in 6 months. Every other `SKILL.md` belongs to one of three groups:
  - developer coding-agent skills (`.agents/skills/`), which are out of scope under brief §10;
  - examples;
  - test fixtures.

**Key point:** in agent frameworks, a skill is mostly a *mechanism*. The skill *content* is usually written by the user, which is the same reason OpenAI Agents has so few prompt events.

Example, `config/rules/OpenHands_software-agent-sdk.json`:

```json
 "skill_paths": [
  "^openhands-sdk/openhands/sdk/skills/",
  "^openhands-sdk/openhands/sdk/context/skills/",
  "^openhands-sdk/openhands/sdk/plugin/",
  "^openhands-sdk/openhands/sdk/marketplace/",
  "^openhands-sdk/openhands/sdk/extensions/",
  "^openhands-sdk/openhands/sdk/tool/builtins/invoke_skill\\.py$",
  "^openhands-sdk/openhands/sdk/context/prompts/templates/skill_knowledge_info\\.j2$",
  "^openhands-agent-server/openhands/agent_server/(skills|plugins)_(router|service)\\.py$",
  "^(?!\\.agents/)(.+/)?SKILL\\.md$"
 ],
```



## Main difficulties

1. **Boundaries.** Skill code overlaps with the other three types:
   - `invoke_skill.py` is a tool;
   - the skills middleware injects text into the system prompt, so it is both workflow and prompt;
   - `skill_knowledge_info.j2` is a prompt template.

   Without clear rules, agreement on the harness type will drop.
2. **Volume.** The 129 PRs are only candidates. At the pilot's ~68% qualifying rate, about 85 would remain, mostly in OpenHands and DeepAgents. OpenAI Agents and crewAI would likely have too few for a separate analysis.
3. **What counts as a corresponding test.** Most skill tests check that a loader parses a fixture skill. They test the mechanism, not whether a skill makes the agent behave correctly.


## Proposed Scope for the Skill Category
A reasonable way to include Skill as a fourth harness category is to focus mainly on the actual skill content consumed by the runtime agent, such as instructions defined in SKILL.md.
Skill-related implementation code, such as loaders, routers, middleware, invocation logic, or prompt templates, can overlap with the existing Tool, Workflow, and Prompt categories. In these cases, it may be clearer to classify the change based on its main functional role rather than treating every skill-related file as a Skill change.
Developer-facing coding-agent skills, examples, and test fixtures can remain outside the main scope.
If only a small number of Skill-content changes are found, they can still be reported separately without making strong statistical comparisons with the other harness categories.
