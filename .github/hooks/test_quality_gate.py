"""Tests for the agent quality gates in quality_gate.py. Run them with scripts/hooks-test.sh.

Every case runs the real hook in a throwaway git repo that holds copies of the real scripts. Only
`uv` is replaced: a stub that looks for marker words in files (BROKEN_LINT, BROKEN_TYPE,
BROKEN_TEST) instead of running ruff, mypy or Django. STUB_MISSING=<tool> makes the stub act as if
that tool is not installed.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HOOKS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HOOKS_DIR.parents[1]
HOOK = HOOKS_DIR / "quality_gate.py"

UV_STUB = """#!/usr/bin/env bash
# Test double for uv: `uv run <tool> ...` checks files for markers instead of running the tool.
set -u
[ "${1:-}" = run ] || exit 2
tool=${2:-}
if [ "${STUB_MISSING:-}" = "$tool" ]; then
    echo "$tool: command not found" >&2
    exit 127
fi
case "$tool" in
    ruff)
        shift 2
        for arg in "$@"; do
            [ -f "$arg" ] || continue
            if grep -q BROKEN_LINT "$arg"; then
                printf '%s:1:1: \033[1mF401\033[0m %s\n' "$arg" "'os' imported but unused"
                exit 1
            fi
        done
        ;;
    mypy)
        if grep -rl --include='*.py' BROKEN_TYPE . ; then
            echo "mypy: incompatible type"
            exit 1
        fi
        ;;
    python)
        if grep -rl --include='*.py' BROKEN_TEST . ; then
            echo "FAILED: broken test"
            exit 1
        fi
        ;;
    *)
        exit 2
        ;;
