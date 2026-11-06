"""Online stages: preflight, enumerate, fetch.

Enumeration uses two independent GitHub sources and keeps both:
  1. Search API (`repo:X is:pr is:merged merged:A..B`) over date segments that are split until each segment
     returns <= search_segment_max_results; every page is archived and unique items must equal total_count.
  2. A complete page-by-page crawl of `GET /repos/{o}/{r}/pulls?state=closed&sort=created&direction=desc`
     (stable ordering), filtered locally by merged_at.
The union (keyed by repository + PR number) is then verified against the PR detail endpoint in `fetch`.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common import (REPOS, STUDY, WINDOW_END, WINDOW_START, GitHub, RawArchive, Run, fmt_ts, in_window, parse_ts,
                    read_raw, slug, utcnow, write_text_atomic, environment_versions)

API = STUDY["github"]["api_base"]


def done_requests(archive: RawArchive) -> dict[str, dict]:
    """logical_key -> last final record (2xx, or permanent 4xx). Used for checkpoint/resume."""
    done = {}
    for r in archive.load_requests():
        st = r.get("status")
        if r.get("logical_key") and st is not None and (200 <= st < 300 or st in (404, 406, 410, 422)):
            done[r["logical_key"]] = r
    return done


def load_body(rec: dict):
    body = read_raw(rec["stored_path"])
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return body


# ============================================================================================ preflight

def preflight(run: Run, gh: GitHub, archive: RawArchive) -> dict:
    info = {"run_id": run.run_id, "checked_at_utc": utcnow(), "authenticated": gh.authenticated,
            "token_source": gh.token_source, "environment": environment_versions(), "repositories": {}}
    rl = gh.get(f"{API}/rate_limit", kind="preflight", repository="", pr=None, rel_dir="preflight",
                name="rate_limit", ext="json", logical_key=f"preflight:rate_limit:{utcnow()}")
    info["rate_limit_status"] = rl.get("status")
    if rl.get("json"):
        info["rate_limit_core_limit"] = rl["json"]["resources"]["core"]["limit"]
        info["rate_limit_search_limit"] = rl["json"]["resources"]["search"]["limit"]
    for repo in REPOS:
        r = gh.get(f"{API}/repos/{repo}", kind="preflight", repository=repo, pr=None,
                   rel_dir=f"{slug(repo)}/repo", name="repo", ext="json", logical_key=f"{repo}:repo:{utcnow()}")
        j = r.get("json") or {}
        exp = next(x["expected_default_branch"] for x in STUDY["repositories"] if x["full_name"] == repo)
        info["repositories"][repo] = {"http_status": r.get("status"), "default_branch": j.get("default_branch"),
                                      "expected_default_branch": exp, "queried_at_utc": r.get("received_at_utc"),
                                      "repo_request_id": r.get("request_id"), "archived": r.get("stored_path")}
        run.log("preflight", "OK" if r.get("ok") else "ERROR", f"default_branch={j.get('default_branch')}", repo)
    write_text_atomic(run.output / "preflight.json", json.dumps(info, indent=2))
    return info


# ============================================================================================ enumerate

def month_segments(start: str, end: str) -> list[tuple[dt.datetime, dt.datetime]]:
    s, e = parse_ts(start), parse_ts(end)
    segs, cur = [], s
    while cur < e:
        nxt = (cur.replace(day=1) + dt.timedelta(days=32)).replace(day=1, hour=0, minute=0, second=0)
        nxt = min(nxt, e)
        segs.append((cur, nxt))
        cur = nxt
    return segs


def search_iso(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def search_segment(run: Run, gh: GitHub, done: dict, repo: str, s: dt.datetime, e: dt.datetime,
                   label: str = "window") -> dict:
    """Search one half-open segment [s, e). Returns a ledger row; items in row['items']."""
    e_incl = e - dt.timedelta(seconds=1)
    q = f"repo:{repo} is:pr is:merged merged:{search_iso(s)}..{search_iso(e_incl)}"
    per_page = 100
    items, req_ids, total, incomplete, page = {}, [], None, False, 1
    while True:
        key = f"{repo}:search:{fmt_ts(s)}..{fmt_ts(e)}:p{page}"
        if key in done and done[key].get("status") == 200:
            rec = done[key]
            j = load_body(rec)
        else:
            rec = gh.get(f"{API}/search/issues", params={"q": q, "per_page": per_page, "page": page,
                                                         "sort": "created", "order": "asc"},
                         kind="enumerate_search", repository=repo, pr=None, resource="search",
                         rel_dir=f"{slug(repo)}/search/{fmt_ts(s)[:10]}_{fmt_ts(e)[:10]}".replace(":", ""),
                         name=f"{label}_{fmt_ts(s).replace(':', '')}_{fmt_ts(e).replace(':', '')}_p{page}",
                         ext="json", logical_key=key)
            if not rec.get("ok"):
                return {"repository": repo, "segment_start_utc": fmt_ts(s), "segment_end_utc_exclusive": fmt_ts(e),
                        "query": q, "status": "FAILED", "total_count": total, "unique_items": len(items),
                        "pages": page - 1, "incomplete_results": incomplete, "request_ids": req_ids,
                        "reason": f"http {rec.get('status')}", "items": items, "label": label}
            j = rec["json"]
        req_ids.append(rec["request_id"])
        total = j["total_count"]
        incomplete = incomplete or bool(j.get("incomplete_results"))
        for it in j["items"]:
            items[it["number"]] = {"number": it["number"], "merged_at": (it.get("pull_request") or {}).get("merged_at"),
                                   "html_url": it.get("html_url"), "source_request_id": rec["request_id"]}
        if total > STUDY["github"]["search_segment_max_results"]:
            break
        if page * per_page >= total or not j["items"]:
            break
        page += 1
    row = {"repository": repo, "segment_start_utc": fmt_ts(s), "segment_end_utc_exclusive": fmt_ts(e), "query": q,
           "total_count": total, "unique_items": len(items), "pages": page, "incomplete_results": incomplete,
           "request_ids": req_ids, "items": items, "label": label}
    if total is not None and total > STUDY["github"]["search_segment_max_results"]:
        row.update(status="SPLIT", reason="total_count above segment cap")
    elif incomplete or len(items) != total:
        row.update(status="MISMATCH", reason=f"unique {len(items)} vs total {total}; incomplete={incomplete}")
    else:
        row.update(status="COMPLETE", reason="")
    return row


def enumerate_search(run: Run, gh: GitHub, done: dict, repo: str, start: str, end: str) -> list[dict]:
    queue = month_segments(start, end)
    ledger = []
    while queue:
        s, e = queue.pop(0)
        row = search_segment(run, gh, done, repo, s, e)
        if row["status"] in ("SPLIT", "MISMATCH") and (e - s) > dt.timedelta(hours=1):
            mid = s + (e - s) / 2
            mid = mid.replace(microsecond=0)
            run.log("enumerate_search", row["status"], f"{fmt_ts(s)}..{fmt_ts(e)} {row['reason']}; splitting", repo)
            row["status"] = "SUPERSEDED_BY_SPLIT"
            ledger.append(row)
            queue[0:0] = [(s, mid), (mid, e)]
            continue
        ledger.append(row)
        run.log("enumerate_search", "OK" if row["status"] == "COMPLETE" else row["status"],
                f"{fmt_ts(s)}..{fmt_ts(e)} total={row['total_count']} unique={row['unique_items']}", repo)
    return ledger


def boundary_probe(run: Run, gh: GitHub, done: dict, repo: str) -> list[dict]:
    """One day on each side of the window; documents merged_at boundary handling (not part of the inventory)."""
    s, e = parse_ts(WINDOW_START), parse_ts(WINDOW_END)
    rows = []
    for a, b, lab in ((s - dt.timedelta(days=1), s, "probe_before"), (e, e + dt.timedelta(days=1), "probe_after")):
        r = search_segment(run, gh, done, repo, a, b, label=lab)
        rows.append(r)
    return rows


def crawl_pull_list(run: Run, gh: GitHub, done: dict, repo: str, max_pages: int | None = None) -> dict:
    items, req_ids, page = {}, [], 1
    status, reason = "COMPLETE", ""
    while True:
        key = f"{repo}:pulls_list:closed:created_desc:p{page}"
        if key in done and done[key].get("status") == 200:
            rec = done[key]
            arr = load_body(rec)
        else:
            rec = gh.get(f"{API}/repos/{repo}/pulls", params={"state": "closed", "sort": "created",
                                                               "direction": "desc", "per_page": 100, "page": page},
                         kind="enumerate_pulls_list", repository=repo, pr=None,
                         rel_dir=f"{slug(repo)}/pulls_list", name=f"closed_created_desc_p{page:04d}", ext="json",
                         logical_key=key)
            if not rec.get("ok"):
                status, reason = "FAILED", f"page {page} http {rec.get('status')}"
                break
            arr = rec["json"]
        req_ids.append(rec["request_id"])
        for it in arr:
            items[it["number"]] = {"number": it["number"], "merged_at": it.get("merged_at"),
                                   "base_ref": (it.get("base") or {}).get("ref"),
                                   "merge_commit_sha": it.get("merge_commit_sha"), "source_request_id": rec["request_id"]}
        if len(arr) < 100:
            break
        page += 1
        if max_pages and page > max_pages:
            status, reason = "TRUNCATED_BY_SMOKE_LIMIT", f"stopped after {max_pages} pages"
            break
    run.log("enumerate_pulls_list", "OK" if status == "COMPLETE" else status,
            f"pages={page} closed_prs={len(items)} {reason}", repo)
    return {"repository": repo, "status": status, "reason": reason, "pages": page, "closed_prs_seen": len(items),
            "request_ids": req_ids, "items": items}


def enumerate_repo(run: Run, gh: GitHub, archive: RawArchive, repo: str, start: str = WINDOW_START,
                   end: str = WINDOW_END, crawl_list: bool = True, list_max_pages: int | None = None) -> dict:
    done = done_requests(archive)
    ledger = enumerate_search(run, gh, done, repo, start, end)
    probes = boundary_probe(run, gh, done, repo)
    crawl = crawl_pull_list(run, gh, done, repo, list_max_pages) if crawl_list else None
    union: dict[int, dict] = {}
    for row in ledger:
        if row["status"] == "SUPERSEDED_BY_SPLIT":
            continue
        for n, it in row["items"].items():
            u = union.setdefault(int(n), {"number": int(n), "sources": set(), "merged_at_search": None,
                                         "merged_at_list": None, "base_ref_list": None})
            u["sources"].add("search")
            u["merged_at_search"] = it["merged_at"]
    if crawl:
        for n, it in crawl["items"].items():
            if it["merged_at"] and start <= it["merged_at"] < end:
                u = union.setdefault(int(n), {"number": int(n), "sources": set(), "merged_at_search": None,
                                             "merged_at_list": None, "base_ref_list": None})
                u["sources"].add("pulls_list")
                u["merged_at_list"] = it["merged_at"]
                u["base_ref_list"] = it["base_ref"]
    out = {"repository": repo, "window_start_utc": start, "window_end_utc_exclusive": end,
           "enumerated_at_utc": utcnow(),
           "search_ledger": [{k: v for k, v in r.items() if k != "items"} for r in ledger],
           "boundary_probe": [{**{k: v for k, v in r.items() if k != "items"},
                               "numbers": sorted(int(n) for n in r["items"])} for r in probes],
           "pulls_list": {k: v for k, v in crawl.items() if k != "items"} if crawl else None,
           "union": [{**u, "sources": sorted(u["sources"])} for u in sorted(union.values(), key=lambda x: x["number"])]}
    p = run.evidence / "enumeration" / f"{slug(repo)}_enumeration.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(p, json.dumps(out, indent=1))
    only_s = sum(1 for u in union.values() if u["sources"] == {"search"})
    only_l = sum(1 for u in union.values() if u["sources"] == {"pulls_list"})
    run.log("enumerate", "OK", f"union={len(union)} search_only={only_s} list_only={only_l}", repo)
    return out


# ============================================================================================ fetch

def fetch_pr(run: Run, gh: GitHub, done: dict, repo: str, n: int, default_branch: str) -> dict:
    """Fetch detail for any enumerated PR; files + diff only for PRs whose base is the default branch."""
    d = f"{slug(repo)}/pr/{n}"
    res = {"repository": repo, "number": n}
    key = f"{repo}#{n}:detail"
    rec = done.get(key) or gh.get(f"{API}/repos/{repo}/pulls/{n}", kind="pr_detail", repository=repo, pr=n,
                                  rel_dir=d, name="detail", ext="json", logical_key=key)
    res["detail_status"] = rec.get("status")
    if rec.get("status") != 200:
        run.log("fetch", "ERROR", f"detail http {rec.get('status')}", repo, n)
        return res
    detail = rec.get("json") or load_body(rec)
    base_ref = detail["base"]["ref"]
    if base_ref != default_branch or not in_window(detail.get("merged_at")):
        res["fetched"] = "detail_only"
        return res
    # files, paginated (API cap 3,000 files = 30 pages of 100)
    cap_pages = STUDY["github"]["files_api_cap"] // STUDY["github"]["files_page_size"]
    page = 1
    while page <= cap_pages:
        key = f"{repo}#{n}:files:p{page}"
        rec = done.get(key) or gh.get(f"{API}/repos/{repo}/pulls/{n}/files",
                                      params={"per_page": STUDY["github"]["files_page_size"], "page": page},
                                      kind="pr_files", repository=repo, pr=n, rel_dir=d, name=f"files_p{page:02d}",
                                      ext="json", logical_key=key)
        if rec.get("status") != 200:
            run.log("fetch", "ERROR", f"files page {page} http {rec.get('status')}", repo, n)
            break
        arr = rec.get("json") if "json" in rec else load_body(rec)
        if len(arr) < STUDY["github"]["files_page_size"]:
            break
        page += 1
    key = f"{repo}#{n}:diff"
    rec = done.get(key) or gh.get(f"{API}/repos/{repo}/pulls/{n}", accept="application/vnd.github.diff",
                                  kind="pr_diff", repository=repo, pr=n, rel_dir=d, name="pr", ext="diff",
                                  logical_key=key)
    res["diff_status"] = rec.get("status")
    res["fetched"] = "full"
    return res


def fetch_all(run: Run, gh: GitHub, archive: RawArchive, repo: str, default_branch: str,
              numbers: list[int] | None = None) -> None:
    enum_p = run.evidence / "enumeration" / f"{slug(repo)}_enumeration.json"
    if numbers is None:
        numbers = [u["number"] for u in json.loads(enum_p.read_text(encoding="utf-8"))["union"]]
    done = done_requests(archive)
    todo = numbers
    run.log("fetch", "START", f"{len(todo)} PRs", repo)
    lock = threading.Lock()
    counter = {"n": 0}
    with ThreadPoolExecutor(max_workers=STUDY["github"]["fetch_workers"]) as ex:
        futs = {ex.submit(fetch_pr, run, gh, done, repo, n, default_branch): n for n in todo}
        for f in as_completed(futs):
            n = futs[f]
            try:
                f.result()
            except Exception as e:  # keep going; the PR is retried on the next resume
                run.log("fetch", "EXCEPTION", f"{type(e).__name__}: {str(e)[:200]}", repo, n)
            with lock:
                counter["n"] += 1
                if counter["n"] % 100 == 0:
                    run.log("fetch", "PROGRESS", f"{counter['n']}/{len(todo)}", repo)
                    write_text_atomic(run.logs / f"checkpoint_fetch_{slug(repo)}.json",
                                      json.dumps({"repository": repo, "completed": counter["n"], "total": len(todo),
                                                  "updated_at_utc": utcnow()}))
    write_text_atomic(run.logs / f"checkpoint_fetch_{slug(repo)}.json",
                      json.dumps({"repository": repo, "completed": counter["n"], "total": len(todo),
                                  "updated_at_utc": utcnow(), "finished": True}))
    run.log("fetch", "DONE", f"{counter['n']} PRs processed", repo)
