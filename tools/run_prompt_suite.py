"""
Run a prompt suite end-to-end.

For each prompt: compile → validate → render (mp4|preview|skip). Tracks
asset reuse vs forge against the live registry, writes a structured JSON +
Markdown report, and logs prompt_suite_* provenance events.

Usage:
    python tools/run_prompt_suite.py
    python tools/run_prompt_suite.py --render-modes 001=mp4 002=preview 003=preview 004=preview 005=mp4
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry  # noqa: E402
from mcp_event_log import log_event  # noqa: E402

DEFAULT_PROMPT_DIR = REPO_ROOT / "examples" / "prompt_suite" / "prompts"
RESULTS_DIR        = REPO_ROOT / "examples" / "prompt_suite" / "results"
SUITE_REPORT_DIR   = REPO_ROOT / "outputs" / "prompt_suite"


def _run(args: list[str]) -> int:
    return subprocess.call([sys.executable, *args])


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _registry_size() -> int:
    return len(load_registry().get("assets", []))


def _registry_asset_ids() -> set[str]:
    return {a["asset_id"] for a in load_registry().get("assets", [])}


def run_prompt(prompt_path: Path, prompt_id: str, render_mode: str, suite_id: str) -> dict:
    scene_dir = RESULTS_DIR / prompt_id
    scene_dir.mkdir(parents=True, exist_ok=True)
    state_pack_id = f"state_pack_{prompt_id}"

    scene_result = {
        "prompt_id": prompt_id,
        "state_pack_id": state_pack_id,
        "render_mode": render_mode,
        "compile": "fail",
        "validate": "skip",
        "render": "skip",
        "assets_requested": 0,
        "assets_reused": 0,
        "assets_forged": 0,
        "new_asset_ids": [],
        "reused_asset_ids": [],
        "errors": [],
    }

    ids_before = _registry_asset_ids()

    rc = _run([
        str(REPO_ROOT / "tools" / "compile_prompt.py"),
        "--text-file", str(prompt_path),
        "--state-pack-id", state_pack_id,
        "--example-dir", str(scene_dir),
    ])
    if rc != 0:
        scene_result["errors"].append(f"compile rc={rc}")
        return scene_result
    scene_result["compile"] = "pass"

    state_pack_json = REPO_ROOT / "outputs" / "manifests" / f"{state_pack_id}.state_pack.json"
    state_pack = json.loads(state_pack_json.read_text(encoding="utf-8"))
    resolved = state_pack.get("resolved_assets", [])
    scene_result["assets_requested"] = len(resolved)
    ids_after = _registry_asset_ids()
    new_ids = sorted(ids_after - ids_before)
    used_ids = sorted({r["asset_id"] for r in resolved})
    forged_in_scene = [aid for aid in used_ids if aid in new_ids]
    reused_in_scene = [aid for aid in used_ids if aid not in new_ids]
    scene_result["new_asset_ids"] = forged_in_scene
    scene_result["reused_asset_ids"] = reused_in_scene
    scene_result["assets_forged"] = len(forged_in_scene)
    scene_result["assets_reused"] = len(reused_in_scene)

    rc = _run([str(REPO_ROOT / "tools" / "validate_state_pack.py"), str(state_pack_json)])
    scene_result["validate"] = "pass" if rc == 0 else "fail"
    if rc != 0:
        scene_result["errors"].append(f"validate rc={rc}")
        log_event("prompt_suite_scene_validated", suite_id=suite_id, prompt_id=prompt_id,
                  state_pack_id=state_pack_id, result="fail")
        return scene_result
    log_event("prompt_suite_scene_validated", suite_id=suite_id, prompt_id=prompt_id,
              state_pack_id=state_pack_id, result="pass",
              assets_reused=scene_result["assets_reused"], assets_forged=scene_result["assets_forged"])

    if render_mode == "mp4":
        rc = _run([str(REPO_ROOT / "tools" / "build_video.py"), str(scene_dir)])
        if rc == 0:
            scene_result["render"] = "pass"
            scene_result["render_artifact"] = f"outputs/videos/{state_pack_id}.mp4"
            log_event("prompt_suite_scene_rendered", suite_id=suite_id, prompt_id=prompt_id,
                      state_pack_id=state_pack_id, render_mode="mp4", result="pass",
                      output_path=scene_result["render_artifact"])
        else:
            scene_result["render"] = "fail"
            scene_result["errors"].append(f"render mp4 rc={rc}")
            log_event("prompt_suite_scene_rendered", suite_id=suite_id, prompt_id=prompt_id,
                      state_pack_id=state_pack_id, render_mode="mp4", result="fail")
    elif render_mode == "preview":
        out_png = REPO_ROOT / "outputs" / "previews" / f"{state_pack_id}_preview.png"
        rc = _run([str(REPO_ROOT / "tools" / "render_preview.py"),
                   str(scene_dir), "--out", str(out_png)])
        if rc == 0:
            scene_result["render"] = "pass"
            scene_result["render_artifact"] = str(out_png.relative_to(REPO_ROOT)).replace("\\", "/")
            log_event("prompt_suite_scene_rendered", suite_id=suite_id, prompt_id=prompt_id,
                      state_pack_id=state_pack_id, render_mode="preview", result="pass",
                      output_path=scene_result["render_artifact"])
        else:
            scene_result["render"] = "fail"
            scene_result["errors"].append(f"render preview rc={rc}")
            log_event("prompt_suite_scene_rendered", suite_id=suite_id, prompt_id=prompt_id,
                      state_pack_id=state_pack_id, render_mode="preview", result="fail")
    else:
        scene_result["render"] = "skip"

    return scene_result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-dir", default=str(DEFAULT_PROMPT_DIR))
    ap.add_argument("--render-modes", nargs="*", default=[],
                    help="Per-prompt overrides like 001=mp4 002=preview. Default: first and last as mp4, others as preview.")
    args = ap.parse_args()

    prompt_dir = Path(args.prompt_dir).resolve()
    prompts = sorted(prompt_dir.glob("*.txt"))
    if not prompts:
        print(f"[suite] no prompts found in {prompt_dir}", file=sys.stderr)
        return 2

    mode_overrides = {}
    for spec in args.render_modes:
        if "=" not in spec:
            continue
        k, v = spec.split("=", 1)
        mode_overrides[k] = v

    suite_id = "svs_m7_suite"
    started_t = time.time()
    started_at = _now()
    backlot_size_before = _registry_size()
    log_event("prompt_suite_started", suite_id=suite_id, prompt_count=len(prompts),
              backlot_size_before=backlot_size_before)

    scenes: list[dict] = []
    for i, p in enumerate(prompts):
        prompt_id = p.stem
        default_mode = "mp4" if (i == 0 or i == len(prompts) - 1) else "preview"
        render_mode = mode_overrides.get(prompt_id[:3], default_mode)
        print(f"\n=== [{prompt_id}] mode={render_mode} ===")
        scene = run_prompt(p, prompt_id, render_mode, suite_id)
        scenes.append(scene)
        log_event("prompt_suite_prompt_compiled", suite_id=suite_id, prompt_id=prompt_id,
                  state_pack_id=scene["state_pack_id"], compile=scene["compile"],
                  validate=scene["validate"], render=scene["render"])

    ended_t = time.time()
    ended_at = _now()
    backlot_size_after = _registry_size()

    totals = {
        "prompts": len(scenes),
        "compiled": sum(1 for s in scenes if s["compile"] == "pass"),
        "validated": sum(1 for s in scenes if s["validate"] == "pass"),
        "rendered_mp4": sum(1 for s in scenes if s["render_mode"] == "mp4" and s["render"] == "pass"),
        "rendered_preview": sum(1 for s in scenes if s["render_mode"] == "preview" and s["render"] == "pass"),
        "skipped": sum(1 for s in scenes if s["render"] == "skip"),
        "failures": sum(1 for s in scenes if "fail" in (s["compile"], s["validate"], s["render"])),
        "assets_reused": sum(s["assets_reused"] for s in scenes),
        "assets_forged": sum(s["assets_forged"] for s in scenes),
    }
    status = "pass" if totals["failures"] == 0 else "fail"

    report = {
        "suite_id": suite_id,
        "status": status,
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_seconds": round(ended_t - started_t, 3),
        "backlot_size_before": backlot_size_before,
        "backlot_size_after": backlot_size_after,
        "totals": totals,
        "scenes": scenes,
    }

    SUITE_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (SUITE_REPORT_DIR / "latest_suite_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (SUITE_REPORT_DIR / "latest_suite_report.md").write_text(_render_md(report), encoding="utf-8")

    log_event("prompt_suite_completed", suite_id=suite_id, status=status,
              backlot_size_before=backlot_size_before, backlot_size_after=backlot_size_after,
              totals=totals)

    print()
    print(f"SUITE {status.upper()} — compiled {totals['compiled']}/{totals['prompts']}, "
          f"validated {totals['validated']}, mp4 {totals['rendered_mp4']}, preview {totals['rendered_preview']}, "
          f"reused {totals['assets_reused']}, forged {totals['assets_forged']}")
    print(f"backlot {backlot_size_before} -> {backlot_size_after}")
    print(f"Reports: outputs/prompt_suite/latest_suite_report.{{json,md}}")
    return 0 if status == "pass" else 1


def _render_md(r: dict) -> str:
    lines = [
        "# Prompt Suite Report",
        f"- **Suite**: {r['suite_id']}",
        f"- **Status**: **{r['status'].upper()}**",
        f"- **Duration**: {r['duration_seconds']}s",
        f"- **Backlot**: {r['backlot_size_before']} → {r['backlot_size_after']} assets",
        "",
        "## Totals",
        "",
    ]
    for k, v in r["totals"].items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Scenes", "", "| ID | compile | validate | render | reused | forged | new |", "|---|---|---|---|---:|---:|---|"]
    for s in r["scenes"]:
        lines.append(f"| {s['prompt_id']} | {s['compile']} | {s['validate']} | {s['render']} | {s['assets_reused']} | {s['assets_forged']} | {', '.join(s['new_asset_ids']) or '—'} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
