# Group B Review Manual

Group B checks the study's automatic labels independently. Two reviewers each label the same 80 pull requests (PRs), B001–B080, on their own. Apply the frozen Codebook: [`anchor_study/freeze_v1/protocol/CODEBOOK.md`](../../anchor_study/freeze_v1/protocol/CODEBOOK.md).

## Rules

1. **Work alone.** Do not discuss items or look at the other reviewer's sheet until both sheets are submitted.
2. **No AI for decisions.** Every label, evidence entry, and reason is your own judgment. Don't ask an AI tool to classify, explain, or summarize a Group B PR.
3. **Use only the listed sources:** the PR page, **Files changed**, and the base and head commit links in the item's packet. If a file is folded or missing, ask the organizer for the archived diff.
4. **Do not open** `formal_study/group_b/organizer/` or `formal_study/runs/`. They contain predictions and selection details.
5. **Do not change a sheet after you submit it.** Disagreements are settled in the discussion after both submissions are saved.

## Files

| File | Use |
|---|---|
| `group_b_reviewer_1.xlsx` / `group_b_reviewer_2.xlsx` | Your blank review workbook. It has two sheets: `events` and `pr_types`. |
| `review_packets/B###.md` | One packet per PR: links, commits, and which rows to fill. |
| `review_list.csv` | The 80 items in review order. |

Fill only the yellow cells, and use the drop-down values. Keep the grey columns as supplied.

## For each item

1. Open the packet, then **Files changed**. Read the code and instruction changes first, then the test changes. Use the base commit link when you need code the diff doesn't show.
2. Fill the item's rows in `events`.
3. If the item has rows in `pr_types`, fill them too.

## Sheet `events`: one row per event

Each row names one harness type in `candidate_harness_type`. **Judge only that type** (Codebook §1, event rows).

| Field | Rule |
|---|---|
| `behavior_changed` | `YES` if the PR contains an in-scope behavior change **of this type** (Codebook §2, §2.1, §2.2, §3, §3.1). `NO` if it has none, including when its changes belong only to other types. `AMBIGUOUS` if the evidence cannot settle whether the change is in scope or belongs to this type. |
| `reviewed_harness_type` | Equal to `candidate_harness_type` when behavior is `YES`; otherwise blank. |
| `test_correspondence` | Codebook §4, for this type only. `NA` when behavior is `NO` or `AMBIGUOUS`. |
| `test_added`, `test_modified`, `test_removed` | Codebook §5.1, compared between the base and the final diff. Use `YES`/`NO` only when correspondence is `YES`; otherwise leave them blank. |
| `code_evidence` | One short fragment: file + function or symbol + before → after. For `NO` or `AMBIGUOUS`, the location you checked or the missing evidence. |
| `test_evidence` | Test file + test name or assertion. Blank when behavior is `NO` or `AMBIGUOUS`. |
| `reason` | One or two sentences linking the change to your test decision, or explaining the scope decision. |

Some items list **three rows** (TOOL, WORKFLOW, RUNTIME_PROMPT). Check each type and fill every row by the same rules. Each type that is present becomes a full event.

## Sheet `pr_types`: whole-PR type check

Some items also have three rows here. For each type, record whether the PR contains an in-scope behavior change of that type **anywhere in the PR**, whatever the `events` rows ask.

| Field | Rule |
|---|---|
| `present` | `YES`, `NO`, or `AMBIGUOUS`, using the same scope and type rules as above. |
| `code_evidence` | Required for `YES` and `AMBIGUOUS`: file + function or symbol + before → after. |
| `notes` | Optional. |

This sheet does not ask about tests. It has to agree with `events`: a type marked `YES` in `events` is `present = YES` here.
