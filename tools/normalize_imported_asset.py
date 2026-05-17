"""
Host-side orchestrator for the headless Blender normalizer.

Reads the staged raw import (assets/imports/raw/<asset_id>.<ext>), spawns
Blender --background --python blender/normalize_imported_asset.py with the
asset id and output paths, parses the NORMALIZE_RESULT JSON from stdout,
writes outputs/manifests/<asset_id>.normalized.json, and logs the
external_asset_normalized + external_asset_preview_rendered events.

Usage:
    python tools/normalize_imported_asset.py --asset-id <id>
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

from mcp_event_log import log_event  # noqa: E402


NORMALIZED_DIR = REPO_ROOT / "assets" / "imports" / "normalized"
PREVIEW_DIR = REPO_ROOT / "assets" / "previews" / "imported"


def _find_blender() -> str:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    for c in (r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
              r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe"):
        if Path(c).exists():
            return c
    which = shutil.which("blender")
    if which:
        return which
    raise SystemExit("[normalize] Blender not found (set SEMVID_BLENDER)")


def normalize(asset_id: str) -> dict:
    raw_import_path = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.raw_import.json"
    if not raw_import_path.exists():
        raise SystemExit(f"[normalize] raw_import_result missing: {raw_import_path}. Run tools/import_external_asset.py first.")
    raw_import = json.loads(raw_import_path.read_text(encoding="utf-8"))
    raw_path = REPO_ROOT / raw_import["raw_path"]
    if not raw_path.exists():
        raise SystemExit(f"[normalize] RAW_PATH_MISSING: {raw_path}")

    normalized_blend = NORMALIZED_DIR / f"{asset_id}.blend"
    preview_png = PREVIEW_DIR / f"{asset_id}.png"
    NORMALIZED_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    blender = _find_blender()
    script = REPO_ROOT / "blender" / "normalize_imported_asset.py"
    cmd = [blender, "--background", "--python", str(script), "--",
           str(raw_path), asset_id, str(normalized_blend), str(preview_png)]

    print(f"[normalize] launching Blender headless for {asset_id}")
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.time() - started

    out = proc.stdout + "\n" + proc.stderr
    if proc.returncode != 0:
        # Parse known error tokens for typed dispatch.
        err_class = "OTHER"
        for token in ("RAW_PATH_MISSING", "UNSUPPORTED_FORMAT", "DIMENSIONS_MISSING", "DIMENSIONS_ZERO"):
            if token in out:
                err_class = token
                break
        print(out)
        raise SystemExit(f"[normalize] FAIL ({err_class}) rc={proc.returncode}")

    payload = None
    for ln in out.splitlines():
        if ln.startswith("NORMALIZE_RESULT:"):
            payload = json.loads(ln.split(":", 1)[1].strip())
            break
    if payload is None:
        print(out)
        raise SystemExit("[normalize] no NORMALIZE_RESULT in Blender output")

    payload["normalized_blend"] = str(Path(payload["normalized_blend"]).resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    payload["preview"] = str(Path(payload["preview"]).resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    payload["raw_path"] = raw_import["raw_path"]
    payload["normalization"]["normalized_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    payload["source"] = raw_import["source"]

    out_path = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.normalized.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    log_event("external_asset_normalized", actor="normalize_imported_asset",
              asset_id=asset_id,
              mesh_count=payload["normalization"]["mesh_count"],
              dimensions=payload["dimensions"],
              elapsed_seconds=round(elapsed, 2))
    log_event("external_asset_preview_rendered", actor="normalize_imported_asset",
              asset_id=asset_id, preview=payload["preview"])

    print(f"[normalize] OK in {elapsed:.1f}s -> {out_path.relative_to(REPO_ROOT)}")
    return payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-id", required=True)
    args = ap.parse_args()
    normalize(args.asset_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
