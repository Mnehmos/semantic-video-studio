"""
Test 00 — environment.

Confirms Python/Blender/ffmpeg are discoverable, workspace paths exist,
schemas exist, example fixtures exist, MCP socket reachability (informational
only unless --require-mcp).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from _common import (
    REPO_ROOT, SCHEMA_DIR, EXAMPLES_DIR, OUTPUTS_DIR, TOOLS_DIR,
    TestResult, measured, mcp_available, assert_true,
)


NAME = "environment"

REQUIRED_SCHEMAS = [
    "scene_graph.schema.json", "timeline.schema.json",
    "asset_manifest.schema.json", "render_plan.schema.json",
    "state_patch.schema.json", "semantic_edit.schema.json", "patch_result.schema.json",
    "production_brief.schema.json", "state_pack.schema.json", "prompt_compile_result.schema.json",
]
REQUIRED_TOOLS = [
    "validate_scene.py", "build_video.py", "regen_report.py",
    "blender_socket.py", "mcp_build_scene.py", "mcp_inspect_scene.py",
    "mcp_drift_report.py", "mcp_export_scene_graph.py", "mcp_event_log.py",
    "semantic_edit_to_patch.py", "validate_state_patch.py", "apply_state_patch.py",
    "preview_patch.py", "patch_regen_report.py", "state_patch_core.py",
    "prompt_to_brief.py", "brief_to_state_pack.py", "validate_state_pack.py",
    "compile_prompt.py", "prompt_regen_report.py",
]
REQUIRED_EXAMPLES = ["alien_rover", "mars_greenhouse"]


def _find_blender() -> str | None:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    for cand in (
        r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
    ):
        if Path(cand).exists():
            return cand
    return shutil.which("blender")


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        assert_true(sys.version_info >= (3, 10), f"Python >= 3.10 required, have {sys.version_info[:3]}", r)

        for d in (REPO_ROOT, SCHEMA_DIR, EXAMPLES_DIR, TOOLS_DIR):
            assert_true(d.exists(), f"missing required directory: {d}", r)

        for s in REQUIRED_SCHEMAS:
            assert_true((SCHEMA_DIR / s).exists(), f"missing schema: {s}", r)

        for t in REQUIRED_TOOLS:
            assert_true((TOOLS_DIR / t).exists(), f"missing tool: {t}", r)

        for e in REQUIRED_EXAMPLES:
            assert_true((EXAMPLES_DIR / e).is_dir(), f"missing example dir: {e}", r)

        blender = _find_blender()
        ffmpeg = _find_ffmpeg()
        r.notes.append(f"blender: {blender or 'NOT FOUND'}")
        r.notes.append(f"ffmpeg:  {ffmpeg or 'NOT FOUND'}")
        if not opts.get("offline"):
            assert_true(blender is not None, "Blender not found (set SEMVID_BLENDER)", r)
            assert_true(ffmpeg is not None, "ffmpeg not found (pip install imageio-ffmpeg, or set SEMVID_FFMPEG)", r)

        mcp_up = mcp_available()
        r.notes.append(f"mcp_socket_9876: {'open' if mcp_up else 'closed'}")
        if opts.get("require_mcp"):
            assert_true(mcp_up, "MCP socket on localhost:9876 not reachable (start Blender + addon)", r)

        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUTS_DIR / "basics").mkdir(exist_ok=True)

    return r.to_dict()
