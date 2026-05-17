"""
Compose a 3-frame contact sheet JPG from a scene's start/mid/end preview PNGs.

Reads the preview_report.json, lays out the three frames horizontally with
labels and minimal metadata, and writes a JPG to outputs/contact_sheets/.

Usage:
    python tools/preview_contact_sheet.py <preview_report.json>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "outputs" / "contact_sheets"

THUMB_WIDTH = 640
LABEL_HEIGHT = 32
PADDING = 12


def _font() -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("arial.ttf", 18)
    except OSError:
        return ImageFont.load_default()


def build_contact_sheet(preview_report_path: Path, out_dir: Path) -> Path:
    report = json.loads(preview_report_path.read_text(encoding="utf-8"))
    frames = report["frames"]
    if not frames:
        raise SystemExit("[contact] preview report has no frames")

    images: list[tuple[str, Image.Image, dict]] = []
    for f in frames:
        p = REPO_ROOT / f["path"]
        if not p.exists():
            raise SystemExit(f"[contact] missing preview frame: {p}")
        img = Image.open(p).convert("RGB")
        w_h_ratio = img.height / img.width
        thumb = img.resize((THUMB_WIDTH, int(THUMB_WIDTH * w_h_ratio)))
        images.append((f["label"], thumb, f))

    thumb_h = images[0][1].height
    total_w = THUMB_WIDTH * 3 + PADDING * 4
    total_h = LABEL_HEIGHT + thumb_h + LABEL_HEIGHT + PADDING * 3
    sheet = Image.new("RGB", (total_w, total_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = _font()

    title = f"{report['state_pack_id']}  |  {report['shot_plan_id']}  |  {report['render_plan_applied']['resolution'][0]}x{report['render_plan_applied']['resolution'][1]}"
    draw.text((PADDING, 6), title, fill=(200, 200, 220), font=font)

    for i, (label, thumb, meta) in enumerate(images):
        x = PADDING + i * (THUMB_WIDTH + PADDING)
        y = LABEL_HEIGHT + PADDING
        sheet.paste(thumb, (x, y))
        caption = f"{label.upper()}  frame {meta['frame']}  t={meta['t_seconds']:.2f}s  shot={meta['shot_id']} ({meta['shot_type']})"
        draw.text((x, y + thumb.height + 4), caption, fill=(220, 220, 230), font=font)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{report['state_pack_id']}_contact.jpg"
    sheet.save(out_path, "JPEG", quality=88)

    report["contact_sheet"] = str(out_path.relative_to(REPO_ROOT)).replace("\\", "/")
    preview_report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"[contact] -> {out_path.relative_to(REPO_ROOT)} ({out_path.stat().st_size // 1024} KB)")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("preview_report_json")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = ap.parse_args()
    build_contact_sheet(Path(args.preview_report_json).resolve(), Path(args.out_dir).resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
