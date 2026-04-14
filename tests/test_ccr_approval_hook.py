"""Subprocess tests for the PreToolUse hook script.

The hook is invoked by Claude Code as a standalone script, so we exercise it
the same way: spawn a python subprocess, feed JSON on stdin, read stdout, and
validate the output against Claude Code's documented PreToolUse schema.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "claude_code_remote"
    / "hooks"
    / "ccr_approval.py"
)


def run_hook(
    stdin: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """Invoke the hook as Claude Code would. Inherit a minimal env."""
    base_env = {"PATH": os.environ.get("PATH", "")}
    if env:
        base_env.update(env)
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        env=base_env,
        timeout=10,
    )


def test_non_ccr_session_emits_valid_allow():
    """Without CCR env vars, the hook emits an allow decision. The output
    must include hookEventName='PreToolUse' so Claude Code's schema
    validator accepts it (this is what was previously missing and caused
    the 'Hook JSON output validation failed' spam)."""
    result = run_hook(
        json.dumps({"tool_name": "Read", "tool_input": {"file_path": "/tmp/x"}})
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    hso = payload["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert hso["permissionDecision"] == "allow"


def test_ccr_safe_tool_emits_valid_allow():
    """CCR session + safe tool → allow, with the hookEventName field."""
    env = {"CCR_SESSION_ID": "test-session", "CCR_API_URL": "http://127.0.0.1:9"}
    result = run_hook(
        json.dumps({"tool_name": "Read", "tool_input": {"file_path": "/tmp/x"}}),
        env=env,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    hso = payload["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert hso["permissionDecision"] == "allow"


def test_ccr_skip_approval_emits_valid_allow():
    """CCR session with CCR_SKIP_APPROVAL → allow for any tool, still
    with the required hookEventName field."""
    env = {
        "CCR_SESSION_ID": "test-session",
        "CCR_API_URL": "http://127.0.0.1:9",
        "CCR_SKIP_APPROVAL": "1",
    }
    result = run_hook(
        json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}),
        env=env,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    hso = payload["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert hso["permissionDecision"] == "allow"


def test_ccr_rule_denied_emits_valid_deny(tmp_path):
    """CCR session + matching deny rule → deny. The output must include
    hookEventName='PreToolUse' and surface the reason via
    permissionDecisionReason (the schema-approved field), not a top-level
    systemMessage."""
    rules_dir = tmp_path / ".local" / "state" / "claude-code-remote"
    rules_dir.mkdir(parents=True)
    (rules_dir / "approval_rules.json").write_text(
        json.dumps([{"tool_pattern": "Bash", "action": "deny"}])
    )
    env = {
        "HOME": str(tmp_path),
        "CCR_SESSION_ID": "test-session",
        "CCR_API_URL": "http://127.0.0.1:9",
    }
    result = run_hook(
        json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}),
        env=env,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    hso = payload["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert hso["permissionDecision"] == "deny"
    assert "Bash" in hso["permissionDecisionReason"]
    # The old top-level systemMessage field must not appear — it is not part
    # of the PreToolUse schema and its presence contributed to the validation
    # errors we're fixing.
    assert "systemMessage" not in payload
