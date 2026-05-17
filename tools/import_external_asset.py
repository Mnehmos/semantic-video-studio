"""
Stage a raw external asset for the import pipeline.

Copies the source file into assets/imports/raw/<asset_id>.<ext>, hashes it,
writes a RawImportResult JSON to outputs/manifests/<asset_id>.raw_import.json,
and logs `external_asset_import_started`. Does NOT do normalization — that's
the next step.

Usage:
    python tools/import_external_asset.py --raw <path> --asset-id <id> [--provider manual_import] [--license unknown] [--source-url ""]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from mcp_event_log import log_event  # noqa: E402

SUPPORTED_FORMATS = {"glb": "glb", "gltf": "gltf", "fbx": "fbx", "obj": "obj",
                     "blend": "blend", "stl": "stl", "ply": "ply"}
IMPORTS_RAW_DIR = REPO_ROOT / "assets" / "imports" / "raw"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def stage(raw_path: Path, asset_id: str, provider: str, license_str: str,
          source_url: str | None, external_id: str | None) -> dict:
    if not raw_path.exists():
        raise SystemExit(f"[import] raw path missing: {raw_path}")
    ext = raw_path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED_FORMATS:
        raise SystemExit(f"[import] unsupported format: .{ext} (supported: {sorted(SUPPORTED_FORMATS)})")

    IMPORTS_RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = IMPORTS_RAW_DIR / f"{asset_id}.{ext}"
    shutil.copy2(raw_path, dest)
    size = dest.stat().st_size

    result = {
        "asset_id": asset_id,
        "raw_path": str(dest.relative_to(REPO_ROOT)).replace("\\", "/"),
        "source": {
            "provider": provider,
            "raw_path": str(dest.relative_to(REPO_ROOT)).replace("\\", "/"),
            "license": license_str,
            "source_url": source_url,
            **({"external_id": external_id} if external_id else {}),
        },
        "format": ext,
        "size_bytes": size,
        "sha256": _sha256(dest),
        "imported_at_utc": _now(),
    }
    out = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.raw_import.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    log_event("external_asset_import_started", actor="import_external_asset",
              asset_id=asset_id, provider=provider, format=ext, size_bytes=size,
              raw_path=result["raw_path"])
    print(f"[import] {asset_id} <- {raw_path.name} ({size // 1024} KB) -> {dest.relative_to(REPO_ROOT)}")
    print(f"[import] raw_import result -> {out.relative_to(REPO_ROOT)}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--asset-id", required=True)
    ap.add_argument("--provider", default="manual_import",
                    choices=["manual_import", "external_mesh", "hyper3d_rodin", "sketchfab", "polyhaven_model"])
    ap.add_argument("--license", default="unknown")
    ap.add_argument("--source-url", default=None)
    ap.add_argument("--external-id", default=None)
    args = ap.parse_args()
    stage(Path(args.raw).resolve(), args.asset_id, args.provider, args.license, args.source_url, args.external_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
