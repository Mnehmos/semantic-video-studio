"""
Human-readable script timeline markdown for a script_plan + edit_plan.

Usage:
    python tools/script_contact_sheet.py <example_dir>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "outputs" / "script_reports"


def _render(script_plan: dict, edit_plan: dict, narration_plan: dict, caption_plan: dict) -> str:
    beat_by_id = {b["beat_id"]: b for b in edit_plan["beats"]}
    captions_by_line = {c.get("line_id"): c for c in caption_plan["captions"]}
    narration_by_line = {n["line_id"]: n for n in narration_plan["lines"]}

    lines = [
        f"# Script — {script_plan['script_plan_id']}",
        "",
        f"- **Scene**: {script_plan['scene_id']}",
        f"- **Edit plan**: `{script_plan.get('source_edit_plan_id','')}`",
        f"- **Duration**: {script_plan['duration_seconds']}s",
        f"- **Lines**: {len(script_plan['lines'])}",
        f"- **Narration model**: `{narration_plan.get('model','')}`  voice=`{narration_plan.get('default_voice','')}`",
        "",
        "## Lines",
        "",
        "| Line | Beat | t (s) | Voice | Caption | Text |",
        "|---|---|---:|---|---|---|",
    ]
    for ln in script_plan["lines"]:
        beat = beat_by_id.get(ln["beat_id"], {})
        nar = narration_by_line.get(ln["line_id"], {})
        cap = captions_by_line.get(ln["line_id"], {})
        t = f"{nar.get('start_seconds', beat.get('start','?'))}–{cap.get('end', beat.get('end','?'))}"
        voice = nar.get("voice", "—")
        cap_pos = (cap.get("layout") or {}).get("position", "—")
        text = ln["text"].replace("|", "\\|")
        lines.append(f"| `{ln['line_id']}` | `{ln['beat_id']}` | {t} | `{voice}` | `{cap_pos}` | {text} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    args = ap.parse_args()
    example_dir = Path(args.example_dir).resolve()
    script_plan    = json.loads((example_dir / "script_plan.json").read_text(encoding="utf-8"))
    edit_plan      = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))
    narration_plan = json.loads((example_dir / "narration_plan.json").read_text(encoding="utf-8"))
    caption_plan   = json.loads((example_dir / "caption_plan.json").read_text(encoding="utf-8"))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sp_id = script_plan["scene_id"].rsplit("_scene", 1)[0]
    out = OUT_DIR / f"{sp_id}_script_timeline.md"
    out.write_text(_render(script_plan, edit_plan, narration_plan, caption_plan), encoding="utf-8")
    print(f"[script-contact] -> {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
