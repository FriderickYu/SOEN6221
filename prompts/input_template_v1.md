# PR to annotate

- review_item_id: {review_item_id}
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
