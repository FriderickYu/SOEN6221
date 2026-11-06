"""Offline evidence assembly: choose the adopted archived response per logical request and check completeness."""
from __future__ import annotations

import gzip
import json
from collections import defaultdict
from pathlib import Path

from common import ROOT, STUDY, Run, read_jsonl, read_raw, slug
from diffparse import files_from_patches, parse_diff

FINAL_STATUSES = (404, 406, 410, 422)


class RequestIndex:
    def __init__(self, run: Run):
        self.by_key: dict[str, list[dict]] = defaultdict(list)
        self.all = read_jsonl(run.raw / "requests.jsonl")
        for r in self.all:
            if r.get("logical_key"):
                self.by_key[r["logical_key"]].append(r)

    def adopted(self, key: str) -> dict | None:
        """Latest successful record; else latest permanent-error record; else latest attempt (for reporting)."""
        recs = self.by_key.get(key, [])
        ok = [r for r in recs if r.get("status") and 200 <= r["status"] < 300]
        if ok:
            return ok[-1]
        fin = [r for r in recs if r.get("status") in FINAL_STATUSES]
        if fin:
            return fin[-1]
        return recs[-1] if recs else None


def load_json(rec: dict):
    return json.loads(read_raw(rec["stored_path"]))


def recovered_meta_path(run: Run, repo: str, n: int) -> Path:
    return run.evidence / "git_recovered" / slug(repo) / f"PR{n}.meta.json"


def pr_evidence(run: Run, idx: RequestIndex, repo: str, n: int, load_diff: bool = True) -> dict:
    ev = {"repository": repo, "number": n, "reasons": [], "evidence_ids": {}}
    drec = idx.adopted(f"{repo}#{n}:detail")
    ev["detail_rec"] = drec
    if not drec or drec.get("status") != 200:
        ev["detail"] = None
        ev["evidence_status"] = "UNAVAILABLE"
        ev["reasons"].append("DETAIL_NOT_RETRIEVED" if not drec else f"DETAIL_HTTP_{drec.get('status')}")
        return ev
    ev["detail"] = load_json(drec)
    ev["evidence_ids"]["detail"] = drec["request_id"]
    changed_files = ev["detail"].get("changed_files")
    cap = STUDY["github"]["files_api_cap"]
    page_size = STUDY["github"]["files_page_size"]

    # ---- files list (paginated)
    files, page, files_ok, file_recs = [], 1, True, []
    while True:
        r = idx.adopted(f"{repo}#{n}:files:p{page}")
        if r is None:
            files_ok = page > 1 and False
            if page == 1:
                ev["reasons"].append("FILES_NOT_RETRIEVED")
            else:
                ev["reasons"].append(f"FILES_PAGE_{page}_MISSING")
            files_ok = False
            break
        if r.get("status") != 200:
            ev["reasons"].append(f"FILES_PAGE_{page}_HTTP_{r.get('status')}")
            files_ok = False
            break
        file_recs.append(r)
        arr = load_json(r)
        files += arr
        if len(arr) < page_size or page * page_size >= cap:
            break
        page += 1
    ev["files_list"] = files
    ev["files_request_ids"] = [r["request_id"] for r in file_recs]
    ev["n_files_list"] = len(files)
    ev["files_cap_hit"] = len(files) >= cap
    if files_ok and changed_files is not None and len(files) != changed_files:
        ev["reasons"].append(f"FILES_COUNT_MISMATCH_{len(files)}_VS_{changed_files}")
        files_ok = False
    if ev["files_cap_hit"]:
        ev["reasons"].append("FILES_API_CAP_3000")
        files_ok = False
    ev["files_ok"] = files_ok
    ev["n_patch_missing"] = sum(1 for f in files if "patch" not in f)
    ev["n_patch_missing_text"] = sum(1 for f in files if "patch" not in f and f.get("changes", 0) > 0)
    file_paths = {f["filename"] for f in files}

    # ---- API diff
    dr = idx.adopted(f"{repo}#{n}:diff")
    ev["diff_rec"] = dr
    api_diff_ok = False
    parsed_api = None
    if dr is None:
        ev["reasons"].append("DIFF_NOT_RETRIEVED")
    elif dr.get("status") != 200:
        ev["reasons"].append(f"DIFF_HTTP_{dr.get('status')}")
    else:
        ev["evidence_ids"]["diff"] = dr["request_id"]
        if load_diff:
            text = read_raw(dr["stored_path"]).decode("utf-8", "replace")
            parsed_api = parse_diff(text)
            diff_paths = {f["path"] for f in parsed_api}
            ev["n_files_diff"] = len(parsed_api)
            ev["n_binary_diff"] = sum(1 for f in parsed_api if f["binary"])
            ev["n_header_only_diff"] = sum(1 for f in parsed_api if f["header_only"] and not f["binary"])
            if changed_files is not None and len(parsed_api) != changed_files:
                ev["reasons"].append(f"DIFF_FILE_COUNT_{len(parsed_api)}_VS_{changed_files}")
            elif files_ok and diff_paths != file_paths:
                ev["reasons"].append("DIFF_PATHS_DIFFER_FROM_FILES_LIST")
            else:
                api_diff_ok = True
        else:
            api_diff_ok = True
    ev["api_diff_ok"] = api_diff_ok

    # ---- git-recovered diff (only produced for gaps)
    meta_p = recovered_meta_path(run, repo, n)
    rec_ok, parsed_rec = False, None
    if meta_p.exists():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        ev["recovered_meta"] = meta
        if meta.get("verified"):
            rec_ok = True
            ev["evidence_ids"]["git_recovered_diff"] = meta["evidence_id"]
            if load_diff:
                with gzip.open(ROOT / meta["stored_path"], "rb") as fh:
                    parsed_rec = parse_diff(fh.read().decode("utf-8", "replace"))
        else:
            ev["reasons"].append("GIT_RECOVERY_NOT_VERIFIED:" + ",".join(meta.get("problems", [])))

    # ---- adopted change evidence and status
    if api_diff_ok and (files_ok or not files):
        ev["diff_source"], ev["parsed"] = "API_DIFF", parsed_api
        ev["evidence_status"] = "COMPLETE" if files_ok else "PARTIAL"
    elif rec_ok:
        ev["diff_source"], ev["parsed"] = "GIT_RECOVERED", parsed_rec
        ev["evidence_status"] = "COMPLETE"
    elif api_diff_ok:
        ev["diff_source"], ev["parsed"] = "API_DIFF", parsed_api
        ev["evidence_status"] = "PARTIAL"
    elif files:
        ev["diff_source"], ev["parsed"] = "FILES_API_PATCHES", (files_from_patches(files) if load_diff else None)
        ev["evidence_status"] = "PARTIAL"
    else:
        ev["diff_source"], ev["parsed"] = "NONE", None
        ev["evidence_status"] = "UNAVAILABLE"
    if ev["evidence_status"] == "COMPLETE" and not files_ok and ev["diff_source"] == "API_DIFF":
        ev["evidence_status"] = "PARTIAL"
    return ev
