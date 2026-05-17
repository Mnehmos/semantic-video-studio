# Third-Party Notices

Semantic Video Studio bundles or depends on the following third-party
components. Each is used under its own license.

## Vendored

### BlenderMCP addon — `blender/addon.py`
- **Author:** Siddharth Ahuja — https://github.com/ahujasid
- **Source:** https://github.com/ahujasid/blender-mcp
- **Usage:** Provides the localhost:9876 control socket used by SVS for the
  live Blender round-trip and `bpy` execute_code path (basics gate test
  `mcp_roundtrip`).

This file is bundled for convenience so the SVS basics gate is reproducible
from a single clone. If you want the upstream version, install the addon
directly from the source repo. SVS does not modify the addon's protocol;
it only consumes it.

## Runtime dependencies

- **Blender** — https://www.blender.org/ — GPL-3.0. SVS does not include
  Blender; it shells out to a local install.
- **ffmpeg** — https://ffmpeg.org/ — LGPL/GPL depending on build. SVS uses
  ffmpeg only as an external mux tool, discovered via `imageio_ffmpeg`.
- **Polyhaven HDRIs** (`assets/library/hdri/*.hdr`) — CC0 1.0 Universal —
  https://polyhaven.com/license. Free to use for any purpose including
  commercial.

## Python packages

See `requirements.txt`. All standard PyPI packages, each under its own
license (most MIT/Apache-2.0/BSD).

## Generated content

`assets/imports/raw/*.blend` are test fixtures created in Blender as part
of the M11 import-gate validation suite (no external IP).

`outputs/` contains rendered MP4s, PNG previews, audio, and provenance
manifests. All are derived products of the state packs under `examples/`
and the procedural generators in `blender/render_scene.py`. They are not
distributed in the published repository; `.gitignore` excludes them.
