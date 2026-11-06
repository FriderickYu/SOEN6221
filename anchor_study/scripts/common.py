"""Shared infrastructure for the SOEN 6221 Anchor collection.

* configuration and run directories
* structured English logging (JSONL) with the fields required by the design
* write-once raw archive: every response body is stored gzip-compressed under a content-addressed name,
  and every request is recorded in raw/<run_id>/requests.jsonl (no credentials are ever written)
* a GitHub REST client with rate-limit handling, bounded exponential backoff and Retry-After support
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]          # anchor_study/
CONFIG_DIR = ROOT / "config"
STUDY = json.loads((CONFIG_DIR / "study.json").read_text(encoding="utf-8"))
REPOS = [r["full_name"] for r in STUDY["repositories"]]
SHORT = {r["full_name"]: r["short_name"] for r in STUDY["repositories"]}
WINDOW_START = STUDY["window"]["start_utc"]
WINDOW_END = STUDY["window"]["end_utc_exclusive"]


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def fmt_ts(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def in_window(ts: str | None) -> bool:
    return bool(ts) and WINDOW_START <= ts < WINDOW_END


def slug(repo: str) -> str:
    return repo.replace("/", "_")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path: Path, data: bytes) -> None:
    """Write to a temporary file, verify, then rename into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if tmp.stat().st_size != len(data):
        tmp.unlink(missing_ok=True)
        raise IOError(f"short write for {path}")
    os.replace(tmp, path)


def write_text_atomic(path: Path, text: str) -> None:
    write_atomic(path, text.encode("utf-8"))


class Run:
    """Directory layout of one run. Smoke runs live under smoke/ so they never mix with the deliverable."""

    def __init__(self, run_id: str, smoke: bool = False):
        self.run_id = run_id
        self.smoke = smoke
        base = ROOT / "smoke" if smoke else ROOT
        self.base = base
        self.raw = base / "raw" / run_id
        self.evidence = base / "evidence" / run_id
        self.logs = base / "logs" / run_id
        self.output = base / "output" / run_id
        for d in (self.raw, self.evidence, self.logs, self.output):
            d.mkdir(parents=True, exist_ok=True)
        self._log_lock = threading.Lock()
        self.log_path = self.logs / "pipeline.jsonl"

    def rel(self, p: Path) -> str:
        """Path relative to anchor_study/ with forward slashes (used in all CSV references)."""
        return Path(os.path.relpath(p, ROOT)).as_posix()

    def log(self, stage: str, status: str, reason: str = "", repository: str = "", pr: int | None = None,
            attempt: int | None = None, **extra: Any) -> None:
        rec = {"timestamp_utc": utcnow(), "run_id": self.run_id, "stage": stage, "repository": repository,
               "pull_request_number": pr, "status": status, "attempt": attempt, "reason": reason}
        rec.update(extra)
        line = json.dumps(rec, ensure_ascii=False)
        with self._log_lock:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        if status not in ("OK", "SKIP_DONE"):
            print(f"[{rec['timestamp_utc']}] {stage} {repository} {pr or ''} {status} {reason}", flush=True)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # a torn final line after an interruption; the request is simply redone
    return out


def append_jsonl(path: Path, rec: dict, lock: threading.Lock) -> None:
    line = json.dumps(rec, ensure_ascii=False)
    with lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()


# --------------------------------------------------------------------------------------------- token

def load_token() -> tuple[str | None, str]:
    """Return (token, source_description). The token value itself is never logged or written."""
    env = STUDY["github"]["token_env_var"]
    if os.environ.get(env):
        return os.environ[env].strip(), f"env:{env}"
    for cand in STUDY["github"]["token_file_candidates"]:
        p = Path(cand).expanduser()
        if not p.is_absolute():
            p = (ROOT / p).resolve()
        if p.exists():
            tok = p.read_text(encoding="utf-8").strip()
            if tok:
                return tok, f"file:{cand}"
    return None, "none"


# --------------------------------------------------------------------------------------------- archive

