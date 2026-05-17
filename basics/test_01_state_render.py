"""
Test 01 — state -> video integrity.

`--fast` (default in run_all): verify the alien_rover render manifest's
depends_on entries still hash-match the current files, AND the output MP4
exists with the recorded sha256. This proves the last successful render's
provenance is still consistent with the state on disk.

Full mode: re-render the alien_rover example via build_video.py and check
the resulting manifest + MP4.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from _common import (
    REPO_ROOT, OUTPUTS_DIR, EXAMPLES_DIR,
    TestResult, measured, load_json, sha256_of_file, assert_true, add_artifact,
)


NAME = "state_render"
ALIEN_ROVER_MANIFEST = OUTPUTS_DIR / "manifests" / "alien_rover_render_001.json"


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        if not opts.get("fast"):
            r.notes.append("full mode: re-running build_video.py for alien_rover")
            rc = subprocess.call([sys.executable, str(REPO_ROOT / "tools" / "build_video.py"),
                                  str(EXAMPLES_DIR / "alien_rover"), "--skip-render" if opts.get("offline") else "--skip-validate"])
            if not assert_true(rc == 0, f"build_video.py returned {rc}", r):
                return r.to_dict()

        if not assert_true(ALIEN_ROVER_MANIFEST.exists(),
                           f"render manifest missing: {ALIEN_ROVER_MANIFEST.relative_to(REPO_ROOT)}", r):
            return r.to_dict()
        add_artifact(r, ALIEN_ROVER_MANIFEST)

        manifest = load_json(ALIEN_ROVER_MANIFEST)

        for dep in manifest["depends_on"]:
            p = REPO_ROOT / dep["path"]
            if not assert_true(p.exists(), f"depends_on file missing: {dep['path']}", r):
                return r.to_dict()
            current = sha256_of_file(p)
            if current != dep["sha256"]:
                r.notes.append(f"DRIFT: {dep['path']}: recorded={dep['sha256'][:12]} current={current[:12]}")
                if not assert_true(False, f"state drift since last render: {dep['path']}", r):
                    return r.to_dict()

        for out in manifest["outputs"]:
            p = REPO_ROOT / out["path"]
            if not assert_true(p.exists(), f"output missing: {out['path']}", r):
                return r.to_dict()
            add_artifact(r, p)
            assert_true(p.stat().st_size == out["size_bytes"],
                        f"output size differs: {out['path']}", r)
            assert_true(sha256_of_file(p) == out["sha256"],
                        f"output sha256 differs: {out['path']}", r)

        plan = load_json(EXAMPLES_DIR / "alien_rover" / "render_plan.json")
        assert_true(plan["fps"] == manifest["fps"], "render_plan.fps != manifest.fps", r)
        assert_true(plan["resolution"]["x"] == manifest["resolution"]["x"], "resolution.x drift", r)
        assert_true(plan["resolution"]["y"] == manifest["resolution"]["y"], "resolution.y drift", r)

    return r.to_dict()
