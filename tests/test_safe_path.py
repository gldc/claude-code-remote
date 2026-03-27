"""Tests for safe path helpers."""

import pytest
from pathlib import Path
from claude_code_remote.safe_path import validate_safe_id, safe_child_path


class TestValidateSafeId:
    def test_accepts_hex_id(self):
        assert validate_safe_id("a1b2c3d4e5f6") == "a1b2c3d4e5f6"

    def test_accepts_short_hex(self):
        assert validate_safe_id("abcd1234") == "abcd1234"

    def test_accepts_hyphenated_id(self):
        """Builtin template IDs use hyphens (e.g. 'builtin-review')."""
        assert validate_safe_id("builtin-review") == "builtin-review"

    def test_rejects_path_traversal(self):
        with pytest.raises(ValueError, match="must contain only lowercase hex"):
            validate_safe_id("../../etc/passwd")

    def test_rejects_slashes(self):
        with pytest.raises(ValueError, match="must contain only lowercase hex"):
            validate_safe_id("abc/def")

    def test_rejects_dots(self):
        with pytest.raises(ValueError, match="must contain only lowercase hex"):
            validate_safe_id("abc..def")

    def test_rejects_empty(self):
        with pytest.raises(ValueError, match="must not be empty"):
            validate_safe_id("")

    def test_rejects_uppercase(self):
        with pytest.raises(ValueError, match="must contain only lowercase hex"):
            validate_safe_id("ABCDEF")

    def test_rejects_spaces(self):
        with pytest.raises(ValueError, match="must contain only lowercase hex"):
            validate_safe_id("abc def")


class TestSafeChildPath:
    def test_returns_path_for_safe_name(self, tmp_path):
        result = safe_child_path(tmp_path, "abc123.json")
        assert result == tmp_path / "abc123.json"

    def test_rejects_traversal(self, tmp_path):
        with pytest.raises(ValueError, match="outside"):
            safe_child_path(tmp_path, "../etc/passwd")

    def test_rejects_absolute(self, tmp_path):
        with pytest.raises(ValueError, match="outside"):
            safe_child_path(tmp_path, "/etc/passwd")