class RawArchive:
    """Write-once, content-addressed archive of response bodies plus a request log."""

    def __init__(self, run: Run):
        self.run = run
        self.req_log = run.raw / "requests.jsonl"
        self.lock = threading.Lock()
        self._counter = 0

    def next_request_id(self) -> str:
        with self.lock:
            self._counter += 1
            return f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f')}-{self._counter:06d}"

    def store(self, rel_dir: str, name: str, ext: str, body: bytes) -> tuple[str, str, int]:
        """Store body gzip-compressed as <rel_dir>/<name>.<sha12>.<ext>.gz. Returns (rel_path, sha256, n_bytes)."""
        digest = sha256_bytes(body)
        path = self.run.raw / rel_dir / f"{name}.{digest[:12]}.{ext}.gz"
        if path.exists():
            # same content already archived: verify instead of rewriting (raw files are read-only)
            with gzip.open(path, "rb") as f:
                if sha256_bytes(f.read()) == digest:
                    return self.run.rel(path), digest, len(body)
            path = path.with_name(path.name.replace(".gz", f".dup{int(time.time())}.gz"))
        write_atomic(path, gzip.compress(body, compresslevel=6, mtime=0))
        with gzip.open(path, "rb") as f:  # verify lossless round trip before recording
            if sha256_bytes(f.read()) != digest:
                raise IOError(f"archive verification failed for {path}")
        try:
            os.chmod(path, 0o444)
        except OSError:
            pass
        return self.run.rel(path), digest, len(body)

    def record(self, rec: dict) -> None:
        append_jsonl(self.req_log, rec, self.lock)

    def load_requests(self) -> list[dict]:
        return read_jsonl(self.req_log)


def read_raw(rel_path: str) -> bytes:
    with gzip.open(ROOT / rel_path, "rb") as f:
        return f.read()


# --------------------------------------------------------------------------------------------- GitHub client

KEEP_HEADERS = ["date", "etag", "last-modified", "link", "content-type", "x-github-request-id",
                "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset", "x-ratelimit-resource",
                "x-ratelimit-used", "retry-after", "x-github-api-version-selected"]


