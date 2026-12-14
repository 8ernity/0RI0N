"""Splits a git unified diff into per-file entries with +/- counts for the Changes panel."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

MAX_FILES = 300
MAX_PATCH_BYTES = 200_000  # per file; the rest is cut and flagged

_HUNK_RE = re.compile(r"^@@ ")
_OCTAL_RE = re.compile(r"\\([0-7]{3})")


@dataclass
class ChangedFile:
    path: str
    old_path: str | None
    status: str  # added | modified | deleted | renamed
    additions: int
    deletions: int
    binary: bool
    patch: str
    truncated: bool


def _unquote(value: str) -> str:
    """Git quotes unusual paths as "..." with C-style escapes (octal bytes for non-ASCII)."""
    value = value.strip()
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        inner = value[1:-1]
        raw = bytearray()
        i = 0
        while i < len(inner):
            match = _OCTAL_RE.match(inner, i)
            if inner[i] == "\\" and match:
                raw.append(int(match.group(1), 8))
                i += 4
            elif inner[i] == "\\" and i + 1 < len(inner):
                raw.extend({"n": b"\n", "t": b"\t", '"': b'"', "\\": b"\\"}.get(inner[i + 1], inner[i + 1].encode()))
                i += 2
            else:
                raw.extend(inner[i].encode("utf-8"))
                i += 1
        return raw.decode("utf-8", errors="replace")
    return value


def _strip_prefix(path: str, prefix: str) -> str:
    return path[len(prefix) :] if path.startswith(prefix) else path


def _paths_from_git_header(header: str) -> tuple[str, str]:
    """Best-effort ``(old, new)`` paths from ``diff --git a/x b/y`` when no ---/+++ lines exist."""
    rest = header[len("diff --git ") :]
    if rest.startswith('"'):
        parts = re.findall(r'"(?:[^"\\]|\\.)*"|\S+', rest)
        if len(parts) >= 2:
            return _strip_prefix(_unquote(parts[0]), "a/"), _strip_prefix(_unquote(parts[1]), "b/")
    # Unchanged names appear twice: "a/<p> b/<p>", so the path is exactly half the remainder.
    half = (len(rest) - 5) // 2
    if half > 0 and rest[2 : 2 + half] == rest[len(rest) - half :]:
        return rest[2 : 2 + half], rest[2 : 2 + half]
    left, _, right = rest.partition(" b/")
    return _strip_prefix(left, "a/"), right or _strip_prefix(left, "a/")


_MAX_REALIGN_LINES = 8000


def collapse_eol_noise(body: list[str]) -> list[str]:
    r"""Hides changes that only differ in line endings, and strips the ``\r`` from what is shown.

    A file saved with CRLF where Git has LF looks completely rewritten even though most lines are the same.
    Within each run of removed/added lines the two sides are compared without the ``\r``, and lines that are
    equal become unchanged context. Line numbers stay correct because every equal pair is one context line
    in both files.
    """
    out: list[str] = []
    index = 0
    while index < len(body):
        line = body[index]
        if not (line.startswith("-") or line.startswith("+")):
            out.append(line.rstrip("\r") if line.startswith(" ") else line)
            index += 1
            continue
        end = index
        while end < len(body) and (body[end].startswith("-") or body[end].startswith("+")):
            end += 1
        run = body[index:end]
        index = end
        removed = [item[1:] for item in run if item.startswith("-")]
        added = [item[1:] for item in run if item.startswith("+")]
        if not any(item.endswith("\r") for item in removed + added):
            out.extend(run)
            continue
        old = [item.rstrip("\r") for item in removed]
        new = [item.rstrip("\r") for item in added]
        if len(old) + len(new) > _MAX_REALIGN_LINES:
            out.extend(["-" + item for item in old] + ["+" + item for item in new])
            continue
        for tag, a1, a2, b1, b2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
            if tag == "equal":
                out.extend(" " + item for item in old[a1:a2])
            else:
                out.extend("-" + item for item in old[a1:a2])
                out.extend("+" + item for item in new[b1:b2])
    return out


def _parse_block(lines: list[str]) -> ChangedFile:
    header = lines[0]
    old_path: str | None = None
    new_path: str | None = None
    status = "modified"
    binary = False
    rename_from: str | None = None
    rename_to: str | None = None
    first_hunk = len(lines)
    for index, line in enumerate(lines[1:], start=1):
        if _HUNK_RE.match(line):
            first_hunk = index
            break
        if line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("rename from "):
            rename_from = _unquote(line[len("rename from ") :])
        elif line.startswith("rename to "):
            rename_to = _unquote(line[len("rename to ") :])
        elif line.startswith("--- "):
            value = _unquote(line[4:].split("\t")[0])
            old_path = None if value == "/dev/null" else _strip_prefix(value, "a/")
        elif line.startswith("+++ "):
            value = _unquote(line[4:].split("\t")[0])
            new_path = None if value == "/dev/null" else _strip_prefix(value, "b/")
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            binary = True

    header_old, header_new = _paths_from_git_header(header)
    if rename_from is not None and rename_to is not None:
        status = "renamed"
        old_path, new_path = rename_from, rename_to
    path = new_path or old_path or header_new or header_old
    if status == "deleted":
        path = old_path or header_old
    previous = old_path if status == "renamed" else None

    body = collapse_eol_noise(lines[first_hunk:])
    additions = sum(1 for line in body if line.startswith("+"))
    deletions = sum(1 for line in body if line.startswith("-"))
    patch = "\n".join(body)
    truncated = False
    encoded = patch.encode("utf-8", errors="replace")
    if len(encoded) > MAX_PATCH_BYTES:
        patch = encoded[:MAX_PATCH_BYTES].decode("utf-8", errors="ignore")
        patch = patch.rsplit("\n", 1)[0]  # never end on a cut line
        truncated = True
    return ChangedFile(
        path=path,
        old_path=previous,
        status=status,
        additions=additions,
        deletions=deletions,
        binary=binary,
        patch="" if binary else patch,
        truncated=truncated,
    )


def parse_unified_diff(diff_text: str, max_files: int = MAX_FILES) -> tuple[list[ChangedFile], bool]:
    """Returns ``(files, files_omitted)``. Counts cover every file even when patches are cut."""
    blocks: list[list[str]] = []
    # Split on newlines only. `splitlines()` also breaks on carriage returns and other separators,
    # which would hide the line endings the diff needs to look at.
    lines = diff_text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # the text ends with a newline
    for line in lines:
        if line.startswith("diff --git "):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
    files = [_parse_block(block) for block in blocks[:max_files]]
    return files, len(blocks) > max_files
