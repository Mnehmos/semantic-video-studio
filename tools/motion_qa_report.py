"""
Verify per-motion evidence sampled at start/mid/end frames.

For each motion in the motion plan, checks that the relevant property
actually changed across the sampled frames:

  motion.orbit_showcase   -> object.location differs start vs mid (or mid vs end)
  motion.growth_reveal    -> object.scale differs start vs end
  motion.rotate_display   -> object.rotation differs start vs mid
  motion.unfold_reveal    -> object.rotation differs start vs end
  motion.float_drift      -> object.location[z] differs start vs mid
  effect.light_pulse      -> light.energy differs across frames
  effect.lightning_flash  -> light.energy differs (or material emission)
  effect.cloud_drift      -> object.location differs start vs end
  effect.dust_trail       -> material emission differs start vs end
  effect.energy_glow      -> material emission differs start vs end

Writes outputs/motion_reports/<state_pack_id>_motion_qa.json.

Usage:
    python tools/motion_qa_report.py <motion_preview_report.json> [--motion-plan <path>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

MIN_LOCATION_DELTA = 0.05
MIN_ROTATION_DELTA = 0.05
MIN_SCALE_DELTA    = 0.05
MIN_ENERGY_DELTA   = 5.0
MIN_EMISSION_DELTA = 0.1


def _diff_vec(a, b) -> float:
    return max(abs(float(a[i]) - float(b[i])) for i in range(3))


def _samples(frames: list[dict], target: str, kind: str):
    out = []
    for f in frames:
        state = f["state"]
        if kind == "object":
            obj = state["objects"].get(target)
            out.append(obj)
        elif kind == "light":
            light = state["lights"].get(target)
            out.append(light)
        elif kind == "emission":
            out.append(state["emissions"].get(target))
    return out


def _check_motion(motion: dict, frames: list[dict]) -> tuple[str, dict, str]:
    """Return (status, evidence, detail)."""
    t = motion["type"]
    target = motion["target_object_id"]

    if t in {"motion.orbit_showcase", "effect.cloud_drift", "motion.float_drift"}:
        targets = [target] + list((motion.get("params") or {}).get("extra_target_ids") or [])
        for tt in targets:
            samples = _samples(frames, tt, "object")
            if not all(samples):
                continue
            d_sm = _diff_vec(samples[0]["location"], samples[1]["location"])
            d_se = _diff_vec(samples[0]["location"], samples[-1]["location"])
            d_max = max(d_sm, d_se)
            if d_max >= MIN_LOCATION_DELTA:
                return ("pass",
                        {"target": tt, "start_location": samples[0]["location"],
                         "mid_location": samples[1]["location"], "end_location": samples[-1]["location"],
                         "max_delta": round(d_max, 4)}, "")
        return ("fail", {}, f"no orbital/drift movement detected on {targets}")

    if t == "motion.growth_reveal":
        samples = _samples(frames, target, "object")
        if not all(samples):
            return ("fail", {}, f"target {target} missing from frames")
        d = _diff_vec(samples[0]["scale"], samples[-1]["scale"])
        if d >= MIN_SCALE_DELTA:
            return ("pass",
                    {"start_scale": samples[0]["scale"], "end_scale": samples[-1]["scale"],
                     "scale_delta": round(d, 4)}, "")
        return ("fail", {"start_scale": samples[0]["scale"], "end_scale": samples[-1]["scale"]},
                "scale unchanged across timeline")

    if t in {"motion.rotate_display", "motion.unfold_reveal"}:
        samples = _samples(frames, target, "object")
        if not all(samples):
            return ("fail", {}, f"target {target} missing from frames")
        d = max(_diff_vec(samples[0]["rotation"], samples[1]["rotation"]),
                _diff_vec(samples[0]["rotation"], samples[-1]["rotation"]))
        if d >= MIN_ROTATION_DELTA:
            return ("pass",
                    {"start_rotation": samples[0]["rotation"], "end_rotation": samples[-1]["rotation"],
                     "rotation_delta": round(d, 4)}, "")
        return ("fail", {"start_rotation": samples[0]["rotation"], "end_rotation": samples[-1]["rotation"]},
                "rotation unchanged across timeline")

    if t in {"effect.light_pulse", "effect.lightning_flash"}:
        candidates = [target, "pulse_light", "flash_light"]
        seen = set()
        for tt in candidates:
            if tt in seen or tt is None:
                continue
            seen.add(tt)
            samples = _samples(frames, tt, "light")
            if not all(samples):
                continue
            energies = [s["energy"] for s in samples]
            d = max(energies) - min(energies)
            if d >= MIN_ENERGY_DELTA:
                return ("pass",
                        {"target_light": tt, "energies": energies, "brightness_delta": round(d, 4)}, "")
        if t == "effect.lightning_flash":
            emi = _samples(frames, target, "emission")
            if all(e is not None for e in emi):
                d = max(emi) - min(emi)
                if d >= MIN_EMISSION_DELTA:
                    return ("pass",
                            {"target_material": target, "emissions": emi, "emission_delta": round(d, 4)}, "")
        return ("fail", {}, f"no measurable light or emission change for {target}")

    if t in {"effect.dust_trail", "effect.energy_glow"}:
        emi = _samples(frames, target, "emission")
        if not all(e is not None for e in emi):
            return ("fail", {}, f"target {target} has no animated principled material")
        d = max(emi) - min(emi)
        if d >= MIN_EMISSION_DELTA:
            return ("pass", {"emissions": emi, "emission_delta": round(d, 4)}, "")
        return ("fail", {"emissions": emi}, "emission unchanged")

    return ("warn", {}, f"unknown motion type for QA: {t}")


def run_qa(preview_report: dict, motion_plan: dict) -> dict:
    frames = preview_report["frames"]
    checks: list[dict] = []
    errors: list[str] = []
    for m in motion_plan["motions"]:
        status, evidence, detail = _check_motion(m, frames)
        entry = {"motion_id": m["motion_id"], "type": m["type"], "status": status, "evidence": evidence}
        if detail:
            entry["detail"] = detail
            entry["error_class"] = "NO_CHANGE" if status == "fail" else "OTHER"
        checks.append(entry)
        if status == "fail":
            errors.append(f"{m['motion_id']} ({m['type']}): {detail}")

    return {
        "scene_id": preview_report["scene_id"],
        "motion_plan_id": preview_report.get("motion_plan_id", motion_plan["motion_plan_id"]),
        "preview_report": preview_report.get("__source_path__", ""),
        "status": "fail" if errors else "pass",
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "motions_checked": len(motion_plan["motions"]),
        "checks": checks,
        "errors": errors,
        "warnings": [],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("preview_report_json")
    ap.add_argument("--motion-plan")
    ap.add_argument("--out")
    args = ap.parse_args()

    pr_path = Path(args.preview_report_json).resolve()
    preview_report = json.loads(pr_path.read_text(encoding="utf-8"))
    preview_report["__source_path__"] = str(pr_path.relative_to(REPO_ROOT)).replace("\\", "/")

    if args.motion_plan:
        mp_path = Path(args.motion_plan).resolve()
    else:
        # find the example dir from state_pack
        sp = REPO_ROOT / "outputs" / "manifests" / f"{preview_report['state_pack_id']}.state_pack.json"
        sp_data = json.loads(sp.read_text(encoding="utf-8"))
        example_dir = (REPO_ROOT / sp_data["files"]["scene_graph"]).parent
        mp_path = example_dir / "motion_plan.json"
    motion_plan = json.loads(mp_path.read_text(encoding="utf-8"))

    report = run_qa(preview_report, motion_plan)
    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "motion_reports" / f"{preview_report['state_pack_id']}_motion_qa.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"[motion-qa] {report['scene_id']}: status={report['status']} motions={report['motions_checked']} errors={len(report['errors'])} -> {out.relative_to(REPO_ROOT)}")
    for e in report["errors"][:5]:
        print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
