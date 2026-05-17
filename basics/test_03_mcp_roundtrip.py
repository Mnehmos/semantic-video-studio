"""
Test 03 — live Blender round-trip via MCP.

If the MCP socket isn't reachable, SKIP unless `--require-mcp` is set. When
running: build alien_rover scene, inspect, expect clean drift; move rover via
execute_code, inspect, expect drift_count >= 1; fork variant; assert original
scene_graph.json byte-identical.

This test mutates the live Blender scene. Run from a state you don't mind
overwriting.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _common import (
    REPO_ROOT, EXAMPLES_DIR, OUTPUTS_DIR, TestResult, measured,
    sha256_of_file, mcp_available, assert_true, add_artifact, load_json,
)


NAME = "mcp_roundtrip"


def _run_tool(args: list[str]) -> int:
    return subprocess.call([sys.executable, *args])


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        if not mcp_available():
            if opts.get("require_mcp"):
                r.status = "fail"
                r.failure_reason = "MCP socket on localhost:9876 not reachable (--require-mcp)"
                return r.to_dict()
            r.status = "skip"
            r.skipped_reason = "MCP socket on localhost:9876 not reachable; rerun with --require-mcp to enforce"
            return r.to_dict()

        example = EXAMPLES_DIR / "alien_rover"
        orig_sg = example / "scene_graph.json"
        if not assert_true(orig_sg.exists(), "alien_rover/scene_graph.json missing", r):
            return r.to_dict()
        hash_before = sha256_of_file(orig_sg)

        inspection_clean = OUTPUTS_DIR / "manifests" / "basics_m5_inspection_clean.json"
        inspection_moved = OUTPUTS_DIR / "manifests" / "basics_m5_inspection_moved.json"
        drift_clean      = OUTPUTS_DIR / "manifests" / "basics_m5_drift_clean.json"
        drift_moved      = OUTPUTS_DIR / "manifests" / "basics_m5_drift_moved.json"
        fork_dir         = EXAMPLES_DIR / "alien_rover_m5_basics_fork"

        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_build_scene.py"), str(example)])
        if not assert_true(rc == 0, f"mcp_build_scene rc={rc}", r):
            return r.to_dict()

        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_inspect_scene.py"), str(inspection_clean)])
        if not assert_true(rc == 0, f"mcp_inspect_scene rc={rc}", r):
            return r.to_dict()
        add_artifact(r, inspection_clean)

        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_drift_report.py"),
                        str(orig_sg), str(inspection_clean), str(drift_clean)])
        if not assert_true(rc == 0, f"mcp_drift_report (clean) rc={rc}", r):
            return r.to_dict()
        add_artifact(r, drift_clean)
        clean_report = load_json(drift_clean)
        assert_true(clean_report["status"] == "clean",
                    f"expected clean drift report; got status={clean_report['status']} count={clean_report['drift_count']}", r)

        from blender_socket import run_blender_code  # noqa: E402
        try:
            run_blender_code(
                "import bpy\n"
                "o = bpy.data.objects['rover_001']\n"
                "o.location = (-2.7, 0.4, 0.0)\n"
                "print('OK')\n"
            )
        except Exception as e:
            r.status = "fail"
            r.failure_reason = f"could not mutate rover_001 via MCP execute_code: {e}"
            return r.to_dict()

        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_inspect_scene.py"), str(inspection_moved)])
        if not assert_true(rc == 0, f"mcp_inspect_scene (moved) rc={rc}", r):
            return r.to_dict()
        add_artifact(r, inspection_moved)

        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_drift_report.py"),
                        str(orig_sg), str(inspection_moved), str(drift_moved)])
        if not assert_true(rc == 0, f"mcp_drift_report (moved) rc={rc}", r):
            return r.to_dict()
        add_artifact(r, drift_moved)
        moved_report = load_json(drift_moved)
        assert_true(moved_report["status"] == "drift_detected" and moved_report["drift_count"] >= 1,
                    f"expected drift_detected with count>=1; got {moved_report['status']} count={moved_report['drift_count']}", r)

        if fork_dir.exists():
            shutil.rmtree(fork_dir)
        rc = _run_tool([str(REPO_ROOT / "tools" / "mcp_export_scene_graph.py"),
                        str(orig_sg), str(inspection_moved),
                        str(fork_dir / "scene_graph.json"),
                        "--new-scene-id", "alien_rover_scene_m5_basics_fork"])
        if not assert_true(rc == 0, f"mcp_export_scene_graph rc={rc}", r):
            return r.to_dict()
        add_artifact(r, fork_dir / "scene_graph.json")

        hash_after = sha256_of_file(orig_sg)
        assert_true(hash_before == hash_after,
                    f"original scene_graph.json was modified during round-trip: before={hash_before[:12]} after={hash_after[:12]}", r)

    return r.to_dict()
