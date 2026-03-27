"""Shared path-safety helpers to prevent path traversal attacks."""

from __future__ import annotations

import re
from pathlib import Path


def validate_safe_id(value: str) -> str:
    """Validate that an ID contains only safe characters (hex + hyphens).

    Allows lowercase hex characters and hyphens (for builtin template IDs
    like "builtin-review"). Blocks path traversal characters (/, .., spaces).

    Raises ValueError if the ID is empty or contains unsafe characters.
    """
    if not value:
        raise ValueError("ID must not be empty")
    if not re.fullmatch(r"[a-z0-9-]+", value):
        raise ValueError(
            f"ID must contain only lowercase hex characters and hyphens, got: {value!r}"
        )
    return value


def safe_child_path(parent: Path, filename: str) -> Path:
    """Build a child path and verify it doesn't escape the parent directory.

    Defense-in-depth: even if the filename looks safe, resolve and check
    that the result stays within the parent directory.

    Raises ValueError on path traversal.
    """
    child = (parent / filename).resolve()
    if not child.is_relative_to(parent.resolve()):
        raise ValueError(f"Path escapes outside {parent}: {filename!r}")
    return child
