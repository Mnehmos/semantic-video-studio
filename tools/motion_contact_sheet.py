"""
Compose a 3-frame motion contact sheet JPG from a motion preview report.

Usage:
    python tools/motion_contact_sheet.py <motion_preview_report.json>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "outputs" / "contact_sheets"

THUMB_WIDTH = 640
LABEL_HEIGHT = 32
PADDING = 12


def _font():
    try:
        return ImageFont.truetype("arial.ttf", 18)
    except OSError:
        return ImageFont.load_default()


def build(preview_report_path: Path, out_dir: Path) -> Path:
    report = json.loads(preview_report_path.read_text(encoding="utf-8"))
    frames = report["frames"]
    if not frames:
        raise SystemExit("[motion-contact] no frames")
    images = []
    for f in frames:
        p = REPO_ROOT / f["path"]
        img = Image.open(p).convert("RGB")
        ratio = img.height / img.width
        thumb = img.resize((THUMB_WIDTH, int(THUMB_WIDTH * ratio)))
        images.append((f["label"], thumb, f))

    th = images[0][1].height
    total_w = THUMB_WIDTH * 3 + PADDING * 4
    total_h = LABEL_HEIGHT + th + LABEL_HEIGHT + PADDING * 3
    sheet = Image.new("RGB", (total_w, total_h), (12, 14, 22))
    draw = ImageDraw.Draw(sheet)
    font = _font()
    title = f"MOTION  |  {report['state_pack_id']}  |  {report.get('motion_plan_id', '')}"
    draw.text((PADDING, 6), title, fill=(220, 220, 235), font=font)
    for i, (label, thumb, meta) in enumerate(images):
        x = PADDING + i * (THUMB_WIDTH + PADDING)
        y = LABEL_HEIGHT + PADDING
        sheet.paste(thumb, (x, y))
        caption = f"{label.upper()}  frame {meta['frame']}"
        draw.text((x, y + thumb.height + 4), caption, fill=(220, 220, 230), font=font)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{report['state_pack_id']}_motion_contact.jpg"
    sheet.save(out_path, "JPEG", quality=88)
    print(f"[motion-contact] -> {out_path.relative_to(REPO_ROOT)} ({out_path.stat().st_size // 1024} KB)")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("motion_preview_report_json")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = ap.parse_args()
    build(Path(args.motion_preview_report_json).resolve(), Path(args.out_dir).resolve())
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
