"""
Query the asset registry.

Usage:
    python tools/asset_query.py --type vehicle.drone
    python tools/asset_query.py --capability orbit
    python tools/asset_query.py --style low_poly
    python tools/asset_query.py --interface vehicle.rover.v1
    python tools/asset_query.py --status approved
    python tools/asset_query.py --json     # emit JSON instead of human-readable
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry  # noqa: E402


def query(*, type: str | None = None, capability: str | None = None,
          style: str | None = None, interface: str | None = None,
          status: str | None = None) -> list[dict]:
    reg = load_registry()
    results = []
    for a in reg["assets"]:
        if type is not None and a["type"] != type:
            continue
        if capability is not None and capability not in a.get("capabilities", []):
            continue
        if style is not None and style not in a.get("style_tags", []):
            continue
        if interface is not None and interface not in a.get("interfaces", []):
            continue
        if status is not None and a.get("status") != status:
            continue
        results.append(a)
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--type")
    ap.add_argument("--capability")
    ap.add_argument("--style")
    ap.add_argument("--interface")
    ap.add_argument("--status")
    ap.add_argument("--json", action="store_true", help="Emit JSON list (full records).")
    args = ap.parse_args()

    matches = query(
        type=args.type, capability=args.capability,
        style=args.style, interface=args.interface, status=args.status,
    )

    if args.json:
        print(json.dumps(matches, indent=2))
        return 0

    if not matches:
        print("[asset-query] (no matches)")
        return 0
    for a in matches:
        print(f"  {a['asset_id']:<32} {a['type']:<28} v{a['version']:<3} {a['status']:<10} caps={','.join(a['capabilities'])} styles={','.join(a.get('style_tags', []))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
