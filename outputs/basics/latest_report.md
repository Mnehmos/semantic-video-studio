# SVS Basics Gate

- **Suite**: `svs_basics`
- **Status**: **PASS**
- **Started**: 2026-05-16T17:57:18Z
- **Ended**:   2026-05-16T18:08:42Z
- **Duration**: 684.046s
- **Options**: `{'fast': False, 'offline': False, 'require_mcp': False}`

## Summary

| Test | Status | Assertions | Duration | Artifacts |
|---|---|---:|---:|---:|
| Environment | [PASS] | 39 | 0.671s | 0 |
| State render | [PASS] | 47 | 136.375s | 2 |
| Plane regen | [PASS] | 14 | 0.003s | 3 |
| MCP round-trip | [PASS] | 10 | 9.463s | 5 |
| Semantic patch | [PASS] | 22 | 2.218s | 4 |
| Prompt-to-state | [PASS] | 10 | 531.242s | 4 |
| Negative fixtures | [PASS] | 39 | 4.069s | 10 |

## Per-test detail

### Environment — [PASS]

- blender: C:\Program Files\Blender Foundation\Blender 5.1\blender.exe
- ffmpeg:  C:\Users\Vario\AppData\Roaming\Python\Python313\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe
- mcp_socket_9876: open

### State render — [PASS]

- full mode: re-running build_video.py for alien_rover

Artifacts:
- `outputs/manifests/alien_rover_render_001.json`
- `outputs/videos/alien_rover.mp4`

### Plane regen — [PASS]

- variants checked: ['alien_rover_v002_asset', 'alien_rover_v002_render', 'alien_rover_v002_timeline']

Artifacts:
- `examples/alien_rover_v002_timeline`
- `examples/alien_rover_v002_asset`
- `examples/alien_rover_v002_render`

### MCP round-trip — [PASS]

Artifacts:
- `outputs/manifests/basics_m5_inspection_clean.json`
- `outputs/manifests/basics_m5_drift_clean.json`
- `outputs/manifests/basics_m5_inspection_moved.json`
- `outputs/manifests/basics_m5_drift_moved.json`
- `examples/alien_rover_m5_basics_fork/scene_graph.json`

### Semantic patch — [PASS]

Artifacts:
- `examples/alien_rover/semantic_edits/basics_m5_happy.patch.json`
- `examples/alien_rover_m5_basics_patch_happy/scene_graph.json`
- `examples/alien_rover/semantic_edits/basics_m5_happy.result.json`
- `examples/alien_rover/semantic_edits/basics_m5_happy.regen.json`

### Prompt-to-state — [PASS]

Artifacts:
- `outputs/manifests/state_pack_mars_greenhouse_001.state_pack.json`
- `outputs/manifests/state_pack_mars_greenhouse_001.prompt_compile_result.json`
- `outputs/manifests/state_pack_mars_greenhouse_001.prompt_regen_report.json`
- `examples/mars_greenhouse_m5_basics_fork/scene_graph.json`

### Negative fixtures — [PASS]

Artifacts:
- `fixtures/bad/missing_asset_reference`
- `fixtures/bad/unknown_timeline_action`
- `fixtures/bad/invalid_render_plan`
- `fixtures/bad/missing_required_anchor`
- `fixtures/bad/stale_patch`
- `fixtures/bad/from_mismatch_patch`
- `fixtures/bad/asset_missing_anchor/asset_record.json`
- `fixtures/bad/asset_missing_capability/asset_record.json`
- `fixtures/bad/asset_wrong_interface/asset_record.json`
- `fixtures/bad/asset_deprecated_selected`

