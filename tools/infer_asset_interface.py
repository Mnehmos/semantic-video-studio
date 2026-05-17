"""
Heuristic interface + capability inference for imported assets.

Given an entity type (e.g. "structure.castle_tower"), pick the most-specific
declared interface + capabilities. Imported assets that don't match a
specific procedural family fall back to the generic <domain>.static.v1 /
<domain>.generic.v1 interfaces, all of which only require basic display
capabilities.

Used by tools/normalize_imported_asset.py (defaults) and tests.
"""

from __future__ import annotations

# Type -> (preferred interface, capabilities)
TYPE_HINTS: dict[str, tuple[str, list[str]]] = {
    "structure.castle_tower":   ("structure.static.v1", ["static.display"]),
    "structure.tower":          ("structure.static.v1", ["static.display"]),
    "structure.building":       ("structure.static.v1", ["static.display"]),
    "structure.prop":           ("structure.static.v1", ["static.display"]),
    "vehicle.generic":          ("vehicle.generic.v1",  ["static.display"]),
    "environment.prop":         ("environment.static.v1", ["static.display"]),
    "celestial.body":           ("celestial.static.v1",   ["static.display"]),
    "effect.static":            ("effect.static.v1",      ["static.display"]),
    "component.module":         ("component.static.v1",   ["static.display"]),
}

# Generic per-domain fallback when no specific hint matches.
DOMAIN_GENERIC = {
    "structure":   ("structure.static.v1",   ["static.display"]),
    "vehicle":     ("vehicle.generic.v1",    ["static.display"]),
    "environment": ("environment.static.v1", ["static.display"]),
    "celestial":   ("celestial.static.v1",   ["static.display"]),
    "effect":      ("effect.static.v1",      ["static.display"]),
    "component":   ("component.static.v1",   ["static.display"]),
}


def infer(type_str: str) -> dict:
    type_str = type_str.strip().lower()
    if type_str in TYPE_HINTS:
        iface, caps = TYPE_HINTS[type_str]
        return {"interfaces": [iface], "capabilities": list(caps), "confidence": "specific"}

    domain = type_str.split(".", 1)[0]
    if domain in DOMAIN_GENERIC:
        iface, caps = DOMAIN_GENERIC[domain]
        return {"interfaces": [iface], "capabilities": list(caps), "confidence": "domain_fallback"}

    return {"interfaces": ["object.static.v1"], "capabilities": ["static.display"], "confidence": "unknown"}


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        print("usage: infer_asset_interface.py <type>")
        sys.exit(2)
    print(json.dumps(infer(sys.argv[1]), indent=2))
