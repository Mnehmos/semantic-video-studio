# Semantic Video Studio: A State-First Architecture for Controllable Cinematic Generation

**Project:** Semantic Video Studio (SVS)
**Author:** Mnehmos
**Status:** Working draft v1.0 — covers milestones M0 through M11
**Date:** 2026-05-16

---

## Abstract

End-to-end neural video generators (Sora-class, Veo-class) produce striking
frames but treat the artifact as the unit of work: a 6-second MP4 is an opaque,
non-editable, non-reusable byte stream. Re-rendering a 10-second clip "but with
the rover on the left" requires re-prompting and re-paying for the whole video.
Provenance is lost the moment the file is downloaded.

This paper describes **Semantic Video Studio (SVS)**, a control-first pipeline
that treats *structured cinematic state* as the unit of work and the rendered
MP4 as a downstream artifact. The system compiles a four-plane JSON state pack
(scene graph, asset manifest, timeline, render plan) into a deterministic
Blender render. Every render writes a provenance manifest with SHA-256 hashes
of every input it consumed, enabling partial regeneration: change only the
camera path, and only the timeline plane is re-baked.

We describe the architecture, the milestone-driven evolution (M0–M11), the
specific guarantees the system offers, and where the approach trades quality
for control.

---

## 1. Motivation

### 1.1 What end-to-end models give you, and what they take

End-to-end text-to-video models optimize for fidelity at a moment. They do
not optimize for any of the following:

- **Editability after the fact.** If the first take is right except for the
  camera angle, the second take is a fresh sampling, not an edit.
- **Reproducibility.** Two identical prompts produce two different videos.
- **Reuse.** A "rover" generated for clip A is not the same rover in clip B,
  even if the prompt asks for it.
- **Provenance.** No artifact records which prompt produced it, which version
  of the model rendered it, which assets fed in.
- **Partial regen.** Changing one thing means regenerating everything.
- **Composition.** You cannot snap a generated scene into a larger project
  the way you can with a clip exported from Blender, Unity, or After Effects.

For domains where the *story* of the artifact matters more than its
photoreal-ness — explainers, simulations, training, education, agent-directed
animation, branded repeatable media, technical visualization — these are not
nice-to-haves. They are the actual product.

### 1.2 Thesis

> Video should be compiled from durable cinematic state, not hallucinated as
> disposable pixels.

State-first is not a rejection of neural rendering. It is a relocation. The
neural component (when present) operates on individual *assets* inside a
controllable scene graph; the scene graph itself is JSON. The render is a
pure function of the state.

---

## 2. System Overview

SVS compiles a **production brief** (a structured intent file, optionally
derived from natural language) into a **state pack** (four JSON planes plus an
envelope), validates the pack against schemas and cross-file invariants, and
hands the validated pack to a headless Blender script that emits a PNG
sequence muxed to MP4 with ffmpeg.

### 2.1 The four planes

| Plane             | File                  | Role                                                  |
|-------------------|-----------------------|-------------------------------------------------------|
| Scene graph       | `scene_graph.json`    | Object IDs, transforms, cameras, lights, environment  |
| Asset manifest    | `asset_manifest.json` | Reusable typed assets with interfaces and anchors     |
| Timeline          | `timeline.json`       | Beats of typed actions over IDs                       |
| Render plan       | `render_plan.json`    | Engine, resolution, fps, sample count, output path    |

The scene graph references objects by `object_id`. Each object cites an
`asset_id` from the manifest. The timeline cites those `object_id` and
`camera_id` and `light_id` values directly — never geometry. The render plan
is independent and may be swapped without touching the other three.

This separation is load-bearing: two rovers with the same interface
(`vehicle.rover.v1`, capability `move.forward`, anchors `camera_focus` +
`front` + `ground_contact`) are interchangeable. The timeline does not need
to know which one is in the scene.

### 2.2 The compile path

```
production_brief.json
        │
        │  tools/brief_to_state_pack.py
        ▼
state_pack = { scene_graph, asset_manifest, timeline, render_plan }
        │
        │  tools/validate_scene.py            (dry-run gate)
        ▼
        │  blender/render_scene.py (headless)
        │   ├── reset scene
        │   ├── instantiate assets via GENERATORS[asset.generator](asset)
        │   ├── place objects, cameras, lights
        │   ├── bake timeline beats to keyframes
        │   └── render PNG sequence
        ▼
ffmpeg mux → outputs/videos/<name>.mp4
        │
        ▼
outputs/manifests/<render_id>.json   (sha256 of every input + every output)
```

