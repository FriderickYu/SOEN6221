# Pilot study: assurance co-change in open-source LLM-agent systems

```
pilot_study/
├── REPORT.md                 findings, tables, figures, recommendations  (Outputs 1, 4, 5 and scope advice)
├── DETECTION_RULES.md        per-repo harness / test / eval detection rules (Output 2)
├── config/
│   ├── study.json            repos, time window, sampling seed and sizes
│   └── rules/<repo>.json     machine-readable rules used by the scripts
├── scripts/                  pipeline, run in numeric order
├── data/
│   ├── raw/                  mined commits, PR metadata (descriptions, linked issues)
│   ├── processed/            file/PR/event classifications, samples, statistics tables
│   └── pilot_dataset.csv     Output 3: one row per sampled harness change event, all brief §23 fields
├── annotation/
│   ├── ANNOTATION_GUIDE.md   step-by-step labelling guide, every column explained (中文: ANNOTATION_GUIDE_zh.md)
│   ├── CODEBOOK.md           labelling rules, short form (v1.2)
│   ├── packets/, recall/     one review packet per sampled PR (diffs + context)
│   ├── agent_labels/         LLM first-pass labels (JSONL)
│   └── human/                blind double-label sheets for two team members (brief §28)
└── figures/                  fig1–fig9 (PNG)
```

## Reproduce

Requirements: Python 3.10+ with `pandas matplotlib requests scipy statsmodels scikit-learn`, plus `git`. A GitHub token is optional: without one the scripts use unauthenticated access, which is limited to 60 requests per hour.

```bash
cd pilot_study/scripts
export PILOT_REPOS_DIR=~/pilot_repos          # where the clones go (≈1.6 GB)
python 01_mine_history.py --clone             # clone + mine first-parent history in the window
python 03_classify.py                         # rule-based file roles, inline-prompt detection, events
python 04_sample.py                           # stratified sample (seed 6221) + recall-check sample
python 02b_fetch_sample_pr_details.py         # PR descriptions/linked issues for sampled PRs
python 05_build_packets.py                    # review packets + blank annotation sheets
#   -> annotate (LLM first pass in annotation/agent_labels/, humans in annotation/human/)
python 06_analyze_population.py               # Output 1 + fig1–5
python 07_analyze_manual.py                   # Output 3/4 + fig6–9
python 08_agreement.py score                  # Cohen's kappa once human sheets are filled
```

`02_fetch_pr_metadata.py` fetches metadata for **all** merged PRs through GraphQL. It needs a token (`GITHUB_TOKEN` or `~/.github_token`) and is only required to recover the PR numbers of crewAI's rebase-merged commits.

## Human double-labelling (to do)

1. Two team members each take one of `annotation/human/double_label_A.csv` and `double_label_B.csv`. Each sheet covers 28 PRs and 43 events.
2. Read `annotation/ANNOTATION_GUIDE.md`. It explains every column, the allowed values and the procedure, and has worked examples.
3. For each row, open `annotation/packets/<repo>/PR<N>.md` and fill in the label columns **without looking at the other person's sheet or at `agent_labels/`**.
4. Record `minutes_spent` per PR.
5. Run `python 08_agreement.py score`. It reports Cohen's κ for A vs B, A vs LLM and B vs LLM, and writes the disagreements to `data/processed/disagreements_*.csv`.
