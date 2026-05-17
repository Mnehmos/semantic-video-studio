"""effect.lightning_flash — lowers to (light.pulse on flash_light) + (material.animate_property on the bolt's emission_strength).

If no `flash_light` exists in the scene the caller is expected to have added
one beforehand (brief_to_state_pack does so when motion `flash` is present);
this primitive still emits the material animation so the bolt itself flashes
even if the dedicated light is absent.
"""

from __future__ import annotations


def lower(motion: dict, scene_graph: dict) -> list[dict]:
    params = motion.get("params", {}) or {}
    flash_count = max(1, int(params.get("flash_count", 4)))
    peak_emission = float(params.get("peak_emission", 8.0))
    peak_energy = float(params.get("peak_energy", 2500.0))
    base_energy = float(params.get("base_energy", 0.0))
    duration = max(motion["end"] - motion["start"], 1e-3)
    freq = flash_count / duration

    actions = []
    light_id = next((l["light_id"] for l in scene_graph.get("lights", []) if l["light_id"] == "flash_light"), None)
    if light_id:
        actions.append({
            "type": "light.pulse", "light_id": light_id,
            "base_energy": base_energy, "peak_energy": peak_energy, "frequency_hz": freq,
        })
    actions.append({
        "type": "material.animate_property", "object_id": motion["target_object_id"],
        "property": "emission_strength", "from": 0.5, "to": peak_emission,
    })
    return [{
        "beat_id": f"beat_{motion['motion_id']}",
        "start": float(motion["start"]),
        "end":   float(motion["end"]),
        "actions": actions,
    }]
