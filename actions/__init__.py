"""Motion/effect primitive lowering modules.

Each primitive module exports `lower(motion: dict, scene_graph: dict) -> list[dict]`
where the returned list contains *beat* dicts ready to be merged into a
timeline.json. The lowering is pure-python: it takes a typed semantic
motion/effect description and produces low-level implemented timeline
actions (object.orbit, object.scale_animate, object.rotate_loop,
object.rotate, object.float, object.translate, light.pulse,
material.animate_property).

Registry of primitive name -> lower function is in tools/apply_motion_plan.py.
"""
