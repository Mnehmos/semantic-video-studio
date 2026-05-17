"""
Validate a CaptionPlan against its source EditPlan + scene duration.

Checks:
  - every caption.beat_id resolves to a real beat
  - caption.start >= 0
  - caption.end <= scene duration
  - caption.end > caption.start
  - caption text non-empty + len <= 240 chars
  - per-line length <= MAX_CHARS_PER_LINE after wrap (warn if must elide)
  - layout.position is in allowed safe-area set
  - layout.max_lines in [1..4]

Also (optional) verifies:
  - SRT file exists
  - if a narrated MP4 path is given, ffprobe-equivalent shows an audio stream
  - if a captioned MP4 path is given, the file exists and is non-trivially sized

Usage:
    python tools/caption_qa_report.py <example_dir> [--avn <mp4>] [--captioned <mp4>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

MAX_CHARS_PER_LINE = 38
ALLOWED_POSITIONS = {"top_safe", "center", "bottom_safe"}


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def _add(checks: list[dict], name: str, ok: bool, *, detail: str = "",
         err_class: str | None = None, warn: bool = False) -> bool:
    e = {"check": name, "status": "pass" if ok else ("warn" if warn else "fail")}
    if detail:
        e["detail"] = detail
    if not ok and err_class:
        e["error_class"] = err_class
    checks.append(e)
    return ok


def run(example_dir: Path, avn_path: Path | None, captioned_path: Path | None) -> dict:
    edit_plan = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))
    caption_plan = json.loads((example_dir / "caption_plan.json").read_text(encoding="utf-8"))
    scene_graph = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    duration = float(scene_graph["duration_seconds"])
    beat_ids = {b["beat_id"] for b in edit_plan["beats"]}

    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    _add(checks, "duration_match",
         abs(caption_plan["duration_seconds"] - duration) < 1e-3,
         detail=f"caption={caption_plan['duration_seconds']} scene={duration}",
         err_class="OTHER")

    for cap in caption_plan["captions"]:
        cid = cap["caption_id"]
        _add(checks, f"beat_resolves[{cid}]", cap["beat_id"] in beat_ids,
             detail=cap["beat_id"], err_class="BEAT_MISSING")
        _add(checks, f"start_non_negative[{cid}]", cap["start"] >= 0,
             detail=str(cap["start"]), err_class="NEGATIVE_START")
        _add(checks, f"end_in_bounds[{cid}]", cap["end"] <= duration + 1e-3,
             detail=f"end={cap['end']} dur={duration}", err_class="OUT_OF_BOUNDS")
        _add(checks, f"end_after_start[{cid}]", cap["end"] > cap["start"],
             detail=f"{cap['start']}..{cap['end']}", err_class="ILLEGAL_TIMING")
        _add(checks, f"text_non_empty[{cid}]", bool(cap["text"].strip()),
             err_class="EMPTY_TEXT")
        _add(checks, f"text_length[{cid}]", len(cap["text"]) <= 240,
             detail=f"len={len(cap['text'])}", err_class="OVERLONG_TEXT")

        layout = cap.get("layout", {})
        _add(checks, f"position_valid[{cid}]",
             layout.get("position") in ALLOWED_POSITIONS,
             detail=str(layout.get("position")), err_class="INVALID_POSITION")
        _add(checks, f"max_lines_valid[{cid}]",
             1 <= int(layout.get("max_lines", 0)) <= 4,
             detail=str(layout.get("max_lines")), err_class="OTHER")

        wrapped = textwrap.wrap(cap["text"], width=MAX_CHARS_PER_LINE) or [cap["text"]]
        will_elide = len(wrapped) > int(layout.get("max_lines", 2))
        _add(checks, f"fits_safe_area[{cid}]", not will_elide,
             detail=f"wrap_lines={len(wrapped)} max={layout.get('max_lines', 2)}",
             err_class="OTHER", warn=True)
        if will_elide:
            warnings.append(f"{cid}: text wraps to {len(wrapped)} lines (max {layout.get('max_lines', 2)}) — will be elided")

    sp_id = caption_plan["scene_id"].rsplit("_scene", 1)[0]
    srt = REPO_ROOT / "outputs" / "captions" / f"{sp_id}.srt"
    if srt.exists():
        _add(checks, "srt_present", True, detail=str(srt.relative_to(REPO_ROOT)))
    else:
        _add(checks, "srt_present", False, detail=f"missing {srt.name}", err_class="OTHER", warn=True)
        warnings.append(f"SRT sidecar missing: {srt.name} (run render_captions.py)")

    if avn_path:
        if not avn_path.exists():
            _add(checks, "avn_present", False, detail=str(avn_path), err_class="OTHER")
            errors.append(f"AVN MP4 missing: {avn_path}")
        else:
            _add(checks, "avn_present", True, detail=str(avn_path.relative_to(REPO_ROOT)))
            ff = _find_ffmpeg()
            if ff:
                proc = subprocess.run([ff, "-hide_banner", "-i", str(avn_path)], capture_output=True, text=True)
                txt = (proc.stdout + proc.stderr).lower()
                has_audio = "audio:" in txt or "aac" in txt
                _add(checks, "avn_audio_stream_present", has_audio, err_class="OTHER")
                if not has_audio:
                    errors.append("AVN has no audio stream")

    if captioned_path:
        if not captioned_path.exists():
            _add(checks, "captioned_present", False, err_class="OTHER")
            errors.append(f"Captioned MP4 missing: {captioned_path}")
        else:
            _add(checks, "captioned_present", True, detail=str(captioned_path.relative_to(REPO_ROOT)))
            size_ok = captioned_path.stat().st_size > 10 * 1024
            _add(checks, "captioned_non_trivial_size", size_ok,
                 detail=f"{captioned_path.stat().st_size} bytes", err_class="OTHER")

    for e in checks:
        if e["status"] == "fail":
            errors.append(f"{e['check']}: {e.get('detail','')}")

    return {
        "scene_id": caption_plan["scene_id"],
        "caption_plan_id": caption_plan["caption_plan_id"],
        "status": "fail" if errors else "pass",
        "duration_seconds": duration,
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "captions_checked": len(caption_plan["captions"]),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    ap.add_argument("--avn")
    ap.add_argument("--captioned")
    ap.add_argument("--out")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    avn = Path(args.avn).resolve() if args.avn else None
    captioned = Path(args.captioned).resolve() if args.captioned else None
    report = run(example_dir, avn, captioned)
    sp_id = report["scene_id"].rsplit("_scene", 1)[0]
    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "caption_reports" / f"{sp_id}_caption_qa.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[caption-qa] {report['scene_id']}: status={report['status']} captions={report['captions_checked']} "
          f"errors={len(report['errors'])} warnings={len(report['warnings'])} -> {out.relative_to(REPO_ROOT)}")
    for e in report["errors"][:5]:
        print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
