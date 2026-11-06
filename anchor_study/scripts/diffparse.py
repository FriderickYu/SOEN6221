"""Parser for git/GitHub unified diffs (byte-faithful enough for screening; never used to rewrite raw data)."""
from __future__ import annotations

import re

HUNK_RX = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
INDEX_RX = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: (\d+))?")


def unquote_path(p: str) -> str:
    """Undo git's C-style quoting ("a/caf\\303\\251.txt")."""
    p = p.strip()
    if not (p.startswith('"') and p.endswith('"')):
        return p
    s = p[1:-1]
    out = bytearray()
    i = 0
    esc = {"n": 10, "t": 9, '"': 34, "\\": 92, "a": 7, "b": 8, "f": 12, "r": 13, "v": 11}
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt in "01234567" and i + 3 < len(s) + 1:
                out.append(int(s[i + 1:i + 4], 8))
                i += 4
                continue
            out.append(esc.get(nxt, ord(nxt)))
            i += 2
            continue
        out.extend(c.encode("utf-8"))
        i += 1
    return out.decode("utf-8", "replace")


def strip_prefix(p: str) -> str | None:
    p = unquote_path(p)
    if p == "/dev/null":
        return None
    if p.startswith(("a/", "b/")):
        return p[2:]
    return p


def _paths_from_header(h: str) -> tuple[str | None, str | None]:
    rest = h[len("diff --git "):]
    if rest.startswith('"'):
        m = re.match(r'^("(?:[^"\\]|\\.)*")\s+(.*)$', rest)
        if m:
            return strip_prefix(m.group(1)), strip_prefix(m.group(2))
    # unquoted: "a/X b/Y"; when X == Y the split is at the middle
    if rest.startswith("a/"):
        n = len(rest)
        if (n - 1) % 2 == 0:
            half = (n - 1) // 2
            a, b = rest[:half], rest[half + 1:]
            if a[2:] == b[2:] and b.startswith("b/"):
                return a[2:], b[2:]
        i = rest.find(" b/")
        if i > 0:
            return rest[2:i], rest[i + 3:]
    return None, None


