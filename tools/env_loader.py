"""
Tiny .env.local loader (no external deps).

Reads <repo_root>/.env.local and populates os.environ for any KEY=VALUE lines
that aren't already set. Comments (lines starting with #) and blank lines are
ignored. Values are NOT shell-expanded; quotes are stripped if matched. The
loader never echoes or logs key contents.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def load_env_local(path: Path | None = None) -> int:
    """Load .env.local entries into os.environ if not already set.

    Returns the number of new keys loaded (for debugging counts — never
    prints values).
    """
    target = path or (REPO_ROOT / ".env.local")
    if not target.exists():
        return 0

    loaded = 0
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if value and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if not key or key in os.environ:
            continue
        os.environ[key] = value
        loaded += 1
    return loaded


def get(name: str, default: str | None = None) -> str | None:
    load_env_local()
    return os.environ.get(name, default)


def require(name: str) -> str:
    v = get(name)
    if not v:
        raise RuntimeError(f"required env var not set: {name} (set it in .env.local or the shell)")
    return v
