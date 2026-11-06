"""Provisional candidate screening (rule-based, no LLM).

Path rules only *locate* files; a candidate needs evidence in the changed content:
  TOOL / WORKFLOW   path role + a non-cosmetic, non-logging code change in that file
                    (Python: AST comparison; TypeScript/JS: token comparison; otherwise changed-line heuristics)
  RUNTIME_PROMPT    prompt-file change, or prompt text edited inside a source file
                    (diff-line regex and/or prompt-bearing string comparison)
A change that only edits model-visible tool-description text is reported as RUNTIME_PROMPT, not TOOL.
Test clues (TEST_CODE / TEST_SUPPORT / EVAL / CI_CONFIG) are recorded per PR; no correspondence is judged here.
"""
from __future__ import annotations

import ast
import json
import re
from functools import lru_cache
from pathlib import Path

from common import CONFIG_DIR, STUDY, slug

DETECTOR_VERSION = STUDY["detector"]["version"]
FAMILY_ROLE = {"ci_config": "CI_CONFIG", "exclude": "EXCLUDED", "test": "TEST_CODE", "test_support": "TEST_SUPPORT",
               "eval": "EVAL", "prompt_file": "RUNTIME_PROMPT", "tool": "TOOL", "workflow": "WORKFLOW",
               "skill_paths": "SKILL"}
HARNESS_TYPES = ["TOOL", "WORKFLOW", "RUNTIME_PROMPT"]
NO_OVERLAY_ROLES = {"EXCLUDED", "TEST_CODE", "TEST_SUPPORT", "EVAL", "CI_CONFIG"}
SNAPSHOT_RX = re.compile(r"snapshot|golden|baseline|expected|cassette|__snapshots__|\.ambr$|\.snap$", re.I)
COMMENT_LINE = re.compile(r"^\s*(#|//|/\*|\*/|\*(\s|$)|<!--)")
LOGGING_LINE = re.compile(
    r"^\s*(await\s+)?((self|this)\.)?(_?logger|_?log|LOGGER|logging|debugLogger|console|telemetry|tracer|span|"
    r"uiTelemetryService|metrics|warnings)\.\w+\s*\(|^\s*(await\s+)?(log[A-Z]\w*|debugLog|logDebug|logInfo|logWarn|"
    r"logError|record[A-Z]\w*Metric\w*)\s*\(|^\s*(print|warnings\.warn)\s*\("
    r"|^\s*(export\s+const\s+)?(__version__|VERSION|version)\s*[:=]\s*['\"][\w.+\-]+['\"][,;]?\s*$")
PY_EXT = (".py",)
TS_EXT = (".ts", ".tsx", ".js", ".mjs", ".cjs", ".jsx", ".mts", ".cts")


# ============================================================================================ rules

@lru_cache(maxsize=None)
def load_rules(repo: str) -> dict:
    d = json.loads((CONFIG_DIR / "rules" / f"{slug(repo)}.json").read_text(encoding="utf-8"))
    c = {"raw": d, "version": d["rule_version"], "order": d["order"], "families": {}}
    for fam in FAMILY_ROLE:
        c["families"][fam] = [(f"{fam}[{i}]", re.compile(p)) for i, p in enumerate(d.get(fam, []))]
    pi = d.get("prompt_inline", {})
    c["inline_files"] = [(f"prompt_inline.file_regex[{i}]", re.compile(p)) for i, p in enumerate(pi.get("file_regex", []))]
    c["inline_lines"] = [(f"prompt_inline.diff_line_regex[{i}]", re.compile(p)) for i, p in enumerate(pi.get("diff_line_regex", []))]
    c["test_level"] = {lvl: [re.compile(p) for p in pats] for lvl, pats in d.get("test_level_hints", {}).items()}
    c["tool_integration"] = [re.compile(p) for p in d.get("tool_integration", [])]
    return c


def file_role(path: str, c: dict) -> tuple[str, str]:
    for fam in c["order"]:
        for rid, rx in c["families"].get(fam, []):
            if rx.search(path):
                return FAMILY_ROLE[fam], rid
    return "NON_HARNESS", ""


def inline_rule(path: str, c: dict) -> str:
    for rid, rx in c["inline_files"]:
        if rx.search(path):
            return rid
    return ""


