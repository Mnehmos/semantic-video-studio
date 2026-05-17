"""
End-to-end prompt -> state pack orchestrator.

Steps (each emits a provenance event):
  1. prompt_received
  2. brief_compiled       (prompt_to_brief)
  3. state_pack_created   (brief_to_state_pack)
  4. state_pack_validated (validate_state_pack)
  5. (optional) blender_scene_built  -- only if --build is set
  6. (optional) render_completed     -- only if --render is set

Output:
  - examples/<dir>/prompt.txt
  - examples/<dir>/production_brief.json
  - examples/<dir>/{scene_graph,asset_manifest,timeline,render_plan}.json
  - outputs/manifests/<state_pack_id>.state_pack.json
  - outputs/manifests/<state_pack_id>.prompt_compile_result.json
  - outputs/manifests/<state_pack_id>.prompt_regen_report.json
  - outputs/logs/mcp_events.jsonl  (5-6 events)

Usage:
    python tools/compile_prompt.py \\
        --text "Create a 12-second low-poly cinematic shot..." \\
        --state-pack-id state_pack_mars_greenhouse_001 \\
        --example-dir examples/mars_greenhouse
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from prompt_to_brief import compile_brief  # noqa: E402
from brief_to_state_pack import compile_state_pack  # noqa: E402
from validate_state_pack import validate_state_pack  # noqa: E402
from prompt_regen_report import build_report as build_regen_report  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


def _hash_prompt(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--text-file")
    ap.add_argument("--state-pack-id", required=True)
    ap.add_argument("--example-dir", required=True)
    ap.add_argument("--brief-id")
    ap.add_argument("--build", action="store_true", help="After compile, build live Blender scene via MCP (requires Blender + addon).")
    ap.add_argument("--render", action="store_true", help="After compile, render MP4 via tools/build_video.py.")
    args = ap.parse_args()

    prompt = args.text if args.text else Path(args.text_file).read_text(encoding="utf-8-sig").strip()
    prompt_hash = _hash_prompt(prompt)
    state_pack_id = args.state_pack_id
    brief_id = args.brief_id or f"brief_{state_pack_id}"
    example_dir = Path(args.example_dir).resolve()

    started = time.time()
    errors: list[str] = []
    result_obj: dict = {
        "source_prompt": prompt,
        "source_prompt_hash": prompt_hash,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "result": "success",
        "errors": [],
    }

    log_event("prompt_received", actor="workspace_agent",
              source_prompt=prompt, source_prompt_hash=prompt_hash,
              state_pack_id=state_pack_id)

    example_dir.mkdir(parents=True, exist_ok=True)
    (example_dir / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")

    try:
        brief = compile_brief(prompt, brief_id)
    except SystemExit as e:
        result_obj["result"] = "brief_failed"
        result_obj["errors"] = [str(e)]
        _finalize(result_obj, state_pack_id, None)
        return 1

    brief_path = example_dir / "production_brief.json"
    brief_path.write_text(json.dumps(brief, indent=2) + "\n", encoding="utf-8")
    result_obj["brief_id"] = brief["brief_id"]
    log_event("brief_compiled", actor="workspace_agent",
              brief_id=brief["brief_id"], source_prompt_hash=prompt_hash,
              duration_seconds=brief["duration_seconds"],
              entity_count=len(brief["entities"]))

    try:
        state_pack = compile_state_pack(brief, example_dir, state_pack_id)
    except SystemExit as e:
        result_obj["result"] = "state_pack_failed"
        result_obj["errors"] = [str(e)]
        _finalize(result_obj, state_pack_id, None)
        return 1

    state_pack_path = REPO_ROOT / "outputs" / "manifests" / f"{state_pack_id}.state_pack.json"
    state_pack_path.parent.mkdir(parents=True, exist_ok=True)
    state_pack_path.write_text(json.dumps(state_pack, indent=2) + "\n", encoding="utf-8")
    result_obj["state_pack_id"] = state_pack_id

    log_event("state_pack_created", actor="workspace_agent",
              state_pack_id=state_pack_id, source_brief_id=brief["brief_id"],
              source_prompt_hash=prompt_hash,
              created_planes=state_pack["created_planes"], result="success")

    ok, vp_errors = validate_state_pack(state_pack_path, brief_path)
    log_event("state_pack_validated", actor="workspace_agent",
              state_pack_id=state_pack_id, result=("success" if ok else "failed"),
              errors=vp_errors[:5])
    if not ok:
        result_obj["result"] = "validation_failed"
        result_obj["errors"] = vp_errors
        _finalize(result_obj, state_pack_id, state_pack)
        return 1

    result_obj["regen_report"] = build_regen_report(state_pack)

    if args.build:
        rc = subprocess.call([
            sys.executable, str(REPO_ROOT / "tools" / "mcp_build_scene.py"),
            str(example_dir),
            "--save-blend", str(REPO_ROOT / "outputs" / "blends" / f"{state_pack_id}.blend"),
        ])
        log_event("blender_scene_built", actor="workspace_agent",
                  state_pack_id=state_pack_id, result=("success" if rc == 0 else "failed"))
        if rc != 0:
            result_obj["result"] = "build_failed"
            result_obj["errors"].append(f"mcp_build_scene returned {rc}")
            _finalize(result_obj, state_pack_id, state_pack)
            return 1

    if args.render:
        rc = subprocess.call([
            sys.executable, str(REPO_ROOT / "tools" / "build_video.py"),
            str(example_dir),
        ])
        log_event("render_completed", actor="workspace_agent",
                  state_pack_id=state_pack_id, result=("success" if rc == 0 else "failed"),
                  output_path=f"outputs/videos/{state_pack_id}.mp4")
        if rc != 0:
            result_obj["result"] = "render_failed"
            result_obj["errors"].append(f"build_video returned {rc}")
            _finalize(result_obj, state_pack_id, state_pack)
            return 1
        result_obj["rendered_video"] = f"outputs/videos/{state_pack_id}.mp4"

    _finalize(result_obj, state_pack_id, state_pack)
    elapsed = time.time() - started
    print(f"[compile_prompt] OK in {elapsed:.1f}s — state_pack={state_pack_id}")
    return 0


def _finalize(result: dict, state_pack_id: str, state_pack: dict | None) -> None:
    result_path = REPO_ROOT / "outputs" / "manifests" / f"{state_pack_id}.prompt_compile_result.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    if state_pack is not None:
        regen_path = REPO_ROOT / "outputs" / "manifests" / f"{state_pack_id}.prompt_regen_report.json"
        regen_path.write_text(json.dumps(build_regen_report(state_pack), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
