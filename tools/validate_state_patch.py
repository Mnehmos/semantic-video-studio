"""
Validate a StatePatch against a scene_graph.

Three classes of failure (exit 1):
  - schema_violation     : patch fails JSON Schema
  - stale_base           : patch.base_scene_hash != sha256(scene_graph)
  - path_not_found       : an op's `path` cannot be resolved in scene_graph
  - from_mismatch        : an op's `from` does not equal the current value at `path`

Usage:
    python tools/validate_state_patch.py <patch.json> <scene_graph.json>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from state_patch_core import canonical_sha256, read_at, values_equivalent, PathError  # noqa: E402

SCHEMA_PATH = REPO_ROOT / "schemas" / "state_patch.schema.json"
REPLACE_LIKE_OPS = {"replace", "scale", "set_environment"}


def _validate_op_semantics(op: dict, index: int) -> list[str]:
    errors: list[str] = []
    op_name = op["op"]
    path = op["path"]
    if op_name not in REPLACE_LIKE_OPS:
        errors.append(f"unsupported_op op[{index}] {op_name!r}: only {sorted(REPLACE_LIKE_OPS)} are applied")
    if op_name == "scale" and not path.endswith("/transform/scale"):
        errors.append(f"op_semantics op[{index}] scale must target /transform/scale, got {path}")
    if op_name == "set_environment" and not path.startswith("/environment/"):
        errors.append(f"op_semantics op[{index}] set_environment must target /environment/*, got {path}")
    return errors


def validate_patch(patch: dict, scene_graph: dict) -> tuple[bool, list[str]]:
    errors: list[str] = []

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(patch, schema)
    except jsonschema.ValidationError as e:
        loc = "/".join(str(p) for p in e.absolute_path)
        errors.append(f"schema_violation at /{loc}: {e.message}")
        return False, errors

    actual_base = canonical_sha256(scene_graph)
    if patch["base_scene_hash"] != actual_base:
        errors.append(
            f"stale_base: patch.base_scene_hash={patch['base_scene_hash'][:12]}... "
            f"current_scene_hash={actual_base[:12]}... — recompile the patch against the current scene_graph."
        )

    for i, op in enumerate(patch["operations"]):
        errors.extend(_validate_op_semantics(op, i))
        try:
            current = read_at(scene_graph, op["path"])
        except PathError as e:
            errors.append(f"path_not_found op[{i}] {op['path']}: {e}")
            continue
        if not values_equivalent(current, op["from"]):
            errors.append(
                f"from_mismatch op[{i}] {op['path']}: patch.from={op['from']!r} "
                f"current_value={current!r}"
            )

    return len(errors) == 0, errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("patch_json")
    ap.add_argument("scene_graph_json")
    args = ap.parse_args()

    patch = json.loads(Path(args.patch_json).read_text(encoding="utf-8"))
    scene_graph = json.loads(Path(args.scene_graph_json).read_text(encoding="utf-8"))

    print(f"[validate-patch] patch_id={patch.get('patch_id', '?')}  ops={len(patch.get('operations', []))}")
    ok, errors = validate_patch(patch, scene_graph)
    if ok:
        print("[validate-patch] OK — schema passes, base matches, all paths resolve, all from-values match current state.")
        return 0
    print(f"[validate-patch] FAIL — {len(errors)} error(s):")
    for e in errors:
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
