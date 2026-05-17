"""
Validate a StatePack envelope + the four state files it references.

Layers checked:
  1. StatePack envelope itself against state_pack.schema.json
  2. All four referenced files exist
  3. ProductionBrief (if available alongside) validates against production_brief.schema.json
  4. The example dir validates via the existing tools/validate_scene.py
     (schemas + cross-refs + beat coverage + writable output + implemented actions)
  5. State pack mirror check: declared created_planes must equal the set of files present

Usage:
    python tools/validate_state_pack.py <state_pack.json> [--brief <brief.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from validate_scene import validate as validate_example_dir  # noqa: E402

SCHEMA_DIR = REPO_ROOT / "schemas"


def validate_state_pack(state_pack_path: Path, brief_path: Path | None) -> tuple[bool, list[str]]:
    errors: list[str] = []

    state_pack = json.loads(state_pack_path.read_text(encoding="utf-8"))
    schema = json.loads((SCHEMA_DIR / "state_pack.schema.json").read_text(encoding="utf-8"))
    try:
        jsonschema.validate(state_pack, schema)
    except jsonschema.ValidationError as e:
        loc = "/".join(str(p) for p in e.absolute_path)
        errors.append(f"state_pack schema_violation at /{loc}: {e.message}")
        return False, errors

    files = state_pack["files"]
    example_dirs: set[Path] = set()
    for plane, path in files.items():
        full = REPO_ROOT / path
        if not full.exists():
            errors.append(f"file_missing {plane}: {path}")
        else:
            example_dirs.add(full.parent)

    if brief_path is not None:
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
        brief_schema = json.loads((SCHEMA_DIR / "production_brief.schema.json").read_text(encoding="utf-8"))
        try:
            jsonschema.validate(brief, brief_schema)
        except jsonschema.ValidationError as e:
            loc = "/".join(str(p) for p in e.absolute_path)
            errors.append(f"brief schema_violation at /{loc}: {e.message}")

    declared = set(state_pack["created_planes"])
    expected = {"scene_graph", "asset_manifest", "timeline", "render_plan"}
    if declared != expected & set(files):
        errors.append(f"created_planes mismatch: declared={sorted(declared)} files={sorted(set(files))}")

    if errors:
        return False, errors

    if len(example_dirs) != 1:
        errors.append(f"state pack files must share one example directory; got {sorted(example_dirs)}")
        return False, errors

    example_dir = next(iter(example_dirs))
    ok, ex_errors = validate_example_dir(example_dir)
    if not ok:
        errors.extend(f"example_dir: {e}" for e in ex_errors)
    return len(errors) == 0, errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--brief", help="Optional path to the ProductionBrief to also validate.")
    args = ap.parse_args()

    sp_path = Path(args.state_pack_json).resolve()
    brief_path = Path(args.brief).resolve() if args.brief else None

    state_pack = json.loads(sp_path.read_text(encoding="utf-8"))
    print(f"[validate-pack] state_pack_id={state_pack.get('state_pack_id', '?')}")
    ok, errors = validate_state_pack(sp_path, brief_path)
    if ok:
        print("[validate-pack] OK — envelope passes, all four planes exist and pass dry-run validator.")
        return 0
    print(f"[validate-pack] FAIL — {len(errors)} error(s):")
    for e in errors:
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