def harness_path_candidate(path: str, c: dict) -> bool:
    """Superset used to decide which source blobs to materialize (any harness-family or inline match)."""
    for fam in ("prompt_file", "tool", "workflow"):
        if any(rx.search(path) for _, rx in c["families"].get(fam, [])):
            return True
    return bool(inline_rule(path, c))


def test_level(path: str, c: dict) -> str:
    for lvl in ("e2e", "integration", "unit"):
        if any(p.search(path) for p in c["test_level"].get(lvl, [])):
            return lvl.upper()
    return "UNSPECIFIED"


# ============================================================================================ Python analysis

TOOL_DECORATORS = {"tool", "function_tool", "register_tool"}
MIN_WORDS = 4
PROMPT_NAME = re.compile(
    r"(PROMPT|INSTRUCTION|DESCRIPTION|PREAMBLE|SUFFIX|PREFIX|TEMPLATE|GUIDANCE|REMINDER|NOTICE|NUDGE|"
    r"SYSTEM_MESSAGE|SOUL|HINT|RUBRIC|GUIDELINE)(?!.*(_KEY|_ID|_PATH|_DIR|_FILE|_FILENAME|_CACHE|_MAX|_LEN|_LIMIT)$)", re.I)
PY_PROMPT_KWARGS = {"description", "instructions", "instruction", "system_prompt", "system_message", "prompt",
                    "tool_description", "handoff_description", "prompt_template", "backstory", "goal", "role",
                    "expected_output", "tool_description_override"}


def _decorator_names(fn) -> set:
    names = set()
    for d in getattr(fn, "decorator_list", []):
        d = d.func if isinstance(d, ast.Call) else d
        if isinstance(d, ast.Name):
            names.add(d.id)
        elif isinstance(d, ast.Attribute):
            names.add(d.attr)
    return names


def _target_names(node) -> list:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    out = []
    for t in targets:
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                out.append(n.id)
            elif isinstance(n, ast.Attribute):
                out.append(n.attr)
    return out


def _strings_in(node) -> list:
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.JoinedStr):
            out.append("".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}"
                               for v in n.values))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
    return out


def py_prompt_strings(tree, allow_field_description: bool) -> set:
    found = []
    field_kw = set()
    if not allow_field_description:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Field":
                field_kw.update(id(k) for k in node.keywords)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            if any(PROMPT_NAME.search(n) for n in _target_names(node)):
                found += _strings_in(node.value)
        elif isinstance(node, ast.keyword) and node.arg in PY_PROMPT_KWARGS and id(node) not in field_kw:
            found += _strings_in(node.value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _decorator_names(node) & TOOL_DECORATORS:
            doc = ast.get_docstring(node, clean=False)
            if doc:
                found.append(doc)
    return {" ".join(t.split()) for t in found if len(t.split()) >= MIN_WORDS}


def _strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


class _MaskStrings(ast.NodeTransformer):
    def visit_Constant(self, node):
        if isinstance(node.value, str):
            return ast.copy_location(ast.Constant(value="<S>"), node)
        return node

    def visit_JoinedStr(self, node):
        vals = [self.visit(v) for v in node.values if not (isinstance(v, ast.Constant))]
        return ast.copy_location(ast.JoinedStr(values=vals), node)


def py_analyze(src: bytes, allow_field_description: bool) -> dict | None:
    try:
        text = src.decode("utf-8", "replace")
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    prompts = py_prompt_strings(tree, allow_field_description)
    stripped = _strip_docstrings(ast.parse(text))
    struct = ast.dump(stripped)
    texts = {" ".join(t.split()) for t in _strings_in(stripped) if len(t.split()) >= MIN_WORDS}
    code = ast.dump(_MaskStrings().visit(_strip_docstrings(ast.parse(text))))
    return {"struct": struct, "code": code, "prompts": prompts, "texts": texts}


# ============================================================================================ TypeScript/JS analysis

TS_PROMPT_KEYS = {"description", "prompt", "systemprompt", "systeminstruction", "instructions", "instruction",
                  "guidance", "prompttext", "userprompt", "reminder", "preamble", "system_prompt", "template"}
REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^") | {"return", "typeof", "instanceof", "in", "of", "new", "delete", "void",
                                            "throw", "case", "do", "else", "yield", "await", "=>"}


