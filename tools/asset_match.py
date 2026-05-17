"""
Scored deterministic asset matcher.

Score:
    +40   type match
    +25   interface match (per declared required interface)
    +20   each required capability present
    +10   each style tag overlap
    +5    status == approved
Penalty / reject:
    type mismatch              -> not a candidate
    missing required interface -> rejected
    missing required capability-> rejected
    status in {deprecated, failed} -> rejected

The matcher returns AssetMatchResult: matched (with selected_asset_id, score,
reasons) or needs_forge (no compatible candidate).

Usage:
    python tools/asset_match.py <asset_request.json> [--out <match_result.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry  # noqa: E402


def score_one(request: dict, asset: dict) -> tuple[int | None, list[str], str | None]:
    """Return (score, reasons, rejection_reason). Score is None if rejected."""
    reasons: list[str] = []

    if asset["type"] != request["type"]:
        return None, [], f"type mismatch: asset.type={asset['type']!r} request.type={request['type']!r}"
    score = 40
    reasons.append("type match")

    asset_ifaces = set(asset.get("interfaces", []))
    for req_iface in request.get("required_interfaces", []) or []:
        if req_iface not in asset_ifaces:
            return None, [], f"missing required interface: {req_iface}"
        score += 25
        reasons.append(f"interface {req_iface}")

    asset_caps = set(asset.get("capabilities", []))
    for req_cap in request.get("required_capabilities", []) or []:
        if req_cap not in asset_caps:
            return None, [], f"missing required capability: {req_cap}"
        score += 20
        reasons.append(f"capability {req_cap}")

    if asset.get("status") in ("deprecated", "failed", "candidate", "draft"):
        return None, [], f"status {asset['status']} not selectable (only `approved` assets may be auto-matched)"
    if asset.get("status") == "approved":
        score += 5
        reasons.append("status approved")

    overlap = set(request.get("style_tags", []) or []) & set(asset.get("style_tags", []) or [])
    if overlap:
        score += 10 * min(len(overlap), 3)
        reasons.append(f"style overlap {sorted(overlap)}")

    return score, reasons, None


def match(request: dict, registry: dict | None = None) -> dict:
    registry = registry or load_registry()
    best_score = -1
    best_asset = None
    best_reasons: list[str] = []
    candidates: list[dict] = []

    for asset in registry["assets"]:
        score, reasons, rej = score_one(request, asset)
        if score is None:
            candidates.append({"asset_id": asset["asset_id"], "score": 0, "rejected_reason": rej})
            continue
        candidates.append({"asset_id": asset["asset_id"], "score": score})
        if score > best_score:
            best_score, best_asset, best_reasons = score, asset, reasons

    if best_asset is None:
        return {
            "request_id": request["request_id"],
            "status": "needs_forge",
            "reason": "no approved asset satisfies type / interface / capability constraints",
            "candidates": candidates,
        }

    return {
        "request_id": request["request_id"],
        "status": "matched",
        "selected_asset_id": best_asset["asset_id"],
        "score": best_score,
        "reasons": best_reasons,
        "candidates": candidates,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("asset_request_json")
    ap.add_argument("--out")
    args = ap.parse_args()

    request = json.loads(Path(args.asset_request_json).read_text(encoding="utf-8"))
    result = match(request)
    print(json.dumps(result, indent=2))
    if args.out:
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
