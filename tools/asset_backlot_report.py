"""
Backlot health report.

Summarizes:
  - total assets
  - by type, by interface, by status
  - capability coverage (capability -> [assets])
  - assets without previews
  - duplicate candidates (same type + same interfaces + same approved status)
  - assets failing interface validation

Outputs:
    outputs/manifests/asset_backlot_report.json
    outputs/manifests/asset_backlot_report.md
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry  # noqa: E402
from asset_validate_interface import validate_record  # noqa: E402


def build_report() -> dict:
    reg = load_registry()
    assets = reg["assets"]

    by_type = Counter(a["type"] for a in assets)
    by_status = Counter(a["status"] for a in assets)

    by_interface: Counter[str] = Counter()
    for a in assets:
        for i in a.get("interfaces", []):
            by_interface[i] += 1

    cap_coverage: dict[str, list[str]] = defaultdict(list)
    for a in assets:
        for c in a.get("capabilities", []):
            cap_coverage[c].append(a["asset_id"])

    missing_previews = [a["asset_id"] for a in assets if not a.get("paths", {}).get("preview")]

    dup_groups: dict[tuple, list[str]] = defaultdict(list)
    for a in assets:
        if a["status"] != "approved":
            continue
        key = (a["type"], tuple(sorted(a.get("interfaces", []))))
        dup_groups[key].append(a["asset_id"])
    duplicate_candidates = {f"{t}|{','.join(i)}": ids for (t, i), ids in dup_groups.items() if len(ids) > 1}

    failing_validation = []
    for a in assets:
        ok, errors = validate_record(a)
        if not ok:
            failing_validation.append({"asset_id": a["asset_id"], "errors": errors})

    return {
        "total_assets": len(assets),
        "by_type": dict(by_type),
        "by_interface": dict(by_interface),
        "by_status": dict(by_status),
        "capability_coverage": {k: sorted(v) for k, v in cap_coverage.items()},
        "missing_previews": sorted(missing_previews),
        "duplicate_candidates": duplicate_candidates,
        "failing_validation": failing_validation,
    }


def _render_md(r: dict) -> str:
    lines = [
        "# Asset Backlot Report",
        "",
        f"- **Total assets**: {r['total_assets']}",
        f"- **Missing previews**: {len(r['missing_previews'])}",
        f"- **Failing validation**: {len(r['failing_validation'])}",
        f"- **Duplicate candidate groups**: {len(r['duplicate_candidates'])}",
        "",
        "## By type",
        "",
    ]
    for t, n in sorted(r["by_type"].items()):
        lines.append(f"- {t}: {n}")
    lines += ["", "## By status", ""]
    for s, n in sorted(r["by_status"].items()):
        lines.append(f"- {s}: {n}")
    lines += ["", "## Capability coverage", ""]
    for cap, ids in sorted(r["capability_coverage"].items()):
        lines.append(f"- **{cap}** — {', '.join(ids)}")
    if r["duplicate_candidates"]:
        lines += ["", "## Duplicate candidates (same type + interface + approved)", ""]
        for key, ids in r["duplicate_candidates"].items():
            lines.append(f"- {key}: {ids}")
    if r["failing_validation"]:
        lines += ["", "## Failing validation", ""]
        for f in r["failing_validation"]:
            lines.append(f"- **{f['asset_id']}**")
            for e in f["errors"]:
                lines.append(f"    - {e}")
    if r["missing_previews"]:
        lines += ["", "## Missing previews", ""]
        for a in r["missing_previews"]:
            lines.append(f"- {a}")
    return "\n".join(lines) + "\n"


def main() -> int:
    out_json = REPO_ROOT / "outputs" / "manifests" / "asset_backlot_report.json"
    out_md   = REPO_ROOT / "outputs" / "manifests" / "asset_backlot_report.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)

    report = build_report()
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(_render_md(report), encoding="utf-8")

    print(f"[backlot] total={report['total_assets']} "
          f"missing_previews={len(report['missing_previews'])} "
          f"failing={len(report['failing_validation'])} "
          f"dup_candidates={len(report['duplicate_candidates'])}")
    print(f"[backlot] -> {out_json.relative_to(REPO_ROOT)}  |  {out_md.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
