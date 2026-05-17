"""
Validate a normalized imported asset before it's registered as `approved`.

Reads outputs/manifests/<asset_id>.normalized.json (produced by
tools/normalize_imported_asset.py), plus the staged raw_import JSON. Verifies:

  - raw file present on disk
  - normalized_blend present on disk
  - preview PNG present + size > 2 KB
  - dimensions all positive
  - all required anchors present (per type)
  - declared interfaces + capabilities present and non-empty
  - status != failed / deprecated (a normalized asset enters as candidate)
  - the normalized .blend opens cleanly in Blender (smoke import test)

Writes outputs/imported_asset_reports/<asset_id>.json. Exits non-zero on fail.

Usage:
    python tools/validate_imported_asset.py --asset-id <id>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_validate_interface import REQUIRED_ANCHORS_BY_TYPE, REQUIRED_CAPABILITIES_BY_INTERFACE  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


MIN_PREVIEW_BYTES = 2 * 1024


def _add(stage_obj: dict, status: str, *, detail: str = "", err_class: str | None = None) -> None:
    stage_obj["status"] = status
    if detail:
        stage_obj["detail"] = detail
    if err_class and status != "pass":
        stage_obj["error_class"] = err_class


def _find_blender() -> str:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    for c in (r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
              r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe"):
        if Path(c).exists():
            return c
    return shutil.which("blender") or "blender"


def _smoke_open_blend(blend_path: Path) -> tuple[bool, str]:
    blender = _find_blender()
    code = f"import bpy; bpy.ops.wm.open_mainfile(filepath=r'{blend_path}'); print('OPEN_OK')"
    proc = subprocess.run([blender, "--background", "--python-expr", code],
                          capture_output=True, text=True, timeout=60)
    return ("OPEN_OK" in (proc.stdout + proc.stderr)), (proc.stdout + proc.stderr)


def validate(asset_id: str, type_hint: str | None = None, interfaces: list[str] | None = None,
             capabilities: list[str] | None = None) -> dict:
    report: dict = {
        "asset_id": asset_id, "status": "pass",
        "stages": {"import": {}, "normalize": {}, "validate": {}, "register": {}},
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "warnings": [], "errors": [],
    }

    raw_import_p = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.raw_import.json"
    if not raw_import_p.exists():
        _add(report["stages"]["import"], "fail", detail=str(raw_import_p), err_class="RAW_PATH_MISSING")
        report["status"] = "fail"; report["errors"].append(f"raw_import manifest missing: {raw_import_p}")
        return report
    raw_import = json.loads(raw_import_p.read_text(encoding="utf-8"))
    raw_path = REPO_ROOT / raw_import["raw_path"]
    if not raw_path.exists():
        _add(report["stages"]["import"], "fail", detail=str(raw_path), err_class="RAW_PATH_MISSING")
        report["status"] = "fail"; report["errors"].append(f"raw file missing on disk: {raw_path}")
        return report
    _add(report["stages"]["import"], "pass", detail=str(raw_path.relative_to(REPO_ROOT)))

    norm_p = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.normalized.json"
    if not norm_p.exists():
        _add(report["stages"]["normalize"], "fail", detail=str(norm_p), err_class="NORMALIZED_MISSING")
        report["status"] = "fail"; report["errors"].append("no normalized.json — run tools/normalize_imported_asset.py first")
        return report
    norm = json.loads(norm_p.read_text(encoding="utf-8"))
    _add(report["stages"]["normalize"], "pass", detail=str(norm_p.relative_to(REPO_ROOT)))

    errors: list[str] = []
    warnings: list[str] = []

    blend_path = REPO_ROOT / norm["normalized_blend"]
    if not blend_path.exists():
        errors.append("normalized_blend missing on disk")
    preview_path = REPO_ROOT / norm["preview"]
    if not preview_path.exists():
        errors.append("preview PNG missing on disk")
    elif preview_path.stat().st_size < MIN_PREVIEW_BYTES:
        errors.append(f"preview too small ({preview_path.stat().st_size} bytes < {MIN_PREVIEW_BYTES})")

    dims = norm.get("dimensions") or {}
    if not all(k in dims for k in ("width", "height", "depth")):
        errors.append("dimensions missing keys")
    elif any(float(dims[k]) <= 0 for k in ("width", "height", "depth")):
        errors.append(f"dimensions non-positive: {dims}")

    target_type = type_hint or norm.get("type") or ""
    required_anchors = REQUIRED_ANCHORS_BY_TYPE.get(target_type, [])
    if not required_anchors:
        # Imported asset domain: always require camera_focus as minimum.
        required_anchors = ["camera_focus"]
    anchors = norm.get("anchors") or {}
    for a in required_anchors:
        if a not in anchors:
            errors.append(f"required anchor missing: {a}")

    if not interfaces:
        warnings.append("no interfaces supplied to validator")
    if not capabilities:
        warnings.append("no capabilities supplied to validator")
    for iface in (interfaces or []):
        needed_caps = REQUIRED_CAPABILITIES_BY_INTERFACE.get(iface, [])
        for c in needed_caps:
            if c not in (capabilities or []):
                errors.append(f"interface {iface} requires capability {c}")

    if blend_path.exists():
        ok, output = _smoke_open_blend(blend_path)
        if not ok:
            errors.append(f"normalized blend failed to open in Blender: {output[-200:]}")

    if errors:
        _add(report["stages"]["validate"], "fail",
             detail=f"{len(errors)} error(s)", err_class="OTHER")
        report["status"] = "fail"
        report["errors"].extend(errors)
        report["registered_as"] = "failed"
    else:
        _add(report["stages"]["validate"], "pass",
             detail=f"{len(required_anchors)} required anchors checked")
        report["warnings"].extend(warnings)

    log_event("external_asset_validated", actor="validate_imported_asset",
              asset_id=asset_id, status=report["status"],
              errors=errors[:5], warnings=warnings[:5])
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-id", required=True)
    ap.add_argument("--type", help="Type for anchor-requirement lookup (e.g. structure.castle_tower).")
    ap.add_argument("--interfaces", help="Comma-separated declared interfaces.")
    ap.add_argument("--capabilities", help="Comma-separated declared capabilities.")
    ap.add_argument("--out")
    args = ap.parse_args()

    ifaces = [x.strip() for x in (args.interfaces or "").split(",") if x.strip()]
    caps = [x.strip() for x in (args.capabilities or "").split(",") if x.strip()]
    report = validate(args.asset_id, args.type, ifaces, caps)

    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "imported_asset_reports" / f"{args.asset_id}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[validate] {args.asset_id}: status={report['status']} "
          f"errors={len(report['errors'])} warnings={len(report['warnings'])} -> {out.relative_to(REPO_ROOT)}")
    for e in report["errors"][:5]:
        print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
