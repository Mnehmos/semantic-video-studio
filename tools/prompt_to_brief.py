"""
Compile a natural-language prompt into a typed ProductionBrief.

For M4 this is a deterministic rule-based parser over a small but recognizable
grammar — enough to demonstrate prompt -> brief without an LLM in the loop.
The brief shape is exactly what an LLM-backed compiler would produce; that swap
is a future internal refactor and doesn't change brief_to_state_pack.

Recognized phrasings (case-insensitive):
  - "<N>-second"                     -> duration_seconds (N can be digits or word number)
  - "low-poly"                       -> style.visual_style = "low_poly"
  - "cinematic"                      -> style.mood = "cinematic"
  - "glass greenhouse"               -> entity {type: structure.greenhouse, hero}
  - "growing" near greenhouse        -> motion grow t=1..min(end-2, 8)
  - "(N) small maintenance drone(s)" -> entity {type: vehicle.drone, count: N, supporting}
  - "Mars"                           -> entity {type: environment.terrain, environment}
  - "circle"/"circling" near drones  -> motion circle for full duration
  - "violet sky"                     -> entity sky atmosphere + palette tag
  - "shot of <X>" + grow motion      -> camera_intent = "slow push-in toward <X>"

Usage:
    python tools/prompt_to_brief.py \\
        --text "Create a 12-second low-poly ..." \\
        --brief-id brief_mars_greenhouse_001 \\
        --out examples/mars_greenhouse/production_brief.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "sixty": 60,
}


def _parse_int(token: str) -> int | None:
    if token is None:
        return None
    token = token.lower().strip()
    if token in WORD_NUMBERS:
        return WORD_NUMBERS[token]
    try:
        return int(token)
    except ValueError:
        return None


def _hash_prompt(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def compile_brief(prompt: str, brief_id: str) -> dict:
    text = prompt.strip()
    text_low = text.lower()
    entities: list[dict] = []
    motion: list[dict] = []
    palette: list[str] = []
    style: dict = {}

    duration: float | None = None
    m = re.search(r"(\b\d+\b|\b[a-z]+\b)\s*-?\s*second", text_low)
    if m:
        n = _parse_int(m.group(1))
        if n is not None:
            duration = float(n)
    if duration is None:
        raise SystemExit("[brief] No duration recognized. Expected '<N>-second' or '<word>-second'.")

    if "low-poly" in text_low or "low poly" in text_low:
        style["visual_style"] = "low_poly"
    if "cinematic" in text_low:
        style["mood"] = "cinematic"

    greenhouse_present = "greenhouse" in text_low
    if greenhouse_present:
        entities.append({
            "entity_id": "greenhouse_001",
            "type": "structure.greenhouse",
            "description": ("glass greenhouse" if "glass greenhouse" in text_low else "greenhouse"),
            "role": "hero_object",
        })
        if "glass" in text_low:
            palette.append("glass cyan")

    rover_present = "rover" in text_low
    if rover_present:
        entities.append({
            "entity_id": "rover_001",
            "type": "vehicle.rover",
            "description": "exploration rover",
            "role": "hero_object" if not greenhouse_present else "supporting_actor",
        })

    monolith_present = "monolith" in text_low
    if monolith_present:
        entities.append({
            "entity_id": "monolith_001",
            "type": "structure.monolith",
            "description": ("black monolith" if "black monolith" in text_low else "monolith"),
            "role": "supporting_actor",
        })

    submersible_match = re.search(r"(\b\d+\b|\b[a-z]+\b)\s+submersible\s+drones?", text_low)
    if submersible_match:
        n = _parse_int(submersible_match.group(1)) or 1
        entities.append({
            "entity_id": "submersible_drone_001",
            "type": "vehicle.submersible_drone",
            "description": "submersible drone",
            "role": "supporting_actor",
            "count": n,
        })
        drone_match = None
    else:
        drone_match = re.search(r"(\b\d+\b|\b[a-z]+\b)\s+(?:small\s+)?(?:maintenance\s+)?drones?", text_low)
        if drone_match:
            n = _parse_int(drone_match.group(1)) or 1
            entities.append({
                "entity_id": "drone_001",
                "type": "vehicle.drone",
                "description": "small maintenance drone",
                "role": "supporting_actor",
                "count": n,
            })

    crystal_forest_present = "crystal forest" in text_low
    if crystal_forest_present:
        entities.append({
            "entity_id": "crystal_forest_001",
            "type": "environment.crystal_forest",
            "description": ("glowing crystal forest" if "glowing" in text_low else "crystal forest"),
            "role": "hero_object",
        })
        palette.append("crystal cyan")

    alien_moon_present = "alien moon" in text_low or (("moon" in text_low) and ("blue" in text_low or "alien" in text_low))
    if alien_moon_present:
        entities.append({
            "entity_id": "alien_moon_001",
            "type": "celestial.moon",
            "description": "blue alien moon" if "blue" in text_low else "alien moon",
            "role": "atmosphere",
        })

    station_present = ("orbital station" in text_low) or ("space station" in text_low)
    if station_present:
        entities.append({
            "entity_id": "orbital_station_001",
            "type": "structure.orbital_station",
            "description": "orbital station",
            "role": "hero_object",
        })

    panel_match = re.search(r"(?:(\b\d+\b|\b[a-z]+\b)\s+)?solar\s+panels?", text_low)
    if panel_match:
        n = _parse_int(panel_match.group(1)) if panel_match.group(1) else 2
        entities.append({
            "entity_id": "solar_panel_001",
            "type": "component.solar_panel",
            "description": "solar panel",
            "role": "supporting_actor",
            "count": max(1, n or 2),
        })

    red_planet_present = "red planet" in text_low or (("planet" in text_low) and ("red" in text_low))
    if red_planet_present:
        entities.append({
            "entity_id": "red_planet_001",
            "type": "celestial.planet",
            "description": "red planet",
            "role": "environment",
        })

    research_base_present = "research base" in text_low or ("research" in text_low and ("base" in text_low or "dome" in text_low))
    if research_base_present:
        entities.append({
            "entity_id": "research_base_001",
            "type": "structure.research_base",
            "description": "underwater research base" if "underwater" in text_low else "research base",
            "role": "hero_object",
        })
        if "underwater" in text_low:
            palette.append("deep blue")

    castle_present = "floating castle" in text_low or (("castle" in text_low) and ("floating" in text_low))
    if castle_present:
        entities.append({
            "entity_id": "floating_castle_001",
            "type": "structure.floating_castle",
            "description": "floating castle",
            "role": "hero_object",
        })

    storm_present = ("storm cloud" in text_low) or ("storm clouds" in text_low) or ("storm" in text_low and "cloud" in text_low)
    if storm_present:
        entities.append({
            "entity_id": "storm_clouds_001",
            "type": "environment.storm_clouds",
            "description": "storm clouds",
            "role": "environment",
        })

    lightning_present = "lightning" in text_low
    if lightning_present:
        entities.append({
            "entity_id": "lightning_001",
            "type": "effect.lightning",
            "description": "lightning bolt",
            "role": "atmosphere",
        })

    if "mars" in text_low or "martian" in text_low:
        entities.append({
            "entity_id": "mars_terrain_001",
            "type": "environment.terrain",
            "description": "rust-colored Martian ground",
            "role": "environment",
        })
        palette.append("rust red")

    if "violet sky" in text_low or ("violet" in text_low and "sky" in text_low):
        entities.append({
            "entity_id": "sky_violet_001",
            "type": "environment.sky",
            "description": "violet sky / atmosphere",
            "role": "atmosphere",
        })
        palette.append("violet sky")
    elif "sky" in text_low:
        entities.append({
            "entity_id": "sky_001",
            "type": "environment.sky",
            "description": "sky / atmosphere",
            "role": "atmosphere",
        })

    if greenhouse_present and ("growing" in text_low or "grows" in text_low or "grow " in text_low):
        end_growth = min(duration - 2.0, 8.0) if duration > 3 else duration * 0.8
        motion.append({
            "subject": "greenhouse_001",
            "action": "grow",
            "start": 1.0,
            "end": round(end_growth, 3),
        })

    if rover_present and ("driv" in text_low or "moves" in text_low or "moving" in text_low):
        motion.append({
            "subject": "rover_001",
            "action": "translate",
            "start": 0.0,
            "end": duration,
        })

    if drone_match and ("circle" in text_low or "circling" in text_low or "orbit" in text_low):
        motion.append({
            "subject": "drone_001",
            "action": "circle",
            "start": 0.0,
            "end": duration,
        })

    if submersible_match and ("circle" in text_low or "circling" in text_low or "orbit" in text_low):
        motion.append({
            "subject": "submersible_drone_001",
            "action": "circle",
            "start": 0.0,
            "end": duration,
        })

    if crystal_forest_present and ("growing" in text_low or "grows" in text_low or "grow " in text_low):
        motion.append({
            "subject": "crystal_forest_001", "action": "grow",
            "start": 1.0, "end": round(min(duration - 2.0, 8.0), 3) if duration > 3 else duration * 0.8,
        })

    if station_present and ("rotat" in text_low or "spinning" in text_low):
        motion.append({
            "subject": "orbital_station_001", "action": "rotate_loop",
            "start": 0.0, "end": duration,
        })

    if "solar_panel_001" in {e["entity_id"] for e in entities} and ("unfold" in text_low or "deploy" in text_low):
        motion.append({
            "subject": "solar_panel_001", "action": "unfold",
            "start": 2.0, "end": round(min(duration - 1.0, 6.0), 3),
        })

    if research_base_present and ("puls" in text_low or "blink" in text_low):
        motion.append({
            "subject": "research_base_001", "action": "pulse",
            "start": 0.0, "end": duration,
        })

    if castle_present and ("floating" in text_low or "drift" in text_low):
        motion.append({
            "subject": "floating_castle_001", "action": "float",
            "start": 0.0, "end": duration,
        })

    if lightning_present and ("flash" in text_low or "strike" in text_low):
        motion.append({
            "subject": "lightning_001", "action": "flash",
            "start": 0.0, "end": duration,
        })

    camera_intent = ""
    shot_match = re.search(r"shot of (?:a |an |the )?(\w+(?:\s\w+)?)", text_low)
    if shot_match:
        hero = shot_match.group(1).strip()
        if hero.endswith(" growing") or hero.endswith(" driving"):
            hero = hero.rsplit(" ", 1)[0]
        camera_intent = f"slow push-in toward {hero}"
    elif greenhouse_present:
        camera_intent = "slow push-in toward greenhouse"
    elif rover_present:
        camera_intent = "slow push-in toward rover"

    if not entities:
        raise SystemExit("[brief] No entities recognized. Expected at least one nameable subject.")

    if palette:
        style["palette"] = palette

    brief = {
        "brief_id": brief_id,
        "source_prompt": prompt.strip(),
        "source_prompt_hash": _hash_prompt(prompt.strip()),
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_seconds": duration,
        "style": style,
        "entities": entities,
        "motion": motion,
        "camera_intent": camera_intent,
        "render": {"resolution": [960, 540], "fps": 24},
    }
    return brief


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--text-file")
    ap.add_argument("--brief-id", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    prompt = args.text if args.text else Path(args.text_file).read_text(encoding="utf-8-sig").strip()
    brief = compile_brief(prompt, args.brief_id)

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(brief, indent=2) + "\n", encoding="utf-8")
    print(f"[brief] {brief['brief_id']}: duration={brief['duration_seconds']}s, entities={len(brief['entities'])}, motion={len(brief['motion'])} -> {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
