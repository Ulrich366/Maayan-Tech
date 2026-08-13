"""Standalone smoke for Maayan flowing-points helpers (no FastAPI deps)."""
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from typing import Optional


def _normalize_search_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _google_maps_point_url(lat, lng):
    if lat is None or lng is None:
        return None
    return f"https://maps.google.com/?q={lat},{lng}"


def _google_maps_overview_url(points):
    coords = [
        (p.get("latitude"), p.get("longitude"))
        for p in points
        if p.get("latitude") is not None and p.get("longitude") is not None
    ]
    if not coords:
        return None
    if len(coords) == 1:
        return _google_maps_point_url(coords[0][0], coords[0][1])
    path = "/".join(f"{lat},{lng}" for lat, lng in coords)
    return f"https://www.google.com/maps/dir/{path}"


def _share_map_url(city, points, base="https://maayantech1.up.railway.app"):
    node_ids = [str(p.get("node_id")) for p in points if p.get("node_id")]
    qs = []
    if city:
        qs.append(f"city={city}")
    if node_ids:
        qs.append(f"nodes={','.join(node_ids)}")
    suffix = f"?{'&'.join(qs)}" if qs else ""
    return f"{base}/share/flowing{suffix}"


def _is_node_flowing(node, leak_node_id: Optional[str]) -> bool:
    status = (getattr(node, "status", "") or "").lower()
    if status in ("leak", "burst"):
        return False
    if bool(getattr(node, "is_anomaly", False)):
        return False
    if leak_node_id and node.id == leak_node_id:
        return False
    return True


@dataclass
class FakeNode:
    id: str
    status: str = "normal"
    is_anomaly: bool = False


def main() -> None:
    assert _normalize_search_text("Cité des Palmiers") == "cite des palmiers"
    assert _normalize_search_text("  Douala  ") == "douala"

    leak = FakeNode(id="J7", status="leak")
    ok = FakeNode(id="J1", status="normal", is_anomaly=False)
    anomalous = FakeNode(id="J2", status="normal", is_anomaly=True)

    assert _is_node_flowing(ok, None) is True
    assert _is_node_flowing(ok, "J7") is True
    assert _is_node_flowing(ok, "J1") is False
    assert _is_node_flowing(leak, None) is False
    assert _is_node_flowing(anomalous, None) is False
    assert math.isfinite(1.0)

    pts = [
        {"node_id": "J1", "latitude": 4.05, "longitude": 9.76},
        {"node_id": "J2", "latitude": 4.06, "longitude": 9.77},
    ]
    assert _google_maps_point_url(4.05, 9.76) == "https://maps.google.com/?q=4.05,9.76"
    assert "maps/dir/" in (_google_maps_overview_url(pts) or "")
    assert _share_map_url("douala", pts).endswith("share/flowing?city=douala&nodes=J1,J2")

    print("maayan flowing-points helpers OK")


if __name__ == "__main__":
    main()
