"""
Compose the final narrated MP4.

Steps:
  1. Take the existing tone-cue WAV (from M10 apply_edit_plan).
  2. Use ffmpeg amix + adelay to mix the per-line narration MP3s on top at
     each line's start_seconds, producing a single mixed WAV in outputs/audio/.
  3. Mux the mixed WAV into the silent MP4 -> outputs/videos/<sp>_avn.mp4.
  4. Optionally burn captions into the result via render_captions.burn_in.

Usage:
    python tools/assemble_narrated_video.py <example_dir> [--burn-captions] [--out <mp4>]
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

from render_captions import write_srt, burn_in  # noqa: E402


def _find_ffmpeg() -> str:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        which = shutil.which("ffmpeg")
        if which:
            return which
    raise SystemExit("[assemble-narrated] ffmpeg not available")


def mix_audio(tone_wav: Path, narration_lines: list[dict], out_wav: Path) -> Path:
    ff = _find_ffmpeg()
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    if not narration_lines:
        shutil.copy2(tone_wav, out_wav)
        return out_wav

    inputs = ["-i", str(tone_wav)]
    for line in narration_lines:
        inputs += ["-i", str(REPO_ROOT / line["output_path"])]

    filters = []
    mixed_inputs = ["[0:a]"]
    for i, line in enumerate(narration_lines, start=1):
        delay_ms = int(round(line["start_seconds"] * 1000))
        filters.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},volume=1.6[n{i}]")
        mixed_inputs.append(f"[n{i}]")
    filter_complex = "; ".join(filters + [
        f"{''.join(mixed_inputs)}amix=inputs={len(narration_lines) + 1}:duration=longest:dropout_transition=0[a]"
    ])

    cmd = [ff, "-y", *inputs,
           "-filter_complex", filter_complex,
           "-map", "[a]",
           "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "1",
           str(out_wav)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout); print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[assemble-narrated] mix failed rc={proc.returncode}")
    return out_wav


def mux_video(video_in: Path, mixed_wav: Path, out_mp4: Path) -> Path:
    ff = _find_ffmpeg()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-y",
           "-i", str(video_in),
           "-i", str(mixed_wav),
           "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
           "-shortest",
           str(out_mp4)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout); print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[assemble-narrated] mux failed rc={proc.returncode}")
    return out_mp4


def assemble(example_dir: Path, burn_captions: bool, out_override: Path | None = None) -> dict:
    edit_plan = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))
    render_plan = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    narration_plan = json.loads((example_dir / "narration_plan.json").read_text(encoding="utf-8"))
    caption_plan = json.loads((example_dir / "caption_plan.json").read_text(encoding="utf-8"))

    sp_id = edit_plan["scene_id"].rsplit("_scene", 1)[0]
    tone_wav = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio.wav"
    silent_mp4 = REPO_ROOT / render_plan["output"]["path"]
    if not tone_wav.exists() or not silent_mp4.exists():
        raise SystemExit(f"[assemble-narrated] missing prereq: tone_wav={tone_wav.exists()} silent_mp4={silent_mp4.exists()}")

    for line in narration_plan["lines"]:
        if not (REPO_ROOT / line["output_path"]).exists():
            raise SystemExit(f"[assemble-narrated] missing narration mp3: {line['output_path']}")

    mixed_wav = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio_with_narration.wav"
    mix_audio(tone_wav, narration_plan["lines"], mixed_wav)

    avn_path = out_override or (REPO_ROOT / "outputs" / "videos" / f"{sp_id}_avn.mp4")
    mux_video(silent_mp4, mixed_wav, avn_path)

    srt_path = REPO_ROOT / "outputs" / "captions" / f"{sp_id}.srt"
    write_srt(caption_plan, srt_path)

    captioned_path = None
    if burn_captions and caption_plan["captions"]:
        captioned_path = REPO_ROOT / "outputs" / "videos" / f"{sp_id}_avn_captioned.mp4"
        burn_in(srt_path, avn_path, captioned_path,
                position=caption_plan["captions"][0]["layout"]["position"])

    return {
        "mixed_wav": str(mixed_wav.relative_to(REPO_ROOT)).replace("\\", "/"),
        "avn_mp4":   str(avn_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "srt":       str(srt_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "captioned_mp4": (str(captioned_path.relative_to(REPO_ROOT)).replace("\\", "/")
                          if captioned_path else None),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    ap.add_argument("--burn-captions", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()
    example_dir = Path(args.example_dir).resolve()
    info = assemble(example_dir, args.burn_captions, Path(args.out).resolve() if args.out else None)
    print(f"[assemble-narrated] avn={info['avn_mp4']}  srt={info['srt']}  captioned={info['captioned_mp4'] or '—'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
