"""
Partial-regeneration audit.

Loads two render manifests and diffs their `depends_on` entries by sha256.
For each input file, reports unchanged vs MODIFIED. Used to prove that a
mutation touched only the intended file(s) and that everything else was
byte-identical — the core partial-regen claim.

Usage:
    python tools/regen_report.py <baseline_manifest> <variant_manifest> [<variant_manifest> ...]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def load_manifest(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


STATE_BASENAMES = {"scene_graph.json", "timeline.json", "asset_manifest.json", "render_plan.json"}


def _key_for(path: str) -> str:
    """Bucket state files (which live inside per-example dirs) by basename so
    Test A's timeline.json compares against the baseline's timeline.json. Other
    paths (code, schemas) compare by full path."""
    parts = path.replace("\\", "/").split("/")
    if len(parts) >= 2 and parts[0] == "examples" and parts[-1] in STATE_BASENAMES:
        return f"state:{parts[-1]}"
    return f"path:{path}"


def index_by_key(deps: list[dict]) -> dict[str, dict]:
    return {_key_for(d["path"]): d for d in deps}


def diff(baseline: dict, variant: dict) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]], list[str], list[str]]:
    b = index_by_key(baseline["depends_on"])
    v = index_by_key(variant["depends_on"])
    common = sorted(set(b) & set(v))
    unchanged: list[tuple[str, str, str]] = []
    modified: list[tuple[str, str, str]] = []
    for k in common:
        bp, vp = b[k]["path"], v[k]["path"]
        if b[k]["sha256"] == v[k]["sha256"]:
            unchanged.append((k, bp, vp))
        else:
            modified.append((k, bp, vp))
    only_in_baseline = sorted(b[k]["path"] for k in (set(b) - set(v)))
    only_in_variant = sorted(v[k]["path"] for k in (set(v) - set(b)))
    return unchanged, modified, only_in_baseline, only_in_variant


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: regen_report.py <baseline_manifest> <variant_manifest> [...]", file=sys.stderr)
        return 2
    baseline_path = Path(sys.argv[1])
    baseline = load_manifest(baseline_path)
    print(f"Baseline: {baseline['render_id']}  ({baseline_path.name})")
    print()

    for variant_arg in sys.argv[2:]:
        variant_path = Path(variant_arg)
        variant = load_manifest(variant_path)
        unchanged, modified, only_b, only_v = diff(baseline, variant)

        print(f"---- VARIANT: {variant['render_id']}  ({variant_path.name}) ----")
        def _label(k: str, bp: str, vp: str) -> str:
            if k.startswith("state:"):
                kind = k.split(":", 1)[1].replace(".json", "")
                return f"{kind:<14}  baseline={bp}  variant={vp}"
            return k.split(":", 1)[1]

        if modified:
            print("  MODIFIED (sha256 differs):")
            for k, bp, vp in modified:
                print(f"    M  {_label(k, bp, vp)}")
        else:
            print("  MODIFIED: (none)")

        if only_v:
            print("  Only in variant:")
            for p in only_v:
                print(f"    +  {p}")
        if only_b:
            print("  Only in baseline:")
            for p in only_b:
                print(f"    -  {p}")

        print(f"  UNCHANGED ({len(unchanged)} bit-identical):")
        for k, bp, vp in unchanged:
            print(f"    =  {_label(k, bp, vp)}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