def parse_diff(text: str) -> list[dict]:
    """Return one dict per file: path, old_path, status (A/D/M/R/C), binary, old_blob, new_blob, mode info, hunks.
    Each hunk: {'header', 'old_start', 'new_start', 'lines': [(tag, text, old_no, new_no)]} with tag in '+-  '."""
    files: list[dict] = []
    cur = None
    hunk = None
    rem_old = rem_new = 0
    for line in text.split("\n"):
        if hunk is not None and (rem_old > 0 or rem_new > 0):
            tag = line[:1]
            if tag == "\\":
                continue
            if tag == "+":
                hunk["lines"].append(("+", line[1:], None, hunk["_n"]))
                hunk["_n"] += 1
                rem_new -= 1
                continue
            if tag == "-":
                hunk["lines"].append(("-", line[1:], hunk["_o"], None))
                hunk["_o"] += 1
                rem_old -= 1
                continue
            if tag == " " or line == "":
                hunk["lines"].append((" ", line[1:], hunk["_o"], hunk["_n"]))
                hunk["_o"] += 1
                hunk["_n"] += 1
                rem_old -= 1
                rem_new -= 1
                continue
            hunk = None  # malformed; fall through to header parsing
        if line.startswith("diff --git "):
            a, b = _paths_from_header(line)
            cur = {"path": b, "old_path": a, "status": "M", "binary": False, "old_blob": None, "new_blob": None,
                   "old_mode": None, "new_mode": None, "similarity": None, "hunks": [], "header_only": True,
                   "n_added": 0, "n_deleted": 0}
            files.append(cur)
            hunk = None
            continue
        if cur is None:
            continue
        if line.startswith("@@"):
            m = HUNK_RX.match(line)
            if not m:
                continue
            o, oc, n, nc = int(m.group(1)), int(m.group(2) or 1), int(m.group(3)), int(m.group(4) or 1)
            hunk = {"header": line, "old_start": o, "new_start": n, "lines": [], "_o": o, "_n": n}
            cur["hunks"].append(hunk)
            cur["header_only"] = False
            rem_old, rem_new = oc, nc
        elif line.startswith("new file mode"):
            cur["status"] = "A"
            cur["new_mode"] = line.split()[-1]
        elif line.startswith("deleted file mode"):
            cur["status"] = "D"
            cur["old_mode"] = line.split()[-1]
        elif line.startswith("rename from "):
            cur["status"] = "R"
            cur["old_path"] = unquote_path(line[len("rename from "):])
        elif line.startswith("rename to "):
            cur["path"] = unquote_path(line[len("rename to "):])
        elif line.startswith("copy from "):
            cur["status"] = "C"
            cur["old_path"] = unquote_path(line[len("copy from "):])
        elif line.startswith("copy to "):
            cur["path"] = unquote_path(line[len("copy to "):])
        elif line.startswith("similarity index "):
            cur["similarity"] = line.split()[-1]
        elif line.startswith("old mode "):
            cur["old_mode"] = line.split()[-1]
        elif line.startswith("new mode "):
            cur["new_mode"] = line.split()[-1]
        elif line.startswith("index "):
            m = INDEX_RX.match(line)
            if m:
                cur["old_blob"], cur["new_blob"] = m.group(1), m.group(2)
                if m.group(3):
                    cur["new_mode"] = cur["new_mode"] or m.group(3)
        elif line.startswith("--- "):
            p = strip_prefix(line[4:].split("\t")[0])
            if p is None:
                cur["status"] = "A"
            else:
                cur["old_path"] = p
        elif line.startswith("+++ "):
            p = strip_prefix(line[4:].split("\t")[0])
            if p is None:
                cur["status"] = "D"
                cur["path"] = cur["old_path"]
            else:
                cur["path"] = p
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            cur["binary"] = True
    for f in files:
        if f["status"] == "D" and f["path"] is None:
            f["path"] = f["old_path"]
        if f["status"] == "A":
            f["old_path"] = None
        for h in f["hunks"]:
            h.pop("_o", None)
            h.pop("_n", None)
            for tag, *_ in h["lines"]:
                if tag == "+":
                    f["n_added"] += 1
                elif tag == "-":
                    f["n_deleted"] += 1
        if f["old_blob"] and set(f["old_blob"]) == {"0"}:
            f["old_blob"] = None
        if f["new_blob"] and set(f["new_blob"]) == {"0"}:
            f["new_blob"] = None
    return files


def files_from_patches(files_list: list[dict]) -> list[dict]:
    """Build parse_diff-shaped records from the paginated PR files API (patch text may be missing)."""
    out = []
    st = {"added": "A", "removed": "D", "renamed": "R", "copied": "C", "modified": "M", "changed": "M",
          "unchanged": "M"}
    for f in files_list:
        rec = {"path": f["filename"], "old_path": f.get("previous_filename") or (None if f["status"] == "added" else f["filename"]),
               "status": st.get(f["status"], "M"), "binary": False, "old_blob": None,
               "new_blob": f.get("sha") if f["status"] != "removed" else None, "hunks": [], "header_only": True,
               "n_added": 0, "n_deleted": 0, "similarity": None, "old_mode": None, "new_mode": None,
               "patch_missing": "patch" not in f}
        if "patch" in f:
            parsed = parse_diff("diff --git a/x b/x\n--- a/x\n+++ b/x\n" + f["patch"] + "\n")
            if parsed:
                rec["hunks"] = parsed[0]["hunks"]
                rec["header_only"] = not rec["hunks"]
                rec["n_added"], rec["n_deleted"] = parsed[0]["n_added"], parsed[0]["n_deleted"]
        out.append(rec)
    return out
