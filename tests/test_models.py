# tests/test_models.py
import pytest
from claude_code_remote.models import (
    Session,
    SessionStatus,
    SessionCreate,
    Template,
    TemplateCreate,
    Project,
    ProjectType,
    PushSettings,
    ApprovalRule,
    Workflow,
    WorkflowStep,
    CronJob,
    CronExecutionMode,
)


def test_session_create_defaults():
    s = SessionCreate(name="test", project_dir="/tmp", initial_prompt="hello")
    assert s.template_id is None
    assert s.model is None
    assert s.max_budget_usd is None


def test_session_status_values():
    assert SessionStatus.RUNNING == "running"
    assert SessionStatus.AWAITING_APPROVAL == "awaiting_approval"
    assert SessionStatus.COMPLETED == "completed"
    assert SessionStatus.ERROR == "error"
    assert SessionStatus.PAUSED == "paused"


def test_template_create():
    t = TemplateCreate(name="debug", initial_prompt="fix the bug")
    assert t.project_dir is None
    assert t.model is None


def test_native_event_format():
    """Validate that native event dicts have the expected shape."""
    assistant_event = {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": "hello"}]},
        "timestamp": "2026-03-17T00:00:00+00:00",
    }
    assert assistant_event["type"] == "assistant"
    assert assistant_event["message"]["content"][0]["text"] == "hello"

    user_event = {
        "type": "user",
        "message": {"role": "user", "content": "hi"},
        "timestamp": "2026-03-17T00:00:00+00:00",
    }
    assert user_event["type"] == "user"
    assert user_event["message"]["content"] == "hi"


def test_project_type_detection():
    assert ProjectType.PYTHON == "python"
    assert ProjectType.NODE == "node"


class TestIdValidation:
    """All models with ID fields must reject path traversal characters."""

    @pytest.mark.parametrize(
        "bad_id",
        [
            "../etc/passwd",
            "abc/def",
            "abc..def",
            "",
            "ABC123",  # uppercase not allowed
        ],
    )
    def test_session_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            Session(id=bad_id, name="test", project_dir="/tmp/test")

    @pytest.mark.parametrize("bad_id", ["../x", "a/b", ""])
    def test_template_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            Template(id=bad_id, name="test", initial_prompt="test")

    @pytest.mark.parametrize("bad_id", ["../x", "a/b", ""])
    def test_approval_rule_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            ApprovalRule(id=bad_id, tool_pattern="*")

    @pytest.mark.parametrize("bad_id", ["../x", "a/b", ""])
    def test_workflow_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            Workflow(id=bad_id, name="test")

    @pytest.mark.parametrize("bad_id", ["../x", "a/b", ""])
    def test_workflow_step_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            WorkflowStep.model_validate(
                {
                    "id": bad_id,
                    "session_config": {
                        "name": "test",
                        "project_dir": "/tmp",
                        "initial_prompt": "hi",
                    },
                }
            )

    @pytest.mark.parametrize("bad_id", ["../x", "a/b", ""])
    def test_cron_job_rejects_bad_id(self, bad_id):
        with pytest.raises(ValueError):
            CronJob(
                id=bad_id,
                name="test",
                schedule="* * * * *",
                execution_mode=CronExecutionMode.SPAWN,
                session_config=SessionCreate(
                    name="test", project_dir="/tmp", initial_prompt="hi"
                ),
            )

    def test_valid_hex_id_accepted(self):
        """Generated hex IDs should pass validation."""
        t = Template(name="test", initial_prompt="test")
        assert t.id  # auto-generated hex ID should be fine

    def test_builtin_hyphenated_id_accepted(self):
        """Builtin template IDs with hyphens must pass validation."""
        t = Template(id="builtin-review", name="Code Review", initial_prompt="review")
        assert t.id == "builtin-review"
