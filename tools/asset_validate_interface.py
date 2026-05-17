"""
Validate one or more asset records.

Layered checks:
  1. Schema: matches asset_record.schema.json
  2. Interface ID format: type maps cleanly to its declared interface (e.g.
     type=vehicle.drone implies interfaces include "vehicle.drone.vN")
  3. Required anchors present: type-specific anchor expectations
  4. Required capabilities present for declared interfaces
  5. status != "failed" if used for reuse

Usage:
    python tools/asset_validate_interface.py <asset_record.json>
    python tools/asset_validate_interface.py --registry  # validate every record in the registry
    python tools/asset_validate_interface.py --asset-id <id>   # one record by id
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO_ROOT / "schemas"
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry  # noqa: E402


REQUIRED_ANCHORS_BY_TYPE = {
    "vehicle.rover":     ["camera_focus", "ground_contact"],
    "vehicle.drone":     ["camera_focus"],
    "structure.greenhouse": ["camera_focus", "ground_contact"],
    "structure.monolith":   ["camera_focus", "base"],
    "celestial.moon":    ["camera_focus"],
    "environment.terrain": ["origin"],
    "environment.ground_plane": ["origin"],
    "environment.sky":   ["world"],
    "environment.hdri":  ["world"],
}

REQUIRED_CAPABILITIES_BY_INTERFACE = {
    "vehicle.drone.v1":      ["orbit", "hover"],
    "vehicle.rover.v1":      ["move.forward"],
    "structure.greenhouse.v1": ["scale.grow"],
    "structure.monolith.v1": ["glow"],
    "celestial.moon.v1":     ["glow"],
    "environment.terrain.v1": ["environment.ground"],
    "environment.ground_plane.v1": ["environment.ground"],
    "environment.sky.v1":    ["environment.sky"],
    "environment.hdri.v1":   ["environment.sky"],
    # Generic interfaces for imported assets (M11): minimum requirement is static.display.
    "structure.static.v1":   ["static.display"],
    "vehicle.generic.v1":    ["static.display"],
    "environment.static.v1": ["static.display"],
    "celestial.static.v1":   ["static.display"],
    "effect.static.v1":      ["static.display"],
    "component.static.v1":   ["static.display"],
    "object.static.v1":      ["static.display"],
}


def validate_record(record: dict) -> tuple[bool, list[str]]:
    errors: list[str] = []
    schema = json.loads((SCHEMA_DIR / "asset_record.schema.json").read_text(encoding="utf-8"))
    try:
        jsonschema.validate(record, schema)
    except jsonschema.ValidationError as e:
        loc = "/".join(str(p) for p in e.absolute_path)
        errors.append(f"schema_violation at /{loc}: {e.message}")
        return False, errors

    declared_type = record["type"]
    declared_iface = record["interfaces"]
    expected_iface_prefix = declared_type + ".v"
    expected_domain_prefix = declared_type.split(".", 1)[0] + "."
    has_specific = any(iface.startswith(expected_iface_prefix) for iface in declared_iface)
    has_generic_in_domain = any(iface.startswith(expected_domain_prefix) for iface in declared_iface)
    if not (has_specific or has_generic_in_domain):
        errors.append(
            f"interface_mismatch: type={declared_type!r} but no declared interface starts with {expected_iface_prefix!r} or {expected_domain_prefix!r} (have {declared_iface})"
        )

    expected_anchors = REQUIRED_ANCHORS_BY_TYPE.get(declared_type, [])
    for a in expected_anchors:
        if a not in record["anchors"]:
            errors.append(f"missing_required_anchor: type={declared_type!r} requires anchor {a!r}")

    caps = set(record["capabilities"])
    for iface in declared_iface:
        needed = REQUIRED_CAPABILITIES_BY_INTERFACE.get(iface, [])
        for c in needed:
            if c not in caps:
                errors.append(f"missing_required_capability for interface {iface}: {c}")

    if record["status"] == "failed":
        errors.append(f"status_failed: asset {record['asset_id']} is marked failed and cannot be reused")

    return len(errors) == 0, errors


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("asset_record_json", nargs="?", help="Path to an asset_record JSON file.")
    src.add_argument("--registry", action="store_true", help="Validate every record in the live registry.")
    src.add_argument("--asset-id", help="Validate one record from the registry by id.")
    args = ap.parse_args()

    if args.registry:
        reg = load_registry()
        n_pass = 0
        n_fail = 0
        for rec in reg["assets"]:
            ok, errors = validate_record(rec)
            if ok:
                print(f"[OK]   {rec['asset_id']}")
                n_pass += 1
            else:
                print(f"[FAIL] {rec['asset_id']}")
                for e in errors:
                    print(f"        {e}")
                n_fail += 1
        print(f"[summary] pass={n_pass} fail={n_fail}")
        return 0 if n_fail == 0 else 1

    if args.asset_id:
        reg = load_registry()
        rec = next((a for a in reg["assets"] if a["asset_id"] == args.asset_id), None)
        if rec is None:
            print(f"[validate-asset] not found: {args.asset_id}", file=sys.stderr)
            return 2
        ok, errors = validate_record(rec)
    else:
        rec = json.loads(Path(args.asset_record_json).read_text(encoding="utf-8"))
        ok, errors = validate_record(rec)

    print(f"[validate-asset] {rec['asset_id']}: {'OK' if ok else 'FAIL'}")
    for e in errors:
        print(f"  - {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
