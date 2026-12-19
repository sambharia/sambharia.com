#!/usr/bin/env python3
"""Generate the Places card's inline SVG map from Natural Earth data.

Natural Earth 1:110m country polygons are public domain. The output is a
theme-aware SVG (countries are styled with CSS classes from _sass/_life.scss).

Usage:
    python3 scripts/build_places_map.py \
        --output _includes/life-map.svg
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.request
from pathlib import Path

SOURCE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_110m_admin_0_countries.geojson"
)

# Equirectangular crop that keeps every inhabited continent and drops Antarctica.
LON_MIN, LON_MAX = -170.0, 180.0
LAT_MIN, LAT_MAX = -56.0, 84.0
WIDTH = 900
HEIGHT = round(WIDTH * (LAT_MAX - LAT_MIN) / (LON_MAX - LON_MIN))

VISITED = {"IN", "JP", "TH", "AE"}
HOME = "IN"

# label, code, lon, lat, label dx, dy, text-anchor
PLACES = [
    ("India · home", "IN", 78.9, 22.0, 0, 25, "middle"),
    ("Dubai, UAE", "AE", 54.3, 24.0, -10, -12, "end"),
    ("Thailand", "TH", 101.0, 15.9, 10, 23, "start"),
    ("Japan", "JP", 138.3, 36.2, -8, -14, "end"),
]


def project(lon: float, lat: float) -> tuple[float, float]:
    x = (lon - LON_MIN) / (LON_MAX - LON_MIN) * WIDTH
    y = (LAT_MAX - lat) / (LAT_MAX - LAT_MIN) * HEIGHT
    return x, y


def clip_polygon(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Clip a projected polygon to the map rectangle (Sutherland–Hodgman)."""

    def clip_edge(
        pts: list[tuple[float, float]], inside, intersect
    ) -> list[tuple[float, float]]:
        if not pts:
            return []
        out = []
        prev = pts[-1]
        prev_in = inside(prev)
        for cur in pts:
            cur_in = inside(cur)
            if cur_in:
                if not prev_in:
                    out.append(intersect(prev, cur))
                out.append(cur)
            elif prev_in:
                out.append(intersect(prev, cur))
            prev, prev_in = cur, cur_in
        return out

    def ix(x0: float):
        def f(p, q):
            t = ((x0 - p[0]) / (q[0] - p[0])) if q[0] != p[0] else 0.0
            return (x0, p[1] + t * (q[1] - p[1]))

        return f

    def iy(y0: float):
        def f(p, q):
            t = ((y0 - p[1]) / (q[1] - p[1])) if q[1] != p[1] else 0.0
            return (p[0] + t * (q[0] - p[0]), y0)

        return f

    pts = points
    pts = clip_edge(pts, lambda p: p[0] >= 0, ix(0))
    pts = clip_edge(pts, lambda p: p[0] <= WIDTH, ix(WIDTH))
    pts = clip_edge(pts, lambda p: p[1] >= 0, iy(0))
    pts = clip_edge(pts, lambda p: p[1] <= HEIGHT, iy(HEIGHT))
    return pts


def simplify(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas–Peucker simplification for a closed-ish polyline."""
    if len(points) <= 3:
        return points

    def perp_dist(p, a, b):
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
            d = perp_dist(pts[i], a, b)
            if d > dmax:
                dmax, idx = d, i
        if dmax > tol:
            left = dp(pts[: idx + 1])
            right = dp(pts[idx:])
            return left[:-1] + right
        return [a, b]

    return dp(points)


def ring_to_path(ring: list[list[float]]) -> str:
    pts = [project(lon, lat) for lon, lat in ring]
    pts = clip_polygon(pts)
    if len(pts) < 3:
        return ""
    # Drop the duplicated closing point before simplifying; restore closure.
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    pts = simplify(pts + [pts[0]], 0.7)[:-1]
    if len(pts) < 3:
        return ""

    # Compute coarse area to drop sub-pixel islands.
    area = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    if abs(area) / 2 < 1.5:
        return ""

    # Integer pixel coordinates keep the inline SVG small without visible loss.
    out: list[tuple[int, int]] = []
    for x, y in pts:
        p = (round(x), round(y))
        if not out or out[-1] != p:
            out.append(p)
    if len(out) < 3:
        return ""
    return "M" + "L".join(f"{x} {y}" for x, y in out) + "Z"


def geometry_to_path(geometry: dict) -> str:
    gtype = geometry["type"]
    coords = geometry["coordinates"]
    polygons = [coords] if gtype == "Polygon" else coords
    return "".join(
        part
        for polygon in polygons
        for ring in polygon
        if (part := ring_to_path(ring))
    )


def build() -> str:
    with urllib.request.urlopen(SOURCE_URL, timeout=60) as resp:
        data = json.load(resp)

    rest_parts: list[str] = []
    visited_parts: dict[str, str] = {}

    for feature in data["features"]:
        props = feature["properties"]
        code = props.get("ISO_A2") or props.get("ADM0_A3") or ""
        geometry = feature.get("geometry")
        if not geometry:
            continue
        path = geometry_to_path(geometry)
        if not path:
            continue
        if code in VISITED:
            visited_parts[code] = path
        else:
            rest_parts.append(path)

    routes = []
    home_lon, home_lat = 78.9, 22.0
    hx, hy = project(home_lon, home_lat)
    for name, code, lon, lat, dx, dy, anchor in PLACES:
        if code == HOME:
            continue
        px, py = project(lon, lat)
        mx, my = (hx + px) / 2, (hy + py) / 2
        lift = max(16.0, abs(px - hx) * 0.22)
        routes.append(
            f'<path class="map-route" d="M{hx:.1f} {hy:.1f} '
            f'Q{mx:.1f} {my - lift:.1f} {px:.1f} {py:.1f}"/>'
        )

    pins = []
    for name, code, lon, lat, dx, dy, anchor in PLACES:
        px, py = project(lon, lat)
        classes = "map-pin map-pin--home" if code == HOME else "map-pin"
        pins.append(
            f'<g class="{classes}">'
            f'<circle class="map-pin-halo" cx="{px:.1f}" cy="{py:.1f}" r="9"/>'
            f'<circle class="map-pin-dot" cx="{px:.1f}" cy="{py:.1f}" r="3.6"/>'
            f'<text class="map-label" x="{px + dx:.1f}" y="{py + dy:.1f}" '
            f'text-anchor="{anchor}">{name}</text>'
            f"</g>"
        )

    visited_svg = []
    for code, path in visited_parts.items():
        cls = "map-home" if code == HOME else "map-visited"
        visited_svg.append(f'<path class="{cls}" d="{path}"/>')

    return (
        f'<svg class="life-map" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-label="World map highlighting India as home, with Japan, '
        f'Thailand and Dubai in the UAE visited">\n'
        f"  <title>Places visited: India (home), Japan, Thailand, Dubai (UAE)</title>\n"
        f'  <path class="map-land" d="{"".join(rest_parts)}"/>\n'
        + "".join(visited_svg)
        + "\n  "
        + "\n  ".join(routes)
        + "\n  "
        + "\n  ".join(pins)
        + "\n</svg>\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="_includes/life-map.svg")
    args = parser.parse_args()
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
