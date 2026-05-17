"""effect.dust_trail — lowers to material.animate_property pulsing the target's emission_strength.

We don't have a particle/trail system in M9. As a proxy, the target's
emission_strength is animated up over the beat so that a moving object reads
as 'kicking up dust' via a soft glow trail effect.
"""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    from_e = float(params.get("from_emission", 0.0))
    to_e   = float(params.get("to_emission", 1.4))
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "material.animate_property", "object_id": motion["target_object_id"],
            "property": "emission_strength", "from": from_e, "to": to_e,
        }],
    }]
