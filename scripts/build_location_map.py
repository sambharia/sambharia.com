#!/usr/bin/env python3
"""Generate the Location tile's static dark city map SVG.

City-level Bengaluru (OpenStreetMap, ODbL): the public city boundary, water,
parks and arterial roads rendered as one committed, self-contained SVG in a
dark blue/green map style. No street names, neighbourhoods, coordinates,
device location, or runtime map requests: the tile never fetches map data.

Usage:
    python3 scripts/build_location_map.py --output assets/images/life/location-map.svg

Offline regeneration (no network):
    python3 scripts/build_location_map.py \
        --boundary blr-boundary.json --elements blr-map-data.json \
        --output assets/images/life/location-map.svg

The committed SVG is additionally minified with svgo (multipass, precision 1,
viewBox/title/desc kept). No third-party service is contacted at page load.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

USER_AGENT = "sambharia.com life dashboard static map build (one-off)"
BOUNDARY_URL = (
    "https://nominatim.openstreetmap.org/lookup?"
    "osm_ids=R7902476&format=geojson&polygon_geojson=1"
)
# City-level bounding box, not a device position.
BBOX = (12.80, 77.35, 13.20, 77.90)  # south, west, north, east
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_QUERY = """
[out:json][timeout:90][bbox:12.80,77.35,13.20,77.90];
(
  way["natural"="water"];
  relation["natural"="water"];
  way["waterway"~"river|canal"];
  way["leisure"~"park|garden|nature_reserve"];
  relation["leisure"~"park|garden|nature_reserve"];
  way["landuse"~"forest|grass|recreation_ground"];
  relation["landuse"~"forest|grass|recreation_ground"];
  way["highway"~"motorway|trunk|primary|secondary"];
);
out geom;
"""

WIDTH = 840
HEIGHT = 600

# Dark map palette (land / water / parks / roads), like ana.sh's dark map.
LAND = "#161a23"
LAND_EDGE = "#2a3242"
WATER = "#1e4874"
WATER_EDGE = "#3874ad"
PARK = "#1e4034"
PARK_EDGE = "#2f5f4a"
ROAD_MINOR = "#2b3342"
ROAD_MAJOR = "#414d64"

WATER_TAGS = (("natural", "water"), ("landuse", "basin"), ("landuse", "reservoir"))
PARK_TAGS = (
    ("leisure", "park"),
    ("leisure", "garden"),
    ("leisure", "nature_reserve"),
    ("landuse", "forest"),
    ("landuse", "grass"),
    ("landuse", "recreation_ground"),
    ("natural", "wood"),
)
MAJOR_ROADS = {"motorway", "trunk", "primary"}
MINOR_ROADS = {"secondary"}


def fetch(url: str, data: bytes | None = None):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as resp:
        return json.load(resp)


def load_sources(boundary: Path | None, elements: Path | None):
    boundary_data = (
        json.loads(boundary.read_text()) if boundary else fetch(BOUNDARY_URL)
    )
    elements_data = (
        json.loads(elements.read_text())
        if elements
        else fetch(OVERPASS_URL, OVERPASS_QUERY.encode())
    )
    return boundary_data, elements_data


def boundary_ring(boundary_data) -> list[tuple[float, float]]:
    geometry = boundary_data["features"][0]["geometry"]
    coords = geometry["coordinates"]
    polygons = [coords] if geometry["type"] == "Polygon" else coords
    ring = max((polygon[0] for polygon in polygons), key=len)
    if ring and ring[0] == ring[-1]:
        ring = ring[:-1]
    return [(float(lon), float(lat)) for lon, lat in ring]


class Projection:
    def __init__(self, ring: list[tuple[float, float]]):
        lons = [p[0] for p in ring]
        lats = [p[1] for p in ring]
        self.min_lon, self.max_lon = min(lons), max(lons)
        self.min_lat, self.max_lat = min(lats), max(lats)
        span_x = max(self.max_lon - self.min_lon, 1e-6)
        span_y = max(self.max_lat - self.min_lat, 1e-6)
        # Zoom slightly past the boundary so the city fills the wide tile
        # edge-to-edge instead of floating in empty margins.
        pad_lon = span_x * 0.03
        pad_lat = span_y * 0.03
        self.min_lon -= pad_lon
        self.max_lon += pad_lon
        self.min_lat -= pad_lat
        self.max_lat += pad_lat
        span_x = self.max_lon - self.min_lon
        span_y = self.max_lat - self.min_lat
        padding = 0.0
        self.scale = min((WIDTH - 2 * padding) / span_x, (HEIGHT - 2 * padding) / span_y)
        self.offset_x = (WIDTH - span_x * self.scale) / 2
        self.offset_y = (HEIGHT - span_y * self.scale) / 2

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        return (
            self.offset_x + (lon - self.min_lon) * self.scale,
            self.offset_y + (self.max_lat - lat) * self.scale,
        )


def path_from_geometry(geometry, project, close: bool) -> str:
    points = [project(point["lon"], point["lat"]) for point in geometry]
    if len(points) < (3 if close else 2):
        return ""
    chunks = [f"M{points[0][0]:.1f} {points[0][1]:.1f}"]
    chunks += [f"L{x:.1f} {y:.1f}" for x, y in points[1:]]
    if close:
        chunks.append("Z")
    return "".join(chunks)


def collect_shapes(elements, project):
    water, parks, rivers, minor_roads, major_roads = [], [], [], [], []
    for element in elements:
        tags = element.get("tags", {})
        kind = element.get("type")
        if kind == "way":
            geometry = element.get("geometry") or []
            highway = tags.get("highway", "")
            if highway in MAJOR_ROADS or highway in MINOR_ROADS:
                path = path_from_geometry(geometry, project, close=False)
                if not path:
                    continue
                (major_roads if highway in MAJOR_ROADS else minor_roads).append(path)
                continue
            is_water = any(tags.get(k) == v for k, v in WATER_TAGS)
            is_park = any(tags.get(k) == v for k, v in PARK_TAGS)
            if tags.get("waterway") in ("river", "canal"):
                path = path_from_geometry(geometry, project, close=False)
                if path:
                    rivers.append(path)
                continue
            if not (is_water or is_park):
                continue
            path = path_from_geometry(geometry, project, close=True)
            if not path:
                continue
            (water if is_water else parks).append(path)
        elif kind == "relation":
            # Multipolygons: outer rings filled, inner rings cut out (evenodd).
            is_water = any(tags.get(k) == v for k, v in WATER_TAGS)
            is_park = any(tags.get(k) == v for k, v in PARK_TAGS)
            if not (is_water or is_park):
                continue
            outers, inners = [], []
            for member in element.get("members", []):
                if member.get("type") != "way" or not member.get("geometry"):
                    continue
                path = path_from_geometry(member["geometry"], project, close=True)
                if not path:
                    continue
                (inners if member.get("role") == "inner" else outers).append(path)
            if not outers:
                continue
            (water if is_water else parks).append("".join(outers + inners))
    return water, parks, rivers, minor_roads, major_roads


def build(boundary_data, elements_data) -> str:
    ring = boundary_ring(boundary_data)
    project = Projection(ring)
    boundary_path = path_from_geometry(
        [{"lon": lon, "lat": lat} for lon, lat in ring], project, close=True
    )
    water, parks, rivers, minor_roads, major_roads = collect_shapes(
        elements_data.get("elements", []), project
    )

    def layer(paths: list[str], fill: str, extra: str = "") -> str:
        joined = "".join(paths)
        if not joined:
            return ""
        return f'    <path d="{joined}" fill="{fill}" fill-rule="evenodd" {extra}/>\n'

    def strokes(paths: list[str], color: str, width: float, opacity: float) -> str:
        joined = "".join(paths)
        if not joined:
            return ""
        return (
            f'    <path d="{joined}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>\n'
        )

    # svgo-friendly: keep title/desc, the viewBox and role="img".
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-labelledby="loc-map-title loc-map-desc">\n',
        '  <title id="loc-map-title">Dark city-level map of Bengaluru, India</title>\n',
        '  <desc id="loc-map-desc">Static city-level map of Bengaluru showing its '
        "boundary, water, parks and arterial roads. No street names, neighbourhoods "
        "or coordinates. Map data &#169; OpenStreetMap contributors.</desc>\n",
        "  <defs>\n",
        f'    <clipPath id="loc-city-clip"><path d="{boundary_path}"/></clipPath>\n',
        "  </defs>\n",
        f'  <rect width="{WIDTH}" height="{HEIGHT}" fill="{LAND}"/>\n',
        '  <g clip-path="url(#loc-city-clip)">\n',
        layer(parks, PARK, f'stroke="{PARK_EDGE}" stroke-width="0.8"'),
        layer(water, WATER, f'stroke="{WATER_EDGE}" stroke-width="1"'),
        strokes(minor_roads, ROAD_MINOR, 1.1, 0.75),
        strokes(major_roads, ROAD_MAJOR, 2.0, 0.9),
        strokes(rivers, WATER_EDGE, 2.2, 0.85),
        "  </g>\n",
        f'  <path class="loc-map-boundary" d="{boundary_path}" fill="none" '
        f'stroke="{LAND_EDGE}" stroke-width="1.6" stroke-linejoin="round"/>\n',
        "</svg>\n",
    ]
    return "".join(svg)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="assets/images/life/location-map.svg")
    parser.add_argument("--boundary", type=Path, default=None)
    parser.add_argument("--elements", type=Path, default=None)
    args = parser.parse_args()
    boundary_data, elements_data = load_sources(args.boundary, args.elements)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(boundary_data, elements_data), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
