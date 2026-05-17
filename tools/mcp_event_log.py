"""
Append-only event log for MCP-mediated mutations.

Every mutation tool (build_scene, fork variant, future direct edits) writes
one JSON line per event to outputs/logs/mcp_events.jsonl. Inspections and
drift reports are read-only and do not log.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = REPO_ROOT / "outputs" / "logs" / "mcp_events.jsonl"


def log_event(event_type: str, actor: str = "workspace_agent", **fields) -> dict:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "event_type": event_type,
        "actor": actor,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **fields,
    }
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")
    return event
