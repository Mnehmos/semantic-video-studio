"""
Shared primitives for StatePatch tools.

- Path syntax: ID-based, NOT RFC 6901 index. A path like
  `/objects/monolith_001/transform/location` walks scene_graph.json by:
    1. /objects        -> the list at scene_graph["objects"]
    2. /monolith_001   -> the dict in that list whose `object_id` == "monolith_001"
    3. /transform      -> dict key "transform"
    4. /location       -> dict key "location"
  Cameras use camera_id, lights use light_id, assets use asset_id (for future
  asset_manifest-targeted patches).

- Plane detection: which of {scene_graph, asset_manifest, timeline, render_plan}
  a path mutates, used by patch_regen_report.

- Scene hashing: canonical-JSON sha256, same algorithm as M2's
  svs.source_state_hash so a patch's base_scene_hash is comparable to a
  custom-property stamp.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

ID_KEYS_BY_PARENT = {
    "objects": "object_id",
    "cameras": "camera_id",
    "lights":  "light_id",
    "assets":  "asset_id",
}

FLOAT_TOL_DEFAULT = 1e-4


# ---------------------------------------------------------------------------
# Canonical hashing (matches M2 svs.source_state_hash)
# ---------------------------------------------------------------------------

def canonical_sha256(state: Any) -> str:
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------

class PathError(KeyError):
    pass


def _split_path(path: str) -> list[str]:
    if not path.startswith("/"):
        raise PathError(f"Path must start with '/': {path!r}")
    parts = path.split("/")[1:]
    if not parts or any(p == "" for p in parts):
        raise PathError(f"Empty segment in path: {path!r}")
    return parts


def resolve_parent_and_key(root: dict, path: str) -> tuple[Any, Any, str]:
    """Return (parent_container, key_or_index, path_kind) so callers can read or write.

    `path_kind` is one of "list_by_id" / "dict_key" — used by the writer to know
    whether to mutate a list element or a dict entry.
    """
    parts = _split_path(path)
    cursor: Any = root
    parent_list_key: str | None = None
    for i, seg in enumerate(parts[:-1]):
        if isinstance(cursor, dict):
            if seg not in cursor:
                raise PathError(f"Key not found at /{('/'.join(parts[:i+1]))}: {seg!r}")
            cursor = cursor[seg]
            parent_list_key = seg if seg in ID_KEYS_BY_PARENT else None
        elif isinstance(cursor, list):
            id_key = ID_KEYS_BY_PARENT.get(parent_list_key or "")
            if id_key is None:
                raise PathError(f"List segment requires an ID-bearing parent, got /{'/'.join(parts[:i])}")
            match = next((item for item in cursor if isinstance(item, dict) and item.get(id_key) == seg), None)
            if match is None:
                raise PathError(f"No element with {id_key}={seg!r} in list at /{'/'.join(parts[:i])}")
            cursor = match
            parent_list_key = None
        else:
            raise PathError(f"Cannot descend into {type(cursor).__name__} at /{'/'.join(parts[:i+1])}")

    last = parts[-1]
    if isinstance(cursor, list):
        id_key = ID_KEYS_BY_PARENT.get(parent_list_key or "")
        if id_key is None:
            raise PathError(f"Final list segment requires an ID-bearing parent: {path!r}")
        match = next((item for item in cursor if isinstance(item, dict) and item.get(id_key) == last), None)
        if match is None:
            raise PathError(f"No element with {id_key}={last!r}")
        return cursor, cursor.index(match), "list_by_id"
    if isinstance(cursor, dict):
        if last not in cursor:
            raise PathError(f"Final key not found: {path!r}")
        return cursor, last, "dict_key"
    raise PathError(f"Cannot terminate at {type(cursor).__name__}: {path!r}")


def read_at(root: dict, path: str) -> Any:
    parent, key, _ = resolve_parent_and_key(root, path)
    return parent[key]


def replace_at(root: dict, path: str, value: Any) -> None:
    parent, key, _ = resolve_parent_and_key(root, path)
    parent[key] = value


# ---------------------------------------------------------------------------
# Value equivalence (handles float fuzz)
# ---------------------------------------------------------------------------

def values_equivalent(a: Any, b: Any, tol: float = FLOAT_TOL_DEFAULT) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), abs_tol=tol)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(values_equivalent(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(values_equivalent(a[k], b[k], tol) for k in a)
    return a == b


# ---------------------------------------------------------------------------
# Plane detection (which durable state file a path mutates)
# ---------------------------------------------------------------------------

PLANE_ALL = ["scene_graph", "asset_manifest", "timeline", "render_plan"]


def plane_for_path(path: str) -> str:
    """Heuristic: top-level segment maps to a plane. Caller decides whether to
    interpret the patch against scene_graph or another file based on its
    target_scene_id; this function answers 'which plane is the data semantically
    in?'"""
    parts = _split_path(path)
    head = parts[0]
    if head in {"objects", "cameras", "lights", "environment", "scene_id", "duration_seconds"}:
        return "scene_graph"
    if head in {"assets"}:
        return "asset_manifest"
    if head in {"beats", "fps", "timeline_id"}:
        return "timeline"
    if head in {"engine", "resolution", "samples", "output", "render_id"}:
        return "render_plan"
    return "scene_graph"


def planes_touched(operations: list[dict]) -> set[str]:
    return {plane_for_path(op["path"]) for op in operations}
