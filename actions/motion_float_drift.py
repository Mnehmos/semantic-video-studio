"""motion.float_drift — lowers to one object.float beat (vertical sin oscillation by default)."""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    amplitude = float(params.get("amplitude", 0.3))
    period    = float(params.get("period_seconds", 4.0))
    axis      = (params.get("axis") or "z").lower()
    freq = 1.0 / max(period, 1e-3)
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "object.float", "object_id": motion["target_object_id"],
            "amplitude": amplitude, "frequency_hz": freq, "axis": axis,
        }],
    }]