Every box in that diagram is a separately testable Python tool. Every arrow
is a JSON state file on disk. There is no in-memory pipeline state that
escapes the file system.

---

## 3. Architectural Rules

Seven rules govern the entire codebase. They are not style preferences; the
basics gate (§7) enforces them.

1. **State before pixels.** No render path bypasses the four-plane state.
2. **The render script is an interpreter, not a scene.** Generators emit
   geometry only from manifest declarations.
3. **The timeline is typed.** Action types are enumerated. Adding a new one
   means: extend the schema, extend `apply_action()`, extend the validator —
   all three.
4. **The scene graph is the center.** Objects, cameras, and lights live
   there. Materials belong to the asset, not the scene.
5. **Asset interfaces must be stable.** Two assets are swappable iff they
   declare the same `capabilities` and `anchors`.
6. **Provenance is a dependency graph, not a log.** Every render writes a
   manifest with SHA-256 hashes of all inputs and outputs.
7. **The dry-run gate is required.** `validate_scene.py` must pass before
   any render. It catches structural mistakes before a 90-second EEVEE
   render does.

---

## 4. Milestone Trajectory

SVS was developed as an explicitly ordered sequence of milestones. Each
milestone closes one capability the next one depends on.

| ID  | Name                                  | What it locked in                                              |
|-----|---------------------------------------|----------------------------------------------------------------|
| M0  | Vertical slice                        | One prompt → one rendered MP4. Proof of render path.           |
| M1  | Schema + validator gate               | All four planes have JSON Schemas. Validator rejects junk.     |
| M2  | Live Blender round-trip               | MCP socket on 9876; inspect & drift-detect a running scene.    |
| M3  | Semantic edit compiler                | Typed patches with `base_scene_hash`; apply or refuse cleanly. |
| M4  | Prompt-to-state compiler              | NL prompt → ProductionBrief → state pack, fully deterministic. |
| M5  | Reliability harness (basics gate)     | Seven invariants the system must keep green forever.           |
| M6  | Asset forge / reusable backlot        | Registry of typed assets; matcher; forge fallback.             |
| M7  | Prompt diversity suite                | 5 distinct briefs through the full pipeline.                   |
| M8  | Preview fidelity + shot grammar       | Per-shot preview frames, shot grammar QA.                      |
| M9  | Motion / effect grammar               | Orbit, float, pulse, flash, lightning — typed motion actions.  |
| M10 | Audio / timing / edit plan            | Tone cues, narration, captions, edit reports.                  |
| M11 | External asset import / normalization | Imported meshes enter only through a normalization gate.       |

The basics gate (M5) is the keystone: it freezes the contract. Every later
milestone has to keep the gate green or it does not ship.

---

## 5. The Asset Backlot (M6)

End-to-end models cannot reuse. SVS can.

### 5.1 Records, requests, matches

The registry (`assets/registry/asset_registry.json`) holds typed
**AssetRecord** entries:

```json
{
  "asset_id": "rover_proxy_v002",
  "type": "vehicle.rover",
  "version": 2,
  "status": "approved",
  "interfaces": ["vehicle.rover.v1"],
  "capabilities": ["move.forward", "turn", "idle"],
  "anchors": {
    "camera_focus":   [0, 0, 0.6],
    "front":          [0, 1, 0.4],
    "ground_contact": [0, 0, 0]
  },
  "source_method": "procedural_blender",
  "generator": "primitive_rover_v002",
  "paths": { ... },
  "provenance": { "created_by": "...", "created_at": "..." }
}
```

A brief entity becomes an **AssetRequest** (type + required interfaces +
required capabilities + style tags). The matcher scores each record:

- +40 type match
- +25 per required interface present
- +20 per required capability present
- +10 per style-tag overlap (capped at 3)
- +5 status approved

Rejection conditions: type mismatch, missing required interface, missing
required capability, `status ∈ {deprecated, failed, candidate, draft}`.

