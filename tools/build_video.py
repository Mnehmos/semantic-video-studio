"""
Compile an example into a video.

End-to-end: validate state -> render via Blender -> write a provenance
manifest with dependency edges. The manifest enables future partial
regeneration: callers compare file hashes against `depends_on` to know
which step is stale.

Usage:
    python tools/build_video.py examples/alien_rover
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def find_blender() -> str:
    env = os.environ.get("SEMVID_BLENDER")
    if env and Path(env).exists():
        return env
    candidates = [
        r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.4\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.3\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    if shutil.which("blender"):
        return "blender"
    raise SystemExit("Blender not found. Set SEMVID_BLENDER env var to the blender.exe path.")


def find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and Path(p).exists():
            return p
    except ImportError:
        pass
    return shutil.which("ffmpeg")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def output_path_in_repo(raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        raise SystemExit(f"render_plan output.path must be relative: {raw_path}")
    resolved = (REPO_ROOT / path).resolve()
    try:
        resolved.relative_to(REPO_ROOT)
    except ValueError:
        raise SystemExit(f"render_plan output.path escapes repo: {raw_path}")
    return resolved


def run_validator(example_dir: Path) -> None:
    print(f"[build] Validating {example_dir.relative_to(REPO_ROOT)}")
    rc = subprocess.call([sys.executable, str(REPO_ROOT / "tools" / "validate_scene.py"), str(example_dir)])
    if rc != 0:
        raise SystemExit(f"Validation failed (rc={rc})")


def run_blender_render(example_dir: Path) -> None:
    blender = find_blender()
    script = REPO_ROOT / "blender" / "render_scene.py"
    env = os.environ.copy()
    ff = find_ffmpeg()
    if ff:
        env["SEMVID_FFMPEG"] = ff
        print(f"[build] ffmpeg: {ff}")
    else:
        print("[build] ffmpeg not found; relying on Blender's bundled FFMPEG (may be unavailable on some builds).")
    cmd = [blender, "--background", "--python", str(script), "--", str(example_dir.relative_to(REPO_ROOT))]
    print(f"[build] Launching Blender: {blender}")
    started = time.time()
    rc = subprocess.call(cmd, env=env)
    if rc != 0:
        raise SystemExit(f"Blender render failed (rc={rc})")
    print(f"[build] Render done in {time.time() - started:.1f}s")


def write_manifest(example_dir: Path) -> Path:
    render_plan = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    timeline = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))
    if timeline["fps"] != render_plan["fps"]:
        raise SystemExit(f"fps mismatch: timeline={timeline['fps']} render_plan={render_plan['fps']}")
    out_path = output_path_in_repo(render_plan["output"]["path"])
    if not out_path.exists():
        raise SystemExit(f"Expected output not produced: {out_path}")

    deps = [
        example_dir / "scene_graph.json",
        example_dir / "timeline.json",
        example_dir / "asset_manifest.json",
        example_dir / "render_plan.json",
        REPO_ROOT / "blender" / "render_scene.py",
        REPO_ROOT / "tools" / "validate_scene.py",
        REPO_ROOT / "tools" / "build_video.py",
    ]
    schemas_dir = REPO_ROOT / "schemas"
    deps += sorted(schemas_dir.glob("*.schema.json"))

    manifest = {
        "render_id": render_plan["render_id"],
        "example": str(example_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
        "rendered_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "depends_on": [
            {
                "path": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
                "sha256": sha256_of(p),
                "size_bytes": p.stat().st_size,
            }
            for p in deps if p.exists()
        ],
        "outputs": [
            {
                "path": str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "sha256": sha256_of(out_path),
                "size_bytes": out_path.stat().st_size,
            }
        ],
        "engine_request": render_plan["engine"],
        "resolution": render_plan["resolution"],
        "fps": render_plan["fps"],
    }

    manifest_dir = REPO_ROOT / "outputs" / "manifests"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{render_plan['render_id']}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[build] Manifest: {manifest_path.relative_to(REPO_ROOT)}")
    return manifest_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile an example into a video.")
    ap.add_argument("example_dir", help="Path to example directory (e.g. examples/alien_rover)")
    ap.add_argument("--skip-validate", action="store_true", help="Skip the dry-run validator gate.")
    ap.add_argument("--skip-render", action="store_true", help="Skip the Blender render (manifest still written if output exists).")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    if not example_dir.is_dir():
        print(f"Not a directory: {example_dir}", file=sys.stderr)
        return 2

    if not args.skip_validate:
        run_validator(example_dir)
    if not args.skip_render:
        run_blender_render(example_dir)
    manifest_path = write_manifest(example_dir)
    print(f"[build] OK -> {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
