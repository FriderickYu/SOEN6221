# Group B Design (fixed before sampling)

Group B is the independent validation sample: 80 PRs, 20 per repository, with 15 flagged and 5 unflagged per repository (Proposal §V-E). This file fixes the frames, strata, quotas, probabilities, and metrics before the draw. Its SHA-256 is recorded in the organizer manifest.

## 1. Flagged part: 15 PRs per repository

**Frame:** the PRs that contributed at least one event to sample S (`formal_study/sample/s_prs.csv`, 421 PRs).

**Class:** assigned from the formal LLM records (`runs/formal-v1/outputs`) of the PR's S events. Priority order, so the classes are mutually exclusive:

- **A:** some event has `behavior_changed = AMBIGUOUS`, `test_correspondence = AMBIGUOUS`, or `test_correspondence = NO`.
- **B:** not A, and some event has `behavior_changed = NO`.
- **C:** all other PRs: every S event has behavior YES and correspondence YES.

**Runtime Prompt flag:** the PR has an S event whose candidate type is `RUNTIME_PROMPT`. The flag comes from the detector, not the LLM.

**Quotas per repository (6 cells, 15 PRs):**

| Class | RP = yes | RP = no |
|---|---|---|
| A | 3 | 3 |
| B | 2 | 2 |
| C | 3 | 2 |

**Shortfall rule**, applied in a fixed order (A-rp, A-no, B-rp, B-no, C-rp, C-no):

1. A cell with fewer PRs than its quota takes all of them.
2. Its deficit goes first to the other cell of the same class.
3. Any deficit left goes to cells in the order A-rp, A-no, C-rp, C-no, B-rp, B-no, each up to its capacity.

An empty cell gets n = 0, and the organizer manifest records every adjustment.

**Draw:** simple random sampling without replacement inside each cell. Cell members are sorted by PR key, then shuffled with seed `int(sha256(f"6221|B-F|{repo}|{class}|{rp}").hexdigest()[:16], 16)`. The first n are taken.

## 2. Unflagged part: 5 PRs per repository

**Frame:** in-scope PRs with `screen_status = NO_CANDIDATE`, excluding Group A and demonstration PRs (7,595 PRs).

**Layers:**

- **U1 (potential harness change):** the PR changes at least one file that is either
  - source code: `.py .pyi .ts .tsx .js .jsx .mjs .cjs .go .rs .java .kt .rb .sh`, or
  - an instruction or configuration file: `.md .mdx .j2 .jinja .jinja2 .txt .prompt .json .yaml .yml .toml`,

  and the file is not
  - test code, test support, CI configuration, or evaluation (detector roles),
  - a lock file,
  - a package manifest or version file (`pyproject.toml`, `package.json`, `setup.py/cfg`, `tsconfig*.json`, `_version.py`, `version.py/ts`),
  - under a documentation-type path (`docs/`, `doc/`, `website/`, `site/`, `examples/`, `cookbook/`, `.github/`, `.vscode/`, `.changeset/`, `assets/`, `images/`, `static/`), or
  - a README, CHANGELOG, CONTRIBUTING, LICENSE, CODE_OF_CONDUCT, SECURITY, or NOTICE file.
- **U0 (rest):** every other unflagged PR.

**Quotas per repository:** 4 from U1 and 1 from U0. If a layer has too few PRs, take all of them and move the difference to the other layer.

**Draw:** simple random sampling. The seed is `int(sha256(f"6221|B-U|{repo}|{layer}").hexdigest()[:16], 16)`, applied to members sorted by PR key.

## 3. Review order and blinding

The 80 PRs get IDs B001-B080 in a random order (seed label `B-order`), with flagged and unflagged PRs mixed.

Reviewer materials contain no LLM output, class, layer, quota, or reason for selection. The organizer folder (`group_b/organizer/`) holds the frames and probabilities. Reviewers must not open it until both independent submissions are saved.

## 4. Selection probabilities and weights

| Quantity | Formula | Use |
|---|---|---|
| Event in S | `pi_event = n_h / N_h` (in `s_events.csv`) | RQ1-RQ3 (LLM estimates) |
| PR in S | `pr_pi_S` (in `s_events.csv`, `s_prs.csv`) | first phase for flagged PRs |
| Flagged PR in B, given S | `pi_B_given_S = n_cell / N_cell` | second phase |
| Flagged PR in B | `pr_pi_S × pi_B_given_S`, weight = its inverse | detector PR-level precision |
| Unflagged PR in B | `n_layer / N_layer`, weight = its inverse | missed proportion, recall |
| S event checked in B | `pi_event × pi_B_given_S` (of its PR) | optional weighted LLM error rates; primary LLM agreement is unweighted (describes Group B) |

These are separate weight sets and are never pooled.

## 5. Review structure

**Events sheet:**

- flagged PRs: one row per S event, with the candidate type filled in;
- unflagged PRs: three rows (TOOL, WORKFLOW, RUNTIME_PROMPT), labeled in full.

**PR-types sheet (flagged PRs only):** three rows per PR. Each row records whether the type is present (YES / NO / AMBIGUOUS), with code evidence required for YES and AMBIGUOUS.

**Consistency rules:**

- The Codebook dependencies apply.
- An event with behavior YES must have its type marked present.
- Evidence is required for every present or ambiguous type.

## 6. Detector metrics

1. **PR-level precision:** among the 1,993 flagged PRs, the weighted share that has at least one harness type present (human reference). Reported overall and per repository. The event-level confirmed-candidate-type share is reported separately.
2. **Missed proportion among unflagged PRs:** the weighted share of unflagged PRs with at least one type present, estimated over 7,595 PRs. Reported per layer and overall.
3. **Recall:** `T_F / (T_F + T_U)`, where `T_F` is the weighted count of true positives among flagged PRs and `T_U` the weighted count of missed PRs among unflagged PRs. The scope is 9,630 in-scope PRs minus 42 excluded. AMBIGUOUS counts as NO in the main analysis and as YES in a sensitivity analysis.
4. **Uncertainty:**
   - Stratified bootstrap within sampling layers.
   - Exact intervals on the raw counts for each layer.
   - With 5 unflagged PRs per repository and U0 weights up to about 991, one positive moves the estimate a lot. If no positive is found, report an upper bound.
   - The missed proportion is not 1 − recall.

## 7. AI and process rules

- AI may help with sampling code, material generation, field checks, and statistics.
- Every case decision is made by a person: classification, correspondence, and adjudication.
- Reviewers use only the PR page, the Files changed view, base-commit links, and the archived diff named in the PR's packet.
- Reviewers do not see LLM predictions or each other's work before submitting.
- Both independent submissions are saved and agreement is computed before discussion. A third team member adjudicates unresolved cases.
- Group B is not used to revise the detector, Codebook, or LLM instructions.