If no record clears the bar, the request falls through to the **forge**,
which generates a procedural proxy and registers it as `approved`.

### 5.2 Why this matters

The matcher is the substrate for non-trivial editability. "Replace the rover
with v3" is a one-line registry promotion if v3 implements the same
interface. No timeline edits. No scene-graph edits.

---

## 6. Semantic Edits (M3)

Once state is durable, edits become diffs.

A **SemanticEditPatch** carries:

- `patch_id`
- `base_scene_hash` — SHA-256 of the scene_graph at the time the patch was
  compiled. Stale patches are rejected.
- An ordered list of typed operations (`scale`, `translate`, `set_property`,
  `set_environment`, …) over JSON-Pointer paths into the scene state.
- For every op: `from` (the value the patch expects) and `to` (the new
  value). If `from` does not match current state, the patch is rejected
  (`from_mismatch`). This is the editorial equivalent of a Git rebase
  conflict.

The result is that scene edits can be authored, reviewed, replayed, and
rolled back as plain JSON. A `regen_report` declares which planes were
touched and therefore which downstream artifacts are stale.

---

## 7. The Basics Gate (M5)

The basics gate is a Python test runner over seven invariants:

| Test                | What it checks                                                      |
|---------------------|---------------------------------------------------------------------|
| `environment`       | Blender + ffmpeg discoverable, MCP socket reachable.                |
| `state_render`      | `alien_rover` example renders; manifest hashes match current files. |
| `plane_regen`       | Edits to one plane only invalidate the right downstream artifacts.  |
| `mcp_roundtrip`     | Inspect a live Blender scene; drift report is byte-stable.          |
| `semantic_patch`    | Happy patch applies, three negative fixtures all rejected cleanly.  |
| `prompt_to_state`   | A natural-language prompt compiles to a validating state pack.      |
| `negative_fixtures` | Bad asset records / bad patches all rejected with named errors.     |

Run mode `--fast` reuses prior render manifests and verifies hash agreement;
the full mode re-renders. Every milestone since M5 has had to keep this gate
green. Currently green at 7/7.

---

## 8. The External Asset Import Gate (M11)

External 3D assets — Hyper3D Rodin outputs, Sketchfab models, manual `.glb`
or `.fbx` files — cannot enter the scene graph directly. They pass through a
five-stage gate, each stage emitting a typed provenance event.

```
┌─────────┐   ┌────────────┐   ┌──────────┐   ┌──────────────┐   ┌──────────┐
│ import  │ → │ normalize  │ → │ validate │ → │ preview      │ → │ register │
└─────────┘   └────────────┘   └──────────┘   └──────────────┘   └──────────┘
     │              │                │               │                  │
     ▼              ▼                ▼               ▼                  ▼
 raw_import.    normalized.    asset_import_   preview PNG       asset registry
   json           json          report.json     in repo           record (`candidate`
                                                                  or `approved`)
```

What each stage actually does:

- **import** — Stages the raw file under `assets/imports/raw/`, computes a
  SHA-256, writes `raw_import.json`.
- **normalize** — Headless Blender opens the raw file, joins meshes, sets the
  origin to bottom-center, applies all transforms, and writes a clean
  `.blend` containing one `asset_root` object. Computes a bounding box,
  measures dimensions, infers up/forward axes, snaps a 640×480 preview PNG.
- **validate** — Verifies all required anchors are present for the declared
  type, dimensions are positive, the normalized `.blend` opens cleanly in
  Blender, the preview PNG is > 2 KB.
- **preview** — Optional re-render of the preview after edits.
- **register** — Appends to `asset_registry.json` with provenance. By
  default the new record enters as `candidate`; with `--promote` it enters
  as `approved`.

The matcher (§5) was tightened in M11 to reject `candidate` records as well
as `deprecated` and `failed`. **No raw mesh can be auto-selected into a
scene graph without an explicit human promotion.** This is the
trust-boundary the gate buys.

Imported assets render through a new `load_normalized_blend` generator that
appends the normalized `asset_root` object via `bpy.data.libraries.load(...,
link=False)`. From the render script's perspective, the imported asset is
indistinguishable from a procedural primitive.

---

## 9. Provenance as a Dependency Graph

Every render writes a JSON manifest:

