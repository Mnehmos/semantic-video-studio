"""
Test 06 — negative fixtures.

Each fixture in fixtures/bad/ encodes one specific failure mode. The basics
test runs the appropriate validator against each and asserts:
  - the validator returns non-zero
  - the failure message contains the expected error class token
  - no variant directory was written by the negative apply attempts
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _common import (
    REPO_ROOT, FIXTURES_BAD, EXAMPLES_DIR, TestResult, measured, assert_true, add_artifact,
)


NAME = "negative_fixtures"


def _run_capture(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    return proc.returncode, (proc.stdout + "\n" + proc.stderr)


def _run_mutated_alien_rover(mutator) -> tuple[int, str]:
    src = EXAMPLES_DIR / "alien_rover"
    state_files = ("scene_graph.json", "timeline.json", "asset_manifest.json", "render_plan.json")
    with tempfile.TemporaryDirectory() as td_name:
        td = Path(td_name)
        for fname in state_files:
            shutil.copy2(src / fname, td / fname)
        mutator(td)
        return _run_capture([str(REPO_ROOT / "tools" / "validate_scene.py"), str(td)])


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        if not assert_true(FIXTURES_BAD.is_dir(), f"fixtures/bad/ missing", r):
            return r.to_dict()

        cases = [
            # (fixture_subdir, validator, args_builder, expected_token_in_output)
            ("missing_asset_reference",
                ["tools/validate_scene.py", str(FIXTURES_BAD / "missing_asset_reference")],
                "asset_that_does_not_exist_999"),
            ("unknown_timeline_action",
                ["tools/validate_scene.py", str(FIXTURES_BAD / "unknown_timeline_action")],
                "this.action.is.not.implemented"),
            ("invalid_render_plan",
                ["tools/validate_scene.py", str(FIXTURES_BAD / "invalid_render_plan")],
                "TOTALLY_MADE_UP_ENGINE"),
            ("missing_required_anchor",
                ["tools/validate_scene.py", str(FIXTURES_BAD / "missing_required_anchor")],
                "should be non-empty"),
            ("stale_patch",
                ["tools/validate_state_patch.py",
                 str(FIXTURES_BAD / "stale_patch" / "patch.json"),
                 str(FIXTURES_BAD / "stale_patch" / "scene_graph.json")],
                "stale_base"),
            ("from_mismatch_patch",
                ["tools/validate_state_patch.py",
                 str(FIXTURES_BAD / "from_mismatch_patch" / "patch.json"),
                 str(FIXTURES_BAD / "from_mismatch_patch" / "scene_graph.json")],
                "from_mismatch"),
        ]

        for label, raw_args, expected_token in cases:
            args = [str((REPO_ROOT / raw_args[0]).resolve())] + raw_args[1:]
            rc, out = _run_capture(args)
            assert_true(rc != 0, f"{label}: validator exited 0 (expected nonzero)", r)
            assert_true(expected_token in out,
                        f"{label}: expected token {expected_token!r} not in validator output", r)
            add_artifact(r, FIXTURES_BAD / label)

        def duplicate_object_id(td: Path) -> None:
            p = td / "scene_graph.json"
            sg = json.loads(p.read_text(encoding="utf-8"))
            sg["objects"].append(dict(sg["objects"][1]))
            p.write_text(json.dumps(sg), encoding="utf-8")

        def overlapping_beats(td: Path) -> None:
            p = td / "timeline.json"
            tl = json.loads(p.read_text(encoding="utf-8"))
            tl["beats"][0]["end"] = 4.5
            p.write_text(json.dumps(tl), encoding="utf-8")

        def missing_parent(td: Path) -> None:
            p = td / "scene_graph.json"
            sg = json.loads(p.read_text(encoding="utf-8"))
            sg["objects"][1]["parent_id"] = "missing_parent_999"
            p.write_text(json.dumps(sg), encoding="utf-8")

        def fps_mismatch(td: Path) -> None:
            p = td / "render_plan.json"
            rp = json.loads(p.read_text(encoding="utf-8"))
            rp["fps"] = 1
            p.write_text(json.dumps(rp), encoding="utf-8")

        def output_traversal(td: Path) -> None:
            p = td / "render_plan.json"
            rp = json.loads(p.read_text(encoding="utf-8"))
            rp["output"]["path"] = "../svs_outside_repo_probe.mp4"
            p.write_text(json.dumps(rp), encoding="utf-8")

        dynamic_cases = [
            ("duplicate_object_id", duplicate_object_id, "duplicate_object_id"),
            ("overlapping_beats", overlapping_beats, "timeline overlap"),
            ("missing_parent", missing_parent, "unknown parent_id"),
            ("fps_mismatch", fps_mismatch, "fps mismatch"),
            ("output_traversal", output_traversal, "must be relative and stay inside repo"),
        ]
        for label, mutator, expected_token in dynamic_cases:
            rc, out = _run_mutated_alien_rover(mutator)
            assert_true(rc != 0, f"{label}: validator exited 0 (expected nonzero)", r)
            assert_true(expected_token in out,
                        f"{label}: expected token {expected_token!r} not in validator output", r)

        with tempfile.TemporaryDirectory() as td_name:
            td = Path(td_name)
            patch = json.loads((EXAMPLES_DIR / "alien_rover" / "semantic_edits" / "edit_001.patch.json").read_text(encoding="utf-8"))
            patch["operations"][0]["op"] = "add"
            patch_path = td / "unsupported_op.patch.json"
            patch_path.write_text(json.dumps(patch), encoding="utf-8")
            rc, out = _run_capture([
                str(REPO_ROOT / "tools" / "validate_state_patch.py"),
                str(patch_path),
                str(EXAMPLES_DIR / "alien_rover" / "scene_graph.json"),
            ])
            assert_true(rc != 0, f"unsupported_patch_op: validator exited 0 (expected nonzero)", r)
            assert_true("schema_violation" in out,
                        "unsupported_patch_op: expected schema_violation in validator output", r)

        for label in ("stale_patch", "from_mismatch_patch"):
            neg_dir = EXAMPLES_DIR / f"neg_fixture_apply_{label}"
            if neg_dir.exists():
                shutil.rmtree(neg_dir)
            patch_arg = str(FIXTURES_BAD / label / "patch.json")
            rc, _ = _run_capture([
                str(REPO_ROOT / "tools" / "apply_state_patch.py"),
                "--patch", patch_arg,
                "--base-example", str(EXAMPLES_DIR / "alien_rover"),
                "--variant-example", str(neg_dir),
                "--variant-scene-id", f"neg_fixture_{label}",
            ])
            assert_true(rc != 0, f"apply should fail on {label}: rc={rc}", r)
            assert_true(not neg_dir.exists() or not any(neg_dir.iterdir()),
                        f"apply of {label} wrote variant files despite failing", r)
            if neg_dir.exists():
                shutil.rmtree(neg_dir)

        asset_cases = [
            ("asset_missing_anchor",     "should be non-empty"),
            ("asset_missing_capability", "missing_required_capability"),
            ("asset_wrong_interface",    "interface_mismatch"),
        ]
        for label, expected_token in asset_cases:
            record_path = FIXTURES_BAD / label / "asset_record.json"
            if not assert_true(record_path.exists(), f"missing fixture: {label}/asset_record.json", r):
                continue
            rc, out = _run_capture([
                str(REPO_ROOT / "tools" / "asset_validate_interface.py"),
                str(record_path),
            ])
            assert_true(rc != 0, f"{label}: validator exited 0 (expected nonzero)", r)
            assert_true(expected_token in out,
                        f"{label}: expected token {expected_token!r} not in output", r)
            add_artifact(r, record_path)

        try:
            import json as _json
            from asset_match import match as _asset_match
            dep_dir = FIXTURES_BAD / "asset_deprecated_selected"
            fixture_registry = _json.loads((dep_dir / "registry.json").read_text(encoding="utf-8"))
            fixture_request = _json.loads((dep_dir / "request.json").read_text(encoding="utf-8"))
            result = _asset_match(fixture_request, fixture_registry)
            assert_true(result["status"] == "needs_forge",
                        f"asset_deprecated_selected: matcher returned {result['status']!r} on registry containing only a deprecated asset (expected needs_forge)", r)
            add_artifact(r, dep_dir)
        except Exception as e:
            r.status = "fail"
            r.failure_reason = f"asset_deprecated_selected: harness error: {e}"

    return r.to_dict()
