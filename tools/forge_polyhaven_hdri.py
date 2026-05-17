"""
Forge an HDRI asset from Polyhaven.

Calls Polyhaven's public REST API directly (no MCP needed — Blender doesn't
have to be open), downloads the .hdr file to
`assets/library/hdri/<asset_id>_<res>.hdr`, registers an `environment.hdri`
asset record in the backlot with `paths.environment` pointing at the cached
file, and logs the `asset_forged` + `asset_registered` events.

The Polyhaven API is open + free, so no API key.

Usage:
    python tools/forge_polyhaven_hdri.py --asset-id cape_hill --resolution 1k
    python tools/forge_polyhaven_hdri.py --asset-id belfast_sunset_puresky --resolution 1k --style-tags outdoor,sunset
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry, save_registry, upsert  # noqa: E402
from asset_validate_interface import validate_record  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


POLYHAVEN_API = "https://api.polyhaven.com"
HDRI_CACHE_DIR = REPO_ROOT / "assets" / "library" / "hdri"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "svs-polyhaven-forge/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file(url: str, dest: Path) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "svs-polyhaven-forge/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, dest.open("wb") as f:
        size = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
            size += len(chunk)
    return size


def forge(asset_id: str, resolution: str = "1k", file_format: str = "hdr",
          style_tags: list[str] | None = None, description: str | None = None) -> dict:
    info = _fetch_json(f"{POLYHAVEN_API}/info/{asset_id}")
    if info.get("type") != 0:  # 0 = HDRI, 1 = texture, 2 = model
        raise SystemExit(f"[hdri] {asset_id} is not an HDRI (type={info.get('type')})")

    files = _fetch_json(f"{POLYHAVEN_API}/files/{asset_id}")
    hdri_block = (files.get("hdri") or {}).get(resolution) or {}
    fmt_block = hdri_block.get(file_format) or {}
    download_url = fmt_block.get("url")
    if not download_url:
        available_res = sorted((files.get("hdri") or {}).keys())
        raise SystemExit(f"[hdri] no {file_format} for {asset_id} at {resolution} (available res: {available_res})")

    dest = HDRI_CACHE_DIR / f"{asset_id}_{resolution}.{file_format}"
    if dest.exists():
        size = dest.stat().st_size
        print(f"[hdri] cache hit: {dest.relative_to(REPO_ROOT)} ({size // 1024} KB)")
    else:
        print(f"[hdri] downloading {asset_id} @ {resolution} -> {dest.relative_to(REPO_ROOT)}")
        size = _download_file(download_url, dest)
        print(f"[hdri] downloaded {size // 1024} KB")

    name = info.get("name", asset_id)
    cats = info.get("categories", []) or []
    tags = sorted({*(style_tags or []), *cats, "polyhaven"})
    short_id = f"hdri_{asset_id}_{resolution}"

    record = {
        "asset_id": short_id,
        "name": f"Polyhaven HDRI — {name} ({resolution})",
        "type": "environment.hdri",
        "version": 1,
        "status": "approved",
        "source_method": "polyhaven_hdri",
        "generator": "hdri_environment_apply",
        "style_tags": tags,
        "description": description or f"{name} HDRI from Polyhaven at {resolution} resolution.",
        "interfaces": ["environment.hdri.v1"],
        "capabilities": ["environment.sky", "environment.lighting"],
        "anchors": {"world": [0, 0, 0]},
        "paths": {
            "environment": str(dest.relative_to(REPO_ROOT)).replace("\\", "/"),
        },
        "provenance": {
            "created_by": "forge_polyhaven_hdri",
            "created_from": f"polyhaven:{asset_id}",
            "created_at": _now(),
        },
    }

    ok, errors = validate_record(record)
    if not ok:
        raise SystemExit(f"[hdri] generated record failed validation: {errors}")

    reg = load_registry()
    added = upsert(reg, record)
    save_registry(reg)

    log_event("asset_forged", actor="forge_polyhaven_hdri",
              asset_id=short_id, type="environment.hdri",
              source_method="polyhaven_hdri", source=f"polyhaven:{asset_id}",
              resolution=resolution, size_bytes=size)
    log_event("asset_registered", actor="forge_polyhaven_hdri",
              asset_id=short_id, type="environment.hdri", status="approved")

    print(f"[hdri] {'added' if added else 'replaced'} {short_id} in registry")
    return record


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-id", required=True, help="Polyhaven asset id (e.g. cape_hill).")
    ap.add_argument("--resolution", default="1k", choices=["1k", "2k", "4k", "8k", "16k"])
    ap.add_argument("--format", default="hdr", choices=["hdr", "exr"])
    ap.add_argument("--style-tags", default="")
    args = ap.parse_args()
    tags = [t.strip() for t in args.style_tags.split(",") if t.strip()]
    forge(args.asset_id, args.resolution, args.format, style_tags=tags)
    return 0


if __name__ == "__main__":
    sys.exit(main())
