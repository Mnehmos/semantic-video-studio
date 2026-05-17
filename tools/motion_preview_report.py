"""
Orchestrate the motion preview pass for one scene.

Steps:
  1. (Re-)compile motion plan if missing.
  2. Validate + apply motion plan -> new timeline.json.
  3. Headlessly render start/mid/end PNGs via blender/render_motion_preview.py.
  4. Parse MOTION_EVIDENCE from stdout, write preview_report.

Usage:
    python tools/motion_preview_report.py <example_dir>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from compile_motion_plan import compile_motion_plan  # noqa: E402

OUT_PREVIEW_DIR = REPO_ROOT / "outputs" / "motion_previews"
OUT_MOTION_REPORTS_DIR = REPO_ROOT / "outputs" / "motion_reports"


def _find_blender() -> str:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    for c in (r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
              r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe"):
        if Path(c).exists():
            return c
    return shutil.which("blender") or "blender"


def _state_pack_for(example_dir: Path) -> dict:
    rel = str(example_dir.relative_to(REPO_ROOT)).replace("\\", "/")
    for cand in (REPO_ROOT / "outputs" / "manifests").glob("state_pack_*.state_pack.json"):
        d = json.loads(cand.read_text(encoding="utf-8"))
        if d["files"]["scene_graph"].startswith(rel):
            return d
    raise SystemExit(f"[motion-preview] no state_pack found for {example_dir.relative_to(REPO_ROOT)}")


def run(example_dir: Path) -> dict:
    state_pack = _state_pack_for(example_dir)
    scene_graph    = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    asset_manifest = json.loads((example_dir / "asset_manifest.json").read_text(encoding="utf-8"))
    timeline       = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))

    motion_plan_path = example_dir / "motion_plan.json"
    if not motion_plan_path.exists():
        plan = compile_motion_plan(state_pack, scene_graph, asset_manifest, timeline)
        motion_plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(f"[motion-preview] auto-compiled motion plan -> {motion_plan_path.relative_to(REPO_ROOT)}")
    rc = subprocess.call([sys.executable, str(REPO_ROOT / "tools" / "apply_motion_plan.py"),
                          str(motion_plan_path), str(example_dir)])
    if rc != 0:
        raise SystemExit(f"[motion-preview] apply_motion_plan rc={rc}")

    timeline = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))
    fps = int(timeline["fps"])
    duration = float(timeline["duration_seconds"])
    total = max(1, int(round(duration * fps)))
    frames = [max(1, int(round(0.08 * total))),
              max(1, int(round(0.50 * total))),
              max(1, int(round(0.92 * total)))]

    blender = _find_blender()
    cmd = [blender, "--background", "--python",
           str(REPO_ROOT / "blender" / "render_motion_preview.py"),
           "--", str(example_dir.relative_to(REPO_ROOT)), ",".join(str(f) for f in frames)]
    print(f"[motion-preview] launching Blender: {' '.join(cmd[:3])} ... {cmd[-1]}")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[motion-preview] Blender returned {proc.returncode}")

    evidence = None
    for ln in proc.stdout.splitlines():
        if ln.startswith("MOTION_EVIDENCE:"):
            evidence = json.loads(ln.split(":", 1)[1].strip())
            break
    if evidence is None:
        raise SystemExit("[motion-preview] no MOTION_EVIDENCE in Blender output")

    motion_plan = json.loads(motion_plan_path.read_text(encoding="utf-8"))
    preview_report = {
        "scene_id":      scene_graph["scene_id"],
        "state_pack_id": state_pack["state_pack_id"],
        "motion_plan_id": motion_plan["motion_plan_id"],
        "rendered_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frames": evidence["frames"],
    }
    out_path = REPO_ROOT / "outputs" / "manifests" / f"{state_pack['state_pack_id']}_motion_preview_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(preview_report, indent=2) + "\n", encoding="utf-8")
    print(f"[motion-preview] {state_pack['state_pack_id']}: 3 frames -> {out_path.relative_to(REPO_ROOT)}")
    return preview_report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    args = ap.parse_args()
    example_dir = Path(args.example_dir).resolve()
    try:
        run(example_dir)
    except SystemExit as e:
        print(f"[motion-preview] FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
