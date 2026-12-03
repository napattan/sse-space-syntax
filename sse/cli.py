"""
SSE — Space Syntax Engine (SSE) - CLI Runner
Author: Napat (Tan) Phasundhiae

Usage:
    sse clean --input <file> --output <file> [--snap 3.0] [--rungs] [--crs 4326|auto|<EPSG>]
    sse export-depthmapx --input <file> --out-dxf <file> [--out-mif <file>]
    sse solve --input <file> --output <file> [--radii 800,2000,5000] [--include-global] [--max-sources 0]
    sse import-depthmapx --mif <file> --output <file> [--source-crs EPSG:XXXX|local]
"""

import argparse
import json
import math
import os
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import pyproj
from shapely.ops import transform as shapely_transform

from .core.dual_carriageway import synthesize_cross_rungs
from .core.graph import CSRDualGraph
from .core.projection import get_utm_epsg_for_lon_lat, resolve_universal_metric_crs_pyproj
from .core.snapping import snap_endpoints_rtree
from .core.solvers_segment import solve_angular_segment_analysis
from .core.topology import planarize_and_node
from .io_handlers.dxf_exporter import export_dxf_lines
from .io_handlers.geojson_io import read_geojson, write_geojson
from .io_handlers.mif_io import read_mif_mid, write_mif_mid

_TRANSFORMER_CACHE: Dict[Tuple[str, str], pyproj.Transformer] = {}


def _normalize_crs_input(crs_value: Optional[Any]) -> Optional[str]:
    """Normalize user or GeoJSON CRS strings/ints into a pyproj-compatible CRS string."""
    if crs_value is None:
        return None
    raw = str(crs_value).strip()
    if not raw:
        return None
    lower = raw.lower()
    if lower in ("local", "none", "planar", "non-earth"):
        return "LOCAL"
    if raw.isdigit():
        return f"EPSG:{int(raw)}"
    if "crs84" in lower or "crs:84" in lower:
        return "EPSG:4326"
    m_urn = re.search(r"epsg::?(\d+)", raw, re.IGNORECASE)
    if m_urn:
        return f"EPSG:{m_urn.group(1)}"
    return raw


