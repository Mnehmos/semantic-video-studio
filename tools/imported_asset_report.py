"""
End-to-end import pipeline orchestrator.

Runs import_external_asset -> normalize_imported_asset -> validate_imported_asset
-> (if pass) register in the registry as `candidate`. Optionally promotes to
`approved` if --promote is set. Writes a single AssetImportReport.

Usage:
    python tools/imported_asset_report.py --raw <path> --asset-id <id> --type structure.castle_tower [--name "Imported castle tower"] [--style-tags low_poly,sci_fi] [--license unknown] [--promote]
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

from asset_registry import load_registry, save_registry, upsert  # noqa: E402
from asset_validate_interface import validate_record  # noqa: E402
from infer_asset_interface import infer  # noqa: E402
from mcp_event_log import log_event  # noqa: E402
from import_external_asset import stage as stage_raw  # noqa: E402
from normalize_imported_asset import normalize as run_normalize  # noqa: E402
from validate_imported_asset import validate as run_validate  # noqa: E402


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def build_record(asset_id: str, name: str, type_str: str, normalized: dict,
                 style_tags: list[str], description: str, status: str) -> dict:
    iface_info = infer(type_str)
    return {
        "asset_id": asset_id,
        "name": name,
        "type": type_str,
        "version": 1,
        "status": status,
        "source_method": "external_mesh",
        "generator": "load_normalized_blend",
        "style_tags": sorted({*(style_tags or []), "imported"}),
        "description": description or name,
        "interfaces": iface_info["interfaces"],
        "capabilities": iface_info["capabilities"],
        "dimensions": normalized["dimensions"],
        "anchors": normalized["anchors"],
        "orientation": normalized.get("orientation", {"forward_axis": "+Y", "up_axis": "+Z"}),
        "paths": {
            "raw":              normalized["raw_path"],
            "normalized_blend": normalized["normalized_blend"],
            "preview":          normalized["preview"],
        },
        "source": normalized.get("source") or {"provider": "manual_import"},
        "normalization": {
            "origin_set":        normalized["normalization"]["origin_set"],
            "scale_applied":     normalized["normalization"]["scale_applied"],
            "bounds_computed":   normalized["normalization"]["bounds_computed"],
            "materials_checked": normalized["normalization"]["materials_checked"],
            "preview_rendered":  normalized["normalization"]["preview_rendered"],
        },
        "provenance": {
            "created_by":   "imported_asset_report",
            "created_from": normalized["source"].get("source_url") or normalized["raw_path"],
            "created_at":   _now(),
        },
    }


def run(args: argparse.Namespace) -> dict:
    raw_path = Path(args.raw).resolve()
    asset_id = args.asset_id
    type_str = args.type
    name = args.name or asset_id
    description = args.description or f"Imported asset {asset_id} of type {type_str}."
    style_tags = [t.strip() for t in (args.style_tags or "").split(",") if t.strip()]

    report = {"asset_id": asset_id, "status": "pass",
              "stages": {"import": {}, "normalize": {}, "validate": {}, "register": {}},
              "checked_at_utc": _now(), "warnings": [], "errors": []}

    try:
        stage_raw(raw_path, asset_id, args.provider, args.license, args.source_url, args.external_id)
        report["stages"]["import"] = {"status": "pass"}
    except SystemExit as e:
        msg = str(e)
        err_class = "OTHER"
        if "unsupported format" in msg or "Unsupported format" in msg:
            err_class = "UNSUPPORTED_FORMAT"
        elif "raw path missing" in msg or "RAW_PATH_MISSING" in msg:
            err_class = "RAW_PATH_MISSING"
        report["stages"]["import"] = {"status": "fail", "detail": msg, "error_class": err_class}
        report["status"] = "fail"; report["errors"].append(msg)
        return report

    try:
        normalized = run_normalize(asset_id)
        report["stages"]["normalize"] = {"status": "pass"}
    except SystemExit as e:
        msg = str(e)
        err_class = "OTHER"
        for token in ("UNSUPPORTED_FORMAT", "DIMENSIONS_ZERO", "DIMENSIONS_MISSING", "NORMALIZED_MISSING"):
            if token in msg:
                err_class = token
                break
        report["stages"]["normalize"] = {"status": "fail", "detail": msg, "error_class": err_class}
        report["status"] = "fail"; report["errors"].append(msg)
        return report

    iface_info = infer(type_str)
    vrep = run_validate(asset_id, type_str, iface_info["interfaces"], iface_info["capabilities"])
    report["stages"]["validate"] = vrep["stages"]["validate"]
    if vrep["status"] != "pass":
        report["status"] = "fail"
        report["errors"].extend(vrep["errors"])
        report["registered_as"] = "failed"
        return report

    initial_status = "approved" if args.promote else "candidate"
    record = build_record(asset_id, name, type_str, normalized, style_tags, description, initial_status)

    ok, errors = validate_record(record)
    if not ok:
        report["stages"]["register"] = {"status": "fail", "detail": "record failed schema validation",
                                        "error_class": "OTHER"}
        report["status"] = "fail"
        report["errors"].extend(errors)
        report["registered_as"] = "failed"
        return report

    reg = load_registry()
    added = upsert(reg, record)
    save_registry(reg)
    report["stages"]["register"] = {"status": "pass", "detail": ("added" if added else "replaced") + f" as {initial_status}"}
    report["registered_as"] = initial_status

    log_event("external_asset_registered", actor="imported_asset_report",
              asset_id=asset_id, type=type_str, status=initial_status,
              source_method="external_mesh")

    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--asset-id", required=True)
    ap.add_argument("--type", required=True)
    ap.add_argument("--name")
    ap.add_argument("--description")
    ap.add_argument("--style-tags")
    ap.add_argument("--provider", default="manual_import",
                    choices=["manual_import", "external_mesh", "hyper3d_rodin", "sketchfab", "polyhaven_model"])
    ap.add_argument("--license", default="unknown")
    ap.add_argument("--source-url", default=None)
    ap.add_argument("--external-id", default=None)
    ap.add_argument("--promote", action="store_true",
                    help="Register as `approved` instead of the default `candidate` (skip the manual review gate).")
    ap.add_argument("--out")
    args = ap.parse_args()

    report = run(args)
    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "imported_asset_reports" / f"{args.asset_id}.import_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    summary = (f"[import-report] {args.asset_id}: status={report['status']} "
               f"registered_as={report.get('registered_as', '—')} errors={len(report['errors'])} -> "
               f"{out.relative_to(REPO_ROOT)}")
    print(summary)
    for e in report["errors"][:5]:
        print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
