"""
Compile a natural-language edit request into a typed StatePatch.

For M3 this is a deterministic rule-based parser over a small grammar — enough
to demonstrate the contract end-to-end without a model in the loop. The output
patch is exactly what an LLM-backed compiler would produce; the LLM swap is a
post-M3 internal refactor that doesn't change any downstream tool.

Recognized phrasings (case-insensitive, comma/period tolerant):
  - "move <obj> [N meters?] farther away"          -> location += N along dominant axis (default 2)
  - "make <obj> (larger|bigger|smaller)"           -> uniform scale by 1.25 or 0.8
  - "make <obj> taller"                            -> scale.z by 1.25
  - "change (the )?sky to (darker|brighter) <color>"-> environment.world_color preset
  - "change (the )?sky to <color>"                 -> environment.world_color preset

`<obj>` matches any object_id by substring (case-insensitive); "rover" -> rover_001.

Usage:
    python tools/semantic_edit_to_patch.py \\
        --text "Move the monolith farther away and make the rover bigger." \\
        --scene-graph examples/alien_rover/scene_graph.json \\
        --patch-id patch_001 \\
        --out examples/alien_rover/semantic_edits/edit_001.patch.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from state_patch_core import canonical_sha256  # noqa: E402


COLOR_PRESETS = {
    "purple":         [0.04, 0.02, 0.10],
    "darker_purple":  [0.015, 0.01, 0.08],
    "brighter_purple":[0.10, 0.05, 0.25],
    "blue":           [0.02, 0.04, 0.12],
    "darker_blue":    [0.01, 0.02, 0.08],
    "black":          [0.005, 0.005, 0.005],
}

WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def _parse_distance(token: str | None) -> float | None:
    if token is None:
        return None
    token = token.lower()
    if token in WORD_NUMBERS:
        return float(WORD_NUMBERS[token])
    try:
        return float(token)
    except ValueError:
        return None


def _resolve_object_id(token: str, scene_graph: dict) -> str | None:
    token_low = token.lower()
    for o in scene_graph.get("objects", []):
        if token_low in o["object_id"].lower():
            return o["object_id"]
    return None


def _dominant_axis(loc: list[float]) -> int:
    """Index of the axis with the largest absolute value — 'farther from origin' direction."""
    abs_vals = [abs(v) for v in loc]
    return abs_vals.index(max(abs_vals))


def _compile_operations(text: str, scene_graph: dict) -> list[dict]:
    operations: list[dict] = []

    move_re = re.compile(
        r"move\s+(?:the\s+)?(?P<obj>[a-z_][a-z0-9_]*)\s+(?:(?P<meters>[a-z0-9.]+)\s+meters?\s+)?farther\s+away",
        re.IGNORECASE,
    )
    for m in move_re.finditer(text):
        oid = _resolve_object_id(m.group("obj"), scene_graph)
        if oid is None:
            continue
        meters = _parse_distance(m.group("meters")) or 2.0
        obj = next(o for o in scene_graph["objects"] if o["object_id"] == oid)
        current_loc = list(obj["transform"]["location"])
        axis = _dominant_axis(current_loc)
        new_loc = list(current_loc)
        new_loc[axis] = round(current_loc[axis] + meters * (1 if current_loc[axis] >= 0 else -1), 6)
        operations.append({
            "op": "replace",
            "path": f"/objects/{oid}/transform/location",
            "from": current_loc,
            "to": new_loc,
            "reason": f"User requested {oid} moved {meters}m farther away (dominant axis {['x','y','z'][axis]})",
        })

    size_re = re.compile(
        r"make\s+(?:the\s+)?(?P<obj>[a-z_][a-z0-9_]*)\s+(?P<adj>larger|bigger|smaller|taller)",
        re.IGNORECASE,
    )
    for m in size_re.finditer(text):
        oid = _resolve_object_id(m.group("obj"), scene_graph)
        if oid is None:
            continue
        adj = m.group("adj").lower()
        obj = next(o for o in scene_graph["objects"] if o["object_id"] == oid)
        current_scale = list(obj["transform"]["scale"])
        if adj in ("larger", "bigger"):
            factor = 1.25
            new_scale = [round(s * factor, 6) for s in current_scale]
        elif adj == "smaller":
            factor = 0.8
            new_scale = [round(s * factor, 6) for s in current_scale]
        else:  # taller
            new_scale = list(current_scale)
            new_scale[2] = round(current_scale[2] * 1.25, 6)
        operations.append({
            "op": "scale" if adj in ("larger", "bigger", "smaller") else "replace",
            "path": f"/objects/{oid}/transform/scale",
            "from": current_scale,
            "to": new_scale,
            "reason": f"User requested {oid} {adj}",
        })

    sky_re = re.compile(
        r"change\s+(?:the\s+)?sky\s+to\s+(?:a\s+)?(?:(?P<modifier>darker|brighter)\s+)?(?P<color>\w+)",
        re.IGNORECASE,
    )
    for m in sky_re.finditer(text):
        color = m.group("color").lower()
        modifier = (m.group("modifier") or "").lower()
        key = f"{modifier}_{color}" if modifier else color
        if key not in COLOR_PRESETS and color in COLOR_PRESETS:
            key = color
        if key not in COLOR_PRESETS:
            continue
        current = scene_graph.get("environment", {}).get("world_color", [0.01, 0.01, 0.02])
        new = list(COLOR_PRESETS[key])
        operations.append({
            "op": "set_environment",
            "path": "/environment/world_color",
            "from": list(current),
            "to": new,
            "reason": f"User requested sky color preset '{key}'",
        })

    return operations


def compile_edit(text: str, scene_graph: dict, patch_id: str) -> dict:
    operations = _compile_operations(text, scene_graph)
    if not operations:
        raise SystemExit(
            "[compile] No operations recognized. Supported phrasings:\n"
            "  - 'move <object> [N meters] farther away'\n"
            "  - 'make <object> (larger|bigger|smaller|taller)'\n"
            "  - 'change (the) sky to (darker|brighter) <color>'\n"
        )
    return {
        "patch_id": patch_id,
        "source_request": text,
        "base_scene_hash": canonical_sha256(scene_graph),
        "target_scene_id": scene_graph["scene_id"],
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "operations": operations,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="NL edit -> typed StatePatch (deterministic for M3).")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="The natural-language edit request.")
    src.add_argument("--text-file", help="Path to a file containing the edit request.")
    ap.add_argument("--scene-graph", required=True)
    ap.add_argument("--patch-id", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    text = args.text if args.text else Path(args.text_file).read_text(encoding="utf-8").strip()
    scene_graph = json.loads(Path(args.scene_graph).read_text(encoding="utf-8"))
    patch = compile_edit(text, scene_graph, args.patch_id)

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(patch, indent=2) + "\n", encoding="utf-8")
    print(f"[compile] {patch['patch_id']}: {len(patch['operations'])} operation(s) -> {out_path.relative_to(REPO_ROOT)}")
    for op in patch["operations"]:
        print(f"  - {op['op']:>16}  {op['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
