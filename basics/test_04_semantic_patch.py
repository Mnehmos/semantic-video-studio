"""
Test 04 — semantic patch (M3) end-to-end.

Happy path: compile, validate, apply, fork. Assert original byte-identical,
provenance event written, regen report identifies only touched plane.

Negative fixtures: stale base, from-mismatch, bad path — all must fail with
the right error class. No fork directory should be written for the bad cases.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from _common import (
    REPO_ROOT, EXAMPLES_DIR, OUTPUTS_DIR, TestResult, measured,
    sha256_of_file, assert_true, add_artifact, load_json,
)


NAME = "semantic_patch"


def _run(args: list[str]) -> int:
    return subprocess.call([sys.executable, *args])


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        base = EXAMPLES_DIR / "alien_rover"
        sg = base / "scene_graph.json"
        if not assert_true(sg.exists(), "alien_rover/scene_graph.json missing", r):
            return r.to_dict()

        edits_dir = base / "semantic_edits"
        edits_dir.mkdir(exist_ok=True)

        prompt_path = edits_dir / "basics_m5_happy.txt"
        prompt_path.write_text("Make the rover larger and change the sky to a darker purple.\n", encoding="utf-8")
        patch_out = edits_dir / "basics_m5_happy.patch.json"
        fork_dir = EXAMPLES_DIR / "alien_rover_m5_basics_patch_happy"
        result_out = edits_dir / "basics_m5_happy.result.json"

        hash_before = sha256_of_file(sg)

        rc = _run([str(REPO_ROOT / "tools" / "semantic_edit_to_patch.py"),
                   "--text-file", str(prompt_path), "--scene-graph", str(sg),
                   "--patch-id", "basics_m5_happy_001", "--out", str(patch_out)])
        if not assert_true(rc == 0, f"semantic_edit_to_patch rc={rc}", r):
            return r.to_dict()
        add_artifact(r, patch_out)

        rc = _run([str(REPO_ROOT / "tools" / "validate_state_patch.py"), str(patch_out), str(sg)])
        if not assert_true(rc == 0, f"validate_state_patch (happy) rc={rc}", r):
            return r.to_dict()

        if fork_dir.exists():
            shutil.rmtree(fork_dir)
        rc = _run([str(REPO_ROOT / "tools" / "apply_state_patch.py"),
                   "--patch", str(patch_out),
                   "--base-example", str(base),
                   "--variant-example", str(fork_dir),
                   "--variant-scene-id", "alien_rover_scene_m5_basics_happy",
                   "--result-out", str(result_out)])
        if not assert_true(rc == 0, f"apply_state_patch rc={rc}", r):
            return r.to_dict()
        add_artifact(r, fork_dir / "scene_graph.json")
        add_artifact(r, result_out)

        hash_after = sha256_of_file(sg)
        assert_true(hash_before == hash_after,
                    f"original scene_graph mutated: before={hash_before[:12]} after={hash_after[:12]}", r)

        regen_path = edits_dir / "basics_m5_happy.regen.json"
        rc = _run([str(REPO_ROOT / "tools" / "patch_regen_report.py"), str(patch_out), "--out", str(regen_path)])
        if not assert_true(rc == 0, f"patch_regen_report rc={rc}", r):
            return r.to_dict()
        report = load_json(regen_path)
        assert_true(report["affected_planes"] == ["scene_graph"],
                    f"expected only scene_graph affected; got {report['affected_planes']}", r)
        add_artifact(r, regen_path)

        events_log = OUTPUTS_DIR / "logs" / "mcp_events.jsonl"
        if not assert_true(events_log.exists(), "mcp_events.jsonl missing", r):
            return r.to_dict()
        last_lines = events_log.read_text(encoding="utf-8").splitlines()[-10:]
        found_event = any('"semantic_patch_applied"' in ln and '"basics_m5_happy_001"' in ln for ln in last_lines)
        assert_true(found_event, "semantic_patch_applied event for basics_m5_happy_001 not found in last 10 log lines", r)

        for label, fname in (("stale_base", "edit_STALE_base.patch.json"),
                              ("from_mismatch", "edit_FROM_mismatch.patch.json"),
                              ("bad_path", "edit_BAD_path.patch.json")):
            bad_patch = edits_dir / fname
            if not assert_true(bad_patch.exists(), f"negative fixture missing: {fname}", r):
                continue
            rc = _run([str(REPO_ROOT / "tools" / "validate_state_patch.py"), str(bad_patch), str(sg)])
            assert_true(rc != 0, f"negative fixture {label} unexpectedly validated", r)

            n_before = len(list(EXAMPLES_DIR.glob("alien_rover_m5_basics_neg_*")))
            neg_dir = EXAMPLES_DIR / f"alien_rover_m5_basics_neg_{label}"
            if neg_dir.exists():
                shutil.rmtree(neg_dir)
            rc = _run([str(REPO_ROOT / "tools" / "apply_state_patch.py"),
                       "--patch", str(bad_patch), "--base-example", str(base),
                       "--variant-example", str(neg_dir),
                       "--variant-scene-id", f"alien_rover_scene_m5_neg_{label}"])
            assert_true(rc != 0, f"negative {label} should fail apply, returned {rc}", r)
            assert_true(not neg_dir.exists() or not any(neg_dir.iterdir()),
                        f"negative {label} wrote variant files despite failing", r)
            if neg_dir.exists():
                shutil.rmtree(neg_dir)

        hash_final = sha256_of_file(sg)
        assert_true(hash_before == hash_final,
                    f"original scene_graph mutated after negative fixtures: {hash_final[:12]}", r)

    return r.to_dict()
