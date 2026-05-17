"""
Compare scene results in the latest suite report.

For each scene, show the resolved assets and which were reused vs newly
forged. Useful for verifying that prompt 001 reuses M6 backlot assets and
that prompts 002-005 forged what they needed without duplicating.

Usage:
    python tools/prompt_suite_compare.py
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT = REPO_ROOT / "outputs" / "prompt_suite" / "latest_suite_report.json"


def main() -> int:
    if not REPORT.exists():
        print(f"[compare] no report at {REPORT.relative_to(REPO_ROOT)}; run tools/run_prompt_suite.py first.")
        return 2
    r = json.loads(REPORT.read_text(encoding="utf-8"))
    print(f"Suite: {r['suite_id']}  status: {r['status']}  backlot {r['backlot_size_before']} -> {r['backlot_size_after']}")
    print()
    for s in r["scenes"]:
        print(f"[{s['prompt_id']}]")
        print(f"  state_pack: {s['state_pack_id']}")
        print(f"  reused : {', '.join(s['reused_asset_ids']) or '—'}")
        print(f"  forged : {', '.join(s['new_asset_ids']) or '—'}")
        print(f"  render : {s['render']} ({s['render_mode']}) -> {s.get('render_artifact','—')}")
        if s.get("errors"):
            print(f"  errors : {s['errors']}")
        print()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
