# Contributing to SSE — Space Syntax Engine

Thank you for your interest in contributing to **SSE — Space Syntax Engine**!

## Development Setup

### Python (`sse` package & QGIS plugin)
```bash
pip install -e ".[dev]"
pytest -v tests/
flake8 sse tests scripts
```

### Native Rust (`sse_core`, `sse-cli`, `sse-mcp`, `sse-desktop`)
```bash
cargo fmt --check
cargo clippy --lib --bin sse-cli --bin sse-mcp -- -D warnings
cargo test --workspace
cargo run --release --bin sse-cli -- benchmark
```

## Core Engineering Invariants

1. **Exact All-Pairs Default (`max_sources = 0`)**: Default segment analysis solvers in Python, QGIS, and Rust MUST execute exact all-pairs computation (`max_sources = 0`). Opt-in approximate sampling (`0 < max_sources < N`) MUST emit a warning and mark unsampled closeness/depth/node-count entries as `NaN` rather than copying values across array indices.
2. **Core ↔ QGIS Plugin Mirror Parity**: The 9 shared core modules in `sse/core/` (`cleaner.py`, `graph.py`, `osm_downloader.py`, `projection.py`, `solvers_axial.py`, `solvers_natural_roads.py`, `solvers_segment.py`, `topology.py`, `utils.py`) MUST remain byte-identical to `sse/plugins/qgis_plugin/core/`. The test suite enforces SHA-256 parity automatically.
3. **Cross-Manifest Version Parity**: `Cargo.toml`, `pyproject.toml`, `sse/__init__.py`, `sse/plugins/qgis_plugin/metadata.txt`, and `CITATION.cff` MUST share the exact same SemVer string. Rust binaries pull their version via `env!("CARGO_PKG_VERSION")`.
4. **No Committed Binaries**: Do not commit compiled `.exe`, `.dll`, `.so`, `.dylib`, or packaged `.zip` release artifacts to Git history; release artifacts belong on GitHub Releases.
5. **Qt6 Scoped Enums**: All PyQGIS plugin code under `sse/plugins/qgis_plugin/` must use Qt6-compatible scoped enums (e.g., `QgsProcessingParameterNumber.Type.Integer`).

## Reporting Issues & Submitting Pull Requests

- **Bug reports**: Open an issue on [GitHub Issues](https://github.com/napattan/sse-space-syntax/issues) with a minimal reproducible graph or GeoJSON/MIF snippet, SSE version, and OS/Python/Rust versions.
- **Pull requests**: Fork the repository, create a feature branch, include unit tests covering your change, verify all Rust and Python checks pass locally, and open a PR with a concise summary.
