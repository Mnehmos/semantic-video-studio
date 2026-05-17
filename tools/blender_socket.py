"""
Tiny TCP client for the Blender MCP addon (port 9876).

The addon speaks JSON: send `{"type": "<cmd>", "params": {...}}`, receive
`{"status": "success|error", "result": ..., "message": ...}`. One JSON
message per connection. `execute_code` runs arbitrary Python inside the live
Blender process; its captured stdout comes back as `result` — that's how we
get structured data out (print JSON, parse it host-side).
"""

from __future__ import annotations

import json
import os
import socket
from typing import Any

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 9876
DEFAULT_TIMEOUT_SECONDS = 60.0
RECV_BUFFER = 65536


class BlenderSocketError(RuntimeError):
    pass


def send_command(cmd_type: str, params: dict | None = None,
                 host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict:
    command = {"type": cmd_type, "params": params or {}}
    token = os.environ.get("SEMVID_MCP_TOKEN")
    if token:
        command["auth_token"] = token
    payload = json.dumps(command)
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(payload.encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                try:
                    chunk = s.recv(RECV_BUFFER)
                except socket.timeout as e:
                    raise BlenderSocketError(f"Timed out waiting for {cmd_type} response") from e
                if not chunk:
                    break
                chunks.append(chunk)
                try:
                    return json.loads(b"".join(chunks).decode("utf-8"))
                except json.JSONDecodeError:
                    continue
    except ConnectionRefusedError as e:
        raise BlenderSocketError(
            f"Connection refused on {host}:{port}. Is Blender open and the BlenderMCP addon's 'Connect to Claude' button toggled on?"
        ) from e

    body = b"".join(chunks).decode("utf-8", errors="replace")
    raise BlenderSocketError(f"Connection closed before JSON parsed; got: {body[:200]!r}")


def run_blender_code(code: str, **kw: Any) -> str:
    """Execute Python in Blender, return captured stdout (whatever the code printed)."""
    resp = send_command("execute_code", {"code": code}, **kw)
    if resp.get("status") != "success":
        raise BlenderSocketError(f"execute_code failed: {resp.get('message', resp)}")
    result = resp.get("result", {})
    if isinstance(result, dict):
        return result.get("result", "")
    if isinstance(result, str):
        return result
    return ""


def run_blender_code_returning_json(code: str, **kw: Any) -> Any:
    """Convenience: code must end with a single `print(json.dumps(<obj>))`. Returns parsed obj."""
    output = run_blender_code(code, **kw).strip()
    if not output:
        raise BlenderSocketError("Blender code returned empty stdout — code did not print JSON")
    last_line = output.splitlines()[-1]
    try:
        return json.loads(last_line)
    except json.JSONDecodeError as e:
        raise BlenderSocketError(f"Could not parse final stdout line as JSON: {last_line!r} (full: {output!r})") from e
