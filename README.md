# SOEN 6221 Harness Changes and Test Maintenance in AI Agents

 *Agent Harness Changes and Corresponding Automated-Test Updates: An Empirical Study*

When developers change how an AI agent operates, do they also update the tests that check its behavior?

This repository contains the study materials, annotation records, datasets, and analysis code for a SOEN 6221 course research project at Concordia University. We examine how changes to agent harnesses—the tools, execution workflows, and runtime prompt instructions surrounding a language model—are accompanied by corresponding automated-test changes in the same pull request. 

The study covers four open-source projects: `CrewAI`, `DeepAgents`, `OpenHands Software Agent SDK`, and `Qwen Code`, using *pull requests merged from April to September 2026*. A corresponding test change must check the behavior affected by the harness change. The presence of unrelated test edits in the same pull request is insufficient.

## Research Questions

* RQ1: How often are behavior-changing harness updates accompanied by corresponding automated-test changes?
* RQ2: How does the frequency of corresponding test changes differ across harness types?
* RQ3: What types of automated-test changes accompany harness behavior changes?

## Repository Structure

| Path                                                 | Contents                                                     |
| ---------------------------------------------------- | ------------------------------------------------------------ |
| [`anchor_study/`](anchor_study/)                     | PR collection and harness-change detection, including repository-specific rules, candidate inventories, and Group A development materials. |
| [`anchor_study/freeze_v1/`](anchor_study/freeze_v1/) | Archived protocol, detector rules, annotation instructions, and reference labels recorded at the development-stage freeze. |
| [`formal_study/`](formal_study/)                     | Formal sampling and annotation scripts, Group B independent review materials, adjudicated labels, and validation results. |
| [`prompts/`](prompts/)                               | Versioned LLM annotation instructions, input templates, and output schemas. |
| [`final_analysis/`](final_analysis/)                 | Final analysis datasets and figures, including event-level records and Group B PR-level data. |
| [`analysis.py`](analysis.py)                         | Statistical analysis of test correspondence, differences across harness types, and test maintenance operations. |
| [`Experiment_Plan.md`](Experiment_Plan.md)           | Experiment planning document describing the proposed methodology and team responsibilities. Some details were refined during implementation. |

**Group A** contains 40 development PRs used to refine the annotation process. **Group B** contains 80 PRs used for independent validation. Development and validation records are kept separately.

## Where to Start

- **For the data and figures:** see [`final_analysis/`](final_analysis/).
- **For annotation definitions:** read the frozen [`Codebook`](anchor_study/freeze_v1/protocol/CODEBOOK.md) and [`v2 annotation instructions`](prompts/annotation_instructions_v2.md).
- **For independent validation:** see the [`Group B design`](formal_study/group_b/GROUP_B_DESIGN.md) and [`evaluation results`](formal_study/analysis/group_b_step5/RESULTS.md).

The study measures test maintenance associated with harness changes. Correspondence alone does not establish test completeness or effectiveness.

## Team List

* Ezzati, Khadijeh
* ***Forgetta, Anthony - Leader***
* Hussain, Maryam
* Nikravesh, Nazgol
* Yu, Tianqi