```json
{
  "render_id": "imported_asset_demo_render_001",
  "rendered_at_utc": "2026-05-16T17:53:..",
  "depends_on": [
    {"path": "examples/.../scene_graph.json",  "sha256": "...", "size_bytes": 712},
    {"path": "examples/.../timeline.json",     "sha256": "...", "size_bytes": 521},
    {"path": "examples/.../asset_manifest.json","sha256": "...", "size_bytes": 1408},
    {"path": "examples/.../render_plan.json",  "sha256": "...", "size_bytes": 251},
    {"path": "blender/render_scene.py",        "sha256": "...", "size_bytes": ...},
    {"path": "tools/validate_scene.py",        "sha256": "...", "size_bytes": ...},
    {"path": "schemas/scene_graph.schema.json","sha256": "...", "size_bytes": ...}
  ],
  "outputs": [
    {"path": "outputs/videos/imported_asset_demo.mp4", "sha256": "...", "size_bytes": 92783}
  ],
  "engine_request": "BLENDER_EEVEE_NEXT",
  "resolution": {"x": 640, "y": 360, "percentage": 100},
  "fps": 24
}
```

`depends_on` is the unit of truth for partial regeneration. Change the
timeline only? Only renders whose `timeline.json` hash diverged need to
re-execute. The render-script SHA matters too: editing the renderer
invalidates every example that depends on it. The basics gate
`state_render` test enforces this — modify `render_scene.py` and the gate
will refuse until manifests are refreshed.

In parallel, `outputs/logs/mcp_events.jsonl` is an append-only JSONL stream
of typed provenance events: `asset_request_created`, `asset_match_completed`,
`asset_reused`, `asset_forged`, `asset_registered`,
`external_asset_import_started`, `external_asset_normalized`,
`external_asset_preview_rendered`, `external_asset_validated`,
`external_asset_registered`, `external_asset_used_in_state_pack`. The event
log is the audit trail; the manifest is the dependency graph.

---

## 10. Audio, Narration, and Edit Plans (M10)

The pipeline supports four audio layers, each on its own plane:

- **Tone cues** — synthesized stingers triggered on beat boundaries.
- **Narration** — OpenAI TTS, scheduled with a `_gate_schedule` function
  that enforces a minimum 0.4 s gap between adjacent narration clips and
  drops any clip whose start time exceeds duration.
- **Captions** — synchronized to narration timing, written to a
  `caption_plan.json` and rendered as overlay text via Blender.
- **Edit plan** — declares which clips compose the final cut. A separate
  `edit_report.json` declares which inputs each output depends on.

Narration gating was the result of a real failure: clips overlapped at beat
boundaries because the brief allowed back-to-back start times with no
spacing. The fix is in `tools/render_narration.py:_gate_schedule`, with a
configurable `min_gap_seconds` (default 0.4 s).

---

## 11. Reproducibility and Determinism

SVS is deterministic in the parts it controls:

- **Brief → state pack** — deterministic. Identical brief → byte-identical
  state pack files (modulo timestamps in the envelope).
- **State pack → MP4** — deterministic up to Blender's own EEVEE sampling
  noise at the configured sample count. With samples held constant and the
  same Blender version, frames are byte-identical across runs on the same
  host.
- **External text-to-3D (Hyper3D Rodin, Sketchfab queries)** — non-deterministic
  by definition; this is exactly why the M11 import gate exists. Once
  normalized and registered, the asset itself becomes deterministic.
- **OpenAI TTS** — non-deterministic across runs. The pipeline caches the
  rendered audio file and hashes it like any other artifact.

The system's guarantee is not "same prompt always produces same video"
across the entire stack — that would require deterministic TTS and
deterministic generative 3D, which do not currently exist. The guarantee is
"the same *state pack* always produces the same video," and any
non-determinism is isolated, named, and cached behind a sha256.

---

## 12. What SVS Is Not

- **Not a competitor to Sora.** SVS does not produce photorealistic frames.
  Its proxy renders look like proxy renders.
- **Not a NeRF/Gaussian pipeline.** Assets are explicit meshes (procedural
  or imported), not view-conditioned radiance fields.
- **Not a real-time engine.** It batches and renders headless.
- **Not opinionated about narrative structure.** It compiles whatever brief
  you hand it; it does not write scripts.

