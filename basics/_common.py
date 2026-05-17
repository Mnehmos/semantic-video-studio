"""
Shared helpers for basics tests.

Each test module exports a single `run(opts)` function that returns a dict
matching the TestResult shape below. run_all.py imports each test by module
name and accumulates results.
"""

from __future__ import annotations

import hashlib
import json
import socket
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
SCHEMA_DIR = REPO_ROOT / "schemas"
EXAMPLES_DIR = REPO_ROOT / "examples"
OUTPUTS_DIR = REPO_ROOT / "outputs"
FIXTURES_BAD = REPO_ROOT / "fixtures" / "bad"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))


@dataclass
class TestResult:
    name: str
    status: str = "pass"
    assertions: int = 0
    artifacts: list[str] = field(default_factory=list)
    failure_reason: str | None = None
    duration_seconds: float = 0.0
    skipped_reason: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "assertions": self.assertions,
            "artifacts": self.artifacts,
            "failure_reason": self.failure_reason,
            "skipped_reason": self.skipped_reason,
            "notes": self.notes,
            "duration_seconds": round(self.duration_seconds, 3),
        }


@contextmanager
def measured(result: TestResult):
    started = time.time()
    try:
        yield
    finally:
        result.duration_seconds = time.time() - started


def sha256_of_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_sha256(state: Any) -> str:
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def assert_true(cond: bool, reason: str, result: TestResult) -> bool:
    result.assertions += 1
    if not cond:
        result.status = "fail"
        result.failure_reason = reason
        return False
    return True


def assert_eq(a: Any, b: Any, reason: str, result: TestResult) -> bool:
    return assert_true(a == b, f"{reason}: {a!r} != {b!r}", result)


def mcp_available(host: str = "localhost", port: int = 9876, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def add_artifact(result: TestResult, p: Path) -> None:
    try:
        rel = str(p.resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        rel = str(p)
    result.artifacts.append(rel)
