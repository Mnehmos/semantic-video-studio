"""motion.orbit_showcase — lowers to one object.orbit beat per target.

If `target_object_id` matches a base id (e.g. "drone_001") and extra targets
are listed in `extra_target_ids`, each gets its own beat with phase offsets so
the orbit reads as a coordinated group. Otherwise multiple ids matching a
naming pattern (e.g. drone_*, submersible_drone_*) are auto-discovered.
"""

from __future__ import annotations


def _siblings_for(target_id: str, scene_graph: dict) -> list[str]:
    prefix = target_id.rsplit("_", 1)[0] + "_"
    matches = [o["object_id"] for o in scene_graph["objects"] if o["object_id"].startswith(prefix)]
    return sorted(matches) or [target_id]


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    target_id = motion["target_object_id"]
    targets = list(motion.get("extra_target_ids") or _siblings_for(target_id, scene_graph))
    if not targets:
        targets = [target_id]
    params = motion.get("params", {}) or {}
    radius      = float(params.get("radius", 3.0))
    revolutions = float(params.get("revolutions", 2.0))
    height      = float(params.get("height_offset", 0.0))
    center      = params.get("center", [0.0, 0.0, 1.4])
    axis        = params.get("axis", "z")

    actions = []
    for i, oid in enumerate(targets):
        phase = (i / max(1, len(targets))) * 360.0
        actions.append({
            "type": "object.orbit", "object_id": oid,
            "center": list(center), "radius": radius, "revolutions": revolutions,
            "phase_degrees": round(phase, 4), "height_offset": height, "axis": axis,
        })

    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": actions,
    }]
