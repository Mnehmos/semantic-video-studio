"""
Visual QA report for a rendered preview.

Consumes the preview_report.json (produced by render_preview.py) and a
shot_plan, then runs structural checks WITHOUT AI vision:

  - file_exists / size > 4 KB
  - image_stats.stddev > MIN_STDDEV (catches empty/uniform images)
  - per-target: in_front + in_frame
  - per-target: screen_size_estimate > MIN_SIZE (catches "target is a speck")
  - environment_reveal shots: include at least one environment object id

Usage:
    python tools/visual_qa_report.py <preview_report.json> [--shot-plan <shot_plan.json>] [--out <visual_qa.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

MIN_PREVIEW_BYTES   = 4 * 1024
MIN_STDDEV          = 6.0
MIN_NONBG_RATIO     = 0.005   # at least 0.5% of pixels visibly differ from background
MIN_TARGET_SCREEN_SIZE = 0.05

ENV_OBJECT_PATTERNS = (
    "terrain", "storm_clouds", "planet", "lightning", "moon", "sky", "ground",
)


def _is_env_object(object_id: str) -> bool:
    return any(p in object_id.lower() for p in ENV_OBJECT_PATTERNS)


def run_visual_qa(preview_report: dict, shot_plan: dict | None) -> dict:
    checks: list[dict] = []
    warnings: list[str] = []
    errors: list[str] = []

    shots_by_id = {s["shot_id"]: s for s in (shot_plan or {}).get("shots", [])}

    for f in preview_report.get("frames", []):
        label = f["label"]
        path = f["path"]
        full = REPO_ROOT / path
        if not full.exists():
            checks.append({"check": "file_exists", "status": "fail", "file": path,
                           "frame_label": label, "error_class": "FILE_MISSING"})
            errors.append(f"missing file: {path}")
            continue
        checks.append({"check": "file_exists", "status": "pass", "file": path, "frame_label": label})

        if f["size_bytes"] < MIN_PREVIEW_BYTES:
            checks.append({"check": "preview_not_tiny", "status": "fail", "file": path,
                           "frame_label": label, "error_class": "PREVIEW_EMPTY",
                           "detail": f"size {f['size_bytes']} < {MIN_PREVIEW_BYTES}"})
            errors.append(f"{label}: file under threshold")
        else:
            checks.append({"check": "preview_not_tiny", "status": "pass", "file": path, "frame_label": label})

        stats = f.get("image_stats", {})
        stddev = float(stats.get("stddev", 0.0))
        nonbg = float(stats.get("nonbg_ratio", 0.0))
        if stddev < MIN_STDDEV and nonbg < MIN_NONBG_RATIO:
            checks.append({"check": "preview_not_uniform", "status": "fail", "file": path,
                           "frame_label": label, "error_class": "PREVIEW_EMPTY",
                           "detail": f"stddev={stddev} nonbg_ratio={nonbg}"})
            errors.append(f"{label}: image essentially uniform (stddev={stddev}, nonbg={nonbg})")
        else:
            checks.append({"check": "preview_not_uniform", "status": "pass", "file": path,
                           "frame_label": label, "detail": f"stddev={stddev} nonbg_ratio={nonbg}"})

        for proj in f.get("target_projections", []):
            tid = proj["object_id"]
            in_front = bool(proj.get("in_front"))
            in_frame = bool(proj.get("in_frame"))
            depth = proj.get("depth")
            if depth is not None and depth < 0.2:
                checks.append({"check": "camera_not_inside_target", "status": "fail",
                               "target_object_id": tid, "frame_label": label,
                               "error_class": "CAMERA_INSIDE_TARGET",
                               "detail": f"depth={depth} below 0.2m"})
                errors.append(f"{label}: camera inside or extremely close to {tid}")
            else:
                checks.append({"check": "camera_not_inside_target", "status": "pass",
                               "target_object_id": tid, "frame_label": label})

            if not in_front or not in_frame:
                checks.append({"check": "target_visible", "status": "fail",
                               "target_object_id": tid, "frame_label": label,
                               "error_class": "CAMERA_TARGET_NOT_VISIBLE",
                               "detail": f"in_front={in_front} in_frame={in_frame} ndc={proj.get('ndc')}"})
                errors.append(f"{label}: target {tid} not in camera frame")
            else:
                checks.append({"check": "target_visible", "status": "pass",
                               "target_object_id": tid, "frame_label": label})

            size_est = float(proj.get("screen_size_estimate", 0.0))
            if size_est < MIN_TARGET_SCREEN_SIZE:
                checks.append({"check": "target_screen_size", "status": "warn",
                               "target_object_id": tid, "frame_label": label,
                               "error_class": "TARGET_TOO_SMALL",
                               "detail": f"screen_size_estimate={size_est}"})
                warnings.append(f"{label}: target {tid} appears small (size={size_est})")
            else:
                checks.append({"check": "target_screen_size", "status": "pass",
                               "target_object_id": tid, "frame_label": label})

        shot_id = f.get("shot_id")
        shot = shots_by_id.get(shot_id) if shot_id else None
        if shot and shot["type"] == "environment_reveal":
            tids = shot.get("target_object_ids", []) or [shot.get("target_object_id")]
            has_env = any(_is_env_object(tid or "") for tid in tids)
            if not has_env:
                checks.append({"check": "env_reveal_includes_env", "status": "fail",
                               "frame_label": label, "error_class": "ENV_REVEAL_NO_ENV",
                               "detail": f"targets={tids}"})
                errors.append(f"environment_reveal shot {shot_id} has no environment-flavored target")
            else:
                checks.append({"check": "env_reveal_includes_env", "status": "pass",
                               "frame_label": label})

    status = "fail" if errors else "pass"
    report = {
        "scene_id": preview_report.get("scene_id"),
        "preview_report": preview_report.get("__source_path__", ""),
        "shot_plan": (shot_plan or {}).get("shot_plan_id", ""),
        "status": status,
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("preview_report_json")
    ap.add_argument("--shot-plan")
    ap.add_argument("--out")
    args = ap.parse_args()

    pr_path = Path(args.preview_report_json).resolve()
    preview_report = json.loads(pr_path.read_text(encoding="utf-8"))
    preview_report["__source_path__"] = str(pr_path.relative_to(REPO_ROOT)).replace("\\", "/")

    shot_plan = None
    if args.shot_plan:
        shot_plan = json.loads(Path(args.shot_plan).read_text(encoding="utf-8"))
    elif preview_report.get("shot_plan_id"):
        candidate = REPO_ROOT / "outputs" / "manifests" / f"{preview_report['shot_plan_id']}.json"
        if candidate.exists():
            shot_plan = json.loads(candidate.read_text(encoding="utf-8"))

    report = run_visual_qa(preview_report, shot_plan)
    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "manifests" / f"{preview_report['state_pack_id']}_visual_qa.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"[qa] {report['scene_id']}: status={report['status']} checks={len(report['checks'])} "
          f"warnings={len(report['warnings'])} errors={len(report['errors'])} -> {out.relative_to(REPO_ROOT)}")
    if report["errors"]:
        for e in report["errors"][:5]:
            print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