def ts_tokenize(src: str) -> list[tuple[str, str, str]]:
    """Tokens (kind, value, context_key). kind: id | num | p | str (string/template static text) | re.
    Comments and whitespace are dropped. Template-literal expressions are tokenized recursively."""
    toks: list[tuple[str, str, str]] = []
    n = len(src)
    i = 0
    key = ""          # last `identifier :` / `identifier =` in the current statement
    prev = None       # previous significant token value

    def emit(kind, val):
        nonlocal prev
        toks.append((kind, val, key if kind == "str" else ""))
        prev = val if kind in ("p", "id") else kind

    stack = []        # template nesting: brace depth at which the template expression closes
    depth = 0
    while i < n:
        c = src[i]
        if c in " \t\r\n\f\v":
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c in "\"'":
            j = i + 1
            buf = []
            while j < n and src[j] != c and src[j] != "\n":
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                buf.append(src[j])
                j += 1
            emit("str", "".join(buf))
            i = j + 1
            continue
        if c == "`" or (c == "}" and stack and stack[-1] == depth):
            if c == "}":
                stack.pop()
            j = i + 1
            buf = []
            closed_expr = False
            while j < n:
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                if src[j] == "`":
                    j += 1
                    break
                if src.startswith("${", j):
                    stack.append(depth)
                    j += 2
                    closed_expr = True
                    break
                buf.append(src[j])
                j += 1
            emit("str", "".join(buf))
            if closed_expr:
                emit("p", "${")
            i = j
            continue
        if c == "/" and (prev is None or prev in REGEX_PREV):
            j = i + 1
            in_cls = False
            while j < n and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    in_cls = True
                elif src[j] == "]":
                    in_cls = False
                elif src[j] == "/" and not in_cls:
                    break
                j += 1
            j += 1
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            emit("re", src[i:j])
            i = j
            continue
        if c.isalpha() or c in "_$":
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            emit("id", src[i:j])
            i = j
            continue
        if c.isdigit():
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in "._"):
                j += 1
            emit("num", src[i:j])
            i = j
            continue
        # punctuation
        if src.startswith("=>", i):
            emit("p", "=>")
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        if c in ";}":
            key = ""
        if c in ":=" and toks and toks[-1][0] in ("id", "str") and not src.startswith("==", i) \
                and not (c == "=" and i > 0 and src[i - 1] in "!<>="):
            key = toks[-1][1]
        emit("p", c)
        i += 1
    return toks


def ts_analyze(src: bytes) -> dict | None:
    try:
        text = src.decode("utf-8")
    except UnicodeDecodeError:
        text = src.decode("utf-8", "replace")
    try:
        toks = ts_tokenize(text)
    except Exception:
        return None
    code = tuple(("S" if k == "str" else v) for k, v, _ in toks)
    strings = tuple(v for k, v, _ in toks if k == "str")
    prompts = set()
    for k, v, key in toks:
        if k != "str":
            continue
        norm = " ".join(v.split())
        if len(norm.split()) < MIN_WORDS:
            continue
        if key and (PROMPT_NAME.search(key) or key.lower() in TS_PROMPT_KEYS):
            prompts.add(norm)
    texts = {" ".join(v.split()) for v in strings if len(v.split()) >= MIN_WORDS}
    return {"struct": (code, strings), "code": code, "prompts": prompts, "texts": texts}


# ============================================================================================ per-file signals

def changed_lines(f: dict):
    for hi, h in enumerate(f["hunks"]):
        for tag, text, old_no, new_no in h["lines"]:
            if tag in "+-":
                yield hi, tag, text, old_no, new_no


def analyze_source(path: str, old: bytes | None, new: bytes | None, allow_field_description: bool) -> dict:
    """Compare old/new contents. Returns {'available', 'cosmetic', 'strings_only', 'prompt_changed', 'method'}."""
    if path.endswith(PY_EXT):
        fn, method = (lambda b: py_analyze(b, allow_field_description)), "PY_AST"
    elif path.endswith(TS_EXT):
        fn, method = ts_analyze, "TS_TOKENS"
    else:
        return {"available": False, "method": "NONE", "reason": "unsupported_language"}
    empty = {"struct": None, "code": None, "prompts": set(), "texts": set()}
    a = fn(old) if old is not None else empty
    b = fn(new) if new is not None else empty
    if a is None or b is None:
        return {"available": False, "method": method, "reason": "parse_failed"}
    return {"available": True, "method": method, "cosmetic": a["struct"] == b["struct"],
            "strings_only": a["code"] == b["code"],
            "prompt_changed": a["prompts"] != b["prompts"],
            "n_prompt_strings_changed": len(a["prompts"] ^ b["prompts"]),
            "n_text_strings_changed": len(a["texts"] ^ b["texts"])}


