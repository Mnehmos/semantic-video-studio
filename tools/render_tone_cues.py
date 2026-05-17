"""
Render an AudioCuePlan to a single mixed 16-bit mono WAV via stdlib.

No external audio deps — uses `wave`, `struct`, `math`, `random`. Supports
the six cue types: silence, low_tone (sine), rise_tone (sweep), pulse_tone
(amplitude-modulated sine), noise_burst (decayed white noise), impact_click
(sharp transient envelope over noise).

Usage:
    python tools/render_tone_cues.py <audio_cue_plan.json> [--out <out.wav>]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import struct
import sys
import wave
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sine(buf: list[float], plan_sr: int, start_s: float, dur_s: float, gain: float, freq: float) -> None:
    n0 = int(start_s * plan_sr)
    n1 = min(len(buf), n0 + int(dur_s * plan_sr))
    two_pi_f = 2 * math.pi * freq
    for n in range(n0, n1):
        t = (n - n0) / plan_sr
        buf[n] += gain * math.sin(two_pi_f * t)


def _sweep(buf: list[float], plan_sr: int, start_s: float, dur_s: float, gain: float,
           f0: float, f1: float) -> None:
    n0 = int(start_s * plan_sr)
    n_total = int(dur_s * plan_sr)
    n1 = min(len(buf), n0 + n_total)
    for n in range(n0, n1):
        t = (n - n0) / plan_sr
        u = t / max(dur_s, 1e-6)
        f = f0 + (f1 - f0) * u
        buf[n] += gain * math.sin(2 * math.pi * f * t)


def _pulse(buf: list[float], plan_sr: int, start_s: float, dur_s: float, gain: float,
           freq: float, pulse_hz: float) -> None:
    n0 = int(start_s * plan_sr)
    n1 = min(len(buf), n0 + int(dur_s * plan_sr))
    two_pi_f = 2 * math.pi * freq
    two_pi_pulse = 2 * math.pi * pulse_hz
    for n in range(n0, n1):
        t = (n - n0) / plan_sr
        env = 0.5 * (1.0 + math.sin(two_pi_pulse * t))
        buf[n] += gain * env * math.sin(two_pi_f * t)


def _noise_burst(buf: list[float], plan_sr: int, start_s: float, dur_s: float, gain: float) -> None:
    n0 = int(start_s * plan_sr)
    n_total = int(dur_s * plan_sr)
    n1 = min(len(buf), n0 + n_total)
    rng = random.Random(int(start_s * 1000) + n_total)
    for n in range(n0, n1):
        t = (n - n0) / plan_sr
        env = math.exp(-3.0 * t / max(dur_s, 1e-6))
        buf[n] += gain * env * (rng.uniform(-1.0, 1.0))


def _impact_click(buf: list[float], plan_sr: int, start_s: float, dur_s: float, gain: float) -> None:
    n0 = int(start_s * plan_sr)
    n_total = max(1, int(dur_s * plan_sr))
    n1 = min(len(buf), n0 + n_total)
    rng = random.Random(int(start_s * 1000))
    for n in range(n0, n1):
        t = (n - n0) / plan_sr
        env = math.exp(-25.0 * t / max(dur_s, 1e-6))
        buf[n] += gain * env * rng.uniform(-1.0, 1.0)


CUE_HANDLERS = {
    "audio.silence":     lambda b, sr, c: None,
    "audio.low_tone":    lambda b, sr, c: _sine(b, sr, c["start"], c["duration"], c["gain"], c.get("frequency_hz", 110.0)),
    "audio.rise_tone":   lambda b, sr, c: _sweep(b, sr, c["start"], c["duration"], c["gain"], c.get("frequency_hz", 150.0), c.get("frequency_end_hz", 400.0)),
    "audio.pulse_tone":  lambda b, sr, c: _pulse(b, sr, c["start"], c["duration"], c["gain"], c.get("frequency_hz", 220.0), c.get("pulse_hz", 2.0)),
    "audio.noise_burst": lambda b, sr, c: _noise_burst(b, sr, c["start"], c["duration"], c["gain"]),
    "audio.impact_click":lambda b, sr, c: _impact_click(b, sr, c["start"], c["duration"], c["gain"]),
}


def render(plan: dict, out_path: Path) -> dict:
    sr = int(plan["sample_rate"])
    total = int(plan["duration_seconds"] * sr)
    buf = [0.0] * total

    for cue in plan["cues"]:
        handler = CUE_HANDLERS.get(cue["type"])
        if handler is None:
            raise SystemExit(f"[audio] unknown cue type: {cue['type']}")
        handler(buf, sr, cue)

    peak = max(1e-6, max(abs(s) for s in buf))
    if peak > 1.0:
        scale = 0.95 / peak
        buf = [s * scale for s in buf]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in buf)
        w.writeframes(frames)

    return {
        "out_path": str(out_path),
        "duration_seconds": plan["duration_seconds"],
        "sample_rate": sr,
        "frames": total,
        "cues_rendered": len(plan["cues"]),
        "peak_amplitude": round(peak, 4),
        "size_bytes": out_path.stat().st_size,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio_cue_plan_json")
    ap.add_argument("--out", help="Output WAV path. Default: outputs/audio/<state_pack_id>_audio.wav")
    args = ap.parse_args()

    plan = json.loads(Path(args.audio_cue_plan_json).read_text(encoding="utf-8"))
    if args.out:
        out_path = Path(args.out).resolve()
    else:
        sp_id = plan["scene_id"].rsplit("_scene", 1)[0]
        out_path = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio.wav"

    info = render(plan, out_path)
    print(f"[audio] {plan['audio_cue_plan_id']}: cues={info['cues_rendered']} dur={info['duration_seconds']}s peak={info['peak_amplitude']} -> {out_path.relative_to(REPO_ROOT)} ({info['size_bytes'] // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
