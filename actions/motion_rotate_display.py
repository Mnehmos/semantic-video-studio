"""motion.rotate_display — lowers to one object.rotate_loop beat (continuous spin)."""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    axis = params.get("axis", "z")
    revolutions = float(params.get("revolutions", 1.0))
    phase = float(params.get("phase_degrees", 0.0))
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "object.rotate_loop", "object_id": motion["target_object_id"],
            "axis": axis, "revolutions": revolutions, "phase_degrees": phase,
        }],
    }]
