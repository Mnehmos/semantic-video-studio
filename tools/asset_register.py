"""
Add (or replace) an asset record in the registry.

Use this for manually-authored asset records or for promoting forged drafts
to approved status. The record is validated before being upserted; failure
short-circuits without touching the registry.

Usage:
    python tools/asset_register.py <asset_record.json>
    python tools/asset_register.py <asset_record.json> --status approved
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry, save_registry, upsert  # noqa: E402
from asset_validate_interface import validate_record  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("asset_record_json")
    ap.add_argument("--status", choices=["approved", "draft", "deprecated", "failed"])
    args = ap.parse_args()

    record = json.loads(Path(args.asset_record_json).read_text(encoding="utf-8"))
    if args.status:
        record["status"] = args.status

    ok, errors = validate_record(record)
    if not ok:
        print(f"[register] FAIL — record did not validate:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        log_event("asset_validation_failed", actor="asset_register",
                  asset_id=record.get("asset_id", "?"), errors=errors[:5])
        return 1

    reg = load_registry()
    added = upsert(reg, record)
    save_registry(reg)
    print(f"[register] {'added' if added else 'replaced'} {record['asset_id']} (status={record['status']})")
    log_event("asset_registered", actor="asset_register",
              asset_id=record["asset_id"], type=record["type"], status=record["status"],
              source_method=record["source_method"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
