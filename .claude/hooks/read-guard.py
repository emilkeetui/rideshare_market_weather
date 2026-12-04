#!/usr/bin/env python3
"""
Hook: read-guard.py
Fires on PreToolUse for Read, Bash, and PowerShell.
Blocks (exit 2) whole-file reads of large text files so they don't flood the context
window. Targeted reads pass: Read with offset/limit, head/tail, Get-Content with
-TotalCount/-Head/-Tail, and any piped or redirected command (cat f | grep ...).
Modeled on the PreToolUse hooks in Spotify's shunt plugin
(github.com/spotify/portal-ai-plugins, plugins/shunt).

Threshold: READ_GUARD_MIN_LINES env var (default 400). Set it in the "env" block of
.claude/settings.json to change it.
"""

import json
import os
import re
import shlex
import sys

MIN_LINES = int(os.environ.get("READ_GUARD_MIN_LINES", "400"))
# Formats the Read tool renders specially (images, PDFs, notebooks) or that are binary
SKIP_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".ipynb",
                   ".parquet", ".xlsx", ".xls", ".docx", ".pptx", ".zip", ".gz", ".rds"}
BASH_READERS = {"cat", "less", "more", "bat"}
PS_READERS = {"get-content", "gc", "cat", "type"}
PS_TARGETED_FLAGS = re.compile(r"^-(totalcount|head|tail|first|last)$", re.IGNORECASE)


def is_large(path: str, cwd: str) -> bool:
    """True if `path` is an existing text file with more than MIN_LINES lines."""
    path = path.strip("'\"")
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    if os.path.splitext(path)[1].lower() in SKIP_EXTENSIONS or not os.path.isfile(path):
        return False
    n_lines = 0
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                n_lines += chunk.count(b"\n")
                if n_lines > MIN_LINES:
                    return True
    except OSError:
        return False
    return False


def block(path: str, how: str):
    name = os.path.basename(path.strip("'\""))
    print(
        f"\n[read-guard] {name} has more than {MIN_LINES} lines; {how} would put all of it "
        f"in context.\n"
        f"Instead: Grep for the function/section you need, then Read with offset/limit "
        f"around it. If you truly need the whole file (e.g. before a rewrite), Read it in "
        f"offset/limit chunks. Threshold: READ_GUARD_MIN_LINES={MIN_LINES}.",
        file=sys.stderr,
    )
    sys.exit(2)


def check_shell(command: str, cwd: str, powershell: bool):
    # Split into simple commands; any segment with a pipe or redirect is a filtered read
    for segment in re.split(r"&&|\|\||;|\n", command):
        if "|" in segment or ">" in segment:
            continue
        try:
            tokens = shlex.split(segment, posix=not powershell)
        except ValueError:
            continue
        if not tokens:
            continue
        cmd = os.path.basename(tokens[0]).lower()
        if powershell:
            if cmd not in PS_READERS or any(PS_TARGETED_FLAGS.match(t) for t in tokens[1:]):
                continue
        elif cmd not in BASH_READERS:
            continue
        for arg in tokens[1:]:
            if not arg.startswith("-") and is_large(arg, cwd):
                block(arg, f"`{cmd}` on the whole file")


def main():
    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, EOFError):
        sys.exit(0)

    tool = hook_input.get("tool_name", "")
    tool_input = hook_input.get("tool_input", {}) or {}
    cwd = hook_input.get("cwd") or os.getcwd()

    if tool == "Read":
        if tool_input.get("offset") is not None or tool_input.get("limit") is not None:
            sys.exit(0)
        path = tool_input.get("file_path", "")
        if path and is_large(path, cwd):
            block(path, "a whole-file Read")
    elif tool in ("Bash", "PowerShell"):
        check_shell(tool_input.get("command", ""), cwd, powershell=(tool == "PowerShell"))

    sys.exit(0)


if __name__ == "__main__":
    main()
