"""motion.growth_reveal — lowers to one object.scale_animate beat.

Reads the target's current scene_graph scale as the "from" value and ramps to
`params.to_scale` (default [1,1,1]). If the target's initial scale is already
[1,1,1] (no seed), uses a small "from_scale" (default [0.05,0.05,0.05]).
"""

from __future__ import annotations


def _scale_of(target_id: str, scene_graph: dict):
    for o in scene_graph["objects"]:
        if o["object_id"] == target_id:
            return list(o["transform"]["scale"])
    return [1.0, 1.0, 1.0]


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    current = _scale_of(motion["target_object_id"], scene_graph)
    from_scale = params.get("from_scale", current if max(current) < 0.5 else [0.05, 0.05, 0.05])
    to_scale   = params.get("to_scale", [1.0, 1.0, 1.0])
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "object.scale_animate", "object_id": motion["target_object_id"],
            "from": [float(x) for x in from_scale],
            "to":   [float(x) for x in to_scale],
        }],
    }]