class GitHub:
    def __init__(self, run: Run, archive: RawArchive):
        self.run = run
        self.archive = archive
        cfg = STUDY["github"]
        self.cfg = cfg
        token, self.token_source = load_token()
        self.authenticated = token is not None
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "X-GitHub-Api-Version": cfg["api_version"]})
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        self.rl_lock = threading.Lock()
        self.rl: dict[str, dict] = {}       # resource -> {"remaining": int, "reset": int}
        self.last_search = 0.0

    # -- rate limiting -----------------------------------------------------------------------------
    def _wait_budget(self, resource: str) -> None:
        while True:
            with self.rl_lock:
                st = self.rl.get(resource)
                if resource == "search":
                    gap = self.cfg["search_min_interval_seconds"] - (time.time() - self.last_search)
                    if gap <= 0 and (not st or st["remaining"] > 1 or time.time() > st["reset"]):
                        self.last_search = time.time()
                        return
                    wait = max(gap, (st["reset"] - time.time() + 2) if st and st["remaining"] <= 1 else 0, 0.2)
                else:
                    reserve = self.cfg["core_rate_reserve"]
                    if not st or st["remaining"] > reserve or time.time() > st["reset"]:
                        if st:
                            st["remaining"] -= 1
                        return
                    wait = st["reset"] - time.time() + 3
            if wait > 30:
                self.run.log("ratelimit", "WAIT", f"{resource} budget low; sleeping {int(wait)}s until reset")
            time.sleep(min(wait, 900))

    def _update_rl(self, resp: requests.Response, resource: str) -> None:
        h = resp.headers
        if "x-ratelimit-remaining" in h:
            with self.rl_lock:
                self.rl[h.get("x-ratelimit-resource", resource)] = {
                    "remaining": int(h["x-ratelimit-remaining"]), "reset": int(h.get("x-ratelimit-reset", 0))}

    # -- request -----------------------------------------------------------------------------------
    def get(self, url: str, *, params: dict | None = None, accept: str = "application/vnd.github+json",
            kind: str, repository: str, pr: int | None, rel_dir: str, name: str, ext: str,
            resource: str = "core", logical_key: str = "") -> dict:
        """GET with retries. Archives every received body. Returns the request record plus 'body' (bytes) and
        'json' (parsed, if JSON). Final failure returns a record with ok=False."""
        max_attempts = self.cfg["max_attempts"]
        last: dict = {}
        for attempt in range(1, max_attempts + 1):
            self._wait_budget(resource)
            rid = self.archive.next_request_id()
            t0 = time.time()
            rec = {"request_id": rid, "logical_key": logical_key, "kind": kind, "repository": repository,
                   "pull_request_number": pr, "method": "GET", "url": url, "params": params or {},
                   "accept": accept, "attempt": attempt, "requested_at_utc": utcnow()}
            try:
                resp = self.s.get(url, params=params, headers={"Accept": accept}, timeout=(15, 180))
            except requests.RequestException as ex:
                rec.update({"status": None, "error": type(ex).__name__, "elapsed_ms": int((time.time() - t0) * 1000),
                            "ok": False})
                self.archive.record(rec)
                self.run.log(kind, "RETRY", f"network error {type(ex).__name__}", repository, pr, attempt)
                time.sleep(min(self.cfg["backoff_cap_seconds"], 2 ** attempt + random.random()))
                last = rec
                continue
            body = resp.content
            self._update_rl(resp, resource)
            stored, digest, nbytes = self.archive.store(rel_dir, f"{name}.http{resp.status_code}", ext if resp.ok else "err", body)
            rec.update({"status": resp.status_code, "received_at_utc": utcnow(),
                        "elapsed_ms": int((time.time() - t0) * 1000), "body_bytes": nbytes, "body_sha256": digest,
                        "stored_path": stored, "headers": {k: resp.headers[k] for k in KEEP_HEADERS if k in resp.headers},
                        "final_url": resp.url.split("?")[0], "ok": resp.ok})
            self.archive.record(rec)
            if resp.ok:
                rec["body"] = body
                if "json" in resp.headers.get("content-type", ""):
                    rec["json"] = json.loads(body)
                return rec
            text = body[:500].decode("utf-8", "replace").lower()
            retry_after = resp.headers.get("retry-after")
            limited = resp.status_code in (403, 429) and (
                resp.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in text or retry_after)
            if limited:
                if retry_after:
                    wait = int(retry_after) + 1
                elif resp.headers.get("x-ratelimit-reset"):
                    wait = max(5, int(resp.headers["x-ratelimit-reset"]) - int(time.time()) + 3)
                else:
                    wait = min(self.cfg["backoff_cap_seconds"], 60 * attempt)
                self.run.log(kind, "RETRY", f"rate limited http {resp.status_code}; wait {wait}s", repository, pr, attempt)
                time.sleep(min(wait, 3700))
                last = rec
                continue
            if resp.status_code >= 500 or resp.status_code == 408:
                self.run.log(kind, "RETRY", f"http {resp.status_code}", repository, pr, attempt)
                time.sleep(min(self.cfg["backoff_cap_seconds"], 2 ** attempt + random.random()))
                last = rec
                continue
            # 4xx other than rate limiting (404, 406 diff too large, 422 ...): permanent for this representation
            rec["body"] = body
            self.run.log(kind, "HTTP_ERROR", f"http {resp.status_code}", repository, pr, attempt)
            return rec
        last["ok"] = False
        last["exhausted"] = True
        self.run.log(kind, "FAILED", "retries exhausted", repository, pr, max_attempts)
        return last


# --------------------------------------------------------------------------------------------- git helpers

def repo_git_dir(repo: str) -> Path:
    return ROOT / STUDY["git"]["repos_dir"] / f"{slug(repo)}.git"


def git(repo: str, *args: str, check: bool = True, input_bytes: bytes | None = None) -> bytes:
    out = subprocess.run(["git", "-c", "core.longpaths=true", "--git-dir", str(repo_git_dir(repo)), *args],
                         capture_output=True, check=False, input=input_bytes)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {out.stderr.decode('utf-8', 'replace')[:300]}")
    return out.stdout


class CatFile:
    """Persistent `git cat-file --batch` reader (accepts full or abbreviated object ids)."""

    def __init__(self, repo: str):
        self.p = subprocess.Popen(["git", "--git-dir", str(repo_git_dir(repo)), "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def get(self, obj: str) -> bytes | None:
        self.p.stdin.write((obj + "\n").encode("utf-8"))
        self.p.stdin.flush()
        header = self.p.stdout.readline().decode("utf-8", "replace").split()
        if len(header) < 3 or header[1] in ("missing", "ambiguous"):
            return None
        size = int(header[2])
        data = self.p.stdout.read(size)
        self.p.stdout.read(1)
        return data

    def close(self) -> None:
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


def environment_versions() -> dict:
    def ver(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
        except Exception:
            return ""
    import matplotlib, pandas  # noqa: E401
    return {"python": sys.version.split()[0], "platform": platform.platform(), "requests": requests.__version__,
            "pandas": pandas.__version__, "matplotlib": matplotlib.__version__, "git": ver(["git", "--version"])}
