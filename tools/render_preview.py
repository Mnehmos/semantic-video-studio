"""
Render preview frames for a scene using its shot plan.

Steps:
  1. Build the scene via mcp_build_scene (live Blender).
  2. Apply the example's render_plan (engine, resolution, fps).
  3. For each frame_slot in {start, mid, end}: find active shot, position the
     camera via camera_fit, set the scene frame, render a PNG, capture
     per-target projection metadata, capture image stats.
  4. Write a preview_report.json that visual_qa_report.py consumes.

Usage:
    python tools/render_preview.py <example_dir> [--out-dir <previews_dir>] [--shot-plan <shot_plan.json>]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from blender_socket import run_blender_code, BlenderSocketError  # noqa: E402
from camera_fit import fit_camera_to_object, fit_camera_to_objects  # noqa: E402
from compile_shot_plan import compile_shot_plan  # noqa: E402

DEFAULT_OUT_DIR = REPO_ROOT / "outputs" / "previews"
MIN_STDDEV_PASS = 6.0  # below this, the image is essentially uniform (almost-empty preview)


def _active_shot(shots: list[dict], t_seconds: float) -> dict:
    for s in shots:
        if s["start"] - 1e-6 <= t_seconds <= s["end"] + 1e-6:
            return s
    return shots[0]


def _frame_camera_for_shot(shot: dict, scene_graph: dict, asset_records_by_id: dict[str, dict],
                           lens_mm: float) -> dict:
    framing = shot["framing"]
    coverage = float(framing["screen_coverage"])
    margin = float(framing.get("safe_margin_percent", 10.0))
    az = float(framing.get("azimuth_degrees", -45.0))
    el = float(framing.get("elevation_degrees", 20.0))
    target_ids = shot.get("target_object_ids") or [shot["target_object_id"]]
    targets = [o for o in scene_graph["objects"] if o["object_id"] in set(target_ids)]
    if not targets:
        raise SystemExit(f"[preview] shot {shot['shot_id']} targets not found in scene")
    if len(targets) == 1:
        return fit_camera_to_object(targets[0], asset_records_by_id, lens_mm=lens_mm,
                                    coverage=coverage, margin_percent=margin,
                                    azimuth_degrees=az, elevation_degrees=el)
    return fit_camera_to_objects(targets, asset_records_by_id, lens_mm=lens_mm,
                                 coverage=coverage, margin_percent=margin,
                                 azimuth_degrees=az, elevation_degrees=el)


def _png_stats(p: Path) -> dict:
    from PIL import Image, ImageStat
    img = Image.open(p).convert("RGB")
    stat = ImageStat.Stat(img)
    mean = [round(x, 3) for x in stat.mean]
    stddev = round(max(stat.stddev), 3)
    bg_threshold = 12  # any channel above this rough threshold considered "non-background"
    nonbg = 0
    total = 0
    for px in img.getdata():
        total += 1
        if max(px[0] - mean[0], px[1] - mean[1], px[2] - mean[2]) > bg_threshold:
            nonbg += 1
    return {"mean_rgb": mean, "stddev": stddev, "nonbg_ratio": round(nonbg / max(total, 1), 4)}


def render_preview(example_dir: Path, out_dir: Path, shot_plan_path: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    state_pack_id = example_dir.name
    sp_pattern = list((REPO_ROOT / "outputs" / "manifests").glob(f"state_pack_{state_pack_id}.state_pack.json"))
    if not sp_pattern:
        # fall back: try any pack whose example dir matches
        candidates = list((REPO_ROOT / "outputs" / "manifests").glob("state_pack_*.state_pack.json"))
        sp_pattern = [c for c in candidates
                      if json.loads(c.read_text(encoding="utf-8"))["files"]["scene_graph"].startswith(str(example_dir.relative_to(REPO_ROOT)).replace("\\", "/"))]
    if not sp_pattern:
        raise SystemExit(f"[preview] could not locate a state_pack for {example_dir}")
    state_pack_path = sp_pattern[0]
    state_pack = json.loads(state_pack_path.read_text(encoding="utf-8"))

    scene_graph    = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    asset_manifest = json.loads((example_dir / "asset_manifest.json").read_text(encoding="utf-8"))
    timeline       = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))
    render_plan    = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    brief_path     = example_dir / "production_brief.json"
    brief          = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.exists() else None

    if shot_plan_path and shot_plan_path.exists():
        shot_plan = json.loads(shot_plan_path.read_text(encoding="utf-8"))
    else:
        shot_plan = compile_shot_plan(state_pack, scene_graph, asset_manifest, timeline, brief)
        sp_path = REPO_ROOT / "outputs" / "manifests" / f"{shot_plan['shot_plan_id']}.json"
        sp_path.parent.mkdir(parents=True, exist_ok=True)
        sp_path.write_text(json.dumps(shot_plan, indent=2) + "\n", encoding="utf-8")
        print(f"[preview] auto-compiled shot plan -> {sp_path.relative_to(REPO_ROOT)}")

    asset_records_by_asset_id = {a["asset_id"]: a for a in asset_manifest["assets"]}

    rc = subprocess.call([sys.executable, str(REPO_ROOT / "tools" / "mcp_build_scene.py"), str(example_dir)])
    if rc != 0:
        raise SystemExit(f"[preview] mcp_build_scene failed: rc={rc}")

    res_x = int(render_plan["resolution"]["x"])
    res_y = int(render_plan["resolution"]["y"])
    fps = int(render_plan["fps"])
    duration = float(scene_graph["duration_seconds"])
    total_frames = max(1, int(round(duration * fps)))

    apply_code = (
        f"import bpy\n"
        f"scene = bpy.context.scene\n"
        f"scene.render.resolution_x = {res_x}\n"
        f"scene.render.resolution_y = {res_y}\n"
        f"scene.render.resolution_percentage = 100\n"
        f"scene.render.fps = {fps}\n"
        f"scene.frame_start = 1\n"
        f"scene.frame_end = {total_frames}\n"
        f"scene.render.image_settings.file_format = 'PNG'\n"
        f"scene.render.image_settings.color_mode = 'RGBA'\n"
        f"# Engine fallback chain\n"
        f"for eng in ('{render_plan['engine']}', 'BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):\n"
        f"    try:\n"
        f"        scene.render.engine = eng\n"
        f"        break\n"
        f"    except (TypeError, ValueError):\n"
        f"        continue\n"
        f"print('APPLIED')\n"
    )
    run_blender_code(apply_code, timeout=60.0)

    cam_lens_mm = float(scene_graph["cameras"][0]["lens_mm"])
    cam_id = scene_graph["cameras"][0]["camera_id"]

    frame_slots = [
        ("start", max(1, int(round(0.10 * total_frames)))),
        ("mid",   max(1, int(round(0.50 * total_frames)))),
        ("end",   max(1, int(round(0.90 * total_frames)))),
    ]

    frames_report = []

    for label, frame in frame_slots:
        t_seconds = (frame - 1) / fps
        shot = _active_shot(shot_plan["shots"], t_seconds)
        cam = _frame_camera_for_shot(shot, scene_graph, asset_records_by_asset_id, cam_lens_mm)
        bounds_center = cam["bounds"]["center"]

        out_png = out_dir / f"{state_pack['state_pack_id']}_{label}.png"
        out_path_str = str(out_png.resolve()).replace("\\", "\\\\")

        target_ids = shot.get("target_object_ids") or [shot["target_object_id"]]
        target_ids_repr = json.dumps(target_ids)

        code = (
            f"import bpy, json\n"
            f"from mathutils import Vector\n"
            f"from bpy_extras.object_utils import world_to_camera_view\n"
            f"scene = bpy.context.scene\n"
            f"cam = bpy.data.objects['{cam_id}']\n"
            f"cam.location = ({cam['location'][0]}, {cam['location'][1]}, {cam['location'][2]})\n"
            f"center = Vector(({bounds_center[0]}, {bounds_center[1]}, {bounds_center[2]}))\n"
            f"direction = center - cam.location\n"
            f"if direction.length > 1e-6:\n"
            f"    cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()\n"
            f"scene.camera = cam\n"
            f"scene.frame_set({frame})\n"
            f"scene.render.filepath = '{out_path_str}'\n"
            f"bpy.ops.render.render(write_still=True)\n"
            f"target_ids = {target_ids_repr}\n"
            f"projections = []\n"
            f"for tid in target_ids:\n"
            f"    obj = bpy.data.objects.get(tid)\n"
            f"    if obj is None:\n"
            f"        projections.append({{'object_id': tid, 'in_frame': False, 'in_front': False, 'depth': None}}); continue\n"
            f"    ndc = world_to_camera_view(scene, cam, obj.location)\n"
            f"    in_front = ndc.z > 0\n"
            f"    in_frame = in_front and 0.0 <= ndc.x <= 1.0 and 0.0 <= ndc.y <= 1.0\n"
            f"    dims = obj.dimensions\n"
            f"    diag = max(dims.x, dims.y, dims.z)\n"
            f"    size_estimate = (diag / max(ndc.z, 1e-3)) if ndc.z > 0 else 0.0\n"
            f"    projections.append({{'object_id': tid, 'ndc': [round(ndc.x, 4), round(ndc.y, 4)], 'depth': round(ndc.z, 4), 'in_front': bool(in_front), 'in_frame': bool(in_frame), 'screen_size_estimate': round(size_estimate, 4)}})\n"
            f"print('PREVIEW_META:', json.dumps({{'shot_id': '{shot['shot_id']}', 'shot_type': '{shot['type']}', 'projections': projections}}))\n"
        )
        out = run_blender_code(code, timeout=300.0).strip()
        meta = None
        for ln in out.splitlines():
            if ln.startswith("PREVIEW_META:"):
                meta = json.loads(ln.split(":", 1)[1].strip())
                break
        if meta is None:
            raise SystemExit(f"[preview] no PREVIEW_META in render output:\n{out}")

        stats = _png_stats(out_png) if out_png.exists() else {"mean_rgb": [0,0,0], "stddev": 0.0, "nonbg_ratio": 0.0}
        frames_report.append({
            "label": label, "frame": frame, "t_seconds": round(t_seconds, 4),
            "path": str(out_png.relative_to(REPO_ROOT)).replace("\\", "/"),
            "size_bytes": out_png.stat().st_size if out_png.exists() else 0,
            "shot_id": meta["shot_id"], "shot_type": meta["shot_type"],
            "camera_location": [round(c, 4) for c in cam["location"]],
            "camera_rotation": [],
            "target_projections": meta["projections"],
            "image_stats": stats,
        })

    preview_report = {
        "scene_id": scene_graph["scene_id"],
        "state_pack_id": state_pack["state_pack_id"],
        "shot_plan_id": shot_plan["shot_plan_id"],
        "rendered_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "render_plan_applied": {"engine": render_plan["engine"], "resolution": [res_x, res_y], "fps": fps},
        "frames": frames_report,
    }
    report_path = REPO_ROOT / "outputs" / "manifests" / f"{state_pack['state_pack_id']}_preview_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(preview_report, indent=2) + "\n", encoding="utf-8")
    print(f"[preview] {state_pack['state_pack_id']}: {len(frames_report)} frames -> {report_path.relative_to(REPO_ROOT)}")
    return preview_report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ap.add_argument("--shot-plan", help="Optional explicit shot_plan JSON; otherwise compiled fresh.")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    shot_plan_path = Path(args.shot_plan).resolve() if args.shot_plan else None

    try:
        render_preview(example_dir, out_dir, shot_plan_path)
    except BlenderSocketError as e:
        print(f"[preview] FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
