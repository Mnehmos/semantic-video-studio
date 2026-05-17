"""effect.light_pulse — lowers to one light.pulse beat on the target light id.

`target_object_id` is interpreted as a light_id when the scene's lights
include it; otherwise we look for a `pulse_light` added by brief_to_state_pack
and use that instead.
"""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    base_energy = float(params.get("base_energy", 80.0))
    peak_energy = float(params.get("peak_energy", 500.0))
    frequency_hz = float(params.get("frequency_hz", 0.8))

    light_ids = {l["light_id"] for l in scene_graph.get("lights", [])}
    target = motion["target_object_id"] if motion["target_object_id"] in light_ids else (
        "pulse_light" if "pulse_light" in light_ids else next(iter(light_ids), None)
    )
    if target is None:
        return []

    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "light.pulse", "light_id": target,
            "base_energy": base_energy, "peak_energy": peak_energy, "frequency_hz": frequency_hz,
        }],
    }]
