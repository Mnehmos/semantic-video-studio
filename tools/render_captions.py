"""
Render a CaptionPlan into an SRT sidecar (always) and optionally burn it
into the assembled MP4 via ffmpeg's `subtitles` filter.

SRT format:
    1
    00:00:03,000 --> 00:00:06,000
    Caption text here.
    Optional second line.

Burn-in uses position-aware Alignment (1..9, SSA convention) derived from
the caption's layout.position. Long lines are wrapped to fit `max_lines` at
a conservative ~38 chars/line.

Usage:
    python tools/render_captions.py <caption_plan.json> [--out-srt <path>] [--burn-in <silent.mp4> --burn-out <out.mp4>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


MAX_CHARS_PER_LINE = 38

# SSA Alignment values: 1..3 bottom (L/C/R), 4..6 middle, 7..9 top
POSITION_TO_ALIGN = {"top_safe": 8, "center": 5, "bottom_safe": 2}


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def _fmt_ts(s: float) -> str:
    if s < 0:
        s = 0.0
    h = int(s // 3600)
    m = int((s - h * 3600) // 60)
    sec = s - h * 3600 - m * 60
    return f"{h:02d}:{m:02d}:{int(sec):02d},{int((sec - int(sec)) * 1000):03d}"


def _wrap_lines(text: str, max_lines: int) -> str:
    wrapped = textwrap.wrap(text.strip(), width=MAX_CHARS_PER_LINE) or [text]
    if len(wrapped) > max_lines:
        kept = wrapped[: max_lines - 1] + [" ".join(wrapped[max_lines - 1:])[: MAX_CHARS_PER_LINE - 1] + "…"]
        wrapped = kept[:max_lines]
    return "\n".join(wrapped)


def write_srt(caption_plan: dict, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for i, cap in enumerate(caption_plan["captions"], start=1):
        text = _wrap_lines(cap["text"], cap["layout"]["max_lines"])
        blocks.append(f"{i}\n{_fmt_ts(cap['start'])} --> {_fmt_ts(cap['end'])}\n{text}\n")
    out_path.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    return out_path


def burn_in(srt_path: Path, video_in: Path, video_out: Path,
            position: str = "bottom_safe", fontsize: int = 22, margin_v: int = 40) -> Path:
    ff = _find_ffmpeg()
    if ff is None:
        raise SystemExit("[captions] ffmpeg not available for burn-in")
    align = POSITION_TO_ALIGN.get(position, 2)
    srt_arg = str(srt_path).replace("\\", "/").replace(":", r"\:")
    style = f"Alignment={align},Fontsize={fontsize},MarginV={margin_v},Outline=1,Shadow=0"
    vf = f"subtitles='{srt_arg}':force_style='{style}'"

    video_out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, "-y",
        "-i", str(video_in),
        "-vf", vf,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-c:a", "copy",
        str(video_out),
    ]
    print(f"[captions] burn-in: {video_in.name} + {srt_path.name} -> {video_out.name}")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout); print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[captions] ffmpeg burn-in failed rc={proc.returncode}")
    return video_out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("caption_plan_json")
    ap.add_argument("--out-srt")
    ap.add_argument("--burn-in", help="path to MP4 to burn captions into")
    ap.add_argument("--burn-out", help="path to write burned-in MP4")
    args = ap.parse_args()

    plan = json.loads(Path(args.caption_plan_json).read_text(encoding="utf-8"))
    sp_id = plan["scene_id"].rsplit("_scene", 1)[0]
    srt_path = Path(args.out_srt).resolve() if args.out_srt else \
               (REPO_ROOT / "outputs" / "captions" / f"{sp_id}.srt")
    write_srt(plan, srt_path)
    print(f"[captions] SRT -> {srt_path.relative_to(REPO_ROOT)} ({srt_path.stat().st_size} bytes, {len(plan['captions'])} cues)")

    if args.burn_in:
        video_in = Path(args.burn_in).resolve()
        if not args.burn_out:
            raise SystemExit("[captions] --burn-in requires --burn-out")
        video_out = Path(args.burn_out).resolve()
        position = plan["captions"][0]["layout"]["position"] if plan["captions"] else "bottom_safe"
        burn_in(srt_path, video_in, video_out, position=position)
        print(f"[captions] burned -> {video_out.relative_to(REPO_ROOT)} ({video_out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
