#!/usr/bin/env python3
"""Generate the Location tile's static city-level map SVG.

The outline is the public city boundary of Bengaluru (OpenStreetMap
relation 7902476, ODbL), projected to plain pixel coordinates, simplified,
and rendered as a self-contained SVG. It is city-level only: no streets,
neighbourhood labels, coordinates, device location, or runtime map requests.
The generated SVG is committed; Jekyll and the browser never fetch map data.

Usage:
    python3 scripts/build_location_map.py \
        --output assets/images/life/location-map.svg

Pass --input <geojson> to regenerate offline from a previously saved
Nominatim GeoJSON response.
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.request
from pathlib import Path

SOURCE_URL = (
    "https://nominatim.openstreetmap.org/lookup?"
    "osm_ids=R7902476&format=geojson&polygon_geojson=1"
)
USER_AGENT = "sambharia.com life dashboard static map build (one-off)"

WIDTH = 420
HEIGHT = 320
PADDING = 26.0
SIMPLIFY_TOLERANCE = 0.0012  # degrees, roughly 130 m

ACCENT = "#8b7cf6"


def load_ring(source_url: str, input_path: Path | None) -> list[list[float]]:
    if input_path is not None:
        data = json.loads(input_path.read_text(encoding="utf-8"))
    else:
        request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as resp:
            data = json.load(resp)
    geometry = data["features"][0]["geometry"]
    coords = geometry["coordinates"]
    polygons = [coords] if geometry["type"] == "Polygon" else coords
    # Use the outer ring of the largest polygon; city-level outline only.
    ring = max((polygon[0] for polygon in polygons), key=len)
    if ring and ring[0] == ring[-1]:
        ring = ring[:-1]
    return ring


def simplify(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker simplification for a closed ring."""
    if len(points) <= 4:
        return points

    def segment_distance(p, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx == 0 and dy == 0:
            return math.hypot(p[0] - a[0], p[1] - a[1])
        return abs(dy * p[0] - dx * p[1] + b[0] * a[1] - b[1] * a[0]) / math.hypot(dx, dy)

    def dp(pts):
        if len(pts) < 3:
            return pts
        a, b = pts[0], pts[-1]
        idx, dmax = 0, 0.0
        for i in range(1, len(pts) - 1):
            d = segment_distance(pts[i], a, b)
            if d > dmax:
                dmax, idx = d, i
        if dmax > tol:
            left = dp(pts[: idx + 1])
            right = dp(pts[idx:])
            return left[:-1] + right
        return [a, b]

    # Split the ring at its two far-apart ends so simplification stays stable.
    split = len(points) // 2
    first = dp(points[: split + 1])
    second = dp(points[split:] + [points[0]])
    return first[:-1] + second[:-1]


def project(ring: list[tuple[float, float]]) -> list[tuple[float, float]]:
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)
    span_x = max(max_lon - min_lon, 1e-6)
    span_y = max(max_lat - min_lat, 1e-6)
    scale = min((WIDTH - 2 * PADDING) / span_x, (HEIGHT - 2 * PADDING) / span_y)
    offset_x = (WIDTH - span_x * scale) / 2
    offset_y = (HEIGHT - span_y * scale) / 2
    return [
        (
            offset_x + (lon - min_lon) * scale,
            offset_y + (max_lat - lat) * scale,
        )
        for lon, lat in ring
    ]


def build(ring: list[list[float]]) -> str:
    simplified = simplify([(float(lon), float(lat)) for lon, lat in ring], SIMPLIFY_TOLERANCE)
    points: list[tuple[int, int]] = []
    for x, y in project(simplified):
        rounded = (round(x), round(y))
        if not points or points[-1] != rounded:
            points.append(rounded)
    path = "M" + "L".join(f"{x} {y}" for x, y in points) + "Z"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-labelledby="loc-map-title loc-map-desc">\n'
        f'  <title id="loc-map-title">City-level outline map of Bengaluru, India</title>\n'
        f'  <desc id="loc-map-desc">Static city boundary outline of Bengaluru at '
        f"city level. Map data &copy; OpenStreetMap contributors.</desc>\n"
        f"  <defs>\n"
        f'    <pattern id="loc-map-grid" width="24" height="24" patternUnits="userSpaceOnUse">\n'
        f'      <path d="M24 0H0V24" fill="none" stroke="{ACCENT}" stroke-opacity="0.14" stroke-width="1"/>\n'
        f"    </pattern>\n"
        f"  </defs>\n"
        f'  <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#loc-map-grid)"/>\n'
        f'  <path class="loc-map-boundary" d="{path}" fill="{ACCENT}" fill-opacity="0.26" '
        f'stroke="{ACCENT}" stroke-opacity="0.9" stroke-width="1.6" stroke-linejoin="round"/>\n'
        f"</svg>\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="assets/images/life/location-map.svg")
    parser.add_argument("--input", type=Path, default=None)
    args = parser.parse_args()
    ring = load_ring(SOURCE_URL, args.input)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(ring), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
