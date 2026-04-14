# Fix PreToolUse Hook JSON Validation Errors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop the `ccr-approval.py` hook from emitting stdout that Claude Code's hook-output validator rejects, which is currently spamming `Hook JSON output validation failed` errors on every tool call in local terminal sessions.

**Architecture:** Two tiny, surgical edits to `src/claude_code_remote/hooks/ccr_approval.py` to bring its output into line with Claude Code's documented PreToolUse schema:

1. Every `hookSpecificOutput` must carry `hookEventName: "PreToolUse"` — that's a required field per the Claude Code hook docs, and omitting it is the direct cause of the validation errors.
2. On a deny decision, the reason string belongs in `hookSpecificOutput.permissionDecisionReason`, not a top-level `systemMessage` key (the latter is non-standard for PreToolUse and also trips validation).

Add subprocess tests that invoke the hook script end-to-end with different env/stdin combinations, so future regressions in the output schema are caught.

**Tech Stack:** Python 3, pytest, subprocess.

**Observed symptom:** In a normal `claude` terminal session (no CCR env vars set), the user sees repeated `PreToolUse:Read hook error` / `PreToolUse:Bash hook error` lines with `JSON output validation failed: Hook JSON output validation failed`. Reproduced: the current hook emits `{"hookSpecificOutput": {"permissionDecision": "allow"}}` — missing `hookEventName`.

**Explicitly out of scope:**
- The fact that this hook effectively auto-approves every tool in local terminal sessions. Per the Claude Code docs, both explicit `permissionDecision: "allow"` and exit-0-with-empty-stdout are treated as implicit allow; there is no "no decision, fall through" value a PreToolUse hook can emit. Changing that behaviour would require a different design (e.g. removing the global matcher, or scoping the hook to CCR-spawned processes some other way). Not tackled here.
- Refactoring hook discovery or install logic in `cli.py`.
- Back-patching the already-installed copy at `~/.claude/hooks/permission/ccr-approval.py` — the user re-runs `ccr install` after merging, which copies the fixed source into place. This is also noted in the PR test plan.

---

## File Structure

- Modify: `src/claude_code_remote/hooks/ccr_approval.py` — fix the JSON output schema in `allow()` and `deny()`.
- Create: `tests/test_ccr_approval_hook.py` — subprocess-based tests for the hook's output schema under three representative invocations.

---

### Task 1: Pin hook behaviour with failing tests

**Files:**
- Create: `tests/test_ccr_approval_hook.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_ccr_approval_hook.py` with:

```python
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


def run_hook(stdin: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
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
```

- [ ] **Step 2: Run tests to verify they fail against the current hook**

Run: `pytest tests/test_ccr_approval_hook.py -v`

Expected: all four tests FAIL with `KeyError: 'hookEventName'` on the assertion `assert hso["hookEventName"] == "PreToolUse"` (the rule-denied test additionally fails on `KeyError: 'permissionDecisionReason'` and the `systemMessage` absence assertion).

- [ ] **Step 3: Commit the failing tests**

```bash
git add tests/test_ccr_approval_hook.py
git commit -m "test: pin PreToolUse hook output schema (failing)"
```

---

### Task 2: Fix the hook output schema

**Files:**
- Modify: `src/claude_code_remote/hooks/ccr_approval.py`

- [ ] **Step 1: Update `allow()` to include `hookEventName`**

Replace the existing `allow()` function (currently lines 41-51) with:

```python
def allow():
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "allow",
                },
            }
        )
    )
    sys.stdout.flush()
```

- [ ] **Step 2: Update `deny()` to include `hookEventName` and use `permissionDecisionReason`**

Replace the existing `deny()` function (currently lines 54-65) with:

```python
def deny(reason="Denied"):
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                },
            }
        )
    )
    sys.stdout.flush()
```

Rationale: Claude Code's hook schema carries the deny reason inside `hookSpecificOutput.permissionDecisionReason`. The previous top-level `systemMessage` key was non-standard for PreToolUse and contributed to the validation failures.

- [ ] **Step 3: Run the hook manually to sanity-check output**

```bash
echo '{"tool_name":"Read","tool_input":{}}' | python3 src/claude_code_remote/hooks/ccr_approval.py
```

Expected:
```
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_ccr_approval_hook.py -v`

Expected: all four tests PASS.

- [ ] **Step 5: Run the full test suite to confirm no regressions**

Run: `pytest -q`

Expected: green (same baseline as before the change; no new failures).

- [ ] **Step 6: Commit the fix**

```bash
git add src/claude_code_remote/hooks/ccr_approval.py
git commit -m "fix(hook): include hookEventName and use permissionDecisionReason"
```

---

### Task 3: Open the PR

- [ ] **Step 1: Push the branch and open a PR**

```bash
git push -u origin fix/hook-json-validation
gh pr create --title "fix(hook): stop PreToolUse JSON validation spam in local sessions" --body "$(cat <<'EOF'
## Summary
- Add \`hookEventName: "PreToolUse"\` to the hook's \`hookSpecificOutput\` so Claude Code's schema validator accepts the decision. Fixes the repeated \`Hook JSON output validation failed\` errors that appear on every tool call in local terminal sessions.
- Move the deny reason from a top-level \`systemMessage\` key to \`hookSpecificOutput.permissionDecisionReason\` (the schema-approved field).
- Add subprocess tests covering the allow paths (non-CCR, CCR safe tool, CCR skip-approval) and the rule-based deny path.

## Out of scope
This PR does not change the fact that, in a non-CCR local terminal session, the hook emits \`allow\` (equivalent per the docs to exit-0-with-empty-stdout). Removing that behaviour would require a design change and is tracked separately.

## Test plan
- [ ] \`pytest tests/test_ccr_approval_hook.py -v\` → all 4 tests pass
- [ ] \`pytest -q\` → green
- [ ] After merging, run \`ccr install\` locally to copy the fixed hook into \`~/.claude/hooks/permission/ccr-approval.py\`, then open a fresh \`claude\` terminal session and confirm the \`PreToolUse:* hook error\` lines are gone.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
EOF
)"
```

---

## Self-Review

**Spec coverage:**
- Missing `hookEventName` field causing validation errors → Task 2 Steps 1 & 2; asserted in all four tests in Task 1.
- Deny reason location → Task 2 Step 2; asserted in `test_ccr_rule_denied_emits_valid_deny` plus the `systemMessage not in payload` assertion.
- Regression coverage for future schema drift → Task 1 creates `tests/test_ccr_approval_hook.py`.
- Stale installed copy → acknowledged in out-of-scope and the PR test plan (user re-runs `ccr install`).
- Non-CCR passthrough behaviour → explicitly documented as out-of-scope; not part of this fix.

**Placeholder scan:** no TODOs, no "similar to…", no "add error handling" hand-waves. Every code step has concrete code; every run step has a concrete command and expected output.

**Type consistency:** `allow()` and `deny()` names match across the tests and implementation. The JSON schema fields (`hookEventName`, `permissionDecision`, `permissionDecisionReason`) are consistent between the fix in Task 2 and the assertions in Task 1. The `HOOK` constant in the test file points at the exact path modified in Task 2.