def _extract_geojson_crs(filepath: str) -> Optional[str]:
    """Inspect GeoJSON top-level 'crs' member if present."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    crs_obj = data.get("crs")
    if isinstance(crs_obj, dict):
        props = crs_obj.get("properties")
        if isinstance(props, dict) and props.get("name"):
            return _normalize_crs_input(props.get("name"))
    return None


def _compute_dataset_bounds(geoms: List[Any]) -> Optional[Tuple[float, float, float, float]]:
    """Compute finite dataset bounding box (minx, miny, maxx, maxy) across all geometries."""
    minx = math.inf
    miny = math.inf
    maxx = -math.inf
    maxy = -math.inf
    for g in geoms:
        if g is None or g.is_empty:
            continue
        bx0, by0, bx1, by1 = g.bounds
        if math.isfinite(bx0) and math.isfinite(by0) and math.isfinite(bx1) and math.isfinite(by1):
            minx = min(minx, bx0)
            miny = min(miny, by0)
            maxx = max(maxx, bx1)
            maxy = max(maxy, by1)
    if not (math.isfinite(minx) and math.isfinite(miny) and math.isfinite(maxx) and math.isfinite(maxy)):
        return None
    return (minx, miny, maxx, maxy)


def _looks_like_geographic_lonlat(bounds: Tuple[float, float, float, float]) -> bool:
    """Distinguish WGS84 lon/lat degree extents from unreferenced local-meter planar grids."""
    minx, miny, maxx, maxy = bounds
    if not (-180.0 <= minx <= maxx <= 180.0 and -90.0 <= miny <= maxy <= 90.0):
        return False
    span_x = maxx - minx
    span_y = maxy - miny
    max_span = max(span_x, span_y)
    # Local architectural / synthetic test grids often start at (0, 0) with spans >= 1 m
    if max_span > 5.0:
        return False
    if minx >= 0.0 and miny >= 0.0 and minx < 5.0 and miny < 5.0 and max_span >= 0.5:
        return False
    return True


def resolve_cli_metric_crs(
    geoms: List[Any],
    source_crs: Optional[Any] = None,
) -> Tuple[Optional[str], Optional[str], bool, str]:
    """
    Resolve source CRS and target local metric CRS without hardcoded regional EPSG defaults.

    Returns:
        (src_crs_str, metric_crs_str, needs_reproject, reason)
    """
    bounds = _compute_dataset_bounds(geoms)
    norm_src = _normalize_crs_input(source_crs)

    if norm_src == "LOCAL":
        return (None, None, False, "Local planar metric coordinates retained 100%")

    if bounds is None:
        raise ValueError("Cannot resolve metric CRS: input dataset contains no valid finite geometries.")

    if norm_src is not None:
        # Guard against unprojected local coordinates written with default CRS84/4326 tags
        if norm_src.upper() == "EPSG:4326" and not _looks_like_geographic_lonlat(bounds):
            if not (-180.0 <= bounds[0] <= bounds[2] <= 180.0 and -90.0 <= bounds[1] <= bounds[3] <= 90.0):
                raise ValueError(
                    f"Input declared as {norm_src} has out-of-range coordinates {bounds}; "
                    "pass --source-crs explicitly."
                )
        needs_reproj, target_crs, reason = resolve_universal_metric_crs_pyproj(
            norm_src, sample_bounds=bounds
        )
        return (norm_src, target_crs, needs_reproj, reason)

    if _looks_like_geographic_lonlat(bounds):
        mid_x = (bounds[0] + bounds[2]) * 0.5
        mid_y = (bounds[1] + bounds[3]) * 0.5
        utm_epsg = get_utm_epsg_for_lon_lat(mid_x, mid_y)
        target_crs = f"EPSG:{utm_epsg}"
        return (
            "EPSG:4326",
            target_crs,
            True,
            f"Geographic CRS (EPSG:4326 detected) -> Auto-reprojected to Local UTM {target_crs} (meters)",
        )

    return (None, None, False, "Unreferenced local planar metric coordinates retained 100%")


def reproject_geometry(geom: Any, src_crs: Any, dst_crs: Any) -> Any:
    """Reproject a Shapely geometry using cached pyproj.Transformer(always_xy=True)."""
    src_str = _normalize_crs_input(src_crs)
    dst_str = _normalize_crs_input(dst_crs)
    if not src_str or not dst_str or src_str == "LOCAL" or dst_str == "LOCAL" or src_str == dst_str:
        return geom
    key = (src_str, dst_str)
    xform = _TRANSFORMER_CACHE.get(key)
    if xform is None:
        xform = pyproj.Transformer.from_crs(src_str, dst_str, always_xy=True)
        _TRANSFORMER_CACHE[key] = xform
    return shapely_transform(xform.transform, geom)


def _extract_mif_epsg(mif_path: str) -> Optional[str]:
    """Attempt to extract WGS84 UTM EPSG code from a MapInfo MIF CoordSys header."""
    if not os.path.exists(mif_path):
        return None
    try:
        with open(mif_path, "r", encoding="utf-8", errors="replace") as f:
            for _ in range(40):
                line = f.readline()
                if not line:
                    break
                low = line.strip().lower()
                if low.startswith("coordsys"):
                    if "nonearth" in low:
                        return "LOCAL"
                    # CoordSys Earth Projection 8, 104, "m", <cm>, 0, 0.9996, 500000, <fn>
                    m_utm = re.search(
                        r"projection\s+8\s*,\s*104\s*,\s*\"m\"\s*,\s*"
                        r"(-?\d+(?:\.\d+)?)\s*,\s*0\s*,\s*0\.9996\s*,\s*500000\s*,\s*(\d+)",
                        low,
                    )
                    if m_utm:
                        cm = float(m_utm.group(1))
                        fn = float(m_utm.group(2))
                        zone = max(1, min(60, int(round((cm + 183.0) / 6.0))))
                        epsg = (32700 + zone) if fn >= 5_000_000.0 else (32600 + zone)
                        return f"EPSG:{epsg}"
    except Exception:
        return None
    return None


def _parse_radii_list(radii_str: str, include_global: bool = False) -> List[float]:
    radii: List[float] = []
    for tok in str(radii_str or "").split(","):
        s = tok.strip().lower()
        if not s:
            continue
        if s in ("n", "rn", "inf", "infinity", "global"):
            radii.append(float("inf"))
        else:
            radii.append(float(s))
    if include_global and not any(math.isinf(r) or r >= 1e8 for r in radii):
        radii.append(float("inf"))
    return radii or [800.0, 2000.0]


def cmd_clean(args):
    """Watertight cleaning and planarization with automatic local UTM projection."""
    print(f"[*] Loading raw network from {args.input}...")
    t0 = time.time()
    raw_feats = read_geojson(args.input)
    print(f"[OK] Loaded {len(raw_feats):,} features in {time.time() - t0:.2f}s.")

    raw_geoms = [f["geometry"] for f in raw_feats]
    declared_crs = _normalize_crs_input(getattr(args, "source_crs", None)) or _extract_geojson_crs(args.input)
    src_crs, metric_crs, needs_reproj, reason = resolve_cli_metric_crs(raw_geoms, declared_crs)
    print(f"[*] CRS Guard: {reason}")

    lines_metric = [
        reproject_geometry(g, src_crs, metric_crs) if needs_reproj else g
        for g in raw_geoms
    ]

    print(f"[*] Snapping endpoints within {args.snap}m tolerance...")
    t_snap = time.time()
    healed_lines = snap_endpoints_rtree(lines_metric, tolerance_m=args.snap)
    print(f"[OK] Snapped in {time.time() - t_snap:.2f}s.")

    if args.rungs:
        print("[*] Synthesizing dual-carriageway transverse pedestrian rungs...")
        t_rungs = time.time()
        rungs = synthesize_cross_rungs(healed_lines)
        healed_lines.extend(rungs)
        print(f"[OK] Added {len(rungs):,} transverse connectors in {time.time() - t_rungs:.2f}s.")

    print("[*] Planarizing and noding all intersections...")
    t_node = time.time()
    noded_lines = planarize_and_node(healed_lines)
    print(f"[OK] Split into {len(noded_lines):,} watertight segments in {time.time() - t_node:.2f}s.")

    out_crs_raw = str(getattr(args, "crs", "4326")).strip()
    if out_crs_raw.lower() == "auto":
        target_out_crs = metric_crs
    else:
        target_out_crs = _normalize_crs_input(out_crs_raw)

    final_lines = []
    for line in noded_lines:
        if metric_crs and target_out_crs and target_out_crs != "LOCAL" and target_out_crs != metric_crs:
            final_lines.append(reproject_geometry(line, metric_crs, target_out_crs))
        else:
            final_lines.append(line)

    out_feats = [{"geometry": g, "properties": {"segment_id": i}} for i, g in enumerate(final_lines)]
    if target_out_crs == "EPSG:4326":
        crs_urn = "urn:ogc:def:crs:OGC:1.3:CRS84"
    elif target_out_crs and target_out_crs != "LOCAL":
        crs_urn = target_out_crs
    else:
        crs_urn = "LOCAL_PLANAR_METERS"
    write_geojson(out_feats, args.output, crs_name=crs_urn)
    print(f"[SUCCESS] Exported watertight network to {args.output} ({len(final_lines):,} features, CRS={crs_urn}).")


def cmd_solve(args):
    """Direct high-performance CSR Tulip-1024 Space Syntax solver with auto-UTM guard."""
    print(f"[*] Loading network from {args.input}...")
    t0 = time.time()
    raw_feats = read_geojson(args.input)
    print(f"[OK] Loaded {len(raw_feats):,} features in {time.time() - t0:.2f}s.")

    raw_geoms = [f["geometry"] for f in raw_feats]
    declared_crs = _normalize_crs_input(getattr(args, "source_crs", None)) or _extract_geojson_crs(args.input)
    src_crs, metric_crs, needs_reproj, reason = resolve_cli_metric_crs(raw_geoms, declared_crs)
    print(f"[*] CRS Guard: {reason}")

    lines_metric = [
        reproject_geometry(g, src_crs, metric_crs) if needs_reproj else g
        for g in raw_geoms
    ]

    noded_lines = planarize_and_node(lines_metric)
    print(f"[*] Topologically verified: {len(noded_lines):,} noded segments.")

    tulip_bins = int(getattr(args, "tulip_bins", 1024))
    graph, seg_records = CSRDualGraph.from_segments(noded_lines, tulip_bins=tulip_bins)
    print(
        f"[OK] CSR Dual Graph: {graph.num_nodes:,} segments, "
        f"{len(graph.target_nodes):,} directed dual edges (tulip_bins={tulip_bins})."
    )

    radii = _parse_radii_list(args.radii, include_global=args.include_global)
    max_sources = int(getattr(args, "max_sources", 0))
    print(
        f"[*] Solving Angular Segment Analysis for radii: {radii} "
        f"(max_sources={max_sources}, {'Exact' if max_sources <= 0 else 'Approximate'})..."
    )

    t_solve = time.time()
    results = solve_angular_segment_analysis(
        graph,
        metric_radii=radii,
        max_sources_per_radius=max_sources,
        include_normalized=True,
    )
    print(f"[OK] Solved all metrics in {time.time() - t_solve:.2f}s.")

    primary_r = radii[0]
    primary_label = "rn" if (math.isinf(primary_r) or primary_r >= 1e8) else f"r{int(primary_r)}"

    out_feats = []
    export_to_wgs84 = bool(metric_crs) and metric_crs != "LOCAL"
    for i, rec in enumerate(seg_records):
        geom_m = rec["geom"] if isinstance(rec, dict) else rec
        geom_out = reproject_geometry(geom_m, metric_crs, "EPSG:4326") if export_to_wgs84 else geom_m

        props: Dict[str, Any] = {
            "segment_id": i,
            "length_m": round(float(graph.segment_lengths[i]), 2),
            "space_syntax_nach": float(results.get(f"nach_{primary_label}", [0.0] * len(seg_records))[i]),
            "space_syntax_nain": float(results.get(f"nain_{primary_label}", [0.0] * len(seg_records))[i]),
        }

        for metric_name, val_arr in results.items():
            fval = float(val_arr[i])
            if not math.isfinite(fval):
                props[metric_name] = None
            elif metric_name.startswith(("connectivity", "node_count_")) and fval.is_integer():
                props[metric_name] = int(fval)
            else:
                props[metric_name] = round(fval, 4)

        out_feats.append({"geometry": geom_out, "properties": props})

    crs_urn = "urn:ogc:def:crs:OGC:1.3:CRS84" if export_to_wgs84 else "LOCAL_PLANAR_METERS"
    write_geojson(out_feats, args.output, crs_name=crs_urn)
    print(
        f"[SUCCESS] Exported analyzed Space Syntax layer to {args.output} "
        f"({len(out_feats):,} features, CRS={crs_urn})!"
    )


def cmd_export_depthmapx(args):
    """Export watertight AC1018 DXF and MapInfo MIF/MID in resolved local metric CRS."""
    print(f"[*] Loading network from {args.input}...")
    t0 = time.time()
    raw_feats = read_geojson(args.input)
    print(f"[OK] Loaded {len(raw_feats):,} features in {time.time() - t0:.2f}s.")

    raw_geoms = [f["geometry"] for f in raw_feats]
    declared_crs = _normalize_crs_input(getattr(args, "source_crs", None)) or _extract_geojson_crs(args.input)
    src_crs, metric_crs, needs_reproj, reason = resolve_cli_metric_crs(raw_geoms, declared_crs)
    print(f"[*] CRS Guard: {reason}")

    lines_metric = []
    mif_feats = []
    for f in raw_feats:
        geom_u = reproject_geometry(f["geometry"], src_crs, metric_crs) if needs_reproj else f["geometry"]
        lines_metric.append(geom_u)
        mif_feats.append({"geometry": geom_u, "properties": f.get("properties", {})})

    print(f"[*] Exporting AutoCAD R2004 (AC1018) DXF to {args.out_dxf}...")
    export_dxf_lines(lines_metric, args.out_dxf)
    print(f"[SUCCESS] DXF written: {args.out_dxf}")

    if args.out_mif:
        print(f"[*] Exporting MapInfo MIF/MID to {args.out_mif}...")
        write_mif_mid(mif_feats, args.out_mif)
        print(f"[SUCCESS] MIF/MID written: {args.out_mif}")


def cmd_import_depthmapx(args):
    """Import DepthmapX exported MIF/MID into GeoJSON using explicit or detected CRS."""
    print(f"[*] Reading DepthmapX export from {args.mif}...")
    mif_features = read_mif_mid(args.mif)
    print(f"[OK] Read {len(mif_features):,} features.")

    src_crs = _normalize_crs_input(getattr(args, "source_crs", None)) or _extract_mif_epsg(args.mif)
    reproj_to_wgs = bool(src_crs) and src_crs not in ("LOCAL", "EPSG:4326")

    out_feats = []
    for feat in mif_features:
        geom = reproject_geometry(feat["geometry"], src_crs, "EPSG:4326") if reproj_to_wgs else feat["geometry"]
        out_feats.append({"geometry": geom, "properties": feat.get("properties", {})})

    crs_urn = (
        "urn:ogc:def:crs:OGC:1.3:CRS84"
        if (reproj_to_wgs or src_crs == "EPSG:4326")
        else "LOCAL_PLANAR_METERS"
    )
    write_geojson(out_feats, args.output, crs_name=crs_urn)
    print(f"[SUCCESS] Exported {len(out_feats):,} analyzed features to {args.output} (CRS={crs_urn}).")


def main():
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="SSE — Space Syntax Engine CLI")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # clean
    clean_p = subparsers.add_parser("clean", help="Watertight snapping, dual-carriageway rungs, and planarization")
    clean_p.add_argument("--input", required=True, help="Input raw GeoJSON path")
    clean_p.add_argument("--output", required=True, help="Output clean GeoJSON path")
    clean_p.add_argument("--snap", type=float, default=3.0, help="Snapping tolerance in meters")
    clean_p.add_argument("--rungs", action="store_true", help="Synthesize dual-carriageway rungs")
    clean_p.add_argument("--source-crs", default=None, help="Input CRS (e.g. EPSG:4326, EPSG:3857, local)")
    clean_p.add_argument(
        "--crs",
        default="4326",
        help="Output CRS: 4326 (WGS84), auto (resolved local UTM), local, or any EPSG code",
    )

    # export-depthmapx
    dxf_p = subparsers.add_parser("export-depthmapx", help="Export watertight AC1018 DXF and MapInfo MIF/MID")
    dxf_p.add_argument("--input", required=True, help="Input clean GeoJSON path")
    dxf_p.add_argument("--out-dxf", required=True, help="Output DXF path")
    dxf_p.add_argument("--out-mif", help="Output MIF path")
    dxf_p.add_argument("--source-crs", default=None, help="Input CRS (e.g. EPSG:4326, EPSG:32630, local)")

    # solve
    solve_p = subparsers.add_parser("solve", help="High-performance CSR Angular Segment Analysis solver")
    solve_p.add_argument("--input", required=True, help="Input clean GeoJSON path")
    solve_p.add_argument("--output", required=True, help="Output analyzed GeoJSON path")
    solve_p.add_argument("--radii", default="800,2000", help="Comma-separated metric radii in meters (or 'n' for Rn)")
    solve_p.add_argument("--include-global", action="store_true", help="Include global Rn through-movement")
    solve_p.add_argument("--source-crs", default=None, help="Input CRS (e.g. EPSG:4326, EPSG:32630, local)")
    solve_p.add_argument(
        "--tulip-bins",
        type=int,
        default=1024,
        help="Tulip angular bins (1024 = depthmapX parity, 0 = continuous)",
    )
    solve_p.add_argument("--max-sources", type=int, default=0, help="Max source samples (0 = exact all-pairs)")

    # import-depthmapx
    imp_p = subparsers.add_parser("import-depthmapx", help="Import DepthmapX MIF/MID results into GeoJSON")
    imp_p.add_argument("--mif", required=True, help="Input MIF file path")
    imp_p.add_argument("--output", required=True, help="Output GeoJSON path")
    imp_p.add_argument(
        "--source-crs",
        default=None,
        help="Source projected CRS of MIF coordinates (e.g. EPSG:32630, local; auto-detected if present)",
    )

    args = parser.parse_args()
    if args.command == "clean":
        cmd_clean(args)
    elif args.command == "export-depthmapx":
        cmd_export_depthmapx(args)
    elif args.command == "solve":
        cmd_solve(args)
    elif args.command == "import-depthmapx":
        cmd_import_depthmapx(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
