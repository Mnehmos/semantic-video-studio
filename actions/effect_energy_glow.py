"""effect.energy_glow — lowers to material.animate_property on the target's emission_strength."""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    from_e = float(params.get("from_emission", 0.3))
    to_e   = float(params.get("to_emission", 2.8))
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "material.animate_property", "object_id": motion["target_object_id"],
            "property": "emission_strength", "from": from_e, "to": to_e,
        }],
    }]
