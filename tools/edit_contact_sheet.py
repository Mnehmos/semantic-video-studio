"""
Human-readable edit timeline + JPG contact sheet for an edit plan.

Outputs:
  outputs/edit_reports/<sp_id>_edit_timeline.md      (markdown table of beats)
  outputs/contact_sheets/<sp_id>_edit_contact.jpg    (motion preview frames + per-beat captions)

Usage:
    python tools/edit_contact_sheet.py <example_dir>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_EDIT_REPORTS = REPO_ROOT / "outputs" / "edit_reports"
OUT_CONTACT = REPO_ROOT / "outputs" / "contact_sheets"

THUMB_WIDTH = 640
LABEL_HEIGHT = 32
PADDING = 12


def _font():
    try:
        return ImageFont.truetype("arial.ttf", 18)
    except OSError:
        return ImageFont.load_default()


def _render_markdown(edit_plan: dict, audio_cue_plan: dict) -> str:
    cues_by_id = {c["cue_id"]: c for c in audio_cue_plan["cues"]}
    lines = [
        f"# Edit Timeline — {edit_plan['edit_plan_id']}",
        "",
        f"- **Scene**: {edit_plan['scene_id']}",
        f"- **Duration**: {edit_plan['duration_seconds']}s @ {edit_plan['fps']} fps",
        f"- **Source shot plan**: `{edit_plan.get('source_shot_plan_id', '')}`",
        f"- **Source motion plan**: `{edit_plan.get('source_motion_plan_id', '')}`",
        f"- **Audio cue plan**: `{edit_plan.get('audio_cue_plan_id', '')}` ({len(audio_cue_plan['cues'])} cues)",
        "",
        "## Beats",
        "",
        "| Beat | Time | Purpose | Shot | Motions | Audio |",
        "|---|---:|---|---|---|---|",
    ]
    for b in edit_plan["beats"]:
        time_col = f"{b['start']:.2f}–{b['end']:.2f}s"
        motions = ", ".join(b.get("motion_ids", [])) or "—"
        cues = []
        for cid in b.get("audio_cues", []) or []:
            c = cues_by_id.get(cid)
            label = f"{cid} ({c['type'].split('.')[-1]})" if c else cid
            cues.append(label)
        cues_col = ", ".join(cues) or "—"
        lines.append(f"| `{b['beat_id']}` | {time_col} | `{b['purpose']}` | `{b.get('shot_id','—')}` | {motions} | {cues_col} |")

    lines += ["", "## Audio cues", "", "| Cue | Type | Time | Gain | Role |", "|---|---|---:|---:|---|"]
    for c in audio_cue_plan["cues"]:
        lines.append(f"| `{c['cue_id']}` | `{c['type']}` | {c['start']:.2f}+{c['duration']:.2f}s | {c['gain']} | {c.get('semantic_role','')} |")
    return "\n".join(lines) + "\n"


def build(example_dir: Path) -> dict:
    edit_plan      = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))
    audio_cue_plan = json.loads((example_dir / "audio_cue_plan.json").read_text(encoding="utf-8"))
    sp_id = edit_plan["scene_id"].rsplit("_scene", 1)[0]

    OUT_EDIT_REPORTS.mkdir(parents=True, exist_ok=True)
    OUT_CONTACT.mkdir(parents=True, exist_ok=True)
    md_path = OUT_EDIT_REPORTS / f"{sp_id}_edit_timeline.md"
    md_path.write_text(_render_markdown(edit_plan, audio_cue_plan), encoding="utf-8")

    motion_preview_report = REPO_ROOT / "outputs" / "manifests" / f"{sp_id}_motion_preview_report.json"
    images: list[tuple[str, Image.Image]] = []
    if motion_preview_report.exists():
        pr = json.loads(motion_preview_report.read_text(encoding="utf-8"))
        for f in pr["frames"]:
            p = REPO_ROOT / f["path"]
            if p.exists():
                img = Image.open(p).convert("RGB")
                ratio = img.height / img.width
                images.append((f"{f['label']} f{f['frame']}", img.resize((THUMB_WIDTH, int(THUMB_WIDTH * ratio)))))

    if not images:
        jpg_path = OUT_CONTACT / f"{sp_id}_edit_contact.jpg"
        Image.new("RGB", (THUMB_WIDTH, 200), (14, 14, 22)).save(jpg_path, "JPEG", quality=88)
        print(f"[edit-contact] (no motion frames) -> {jpg_path.relative_to(REPO_ROOT)}")
        return {"markdown": str(md_path.relative_to(REPO_ROOT)), "contact": str(jpg_path.relative_to(REPO_ROOT))}

    th = images[0][1].height
    total_w = THUMB_WIDTH * len(images) + PADDING * (len(images) + 1)
    total_h = LABEL_HEIGHT + th + LABEL_HEIGHT + PADDING * 3
    sheet = Image.new("RGB", (total_w, total_h), (10, 12, 22))
    draw = ImageDraw.Draw(sheet)
    font = _font()
    title = f"EDIT  |  {edit_plan['edit_plan_id']}  |  {edit_plan['duration_seconds']}s / {len(edit_plan['beats'])} beats / {len(audio_cue_plan['cues'])} cues"
    draw.text((PADDING, 6), title, fill=(220, 220, 235), font=font)
    for i, (label, thumb) in enumerate(images):
        x = PADDING + i * (THUMB_WIDTH + PADDING)
        y = LABEL_HEIGHT + PADDING
        sheet.paste(thumb, (x, y))
        draw.text((x, y + thumb.height + 4), label, fill=(220, 220, 230), font=font)

    jpg_path = OUT_CONTACT / f"{sp_id}_edit_contact.jpg"
    sheet.save(jpg_path, "JPEG", quality=88)
    print(f"[edit-contact] -> {md_path.relative_to(REPO_ROOT)} | {jpg_path.relative_to(REPO_ROOT)}")
    return {"markdown": str(md_path.relative_to(REPO_ROOT)), "contact": str(jpg_path.relative_to(REPO_ROOT))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    args = ap.parse_args()
    build(Path(args.example_dir).resolve())
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