The bet is that *control* is the missing primitive, not pixel quality. If
controllable, reproducible, editable, partially regenerable cinematic state
becomes a normal artifact, neural renderers can plug in *underneath* the
state — improving fidelity without breaking the contract above.

---

## 13. Open Problems

Honest list, in rough priority:

1. **Aesthetic ceiling.** Procedural proxies are intentionally ugly.
   Replacing them with high-quality assets (via the M11 import gate) is now
   possible but not yet stylistically curated.
2. **Generative asset trust.** Hyper3D Rodin output passes the schema gate
   but may still be visually broken (inverted normals, micro-geometry,
   bad UVs). Validation is structural, not aesthetic.
3. **No physics.** Motion is keyframe-baked from typed actions. No
   collisions, no rigid-body sim.
4. **Single-character problem.** No skeletal animation, no facial rigs.
   This rules out a large class of narrative video.
5. **No real lighting design.** Light placement is procedurally derived
   from the brief; no HDR-driven cinematic look-dev pipeline yet (M11
   wired Polyhaven HDRIs, but they are not yet routinely matched against
   brief mood).
6. **Brief richness.** The current `prompt_to_brief` compiler is
   keyword-driven. Briefs with rare entity types fall through to forge,
   which produces a procedural proxy but no artistic intent.
7. **Single-host.** The pipeline assumes a local Blender install and a
   local filesystem. A serverless variant is unproven.

---

## 14. Conclusion

SVS demonstrates that a video pipeline can keep cinematic state as its
primary artifact and treat rendered MP4s as derived outputs, without losing
the ability to compile from natural-language briefs. The cost is photoreal
quality at the leaf level. The gains are reproducibility, partial
regeneration, asset reuse, semantic editing, and an audit trail dense
enough to debug after the fact.

The system has shipped eleven milestones, each one defended by a basics
gate that the next milestone cannot break. The current end-to-end loop:

```
prompt
  → production brief
    → matched/forged/imported assets in registry
      → state pack (validated)
        → headless Blender render (PNG sequence + ffmpeg mux)
          → MP4 + provenance manifest + event log
```

is green at 7/7 invariants and known to compile both hand-crafted and
prompt-derived examples into MP4 files that can be re-rendered, partially
regenerated, and audited.

State first. Pixels second. Provenance always.

---

## Appendix A: Schema Inventory

24 JSON Schemas live under `schemas/`:

```
asset_import_report          asset_record           normalized_asset
asset_manifest               asset_registry         patch_result
asset_match_result           asset_request          preview_report
audio_cue_plan               caption_plan           production_brief
edit_plan                    edit_report            prompt_compile_result
effect_plan                  external_asset_source  prompt_suite
motion_plan                  motion_report          prompt_suite_result
narration_plan               raw_import_result      render_plan
scene_graph                  timeline
```

Schema-driven validation is the cheap human-replaceable gate. Cross-file
invariants (referenced IDs resolve, beats cover duration, etc.) live in
`tools/validate_scene.py` and `tools/validate_state_pack.py`.

## Appendix B: Codebase Size

Roughly 10,000 lines of Python across `blender/` and `tools/`, plus 24
schemas, plus the basics gate. The render script (`blender/render_scene.py`)
is the largest single file and contains all 19 procedural generators plus
the timeline baker.

## Appendix C: Glossary

- **State pack** — the four-plane JSON bundle that fully specifies a
  render.
- **AssetRecord** — a registry entry for a reusable asset with stable
  interface (anchors + capabilities).
- **Interface** — a string like `vehicle.rover.v1` that two assets share
  iff they are swappable.
- **Anchor** — a named local-space point on an asset (e.g. `camera_focus`,
  `ground_contact`) that the timeline can reference without knowing
  geometry.
- **Generator** — a Python function in `blender/render_scene.py`
  `GENERATORS` dict that instantiates an asset's geometry in the scene.
- **Beat** — a timeline interval with typed actions over IDs.
- **Patch** — a typed semantic edit with a base hash and a list of ops.
- **Basics gate** — the M5 invariant suite that every later milestone must
  keep green.
- **Import gate** — the M11 five-stage normalize/validate/preview/register
  pipeline that all external 3D assets pass through.
