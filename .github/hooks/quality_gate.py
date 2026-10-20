#!/usr/bin/env python3
"""Agent quality gates: a ruff check on each edited .py file, and a full sweep at end of turn.

Usage: python3 .github/hooks/quality_gate.py {edit,stop}

Reads the hook payload (JSON) on stdin and always exits 0. Prints one JSON object: `{}` when there
is nothing to report. Copilot CLI reads the top-level keys; VS Code reads hookSpecificOutput for
PostToolUse and Stop. Both are emitted so one script serves both harnesses.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
READ_ONLY_TOOL = re.compile(r"read|view|grep|glob|search|list|find|open|fetch", re.IGNORECASE)
PATH_KEYS = ("file_path", "filePath", "path")
EDIT_TIMEOUT = 25
SWEEP_TIMEOUT = 100
TAIL_LINES = 40
MAX_CHARS = 9000
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    try:
        payload = read_payload()
        if mode == "edit":
            result = handle_edit(payload)
        elif mode == "stop":
            result = handle_stop(payload)
        else:
            raise ValueError(f"unknown mode {mode!r}")
    except Exception as exc:
        result = failure(mode, f"quality gate crashed: {exc!r}")
    print(json.dumps(result))
    return 0


def read_payload() -> dict[str, Any]:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def handle_edit(payload: dict[str, Any]) -> dict[str, Any]:
    tool = str(payload.get("toolName") or payload.get("tool_name") or "")
    if READ_ONLY_TOOL.search(tool):
        return {}
    args = payload.get("toolArgs", payload.get("tool_input"))
    if isinstance(args, str):
        args = parse_json(args)
    cwd = Path(str(payload.get("cwd") or os.getcwd()))
    messages: list[str] = []
    for raw in collect_paths(args):
        if not raw.endswith(".py"):
            continue
        target = resolve_in_repo(raw, cwd)
        if target is None:
            continue
        ok, output = run_gate("lint.sh", ["--force-exclude", str(target)], EDIT_TIMEOUT)
        if not ok:
            rel = target.relative_to(REPO)
            messages.append(f"ruff failed on {rel}:\n{tail(output)}")
    return context_result(messages)


def handle_stop(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("stop_hook_active") or payload.get("stopHookActive"):
        return {}
    python_files = [f for f in changed_files() if f.endswith(".py") and (REPO / f).is_file()]
    if not python_files:
        return {}
    checks = [
        ("ruff", "lint.sh", ["--force-exclude", *python_files]),
        ("mypy", "typecheck.sh", []),
        ("tests", "test.sh", ["--verbosity", "1"]),
    ]
    reasons: list[str] = []
    for label, script, args in checks:
        ok, output = run_gate(script, args, SWEEP_TIMEOUT)
        if not ok:
            reasons.append(f"{label} failed ({script}):\n{tail(output)}")
    return block(reasons) if reasons else {}


def parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def collect_paths(node: object) -> list[str]:
    if isinstance(node, dict):
        found: list[str] = []
        for key, value in node.items():
            if key in PATH_KEYS and isinstance(value, str):
                found.append(value)
            else:
                found.extend(collect_paths(value))
        return found
    if isinstance(node, list):
        return [path for item in node for path in collect_paths(item)]
    return []


def resolve_in_repo(raw: str, cwd: Path) -> Path | None:
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = cwd / candidate
    resolved = candidate.resolve()
    if not resolved.is_file():
        return None
    try:
        resolved.relative_to(REPO)
    except ValueError:
        return None
    return resolved


def changed_files() -> list[str]:
    tracked = git("diff", "--name-only", "HEAD")
    untracked = git("ls-files", "--others", "--exclude-standard")
    return sorted({line for line in (tracked + untracked).splitlines() if line})


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True
    )
    return result.stdout


def run_gate(script: str, args: list[str], timeout: int) -> tuple[bool, str]:
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    try:
        proc = subprocess.run(
            ["bash", str(REPO / "scripts" / script), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"{script} timed out after {timeout}s"
    output = ANSI_ESCAPE.sub("", (proc.stdout + proc.stderr).strip())
    if proc.returncode == 0:
        return True, output
    return False, output or f"{script} exited with status {proc.returncode}"


def tail(output: str) -> str:
    return "\n".join(output.splitlines()[-TAIL_LINES:])


def clip(text: str) -> str:
    return text[:MAX_CHARS]


def context_result(messages: list[str]) -> dict[str, Any]:
    if not messages:
        return {}
    text = clip("Quality gate failed. Fix this before going on:\n\n" + "\n\n".join(messages))
    return {
        "additionalContext": text,
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text},
    }


def block(reasons: list[str]) -> dict[str, Any]:
    header = "Quality gate failed at the end of the turn. Fix these, then finish:\n\n"
    text = clip(header + "\n\n".join(reasons))
    return {
        "decision": "block",
        "reason": text,
        "hookSpecificOutput": {"hookEventName": "Stop", "decision": "block", "reason": text},
    }


def failure(mode: str, message: str) -> dict[str, Any]:
    return block([message]) if mode == "stop" else context_result([message])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