def screen_file(f: dict, c: dict, get_blob) -> dict:
    """Classify one changed file and return its role, test clue and harness signals (no diff text is copied)."""
    path = f["path"] or f["old_path"]
    role, rid = file_role(path, c)
    if f["status"] == "R" and f.get("old_path") and role in ("NON_HARNESS", "EXCLUDED"):
        old_role, old_rid = file_role(f["old_path"], c)
        if old_role in HARNESS_TYPES:          # a harness file moved out of a harness location
            role, rid = old_role, old_rid + "(old_path)"
    out = {"path": path, "old_path": f.get("old_path") if f["status"] in ("R", "C") else None, "status": f["status"],
           "binary": f["binary"], "role": role, "role_rule_id": rid, "n_added": f["n_added"],
           "n_deleted": f["n_deleted"], "signals": [], "notes": []}
    if role == "TEST_CODE":
        out["test_level"] = test_level(path, c)
    if role == "TEST_SUPPORT":
        out["snapshot_like"] = bool(SNAPSHOT_RX.search(path))
    if f["binary"]:
        if role in HARNESS_TYPES:
            out["notes"].append("BINARY_HARNESS_PATH")
        return out
    if f.get("patch_missing") and not f["hunks"] and f["status"] not in ("A", "D"):
        out["notes"].append("PATCH_TEXT_MISSING")

    lines = list(changed_lines(f))
    subst = [(hi, t, x, o, nn) for hi, t, x, o, nn in lines if x.strip() and not COMMENT_LINE.match(x)]
    nonlog = [l for l in subst if not LOGGING_LINE.match(l[2])]
    overlay_rid = inline_rule(path, c) if role not in NO_OVERLAY_ROLES and role != "RUNTIME_PROMPT" else ""
    needs_analysis = role in HARNESS_TYPES or overlay_rid
    analysis = {"available": False, "method": "NONE", "reason": "not_needed"}
    if needs_analysis and path.endswith(PY_EXT + TS_EXT) and (f.get("old_blob") or f.get("new_blob")):
        old = get_blob(f["old_blob"]) if f.get("old_blob") else None
        new = get_blob(f["new_blob"]) if f.get("new_blob") else None
        if (f.get("old_blob") and old is None) or (f.get("new_blob") and new is None):
            analysis = {"available": False, "method": "NONE", "reason": "blob_unavailable"}
        else:
            analysis = analyze_source(path, old, new, allow_field_description=(role == "TOOL"))
    elif needs_analysis and path.endswith(PY_EXT + TS_EXT):
        analysis = {"available": False, "method": "NONE", "reason": "no_blob_ids"}
    out["content_analysis"] = {k: v for k, v in analysis.items()}

    def hunks_of(ls):
        return sorted({l[0] for l in ls})

    # ---- inline prompt overlay
    prompt_hit = None
    if overlay_rid:
        regex_hits, regex_ids = [], set()
        for l in subst:
            body = l[1] + l[2]
            for lrid, rx in c["inline_lines"]:
                if rx.search(body) or rx.search(l[2]):
                    regex_hits.append(l)
                    regex_ids.add(lrid)
                    break
        ast_hit = analysis.get("available") and analysis.get("prompt_changed")
        if regex_hits or ast_hit:
            methods = (["INLINE_REGEX"] if regex_hits else []) + (
                [f"INLINE_{analysis['method']}"] if ast_hit else [])
            prompt_hit = {"type": "RUNTIME_PROMPT", "methods": methods,
                          "rule_ids": sorted({overlay_rid, *regex_ids}), "n_lines": len(regex_hits),
                          "hunks": hunks_of(regex_hits) or hunks_of(subst),
                          "new_line_numbers": sorted({l[4] for l in regex_hits if l[4]})[:50]}
            out["signals"].append(prompt_hit)
        # prompt-only edits of a TOOL/WORKFLOW file do not count as TOOL/WORKFLOW change
        prompt_only = bool(prompt_hit) and (
            (analysis.get("available") and analysis.get("strings_only") and analysis.get("prompt_changed"))
            or (not analysis.get("available") and regex_hits and len(regex_hits) == len(subst)))
    else:
        prompt_only = False

    # ---- prompt files
    if role == "RUNTIME_PROMPT":
        if f["status"] in ("A", "D") and (f["hunks"] or f["status"] == "D"):
            sig_ok, why = True, "FILE_ADDED_OR_DELETED"
        elif analysis.get("available"):
            sig_ok, why = not analysis["cosmetic"], "PROMPT_FILE_CONTENT"
        else:
            sig_ok, why = bool([l for l in lines if l[2].strip()]), "PROMPT_FILE_LINES"
        if sig_ok:
            out["signals"].append({"type": "RUNTIME_PROMPT", "methods": [why], "rule_ids": [rid],
                                   "n_lines": len(subst), "hunks": hunks_of(subst) if subst else [],
                                   "new_line_numbers": []})
        else:
            out["notes"].append("PROMPT_FILE_COSMETIC_ONLY")

    # ---- TOOL / WORKFLOW
    if role in ("TOOL", "WORKFLOW"):
        method, ok = None, False
        if f["status"] in ("A", "D"):
            ok, method = bool(subst) or f["status"] == "D" or f["header_only"], "FILE_ADDED_OR_DELETED"
            if ok and subst and not nonlog:
                ok, method = False, None
                out["notes"].append("LOGGING_OR_VERSION_ONLY")
        elif analysis.get("available"):
            if analysis["cosmetic"]:
                out["notes"].append("COSMETIC_ONLY")
            elif analysis["strings_only"]:
                if prompt_only:
                    out["notes"].append("PROMPT_TEXT_ONLY")
                elif role == "TOOL" and analysis.get("n_text_strings_changed", 0) > 0:
                    ok, method = True, "STRING_LITERAL_ONLY"   # e.g. tool output/error text seen by the model
                elif role == "TOOL":
                    out["notes"].append("SHORT_LITERAL_ONLY")      # version strings, identifiers, keys
                else:
                    out["notes"].append("STRING_LITERAL_ONLY_NO_CONTROL_FLOW")
            elif subst and not nonlog:
                out["notes"].append("LOGGING_OR_VERSION_ONLY")
            else:
                ok, method = True, f"CODE_{analysis['method']}"
        else:
            if not subst:
                out["notes"].append("COSMETIC_LINES_ONLY" if lines else "NO_TEXT_CHANGE")
            elif not nonlog:
                out["notes"].append("LOGGING_OR_VERSION_ONLY")
            elif prompt_only:
                out["notes"].append("PROMPT_TEXT_ONLY")
            else:
                ok, method = True, "CODE_LINES"
            if f["status"] == "R" and not lines:
                ok, method = False, None
                out["notes"].append("PURE_RENAME")
        if ok:
            sig = {"type": role, "methods": [method], "rule_ids": [rid], "n_lines": len(nonlog),
                   "hunks": hunks_of(nonlog), "new_line_numbers": []}
            if role == "TOOL" and c["tool_integration"]:
                sig["tool_subtype"] = "INTEGRATION" if any(rx.search(path) for rx in c["tool_integration"]) else "CORE"
            out["signals"].append(sig)
    return out


def screen_pr(repo: str, files: list[dict], get_blob) -> dict:
    c = load_rules(repo)
    recs = [screen_file(f, c, get_blob) for f in files]
    types = {}
    for r in recs:
        for s in r["signals"]:
            types.setdefault(s["type"], []).append((r, s))
    tests = {"TEST_CODE": [], "TEST_SUPPORT": [], "EVAL": [], "CI_CONFIG": []}
    for r in recs:
        if r["role"] in tests:
            tests[r["role"]].append(r)
    return {"rule_version": c["version"], "detector_version": DETECTOR_VERSION, "files": recs,
            "candidate_types": [t for t in HARNESS_TYPES if t in types], "by_type": types, "tests": tests}
