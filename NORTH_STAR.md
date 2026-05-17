# North Star

Semantic Video Studio is a control-first video generation pipeline. It compiles
editable cinematic state into rendered video. Its first advantage is **not
photorealism**. Its first advantage is that every video can be inspected,
edited, partially regenerated, and reused.

The thesis:

> Video should be compiled from durable cinematic state, not hallucinated as
> disposable pixels.

---

## What "first" means

The MVP is intentionally ugly. The first MP4 (`outputs/videos/alien_rover.mp4`)
uses procedural cube/cylinder/sphere proxies. Beauty is a later concern.
Control comes first because control is what the black-box video models do not
offer.

If the first slice could only do one thing, it was this: prove that a prompt
can become structured state, and structured state can become a rendered video,
deterministically, from files you can read.

---

## Architectural rules (load-bearing)

These are the rules the rest of the system has to respect. They are not style
preferences.

### 1. State before pixels

The render is always a compilation of:

```
scene_graph.json + asset_manifest.json + timeline.json + render_plan.json
    → blender/render_scene.py
    → outputs/videos/<name>.mp4
```

No video escapes that path. There is no "just hardcode this object for the
demo." Everything goes through state.

### 2. The render script is an interpreter, not a scene file

`blender/render_scene.py` may *generate* proxy assets, but only from manifest
declarations. It must not hardcode final scene contents that aren't backed by
an `asset_id`. New assets ship as `generator` functions registered in
`GENERATORS`.

### 3. The timeline is not soup

`timeline.json` is a sequence of beats. Each beat has typed actions over
specific IDs. The schema defines exactly which action types exist:

```
object.translate
object.rotate
object.follow_path
camera.move_to
camera.look_at
camera.dolly
light.fade
material.animate_property
label.show
```

Adding a new action type means: extend the schema, extend `apply_action()`,
extend the validator. All three. An action that exists in only one of the
three places is broken.

### 4. The scene graph is the center

`scene_graph.json` is the only place that says "this object is in this scene."
Cameras and lights live here. Materials are decided by the asset manifest, not
the scene graph (the scene graph says *which* asset; the manifest says what
that asset *is*).

### 5. Asset interfaces must be stable

Two rover assets are swappable if and only if they declare the same
`capabilities` and `anchors`. The timeline references object IDs and asset
anchors — not geometry. A new rover that preserves the interface drops in
without timeline changes. This is the property we are trying to buy.

### 6. Provenance is a dependency graph, not a log

Every render writes `outputs/manifests/<render_id>.json` with sha256 hashes of
every input it consumed and every output it produced. Partial regeneration
means: compare current hashes to manifest hashes, render only the examples
whose inputs changed.

### 7. The dry-run gate is required

`tools/validate_scene.py` must pass before any render. It enforces:

- all four state files match their schemas,
- every referenced object/asset/camera/light ID resolves,
- timeline beats cover `[0, duration_seconds]` without gaps,
- the output path is writable.

This is the cheap human-replaceable gate that catches the structural mistakes
before a 90-second EEVEE render does.

---

## What the MVP deliberately does not have

- No multi-agent orchestration.
- No text-to-3D API calls — proxy primitives only.
- No facial animation, no characters.
- No UI. The "human gate" is the validator's pass/fail.
- No fancy materials beyond Principled BSDF with emission.

Adding any of those is a real project. None of them are prerequisites for the
render path being correct.

---

## Where this is aimed

Long-term, the system is for cases where **control matters more than dreamlike
generation**:

- product videos
- explainers
- education
- technical visualization
- simulation playback
- game cinematics
- procedural trailers
- training content
- branded repeatable media
- agent-directed animation

The first advantage we sell is editability and reproducibility, not pixels per
dollar.

---

## Render first. Abstract second. Document third.

This document exists because the render works. If a future change to the
pipeline would break the render path, that change is in scope for a different
project. The render is the proof; the proof comes first.
