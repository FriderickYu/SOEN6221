"""AST-based detector for prompt text embedded in Python source.

A diff-line regex only sees lines that contain e.g. `SYSTEM_PROMPT =`; an edit in the middle of a
multi-line triple-quoted prompt slips through. Here we compare the set of *model-facing-looking*
string literals (>= 4 words) before and after a commit:

  kept:     strings assigned to prompt-like names (SYSTEM_PROMPT, *_DESCRIPTION, *_INSTRUCTIONS...),
            prompt-like keyword arguments (description=, instructions=, system_prompt=, backstory=...),
            docstrings of @tool / @function_tool functions (sent to the model as the tool description)
  dropped:  everything else (docstrings, error/log messages, SQL, tool *output* messages)
  (v1 of this detector kept all >=4-word literals; its precision on a 42-hit sample was ~30%.)

A file "changes prompt text" if the two sets differ. This trades precision for recall; the manual
review measures the precision.
"""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

TOOL_DECORATORS = {"tool", "function_tool", "register_tool"}
MIN_WORDS = 4


class CatFile:
    """Persistent `git cat-file --batch` (fast, and avoids Windows long-path issues of `git show rev:path`)."""

    def __init__(self, repo_dir: Path):
        self.p = subprocess.Popen(["git", "-C", str(repo_dir), "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def get(self, rev: str, path: str) -> str | None:
        self.p.stdin.write(f"{rev}:{path}\n".encode("utf-8"))
        self.p.stdin.flush()
        header = self.p.stdout.readline().decode("utf-8", "replace").split()
        if len(header) < 3 or header[1] == "missing":
            return None
        size = int(header[2])
        data = self.p.stdout.read(size)
        self.p.stdout.read(1)  # trailing newline
        return data.decode("utf-8", "replace")

    def close(self) -> None:
        self.p.stdin.close()
        self.p.wait()


def _decorator_names(fn: ast.AST) -> set[str]:
    names = set()
    for d in getattr(fn, "decorator_list", []):
        d = d.func if isinstance(d, ast.Call) else d
        if isinstance(d, ast.Name):
            names.add(d.id)
        elif isinstance(d, ast.Attribute):
            names.add(d.attr)
    return names


PROMPT_NAME = re.compile(
    r"(PROMPT|INSTRUCTION|DESCRIPTION|PREAMBLE|SUFFIX|PREFIX|TEMPLATE|GUIDANCE|REMINDER|NOTICE|NUDGE|"
    r"SYSTEM_MESSAGE|SOUL|HINT|RUBRIC)(?!.*(_KEY|_ID|_PATH|_DIR|_FILE|_FILENAME|_CACHE|_MAX|_LEN|_LIMIT)$)", re.I)
PROMPT_KWARGS = {"description", "instructions", "instruction", "system_prompt", "system_message", "prompt",
                 "tool_description", "handoff_description", "prompt_template", "backstory", "goal", "role",
                 "expected_output", "tool_description_override"}


def _target_names(node: ast.AST) -> list[str]:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names = []
    for t in targets:
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                names.append(n.id)
            elif isinstance(n, ast.Attribute):
                names.append(n.attr)
    return names


def _strings_in(node: ast.AST) -> list[str]:
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.JoinedStr):
            out.append("".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}"
                               for v in n.values))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
    return out


def prompt_strings(src: str | None, allow_field_description: bool = True) -> set[str] | None:
    """Strings (>= MIN_WORDS words) found in prompt-bearing contexts only:
    * values assigned to names that look like prompts (SYSTEM_PROMPT, TOOL_DESCRIPTION, *_INSTRUCTIONS, ...)
    * keyword arguments like description=/instructions=/system_prompt= (incl. pydantic Field(description=...))
    * docstrings of functions decorated with @tool/@function_tool (= tool description sent to the model)
    """
    if src is None:
        return set()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    found: list[str] = []
    field_kw: set[int] = set()
    if not allow_field_description:  # Field(description=...) on config models is developer-facing
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Field":
                field_kw.update(id(k) for k in node.keywords)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            if any(PROMPT_NAME.search(n) for n in _target_names(node)):
                found += _strings_in(node.value)
        elif isinstance(node, ast.keyword) and node.arg in PROMPT_KWARGS and id(node) not in field_kw:
            found += _strings_in(node.value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _decorator_names(node) & TOOL_DECORATORS:
            doc = ast.get_docstring(node, clean=False)
            if doc:
                found.append(doc)
    return {" ".join(t.split()) for t in found if len(t.split()) >= MIN_WORDS}


def changed_prompt_strings(cat: CatFile, sha: str, parent: str, path: str, old_path: str | None = None,
                           allow_field_description: bool = True):
    """Return (changed: bool, n_diff: int, sample: str). Unparsable files -> (False, -1, '')."""
    old = prompt_strings(cat.get(parent, old_path or path), allow_field_description)
    new = prompt_strings(cat.get(sha, path), allow_field_description)
    if old is None or new is None:
        return False, -1, ""
    diff = old ^ new
    sample = ""
    if diff:
        added = sorted(new - old, key=len, reverse=True)
        sample = (added or sorted(diff, key=len, reverse=True))[0][:160]
    return bool(diff), len(diff), sample


def _strip_docstrings(tree: ast.AST) -> ast.AST:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def is_cosmetic_change(cat: CatFile, sha: str, parent: str, path: str, old_path: str | None = None) -> bool | None:
    """True if the old and new Python files have identical ASTs once docstrings are removed
    (i.e. only comments, formatting or non-tool docstrings changed). None if not decidable."""
    if not path.endswith(".py"):
        return None
    old, new = cat.get(parent, old_path or path), cat.get(sha, path)
    if old is None or new is None:
        return None
    try:
        a, b = ast.parse(old), ast.parse(new)
    except SyntaxError:
        return None
    if prompt_strings(old) != prompt_strings(new):  # tool docstrings / prompt text changed -> not cosmetic
        return False
    return ast.dump(_strip_docstrings(a)) == ast.dump(_strip_docstrings(b))
