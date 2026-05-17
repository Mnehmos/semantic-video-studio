"""
Test 02 — plane regeneration independence.

For each M1 variant (timeline-only / asset-only / render-plan-only), assert
that the *intended* file's sha256 differs from baseline AND the *unchanged*
files' sha256s are bit-identical. Pure hashing — no Blender required.
"""

from __future__ import annotations

from pathlib import Path

from _common import (
    EXAMPLES_DIR, TestResult, measured, sha256_of_file, assert_true, add_artifact,
)


NAME = "plane_regen"

BASE = "alien_rover"
VARIANTS = {
    "alien_rover_v002_timeline": {"changed": "timeline.json",       "unchanged": ["scene_graph.json", "asset_manifest.json"]},
    "alien_rover_v002_asset":    {"changed": "asset_manifest.json", "unchanged": ["scene_graph.json", "timeline.json"]},
    "alien_rover_v002_render":   {"changed": "render_plan.json",    "unchanged": ["scene_graph.json", "timeline.json", "asset_manifest.json"]},
}


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        base_dir = EXAMPLES_DIR / BASE
        if not assert_true(base_dir.is_dir(), f"baseline example missing: {BASE}", r):
            return r.to_dict()

        for variant_name, expectation in VARIANTS.items():
            v_dir = EXAMPLES_DIR / variant_name
            if not assert_true(v_dir.is_dir(), f"variant missing: {variant_name}", r):
                continue

            changed_fname = expectation["changed"]
            base_changed = sha256_of_file(base_dir / changed_fname)
            var_changed  = sha256_of_file(v_dir / changed_fname)
            assert_true(base_changed != var_changed,
                        f"{variant_name}: {changed_fname} should differ from baseline, but hash matches", r)

            for u in expectation["unchanged"]:
                base_u = sha256_of_file(base_dir / u)
                var_u  = sha256_of_file(v_dir / u)
                assert_true(base_u == var_u,
                            f"{variant_name}: {u} should be byte-identical to baseline, but hash differs ({base_u[:12]} vs {var_u[:12]})", r)

            add_artifact(r, v_dir)

        r.notes.append(f"variants checked: {sorted(VARIANTS)}")
    return r.to_dict()
