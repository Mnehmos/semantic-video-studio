"""
Report writers for the basics gate.

JSON: machine-readable, matches the M5 spec shape.
Markdown: human-readable summary table + per-test details.
"""

from __future__ import annotations

import json
from pathlib import Path

from _common import REPO_ROOT, OUTPUTS_DIR


def write_reports(results: list[dict], started_at: str, ended_at: str,
                  duration_seconds: float, opts: dict, status: str) -> tuple[Path, Path]:
    out_dir = OUTPUTS_DIR / "basics"
    out_dir.mkdir(parents=True, exist_ok=True)

    report = {
        "suite": "svs_basics",
        "status": status,
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_seconds": round(duration_seconds, 3),
        "opts": opts,
        "tests": results,
        "failures": [
            {"test": r["name"], "reason": r["failure_reason"]}
            for r in results if r["status"] == "fail"
        ],
        "skipped": [
            {"test": r["name"], "reason": r["skipped_reason"]}
            for r in results if r["status"] == "skip"
        ],
    }

    json_path = out_dir / "latest_report.json"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    md_path = out_dir / "latest_report.md"
    md_path.write_text(_render_markdown(report), encoding="utf-8")

    return json_path, md_path


def _badge(status: str) -> str:
    return {"pass": "[PASS]", "fail": "[FAIL]", "skip": "[SKIP]"}.get(status, f"[{status.upper()}]")


def _render_markdown(report: dict) -> str:
    lines = [
        "# SVS Basics Gate",
        "",
        f"- **Suite**: `{report['suite']}`",
        f"- **Status**: **{report['status'].upper()}**",
        f"- **Started**: {report['started_at']}",
        f"- **Ended**:   {report['ended_at']}",
        f"- **Duration**: {report['duration_seconds']}s",
        f"- **Options**: `{report['opts']}`",
        "",
        "## Summary",
        "",
        "| Test | Status | Assertions | Duration | Artifacts |",
        "|---|---|---:|---:|---:|",
    ]
    for t in report["tests"]:
        lines.append(f"| {t['name']} | {_badge(t['status'])} | {t['assertions']} | {t['duration_seconds']}s | {len(t['artifacts'])} |")
    lines.append("")

    if report["failures"]:
        lines.append("## Failures")
        lines.append("")
        for f in report["failures"]:
            lines.append(f"- **{f['test']}** — {f['reason']}")
        lines.append("")

    if report["skipped"]:
        lines.append("## Skipped")
        lines.append("")
        for s in report["skipped"]:
            lines.append(f"- **{s['test']}** — {s['reason']}")
        lines.append("")

    lines.append("## Per-test detail")
    lines.append("")
    for t in report["tests"]:
        lines.append(f"### {t['name']} — {_badge(t['status'])}")
        lines.append("")
        if t.get("notes"):
            for n in t["notes"]:
                lines.append(f"- {n}")
            lines.append("")
        if t["artifacts"]:
            lines.append("Artifacts:")
            for a in t["artifacts"]:
                lines.append(f"- `{a}`")
            lines.append("")
        if t["status"] == "fail":
            lines.append(f"**Failure reason**: {t['failure_reason']}")
            lines.append("")
        if t["status"] == "skip":
            lines.append(f"**Skipped**: {t['skipped_reason']}")
            lines.append("")
    return "\n".join(lines) + "\n"
