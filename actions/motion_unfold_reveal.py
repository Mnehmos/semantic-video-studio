"""motion.unfold_reveal — lowers to one object.rotate beat.

Default folds Y-axis from -90° (stowed) to 0° (deployed). Param overrides
`from_euler` / `to_euler` as vec3 radians.
"""

from __future__ import annotations

import math


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    from_euler = params.get("from_euler", [0.0, -math.pi / 2, 0.0])
    to_euler   = params.get("to_euler",   [0.0, 0.0, 0.0])
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": [{
            "type": "object.rotate", "object_id": motion["target_object_id"],
            "from": [float(x) for x in from_euler],
            "to":   [float(x) for x in to_euler],
        }],
    }]
