# SOEN 6221 Group A 准备工作

本文件供 Claude Code 执行。任务是从本次 Anchor 数据选出一批 Group A PR，为每个 PR 准备可查看的改动证据，并生成两份可交给组员的空白标注表。**交付这些材料后结束本次任务。Codebook 由团队随后讨论，审阅者拿到统一规则后再填写标签。**

## 1. 确认输入与输出位置

- 使用本次 Anchor `anchor-20261105T0000Z`。当前本地输入位于 `C:\Users\Fredr\Documents\GitHub\SOEN6221\anchor_study\output\anchor-20261105T0000Z`，对应 [Experiment 分支的 Anchor 输出](https://github.com/FriderickYu/SOEN6221/tree/Experiment/anchor_study/output/anchor-20261105T0000Z)。用户提供不同位置时，以用户指定的输入为准，并记录实际 run ID。
- 输出写入用户指定的工作目录。用户尚未指定时，先确认位置。使用独立的 Group A 输出目录，Anchor 表和归档作为只读输入。运行说明、文件名、字段、选样理由和日志统一使用英文。归档 PR 原文和 diff 按原样保留。
- 仅使用本次 Anchor 中的四个仓库。它们是 `crewAIInc/crewAI`、`langchain-ai/deepagents`、`OpenHands/software-agent-sdk` 和 `QwenLM/qwen-code`。窗口和分支范围沿用 Anchor。

| 输入 | 用哪些列 | 用途 |
|---|---|---|
| `pr_inventory.csv` | `repository`、`pull_request_number`、`pr_url`、`scope_status`、`evidence_status`、`screen_status` | 筛选备选 PR，确定 GitHub 链接。 |
| `anchor_raw_events.csv` | `repository`、`pull_request_number`、`event_id`、`candidate_harness_type`、`evidence_ref` | 查看检出 PR 覆盖哪些候选类型，为组织者定位归档证据。 |
| `candidate_file_hits.csv` | `event_id`、`path`、`hunk_indexes` | 组织者定位触发候选的代码文件。 |
| `pr_test_clue_files.csv` | `repository`、`pull_request_number`、`role`、`path` | 组织者定位测试及测试辅助文件。 |
| 本地 `evidence_manifest.csv`、`raw/`、`evidence/` | `evidence_id`、`relative_path`、`compression`、`sha256` | GitHub diff 缺失或截断时，回查原始或 Git 恢复的 diff。 |

四张主要 CSV 及字段说明在分支里。归档需要本地 Anchor 副本，或由数据负责人提供。优先使用当前已保存的证据。

## 2. 从备选池选出 Group A

1. 在 `pr_inventory.csv` 中筛 `scope_status = IN_SCOPE`、`evidence_status = COMPLETE`。按 `screen_status` 分出 `HAS_CANDIDATE` 和 `NO_CANDIDATE`。用 `repository + pull_request_number` 作唯一键。
2. **从两批备选池挑出实际要审的 PR**。最终选样表只写入被选中的 PR，每个 PR 一行。一个 PR 命中多个类型也占一个名额。
3. 沿用讨论中的默认分配，共 **24 个 PR**。这是暂定工作量。用户给出其他配额时按用户要求调整，并记录实际配额。

| Repository | Detected PRs | Undetected PRs | Total |
|---|---:|---:|---:|
| CrewAI | 5 | 1 | 6 |
| DeepAgents | 5 | 1 | 6 |
| OpenHands SDK | 4 | 2 | 6 |
| Qwen Code | 4 | 2 | 6 |
| Total | 18 | 6 | 24 |

4. **选检出 PR 时**，用仓库和 PR 编号连接候选事件表。先保证整个开发批次覆盖 `TOOL`、`WORKFLOW` 和 `RUNTIME_PROMPT`。有合适案例时，兼顾同 PR 多类型、改了测试文件、未识别到测试代码文件、以及有快照线索的情况。测试文件数量只用于找不同的审核场景。
5. **选未检出 PR 时**，从 `NO_CANDIDATE` 池选。若本地文件清单可读，可优先选改到 agent 运行代码的 PR，方便后续检查漏检。在同等条件下，可先按仓库和 PR 编号排序，再用固定种子 `6221` 打散。记录选择条件和种子。这批数据用于开发规则，覆盖边界案例比估计总体比例更重要。
6. 已经在教程或前期讨论中查看过的 CrewAI `#6341` 和 OpenHands SDK `#1996` 单独记为 `DEMONSTRATION`。两条都作为开发案例保留在排除清单，正式发给两位审阅者的批次使用其他 PR。若某个配额无法满足，记录仓库、类别和短缺原因，并报告实际数量。

**生成 `group_a_selection.csv`。** 这是组织者用的选样记录，保留 detector 线索。建议列如下：

```text
review_item_id,repository,pull_request_number,pr_url,screen_status,candidate_types,selection_reason
```

审核编号用 `A001`、`A002` 这样的中性 ID。每条写一条简短的英文理由，例如 `Covers runtime prompt candidates` 或 `Undetected PR with runtime code changes`。另生成 `development_pr_exclusions.csv`，包含本次入选 PR 和两条演示 PR，字段为 `repository,pull_request_number,reason`。按 PR 去重，供后续正式抽样和 Group B 排除。

## 3. 给每个 PR 准备审核材料

按选样表逐条处理。每个 PR 对应 `review_packets/A001.md` 这样的文件，内容包括仓库、PR 编号、`pr_url`、**Files changed 链接**，以及组员查看改动所需的证据位置。

1. 从 `pr_inventory.csv` 的 `pr_url` 打开 PR。组员在 PR 顶部点 **Files changed**，或直接打开 `${pr_url}/files`。在左侧文件树按文件路径打开 diff。需要上下文时看 PR 的标题和说明。检查代码和测试能否完整展示。
2. 如果网页证据不全，按 inventory 的 `diff_source` 找对应版本。`GIT_RECOVERED` 优先用 `recovered_diff_evidence_id`，`API_DIFF` 用 `diff_evidence_id`。也可以通过候选表的 `evidence_ref` 在 `evidence_manifest.csv` 中匹配 `evidence_id`，按 `relative_path` 打开归档并按 `compression` 解压。将完整 diff 放进审核包，并在包里注明相对路径。未检出的 PR 通过 inventory 查证据，因为它在候选表中没有事件行。
3. 审核者需要能看到该 PR 的完整变更范围。代码命中表和测试线索表只供组织者找位置。发给审阅者的材料使用中性编号，省去 detector 初判、命中规则、选取理由和 LLM 判断。两人拿同一套证据。
4. 如果一个选中的 PR 既无法在 GitHub 查看完整改动，也无法从归档补齐，先记录该缺口，再按同仓库、同筛查类别补选一个可审核 PR。记录原 PR、替代 PR 和原因，更新选样表和审核包。

## 4. 生成两份空白标注表

从 `group_a_selection.csv` 生成两份内容一致的 CSV：

- `group_a_reviewer_a.csv`
- `group_a_reviewer_b.csv`

准备阶段每个入选 PR 预填一行，只填 `review_item_id`、`repository`、`pull_request_number`、`pr_url` 和 `packet_path`。其余全部留空。先用以下表头：

```text
review_item_id,repository,pull_request_number,pr_url,packet_path,behavior_changed,reviewed_harness_type,test_correspondence,test_added,test_modified,test_removed,code_evidence,test_evidence,reason
```

PR 行是待审核入口。一个 PR 后续发现多类事件时，如何展开事件行以及如何登记未检出结果，随 Codebook 和正式填表说明一起确定。审核表和审核包都使用 `review_item_id`，保留 `screen_status` 和 `candidate_types` 的选样清单由组织者单独保管。

## 5. 验收与交付

交付文件如下：

```text
group_a_selection.csv
group_a_reviewer_a.csv
group_a_reviewer_b.csv
development_pr_exclusions.csv
review_packets/
group_a_preparation_summary.md
```

在英文总结中记录 Anchor run ID、选择方法和种子、各仓库检出与未检出数量、候选类型覆盖、证据缺口及替换记录。交付前确认以下各项：

- [ ] 选样表每个仓库和 PR 编号组合只出现一次，所有入选 PR 都在本次 Anchor 的范围内。
- [ ] 选样数量和两类配额与实际计划一致。不同于默认分配的地方有说明。
- [ ] 每条选样记录都有一个审核包，所有 PR 链接或补充 diff 路径可用。
- [ ] 两份审阅表的编号、PR、链接和审核包完全一致，所有待标注列为空。审核包和审阅表里没有 detector 初判。
- [ ] 开发排除清单包含本次 Group A 入选 PR 和已讲解的演示 PR。

完成后告知用户**选了多少个 PR、材料放在哪里、还有哪些证据缺口**。交付点是组员可以拿到各自的空白表和同一批 PR 证据。随后由团队另行确定 Codebook，再启动独立标注。
