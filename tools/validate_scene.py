"""
Dry-run validation gate.

Validates the four state files of an example against their JSON Schemas, then
runs cross-file checks (referenced IDs exist, beats cover the duration, output
path is writable). Prints a report and exits non-zero on failure.

Usage:
    python tools/validate_scene.py examples/alien_rover
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO_ROOT / "schemas"

STATE_FILES = {
    "scene_graph":    "scene_graph.json",
    "timeline":       "timeline.json",
    "asset_manifest": "asset_manifest.json",
    "render_plan":    "render_plan.json",
}

SCHEMA_FILES = {
    "scene_graph":    "scene_graph.schema.json",
    "timeline":       "timeline.schema.json",
    "asset_manifest": "asset_manifest.schema.json",
    "render_plan":    "render_plan.schema.json",
}

IMPLEMENTED_ACTIONS = {
    "object.translate", "object.rotate", "object.follow_path",
    "object.scale_animate", "object.orbit",
    "object.rotate_loop", "object.float",
    "camera.move_to", "camera.look_at", "camera.dolly",
    "light.fade", "light.pulse",
    "material.animate_property", "label.show",
}


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def duplicates(values: list[str]) -> list[str]:
    seen: set[str] = set()
    dupes: set[str] = set()
    for value in values:
        if value in seen:
            dupes.add(value)
        seen.add(value)
    return sorted(dupes)


def output_path_in_repo(raw_path: str) -> Path | None:
    path = Path(raw_path)
    if path.is_absolute():
        return None
    resolved = (REPO_ROOT / path).resolve()
    try:
        resolved.relative_to(REPO_ROOT)
    except ValueError:
        return None
    return resolved


def display_path(path: Path) -> Path:
    try:
        return path.relative_to(REPO_ROOT)
    except ValueError:
        return path


def action_channels(action: dict) -> set[tuple[str, str, str]]:
    t = action["type"]
    if t in {"object.translate", "object.follow_path", "object.orbit", "object.float"}:
        return {("object", action["object_id"], "location")}
    if t in {"object.rotate", "object.rotate_loop"}:
        return {("object", action["object_id"], "rotation")}
    if t == "object.scale_animate":
        return {("object", action["object_id"], "scale")}
    if t == "material.animate_property":
        return {("material", action["object_id"], action["property"])}
    if t in {"camera.move_to", "camera.dolly"}:
        return {("camera", action["camera_id"], "location")}
    if t == "camera.look_at":
        return {("camera", action["camera_id"], "rotation")}
    if t in {"light.fade", "light.pulse"}:
        return {("light", action["light_id"], "energy")}
    if t == "label.show":
        return {("label", action["text"], "visibility")}
    return set()


def validate(example_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    states: dict[str, dict] = {}

    for key, fname in STATE_FILES.items():
        p = example_dir / fname
        if not p.exists():
            errors.append(f"Missing state file: {p}")
            continue
        try:
            states[key] = load_json(p)
        except json.JSONDecodeError as e:
            errors.append(f"Invalid JSON in {p}: {e}")

    if errors:
        return False, errors

    for key, fname in SCHEMA_FILES.items():
        schema = load_json(SCHEMA_DIR / fname)
        try:
            jsonschema.validate(states[key], schema)
        except jsonschema.ValidationError as e:
            loc = "/".join(str(p) for p in e.absolute_path)
            errors.append(f"Schema violation in {key} at /{loc}: {e.message}")

    if errors:
        return False, errors

    sg = states["scene_graph"]
    tl = states["timeline"]
    am = states["asset_manifest"]
    rp = states["render_plan"]

    asset_ids = {a["asset_id"] for a in am["assets"]}
    object_ids = {o["object_id"] for o in sg["objects"]}
    camera_ids = {c["camera_id"] for c in sg["cameras"]}
    light_ids = {l["light_id"] for l in sg["lights"]}

    for label, values in (
        ("asset_id", [a["asset_id"] for a in am["assets"]]),
        ("object_id", [o["object_id"] for o in sg["objects"]]),
        ("camera_id", [c["camera_id"] for c in sg["cameras"]]),
        ("light_id", [l["light_id"] for l in sg["lights"]]),
        ("beat_id", [b["beat_id"] for b in tl["beats"]]),
    ):
        for value in duplicates(values):
            errors.append(f"duplicate_{label}: {value}")

    for o in sg["objects"]:
        if o["asset_id"] not in asset_ids:
            errors.append(f"scene_graph object {o['object_id']} references unknown asset_id: {o['asset_id']}")
        parent_id = o.get("parent_id")
        if parent_id:
            if parent_id not in object_ids:
                errors.append(f"scene_graph object {o['object_id']} references unknown parent_id: {parent_id}")
            if parent_id == o["object_id"]:
                errors.append(f"scene_graph object {o['object_id']} cannot be its own parent")

    parent_by_object = {o["object_id"]: o.get("parent_id") for o in sg["objects"] if o.get("parent_id")}
    for object_id in object_ids:
        seen: set[str] = set()
        cursor_parent = parent_by_object.get(object_id)
        while cursor_parent:
            if cursor_parent in seen:
                errors.append(f"parent_cycle: object {object_id} participates in a parent_id cycle")
                break
            seen.add(cursor_parent)
            cursor_parent = parent_by_object.get(cursor_parent)

    for c in sg["cameras"]:
        if "look_at" in c and c["look_at"] not in object_ids:
            errors.append(f"camera {c['camera_id']} look_at unknown object: {c['look_at']}")

    if abs(sg["duration_seconds"] - tl["duration_seconds"]) > 1e-6:
        errors.append(f"duration mismatch: scene_graph={sg['duration_seconds']} timeline={tl['duration_seconds']}")
    if tl["fps"] != rp["fps"]:
        errors.append(f"fps mismatch: timeline={tl['fps']} render_plan={rp['fps']}")

    beats_sorted = sorted(tl["beats"], key=lambda b: b["start"])
    cursor = 0.0
    for b in beats_sorted:
        if b["start"] > cursor + 1e-6:
            errors.append(f"timeline gap before beat {b['beat_id']} at t={b['start']} (cursor={cursor})")
        if b["end"] <= b["start"]:
            errors.append(f"beat {b['beat_id']} has non-positive duration")
        cursor = max(cursor, b["end"])
    if abs(cursor - tl["duration_seconds"]) > 1e-6:
        errors.append(f"timeline beats end at {cursor} but duration is {tl['duration_seconds']}")

    beat_channels = []
    for b in beats_sorted:
        channels: set[tuple[str, str, str]] = set()
        for a in b["actions"]:
            channels.update(action_channels(a))
        beat_channels.append((b, channels))
    for i, (left, left_channels) in enumerate(beat_channels):
        for right, right_channels in beat_channels[i + 1:]:
            overlaps = left["start"] < right["end"] - 1e-6 and right["start"] < left["end"] - 1e-6
            if not overlaps:
                continue
            shared = sorted(left_channels & right_channels)
            if shared:
                errors.append(
                    f"timeline overlap between {left['beat_id']} and {right['beat_id']} writes same channel(s): {shared}"
                )

    for b in tl["beats"]:
        for i, a in enumerate(b["actions"]):
            t = a["type"]
            if t not in IMPLEMENTED_ACTIONS:
                errors.append(f"beat {b['beat_id']} action[{i}] unimplemented action type: {t}")
                continue
            if t.startswith("object."):
                if a["object_id"] not in object_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] {t} references unknown object_id: {a['object_id']}")
            elif t.startswith("camera."):
                if a["camera_id"] not in camera_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] {t} references unknown camera_id: {a['camera_id']}")
                if t == "camera.look_at" and a["target_object_id"] not in object_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] camera.look_at unknown target: {a['target_object_id']}")
                if t == "camera.dolly" and "look_at" in a and a["look_at"] not in object_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] camera.dolly look_at unknown: {a['look_at']}")
            elif t.startswith("light."):
                if a["light_id"] not in light_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] {t} references unknown light_id: {a['light_id']}")
            elif t == "material.animate_property":
                if a["object_id"] not in object_ids:
                    errors.append(f"beat {b['beat_id']} action[{i}] material.animate_property unknown object_id: {a['object_id']}")

    out_path = output_path_in_repo(rp["output"]["path"])
    if out_path is None:
        errors.append(f"render_plan output.path must be relative and stay inside repo: {rp['output']['path']}")
    else:
        out_dir = out_path.parent
        if not out_dir.exists():
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                errors.append(f"Cannot create output dir {out_dir}: {e}")
        if not os.access(out_dir, os.W_OK):
            errors.append(f"Output dir not writable: {out_dir}")

    return len(errors) == 0, errors


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python tools/validate_scene.py <example_dir>", file=sys.stderr)
        return 2
    example_dir = Path(sys.argv[1]).resolve()
    if not example_dir.is_dir():
        print(f"Not a directory: {example_dir}", file=sys.stderr)
        return 2

    print(f"[validate] Example: {display_path(example_dir)}")
    ok, errors = validate(example_dir)
    if ok:
        print("[validate] OK — all schemas pass, all references resolve, beats cover duration, output writable.")
        return 0
    print(f"[validate] FAIL — {len(errors)} error(s):")
    for e in errors:
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
