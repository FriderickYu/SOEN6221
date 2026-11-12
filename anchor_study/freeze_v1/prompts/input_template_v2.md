# Candidate event to annotate

- event_id: {event_id}
- review_item_id: {review_item_id}
- **Candidate harness type: {candidate_harness_type}** (judge only this type)
- Repository: {repository}
- Pull request: #{pull_request_number} ({pr_url})
- Merged at (UTC): {merged_at_utc}
- Base → head: {base_sha} → {head_sha}
- Changed files: {changed_files} (+{additions} / -{deletions})

## Title

{title}

## Description

{body}

## Changed files

| Status | File | + | - |
|---|---|---|---|
{file_rows}

## Full diff (base → final merged state)

```diff
{diff}
```

## Pre-change source context (reference only)

Changed source files as they were at the base commit. Whole files are shown when small; otherwise windows around each changed region (old line numbers). Test, documentation, lock, and generated files are omitted.

{base_context}
