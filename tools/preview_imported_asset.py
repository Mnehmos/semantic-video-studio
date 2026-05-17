"""
Re-render the preview PNG for an imported asset.

The normalize step already writes a preview, so this tool is mostly for
re-rendering after edits or for fixtures. Uses the existing normalize Blender
script (same camera + lights + bounds fit). For M11 acceptance the preview
must show the whole asset (not crops) and be > 2 KB.

Usage:
    python tools/preview_imported_asset.py --asset-id <id>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from mcp_event_log import log_event  # noqa: E402


def _find_blender() -> str:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    for c in (r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
              r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe"):
        if Path(c).exists():
            return c
    return shutil.which("blender") or "blender"


def re_preview(asset_id: str) -> Path:
    norm_p = REPO_ROOT / "outputs" / "manifests" / f"{asset_id}.normalized.json"
    if not norm_p.exists():
        raise SystemExit(f"[preview] no normalized record for {asset_id}")
    norm = json.loads(norm_p.read_text(encoding="utf-8"))

    raw_path = REPO_ROOT / norm["raw_path"]
    preview_out = REPO_ROOT / norm["preview"]
    normalized_blend = REPO_ROOT / norm["normalized_blend"]

    blender = _find_blender()
    script = REPO_ROOT / "blender" / "normalize_imported_asset.py"
    cmd = [blender, "--background", "--python", str(script), "--",
           str(raw_path), asset_id, str(normalized_blend), str(preview_out)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout); print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"[preview] Blender failed rc={proc.returncode}")

    if not preview_out.exists() or preview_out.stat().st_size < 2 * 1024:
        raise SystemExit(f"[preview] result PNG too small or missing: {preview_out}")

    log_event("external_asset_preview_rendered", actor="preview_imported_asset",
              asset_id=asset_id, preview=str(preview_out.relative_to(REPO_ROOT)).replace("\\", "/"),
              size_bytes=preview_out.stat().st_size)
    print(f"[preview] {asset_id} -> {preview_out.relative_to(REPO_ROOT)} ({preview_out.stat().st_size // 1024} KB)")
    return preview_out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-id", required=True)
    args = ap.parse_args()
    re_preview(args.asset_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
