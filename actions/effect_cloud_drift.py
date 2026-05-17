"""effect.cloud_drift — lowers to one object.translate beat (slow horizontal drift)."""

from __future__ import annotations


def _location_of(target_id: str, scene_graph: dict):
    for o in scene_graph["objects"]:
        if o["object_id"] == target_id:
            return list(o["transform"]["location"])
    return [0.0, 0.0, 0.0]


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    drift = params.get("drift", [2.0, 0.0, 0.0])  # default +X drift over the beat
    origin = _location_of(motion["target_object_id"], scene_graph)
    end_loc = [origin[i] + float(drift[i]) for i in range(3)]
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "object.translate", "object_id": motion["target_object_id"],
            "from": origin, "to": end_loc,
        }],
    }]
