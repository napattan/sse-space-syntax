# SSE Strategic Roadmap & Milestone Plan

> **SSE — Space Syntax Engine (`v1.2.0`)**
> Version Track: 2026–2027

---

## Vision Statement
Transition Space Syntax from an isolated, single-threaded legacy desktop paradigm into a unified, high-performance computational graph and spatial visibility engine natively embedded across Python research scripts, standalone native Rust workstations/CLIs, QGIS (`Qt5`/`Qt6`), and Rhino/Grasshopper.

---

## Release Milestones

### Phase 1: Core Engine, Exact CSR Solvers & Interoperability (`v1.0.0 – v1.2.0` — Current Release) ✅
- [x] **Exact CSR Dual Graph & `Tulip-1024` Parity (`R² = 1.000000`)**: Directed-segment semicircle bucket queue matching `UCL depthmapX v0.8.0` in both Python/Numba (`sse.core`) and Native Rust (`sse_core`).
- [x] **Exact All-Pairs Default (`max_sources = 0`)**: Eliminated silent `2500`-source striding and arbitrary array-index copying across Python, QGIS, and Rust; explicit opt-in approximate mode emits warnings and marks unsampled closeness/depth/node-count values as `NaN`.
- [x] **Universal Auto-UTM CRS Guard (`sse.cli` & `sse.core.projection`)**: Automatic local UTM zone detection for global datasets (`EPSG:32601–32760`) and native retention of local planar meter coordinates.
- [x] **5-Step Adaptive P90 OSM Watertight Cleaner**: Empirical `P90` raycasting, bridge/tunnel grade separation, dead-end stub pruning, and dual-carriageway transverse rungs.
- [x] **Native Rust Workstation, Headless CLI & MCP Server**: `sse-desktop`, `sse-cli`, and `sse-mcp` covering ASA, 16-metric Axial Analysis (`Hillier Diamond D_n`), Natural Roads, Visibility Graph Analysis (`VGA`), 2D Benedikt Isovists, and Gibson Visual Agents.
- [x] **DepthmapX Bi-Directional Bridge**: AutoCAD `AC1018` DXF and MapInfo `MIF/MID` I/O.

### Phase 2: QGIS 3.22–4.x (`Qt6 Ready`) Processing Provider (`v1.1.0 – v1.2.0` — Shipped) ✅
- [x] **5 Native QGIS Processing Algorithms (`sse:*`)**:
  - `sse:prepare_osm_network` (5-step watertight cleaning + grade separation)
  - `sse:angular_segment_analysis` (multi-radius `NACH`/`NAIN`/`Choice`/`Integration` + `MAX_SOURCES` exact default)
  - `sse:origin_step_depth` (angular, metric, and topological step depth)
  - `sse:axial_analysis` (`16` Hillier & Hanson axial metrics)
  - `sse:natural_roads` (Gestalt continuity strokes)
- [x] **Automated Cartographic Symbology & `R²` Scatter Plots**: Classic Space Syntax blue-to-red graduated ramp and interactive `Intelligibility / Synergy R²` diagnostics.
- [x] **Automated CI & Reproducible Release Packaging**: GitHub Actions Rust + Python CI, `CITATION.cff`, and GitHub Releases binary distribution.

### Phase 3: RhinoCommon C# / Grasshopper Ecosystem (`v1.3.0` — Planned 2027)
- [ ] **Yak & Food4Rhino Distribution**: Package the existing `Parallel.For` RhinoCommon C# solver (`sse/plugins/grasshopper_csharp/`) for one-click Grasshopper installation.
- [ ] **Interactive Viewport Step-Depth Probing**: Real-time origin picking inside Rhino viewports.

### Phase 4: WebAssembly & Cross-Platform Ecosystem (`v1.4.0` — Future)
- [ ] **Rust → WebAssembly (`wasm32`) Build**: Browser-native CSR Space Syntax and 2D Isovist computation with zero backend dependency.
- [ ] **Multi-Platform Pre-Built Binaries**: Automated GitHub Releases artifacts for Windows, Linux, and macOS.

---

## Long-Term Research Integration

- **Multi-Criteria Spatial Suitability Coupling**: Direct feed into multi-criteria spatial suitability engines (MCDA) for urban planning and infrastructure assessment.
- **Agent-Based Pedestrian Simulation**: Space Syntax `NACH` weights driving pedestrian agent route choice and gate-count calibration in 2D/3D urban solvers.
- **Microclimate & Environmental Cross-Correlation**: Correlating pedestrian choice corridors with urban heat island (LST), acoustic dispersion, and civic telemetry networks.
