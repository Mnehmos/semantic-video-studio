"""
Mux a rendered video MP4 with its generated audio WAV via ffmpeg.

Reads the example's render_plan to find the existing silent MP4, finds the
audio WAV the edit plan produced, and writes a new MP4 with the audio stream
to outputs/videos/<state_pack_id>_av.mp4.

Usage:
    python tools/assemble_video.py <example_dir>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def assemble(example_dir: Path) -> dict:
    edit_plan_path = example_dir / "edit_plan.json"
    if not edit_plan_path.exists():
        raise SystemExit(f"[assemble] missing edit_plan: {edit_plan_path}")
    edit_plan = json.loads(edit_plan_path.read_text(encoding="utf-8"))
    sp_id = edit_plan["scene_id"].rsplit("_scene", 1)[0]

    render_plan = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    video_in = REPO_ROOT / render_plan["output"]["path"]
    audio_in = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio.wav"
    if not video_in.exists():
        raise SystemExit(f"[assemble] silent MP4 not found: {video_in}")
    if not audio_in.exists():
        raise SystemExit(f"[assemble] audio WAV not found: {audio_in}")

    ffmpeg = _find_ffmpeg()
    if ffmpeg is None:
        raise SystemExit("[assemble] ffmpeg not available (set SEMVID_FFMPEG or pip install imageio-ffmpeg)")

    video_out = REPO_ROOT / "outputs" / "videos" / f"{sp_id}_av.mp4"
    video_out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg, "-y",
        "-i", str(video_in),
        "-i", str(audio_in),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        "-shortest", str(video_out),
    ]
    print(f"[assemble] running: {' '.join(cmd[:3])} ... {video_out.name}")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[assemble] ffmpeg returned {proc.returncode}")

    return {
        "scene_id": edit_plan["scene_id"],
        "video_in":  str(video_in.relative_to(REPO_ROOT)).replace("\\", "/"),
        "audio_in":  str(audio_in.relative_to(REPO_ROOT)).replace("\\", "/"),
        "video_out": str(video_out.relative_to(REPO_ROOT)).replace("\\", "/"),
        "size_bytes": video_out.stat().st_size,
    }


def probe_audio(ffmpeg: str, path: Path) -> bool:
    """Use ffmpeg to verify the file has an audio stream."""
    cmd = [ffmpeg, "-hide_banner", "-i", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    txt = (proc.stdout + proc.stderr).lower()
    return "audio:" in txt or "stream #0:1" in txt or "aac" in txt


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    ap.add_argument("--probe-audio", action="store_true")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    info = assemble(example_dir)
    print(f"[assemble] OK -> {info['video_out']} ({info['size_bytes'] // 1024} KB)")
    if args.probe_audio:
        ff = _find_ffmpeg()
        has_audio = probe_audio(ff, REPO_ROOT / info["video_out"])
        print(f"[assemble] audio_stream_present={has_audio}")
        return 0 if has_audio else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
