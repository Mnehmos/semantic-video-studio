"""
Synthesize narration audio for each enabled line in a NarrationPlan via the
OpenAI TTS API.

Reads OPENAI_API_KEY (and optionally OPENAI_TTS_MODEL / OPENAI_TTS_VOICE)
from .env.local. Writes one MP3 per line to outputs/narration/. Updates the
narration_plan.json in place with `synthesized: true` and (best-effort)
actual duration via ffprobe-equivalent ffmpeg inspection.

If OPENAI_API_KEY is missing, the tool exits non-zero with a clear message
(no silent skip — narration is required for M11 acceptance).

Usage:
    python tools/render_narration.py <narration_plan.json>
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

from env_loader import load_env_local  # noqa: E402


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def _probe_duration_seconds(ff: str, path: Path) -> float | None:
    proc = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", proc.stderr)
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def _gate_schedule(plan: dict, caption_plan: dict | None, min_gap_seconds: float, duration_seconds: float | None) -> tuple[list[str], list[str], list[str]]:
    """Re-pack narration line starts using actual durations + min_gap so two
    speech tracks never overlap. Drops any line whose gated start lands at or
    past the scene's duration (mp3 stays on disk but is removed from the plan
    so the assembler ignores it). Propagates updates to caption_plan.
    Returns (changes, warnings, dropped_line_ids)."""
    changes: list[str] = []
    warnings: list[str] = []
    dropped: list[str] = []
    min_viable_seconds = 0.4  # need this much room after gated start for a caption to render

    lines = sorted(plan["lines"], key=lambda l: float(l["start_seconds"]))
    by_id_updates: dict[str, tuple[float, float]] = {}
    kept_lines: list[dict] = []
    prev_end: float | None = None
    for line in lines:
        intended_start = float(line["start_seconds"])
        actual_dur = float(line.get("actual_duration_seconds") or line.get("estimated_duration_seconds") or 3.0)
        new_start = intended_start if prev_end is None else max(intended_start, prev_end + min_gap_seconds)

        if duration_seconds is not None and new_start >= duration_seconds - min_viable_seconds:
            warnings.append(f"{line['line_id']} dropped: gated start {new_start:.3f}s leaves <{min_viable_seconds}s before scene end ({duration_seconds}s)")
            dropped.append(line["line_id"])
            continue

        if abs(new_start - intended_start) > 1e-3:
            changes.append(f"{line['line_id']}: start {intended_start:.3f}s -> {new_start:.3f}s (+{new_start - intended_start:.3f}s)")

        new_end = new_start + actual_dur
        if duration_seconds is not None and new_end > duration_seconds + 0.05:
            warnings.append(f"{line['line_id']} ends at {new_end:.3f}s > scene duration {duration_seconds}s (mux -shortest will truncate)")

        line["start_seconds"] = round(new_start, 3)
        line["scheduled_end_seconds"] = round(new_end, 3)
        by_id_updates[line["line_id"]] = (new_start, new_end)
        kept_lines.append(line)
        prev_end = new_end

    plan["lines"] = kept_lines
    plan["gating"] = {"min_gap_seconds": min_gap_seconds, "changed": len(changes),
                      "applied_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if dropped:
        plan["gating"]["dropped"] = dropped

    if caption_plan is not None:
        post_hold = 0.3
        kept_caps: list[dict] = []
        for cap in caption_plan.get("captions", []):
            lid = cap.get("line_id")
            if lid in dropped:
                continue
            if lid in by_id_updates:
                new_start, new_end = by_id_updates[lid]
                end_with_hold = new_end + post_hold
                if duration_seconds is not None:
                    end_with_hold = min(end_with_hold, duration_seconds)
                if end_with_hold <= new_start + 0.1:
                    end_with_hold = round(min(new_start + 0.5, duration_seconds or new_start + 0.5), 3)
                cap["start"] = round(new_start, 3)
                cap["end"]   = round(end_with_hold, 3)
            kept_caps.append(cap)
        caption_plan["captions"] = kept_caps

    return changes, warnings, dropped


def synthesize(narration_plan_path: Path, min_gap_seconds: float = 0.4) -> dict:
    load_env_local()
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("[narration] OPENAI_API_KEY not set (.env.local or shell). Cannot synthesize.")

    try:
        from openai import OpenAI
    except ImportError as e:
        raise SystemExit(f"[narration] openai SDK not installed: {e}")

    plan = json.loads(narration_plan_path.read_text(encoding="utf-8"))
    client = OpenAI()  # picks up OPENAI_API_KEY from env
    model = plan.get("model", "gpt-4o-mini-tts")

    ff = _find_ffmpeg()
    out_root = REPO_ROOT / "outputs" / "narration"
    out_root.mkdir(parents=True, exist_ok=True)

    for line in plan["lines"]:
        out_rel = line["output_path"]
        out_path = REPO_ROOT / out_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        voice = line["voice"]

        started = time.time()
        with client.audio.speech.with_streaming_response.create(
            model=model, voice=voice, input=line["text"], response_format="mp3",
        ) as response:
            response.stream_to_file(str(out_path))
        elapsed = time.time() - started

        line["synthesized"] = True
        line["size_bytes"] = out_path.stat().st_size
        if ff:
            dur = _probe_duration_seconds(ff, out_path)
            if dur is not None:
                line["actual_duration_seconds"] = round(dur, 3)
        print(f"[narration] {line['line_id']:<10} ({voice}) {line['size_bytes'] // 1024}KB "
              f"~{line.get('actual_duration_seconds', '?')}s in {elapsed:.2f}s -> {out_rel}")

    caption_plan_path = narration_plan_path.parent / "caption_plan.json"
    caption_plan = json.loads(caption_plan_path.read_text(encoding="utf-8")) if caption_plan_path.exists() else None
    duration = caption_plan.get("duration_seconds") if caption_plan else None

    changes, warnings, dropped = _gate_schedule(plan, caption_plan, min_gap_seconds, duration)
    if changes:
        print(f"[narration] gated {len(changes)} line(s) (min_gap={min_gap_seconds}s):")
        for c in changes:
            print(f"  {c}")
    if dropped:
        print(f"[narration] dropped {len(dropped)} line(s) that would land past scene end: {dropped}")
    for w in warnings:
        print(f"[narration] WARN {w}")

    narration_plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    if caption_plan is not None:
        caption_plan_path.write_text(json.dumps(caption_plan, indent=2) + "\n", encoding="utf-8")
    return plan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("narration_plan_json")
    ap.add_argument("--min-gap", type=float, default=0.4,
                    help="Minimum silence between two consecutive TTS lines in seconds.")
    args = ap.parse_args()
    synthesize(Path(args.narration_plan_json).resolve(), min_gap_seconds=args.min_gap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
