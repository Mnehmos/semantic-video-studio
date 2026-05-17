"""
Camera-fit math for the shot grammar.

Pure-python: works on scene_graph + asset_manifest dicts without needing
Blender. Computes axis-aligned bounding boxes, distances to fit a target or
group on screen at a given coverage, and a positioning offset (azimuth +
elevation) around the bounds center.

Convention: Blender-style right-handed coords. Camera looks toward -Z in its
local frame; we orient it via Euler rotation derived from a look-at vector.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

SENSOR_WIDTH_MM = 36.0  # Blender full-frame default; used for FOV math.


@dataclass
class AABB:
    min: tuple[float, float, float]
    max: tuple[float, float, float]

    @property
    def center(self) -> tuple[float, float, float]:
        return ((self.min[0] + self.max[0]) / 2,
                (self.min[1] + self.max[1]) / 2,
                (self.min[2] + self.max[2]) / 2)

    @property
    def size(self) -> tuple[float, float, float]:
        return (self.max[0] - self.min[0],
                self.max[1] - self.min[1],
                self.max[2] - self.min[2])

    @property
    def max_extent(self) -> float:
        s = self.size
        return max(s[0], s[1], s[2])

    @property
    def diagonal(self) -> float:
        s = self.size
        return math.sqrt(s[0] ** 2 + s[1] ** 2 + s[2] ** 2)


def horizontal_fov_radians(lens_mm: float, sensor_mm: float = SENSOR_WIDTH_MM) -> float:
    return 2.0 * math.atan(sensor_mm / (2.0 * max(lens_mm, 1e-3)))


def aabb_for_object(scene_obj: dict, asset_records_by_id: dict[str, dict]) -> AABB:
    """Estimate an AABB for one scene_graph object using its asset record's dimensions and the object's transform."""
    asset = asset_records_by_id.get(scene_obj["asset_id"], {})
    dims = asset.get("dimensions", {}) or {}
    w = float(dims.get("width", 1.0))
    h = float(dims.get("height", 1.0))
    d = float(dims.get("depth", 1.0))
    sx, sy, sz = scene_obj["transform"]["scale"]
    lx, ly, lz = scene_obj["transform"]["location"]
    hx = (w / 2.0) * abs(sx)
    hy = (d / 2.0) * abs(sy)   # depth maps to Y in our scenes
    hz = (h / 2.0) * abs(sz)
    return AABB(min=(lx - hx, ly - hy, lz - hz), max=(lx + hx, ly + hy, lz + hz))


def union(*boxes: AABB) -> AABB:
    if not boxes:
        return AABB(min=(0, 0, 0), max=(0, 0, 0))
    mn = [min(b.min[i] for b in boxes) for i in range(3)]
    mx = [max(b.max[i] for b in boxes) for i in range(3)]
    return AABB(min=tuple(mn), max=tuple(mx))


def fit_distance(bounds_max_extent: float, lens_mm: float, coverage: float,
                 margin_percent: float = 10.0, sensor_mm: float = SENSOR_WIDTH_MM) -> float:
    """Compute camera distance so the bounds_max_extent fills `coverage` of frame width,
    inflated by safe margin. coverage is in (0, 1]."""
    coverage = max(min(coverage, 0.95), 0.05)
    fov = horizontal_fov_radians(lens_mm, sensor_mm)
    margin = 1.0 + (margin_percent / 100.0)
    target_screen_extent = bounds_max_extent * margin
    distance = target_screen_extent / (2.0 * coverage * math.tan(fov / 2.0))
    return max(distance, 1.0)


def position_around(center: tuple[float, float, float], distance: float,
                    azimuth_degrees: float = -45.0, elevation_degrees: float = 20.0) -> tuple[float, float, float]:
    """Place the camera at (distance, azimuth, elevation) spherical coords centered on `center`."""
    az = math.radians(azimuth_degrees)
    el = math.radians(elevation_degrees)
    cx, cy, cz = center
    return (
        cx + distance * math.cos(el) * math.cos(az),
        cy + distance * math.cos(el) * math.sin(az),
        cz + distance * math.sin(el),
    )


def look_at_euler(cam_pos: tuple[float, float, float], target_pos: tuple[float, float, float]) -> tuple[float, float, float]:
    """Return Euler XYZ that orients a Blender camera (-Z forward, +Y up) at target."""
    dx = target_pos[0] - cam_pos[0]
    dy = target_pos[1] - cam_pos[1]
    dz = target_pos[2] - cam_pos[2]
    horiz = math.sqrt(dx * dx + dy * dy)
    pitch = math.atan2(dz, horiz)            # +Z above plane
    yaw = math.atan2(dx, -dy)                # Blender camera yaw convention
    rot_x = math.pi / 2.0 - pitch
    rot_y = 0.0
    rot_z = yaw
    return (rot_x, rot_y, rot_z)


def fit_camera_to_object(scene_obj: dict, asset_records_by_id: dict[str, dict],
                         lens_mm: float = 40.0, coverage: float = 0.4,
                         margin_percent: float = 10.0,
                         azimuth_degrees: float = -45.0, elevation_degrees: float = 20.0) -> dict:
    aabb = aabb_for_object(scene_obj, asset_records_by_id)
    distance = fit_distance(aabb.max_extent, lens_mm, coverage, margin_percent)
    cam_loc = position_around(aabb.center, distance, azimuth_degrees, elevation_degrees)
    cam_rot = look_at_euler(cam_loc, aabb.center)
    return {"location": list(cam_loc), "rotation": list(cam_rot),
            "distance": distance, "bounds": {"center": list(aabb.center), "size": list(aabb.size)}}


def fit_camera_to_objects(scene_objs: Iterable[dict], asset_records_by_id: dict[str, dict],
                          lens_mm: float = 40.0, coverage: float = 0.55,
                          margin_percent: float = 10.0,
                          azimuth_degrees: float = -45.0, elevation_degrees: float = 20.0) -> dict:
    boxes = [aabb_for_object(o, asset_records_by_id) for o in scene_objs]
    if not boxes:
        raise ValueError("fit_camera_to_objects requires at least one target object")
    aabb = union(*boxes)
    distance = fit_distance(aabb.diagonal, lens_mm, coverage, margin_percent)
    cam_loc = position_around(aabb.center, distance, azimuth_degrees, elevation_degrees)
    cam_rot = look_at_euler(cam_loc, aabb.center)
    return {"location": list(cam_loc), "rotation": list(cam_rot),
            "distance": distance, "bounds": {"center": list(aabb.center), "size": list(aabb.size)}}


def compute_scene_bounds(objects: list[dict], asset_records_by_id: dict[str, dict]) -> AABB:
    boxes = [aabb_for_object(o, asset_records_by_id) for o in objects]
    if not boxes:
        return AABB(min=(-1, -1, -1), max=(1, 1, 1))
    return union(*boxes)


__all__ = [
    "AABB", "horizontal_fov_radians", "aabb_for_object", "union",
    "fit_distance", "position_around", "look_at_euler",
    "fit_camera_to_object", "fit_camera_to_objects", "compute_scene_bounds",
]
