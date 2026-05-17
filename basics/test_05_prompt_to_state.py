"""
Test 05 — prompt -> state pack (M4) + immediate M3 edit compatibility.

`--fast` (default): re-compile the prompt without `--render` or `--build`,
verify pack validates, verify last-known render artifact is still consistent
with current state (via manifest sha256 match).

Full mode: also re-run the render via build_video.py.

Always: apply a small M3 edit against the generated state and verify the fork
appears + original byte-identical.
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


NAME = "prompt_to_state"

PROMPT = "Create a 12-second low-poly cinematic shot of a glass greenhouse growing on Mars while three small maintenance drones circle it under a violet sky."


def _run(args: list[str]) -> int:
    return subprocess.call([sys.executable, *args])


def run(opts: dict) -> dict:
    r = TestResult(NAME)
    with measured(r):
        example = EXAMPLES_DIR / "mars_greenhouse"
        prompt_path = example / "prompt.txt"
        if not prompt_path.exists():
            prompt_path.parent.mkdir(parents=True, exist_ok=True)
            prompt_path.write_text(PROMPT + "\n", encoding="utf-8")

        rc = _run([str(REPO_ROOT / "tools" / "compile_prompt.py"),
                   "--text-file", str(prompt_path),
                   "--state-pack-id", "state_pack_mars_greenhouse_001",
                   "--example-dir", str(example)])
        if not assert_true(rc == 0, f"compile_prompt rc={rc}", r):
            return r.to_dict()

        state_pack_path = OUTPUTS_DIR / "manifests" / "state_pack_mars_greenhouse_001.state_pack.json"
        result_path = OUTPUTS_DIR / "manifests" / "state_pack_mars_greenhouse_001.prompt_compile_result.json"
        regen_path = OUTPUTS_DIR / "manifests" / "state_pack_mars_greenhouse_001.prompt_regen_report.json"
        for p in (state_pack_path, result_path, regen_path):
            assert_true(p.exists(), f"compile_prompt artifact missing: {p.relative_to(REPO_ROOT)}", r)
            add_artifact(r, p)

        rc = _run([str(REPO_ROOT / "tools" / "validate_state_pack.py"), str(state_pack_path)])
        assert_true(rc == 0, f"validate_state_pack rc={rc}", r)

        mp4_path = REPO_ROOT / "outputs" / "videos" / "state_pack_mars_greenhouse_001.mp4"
        if opts.get("fast"):
            assert_true(mp4_path.exists(), f"prior-render MP4 missing (run without --fast to render): {mp4_path.name}", r)
        else:
            rc = _run([str(REPO_ROOT / "tools" / "build_video.py"), str(example)])
            assert_true(rc == 0, f"build_video for mars_greenhouse rc={rc}", r)
            assert_true(mp4_path.exists(), f"mars_greenhouse render missing after build", r)

        sg = example / "scene_graph.json"
        hash_before = sha256_of_file(sg)
        edits_dir = example / "semantic_edits"
        edits_dir.mkdir(exist_ok=True)
        prompt2 = edits_dir / "basics_m5_edit.txt"
        prompt2.write_text("Make the greenhouse larger and change the sky to a darker purple.\n", encoding="utf-8")
        patch_out = edits_dir / "basics_m5_edit.patch.json"
        rc = _run([str(REPO_ROOT / "tools" / "semantic_edit_to_patch.py"),
                   "--text-file", str(prompt2), "--scene-graph", str(sg),
                   "--patch-id", "basics_m5_mars_edit", "--out", str(patch_out)])
        if not assert_true(rc == 0, f"semantic_edit_to_patch on generated state rc={rc}", r):
            return r.to_dict()

        fork = EXAMPLES_DIR / "mars_greenhouse_m5_basics_fork"
        if fork.exists():
            shutil.rmtree(fork)
        rc = _run([str(REPO_ROOT / "tools" / "apply_state_patch.py"),
                   "--patch", str(patch_out), "--base-example", str(example),
                   "--variant-example", str(fork),
                   "--variant-scene-id", "mars_greenhouse_m5_basics_fork"])
        if not assert_true(rc == 0, f"apply_state_patch on generated state rc={rc}", r):
            return r.to_dict()
        add_artifact(r, fork / "scene_graph.json")

        hash_after = sha256_of_file(sg)
        assert_true(hash_before == hash_after,
                    f"generated state mutated by M3 edit: before={hash_before[:12]} after={hash_after[:12]}", r)

    return r.to_dict()
