"""
Render a silent WAV of exactly N seconds at a given sample rate.

Degenerate case of an AudioCuePlan with one audio.silence cue. Useful when a
scene needs an audio stream for assembly but explicitly no cues.

Usage:
    python tools/render_silent_audio.py --duration 12 --out outputs/audio/silence.wav
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from render_tone_cues import render  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--sample-rate", type=int, default=48000)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scene-id", default="silence_scene")
    args = ap.parse_args()

    plan = {
        "audio_cue_plan_id": "silence_plan",
        "scene_id": args.scene_id,
        "duration_seconds": float(args.duration),
        "sample_rate": int(args.sample_rate),
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cues": [{"cue_id": "cue_001_silence", "type": "audio.silence",
                  "start": 0.0, "duration": float(args.duration), "gain": 0.0}],
    }
    info = render(plan, Path(args.out).resolve())
    print(f"[silent-audio] {info['duration_seconds']}s silence -> {args.out} ({info['size_bytes'] // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