esac
exit 0
"""


class HookTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="quality-gate-test-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.repo = tmp / "repo"
        self.bin = tmp / "bin"
        self.repo.mkdir()
        self.bin.mkdir()
        stub = self.bin / "uv"
        stub.write_text(UV_STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.write(".github/hooks/quality_gate.py", HOOK.read_text(encoding="utf-8"))
        for name in ("lint.sh", "typecheck.sh", "test.sh"):
            source = (REPO_ROOT / "scripts" / name).read_text(encoding="utf-8")
            self.write(f"scripts/{name}", source)
        self.write(".env", "")
        self.git("init", "-q")
        self.git("config", "user.email", "hooks@example.invalid")
        self.git("config", "user.name", "quality-gate-test")
        self.commit_all("baseline")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def write(self, rel: str, text: str) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_hook(self, mode: str, payload: object, stub_missing: str = "") -> dict[str, Any]:
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        env["NO_COLOR"] = "1"
        env.pop("STUB_MISSING", None)
        if stub_missing:
            env["STUB_MISSING"] = stub_missing
        body = payload if isinstance(payload, str) else json.dumps(payload)
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".github/hooks/quality_gate.py"), mode],
            input=body,
            capture_output=True,
            text=True,
            cwd=self.repo,
            env=env,
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result: dict[str, Any] = json.loads(proc.stdout)
        return result

    def edit(
        self,
        file_path: str,
        *,
        tool: str = "edit",
        stub_missing: str = "",
        cwd: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "sessionId": "test",
            "toolName": tool,
            "toolArgs": {"file_path": file_path},
            "cwd": cwd or str(self.repo),
        }
        return self.run_hook("edit", payload, stub_missing)

    def stop(self, payload: dict[str, Any] | None = None, stub_missing: str = "") -> dict[str, Any]:
        body = payload or {"sessionId": "test", "cwd": str(self.repo)}
        return self.run_hook("stop", body, stub_missing)

    def assertLintFailure(self, result: dict[str, Any], name: str) -> None:
        context = result.get("additionalContext", "")
        self.assertIn("ruff failed", context, result)
        self.assertIn(name, context)
        self.assertEqual(result["hookSpecificOutput"]["additionalContext"], context)

    def assertBlocked(self, result: dict[str, Any], label: str, name: str) -> None:
        self.assertEqual(result.get("decision"), "block", result)
        self.assertIn(label, result["reason"])
        self.assertIn(name, result["reason"])
        vscode = result["hookSpecificOutput"]
        self.assertEqual(vscode["hookEventName"], "Stop")
        self.assertEqual(vscode["decision"], "block")
        self.assertEqual(vscode["reason"], result["reason"])


class EditHookTests(HookTestCase):
    def test_broken_python_file_is_reported_on_both_channels(self) -> None:
        self.write("app.py", "import os  # BROKEN_LINT\n")
        self.assertLintFailure(self.edit("app.py"), "app.py")

    def test_clean_python_file_is_silent(self) -> None:
        self.write("app.py", "import os\n\nprint(os.name)\n")
        self.assertEqual(self.edit("app.py"), {})

    def test_ansi_color_codes_are_stripped_from_findings(self) -> None:
        self.write("app.py", "import os  # BROKEN_LINT\n")
        result = self.edit("app.py")
        self.assertIn("F401", result["additionalContext"])
        self.assertNotIn("\x1b", result["additionalContext"])

    def test_non_python_file_is_skipped(self) -> None:
        self.write("notes.md", "BROKEN_LINT\n")
        self.assertEqual(self.edit("notes.md"), {})

    def test_nonexistent_path_is_silent(self) -> None:
        self.assertEqual(self.edit("missing.py"), {})

    def test_empty_and_path_less_payloads_are_silent(self) -> None:
        payloads: list[object] = [{}, "not json", {"toolName": "edit", "toolArgs": {}}]
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.run_hook("edit", payload), {})

    def test_read_only_tool_is_skipped(self) -> None:
        self.write("app.py", "import os  # BROKEN_LINT\n")
        self.assertEqual(self.edit("app.py", tool="view"), {})

    def test_camel_case_tool_args_as_json_string(self) -> None:
        self.write("app.py", "import os  # BROKEN_LINT\n")
        payload = {
            "sessionId": "test",
            "toolName": "edit",
            "toolArgs": json.dumps({"filePath": "app.py"}),
            "cwd": str(self.repo),
        }
        self.assertLintFailure(self.run_hook("edit", payload), "app.py")

    def test_vscode_payload_shape(self) -> None:
        self.write("app.py", "import os  # BROKEN_LINT\n")
        payload = {
            "hook_event_name": "PostToolUse",
            "session_id": "test",
            "tool_name": "edit_file",
            "tool_input": {"filePath": "app.py"},
            "cwd": str(self.repo),
        }
        self.assertLintFailure(self.run_hook("edit", payload), "app.py")

    def test_path_nested_in_edit_list(self) -> None:
        self.write("pkg/app.py", "import os  # BROKEN_LINT\n")
        payload = {
            "toolName": "multi_edit",
            "toolArgs": {"edits": [{"path": "pkg/app.py"}]},
            "cwd": str(self.repo),
        }
        self.assertLintFailure(self.run_hook("edit", payload), "pkg/app.py")

    def test_relative_path_resolves_against_cwd(self) -> None:
        self.write("pkg/app.py", "import os  # BROKEN_LINT\n")
        result = self.edit("app.py", cwd=str(self.repo / "pkg"))
        self.assertLintFailure(result, "pkg/app.py")

    def test_file_outside_checkout_is_skipped(self) -> None:
        outside = self.repo.parent / "outside.py"
        outside.write_text("import os  # BROKEN_LINT\n", encoding="utf-8")
        self.assertEqual(self.edit(str(outside)), {})

    def test_missing_ruff_fails_visibly(self) -> None:
        self.write("app.py", "import os\n\nprint(os.name)\n")
        result = self.edit("app.py", stub_missing="ruff")
        self.assertLintFailure(result, "app.py")
        self.assertIn("command not found", result["additionalContext"])


class StopHookTests(HookTestCase):
    def test_file_written_by_shell_is_blocked(self) -> None:
        self.write("shell_made.py", "import os  # BROKEN_LINT\n")
        self.assertBlocked(self.stop(), "ruff failed", "shell_made.py")

    def test_modified_tracked_file_is_blocked_on_typecheck(self) -> None:
        self.write("app.py", "VALUE = 1\n")
        self.commit_all("add app")
        self.write("app.py", "VALUE = 1  # BROKEN_TYPE\n")
        self.assertBlocked(self.stop(), "mypy failed", "app.py")

    def test_broken_test_is_blocked(self) -> None:
        self.write("tests_app.py", "# BROKEN_TEST\n")
        self.assertBlocked(self.stop(), "tests failed", "test.sh")

    def test_clean_changes_are_silent(self) -> None:
        self.write("new.py", "VALUE = 1\n")
        self.assertEqual(self.stop(), {})

    def test_docs_only_change_runs_no_checks(self) -> None:
        self.write("notes.md", "BROKEN_LINT\n")
        self.assertEqual(self.stop(stub_missing="ruff"), {})

    def test_clean_tree_runs_no_checks(self) -> None:
        self.assertEqual(self.stop(stub_missing="ruff"), {})

    def test_retry_flag_lets_turn_finish(self) -> None:
        self.write("shell_made.py", "import os  # BROKEN_LINT\n")
        payloads: list[dict[str, Any]] = [
            {"stop_hook_active": True},
            {"stopHookActive": True},
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.stop(payload), {})

    def test_missing_mypy_fails_visibly(self) -> None:
        self.write("new.py", "VALUE = 1\n")
        result = self.stop(stub_missing="mypy")
        self.assertBlocked(result, "mypy failed", "command not found")

    def test_unparseable_payload_on_clean_tree_is_silent(self) -> None:
        self.assertEqual(self.run_hook("stop", "not json"), {})


class ConfigTests(unittest.TestCase):
    def test_quality_json_wires_both_moments(self) -> None:
        config = json.loads((HOOKS_DIR / "quality.json").read_text(encoding="utf-8"))
        per_edit = config["hooks"]["postToolUse"][0]
        end_of_turn = config["hooks"]["agentStop"][0]
        self.assertTrue(per_edit["command"].endswith("quality_gate.py edit"))
        self.assertLessEqual(per_edit["timeout"], 30)
        self.assertTrue(end_of_turn["command"].endswith("quality_gate.py stop"))
        self.assertEqual(end_of_turn["timeout"], 120)


if __name__ == "__main__":
    unittest.main()
