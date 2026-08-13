"""
Parse WGS84 positions from an EPANET .inp [GEODATA] section.

Hydraulic [COORDINATES] stay in EPANET schematic units. Geographic
lat/lng used by the live leak map are read only from the same .inp
file the simulator is solving — never from a hardcoded city table.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple


GeoPoint = Tuple[float, float]


def parse_inp_geodata(inp_path: str) -> Dict[str, GeoPoint]:
    """Return {node_id: (lat, lng)} including optional CITY map center."""
    geo: Dict[str, GeoPoint] = {}
    in_section = False

    try:
        with open(inp_path, encoding="utf-8") as handle:
            for raw in handle:
                stripped = raw.strip()
                if not stripped:
                    continue
                if stripped.startswith("[") and "]" in stripped:
                    section = stripped.split("]")[0][1:].strip().upper()
                    in_section = section == "GEODATA"
                    continue
                if not in_section:
                    continue
                line = stripped.split(";")[0].strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) < 3:
                    continue
                node_id, lat_s, lng_s = parts[0], parts[1], parts[2]
                try:
                    geo[node_id] = (float(lat_s), float(lng_s))
                except ValueError:
                    continue
    except OSError:
        return {}

    return geo


def lookup_point(geo: Dict[str, GeoPoint], node_id: Optional[str]) -> Optional[GeoPoint]:
    if not node_id:
        return None
    return geo.get(node_id)


def interpolate_pipe(
    geo: Dict[str, GeoPoint],
    start_node: str,
    end_node: str,
    toward_node: Optional[str] = None,
    t: float = 0.5,
) -> Optional[GeoPoint]:
    """
    Place a leak on a pipe using only INP geodata of its EPANET endpoints.

    If `toward_node` is one endpoint (the EPANET leak junction), bias the
    pin 70% of the way toward that junction so the map matches the node
    where EPANET injects extra demand.
    """
    start = geo.get(start_node)
    end = geo.get(end_node)
    if not start or not end:
        return lookup_point(geo, toward_node)

    if toward_node == start_node:
        t = 0.3
    elif toward_node == end_node:
        t = 0.7

    lat = start[0] + (end[0] - start[0]) * t
    lng = start[1] + (end[1] - start[1]) * t
    return (round(lat, 6), round(lng, 6))


def resolve_leak_coordinates(
    geo: Dict[str, GeoPoint],
    node_id: Optional[str],
    pipe_id: Optional[str],
    pipes: list,
) -> Tuple[Optional[float], Optional[float], str]:
    """
    Resolve a leak pin strictly from EPANET [GEODATA].

    Preference:
      1. Interpolate along the leak pipe using endpoint geodata
      2. Exact junction geodata for the leak node
    """
    if pipe_id:
        for pipe in pipes:
            pid = pipe["id"] if isinstance(pipe, dict) else pipe.id
            if pid != pipe_id:
                continue
            start = pipe["start_node"] if isinstance(pipe, dict) else pipe.start_node
            end = pipe["end_node"] if isinstance(pipe, dict) else pipe.end_node
            point = interpolate_pipe(geo, start, end, toward_node=node_id)
            if point:
                return point[0], point[1], "epanet-inp-geodata-pipe"
            break

    point = lookup_point(geo, node_id)
    if point:
        return point[0], point[1], "epanet-inp-geodata-node"

    return None, None, "epanet-inp-geodata-missing"


def map_center(geo: Dict[str, GeoPoint]) -> Optional[GeoPoint]:
    if "CITY" in geo:
        return geo["CITY"]
    points = [pt for key, pt in geo.items() if key != "CITY"]
    if not points:
        return None
    lat = sum(p[0] for p in points) / len(points)
    lng = sum(p[1] for p in points) / len(points)
    return (round(lat, 6), round(lng, 6))
