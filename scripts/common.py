"""Shared helpers for the SOEN 6221 assurance co-change pilot study."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
FIGURES = ROOT / "figures"
ANNOTATION = ROOT / "annotation"

STUDY = json.loads((CONFIG / "study.json").read_text(encoding="utf-8"))


def repos_dir() -> Path:
    """Where the git clones live. Override with PILOT_REPOS_DIR."""
    return Path(os.environ.get("PILOT_REPOS_DIR", STUDY["repos_dir_default"])).expanduser()


def slug(repo: str) -> str:
    return repo.replace("/", "_")


def clone_path(repo: str) -> Path:
    return repos_dir() / slug(repo)


def git(repo: str, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(clone_path(repo)), *args],
        capture_output=True, check=True,
    )
    return out.stdout.decode("utf-8", errors="replace")


def load_rules(repo: str) -> dict:
    return json.loads((CONFIG / "rules" / f"{slug(repo)}.json").read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def github_token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok.strip()
    p = Path.home() / ".github_token"
    if p.exists():
        return p.read_text(encoding="utf-8").strip() or None
    return None


PR_PATTERNS = [
    re.compile(r"\(#(\d+)\)\s*$"),            # squash merge: "subject (#123)"
    re.compile(r"^Merge pull request #(\d+)"),  # merge commit / squash with merge-style subject
    re.compile(r"\(#(\d+)\)"),                 # "(#123)" elsewhere in subject (fallback)
]


def parse_pr_number(subject: str) -> int | None:
    for pat in PR_PATTERNS:
        m = pat.search(subject)
        if m:
            return int(m.group(1))
    return None
