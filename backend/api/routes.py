"""
FastAPI REST API routes for Maayan.
All simulation, leak detection, and reporting endpoints.
"""

import time
import json
import math
import os
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Depends, Query, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from loguru import logger

from backend.iot.telemetry import registry as iot_registry
from backend.api.auth import require_auth, auth_router, require_operator, UserInfo
from backend.gov.reports import archive_ai_report


def _safe_json(obj: Any) -> Any:
    """Recursively convert numpy/non-serializable types to plain Python types."""
    import numpy as np
    if isinstance(obj, dict):
        return {k: _safe_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_safe_json(v) for v in obj]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj

# Import shared state (set by app.py at startup)
_simulator = None
_detector = None
_reporter = None
_history: List[Dict] = []


def set_services(simulator, detector, reporter):
    """Inject service singletons from app startup."""
    global _simulator, _detector, _reporter
    _simulator = simulator
    _detector = detector
    _reporter = reporter


def _display_snapshot() -> Dict[str, Any]:
    from backend.iot.live_snapshot import get_display_snapshot
    if _simulator is None:
        raise HTTPException(503, "Simulator not ready")
    return get_display_snapshot(_simulator)


# Public routes (login + machine-to-machine IoT ingest)
public_router = APIRouter(prefix="/api", tags=["maayan-public"])

# Operator dashboard routes — require JWT when AUTH_ENABLED=true
router = APIRouter(prefix="/api", tags=["maayan"], dependencies=[Depends(require_auth)])


# ── Request / Response Models ──────────────────────────────────────────────────

class ScenarioRequest(BaseModel):
    scenario: str  # normal | small | medium | burst

class NetworkSelectRequest(BaseModel):
    city: str  # douala | bafoussam

class ReportRequest(BaseModel):
    language: str = "en"   # en | fr
    context: Optional[str] = None

class ScenarioResponse(BaseModel):
    success: bool
    scenario: str
    message: str

class IoTTelemetryRequest(BaseModel):
    """Payload from an ESP32/LoRa gateway or MQTT bridge."""
    node_id: str
    pressure: float = Field(..., description="Pressure reading in bar")
    device_type: str = "esp32"
    battery_level: Optional[float] = None
    rssi: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    firmware_version: Optional[str] = None
    status: str = "normal"


class PipeAssetUpdate(BaseModel):
    material: Optional[str] = None
    install_year: Optional[int] = None
    wall_thickness_mm: Optional[float] = None
    notes: Optional[str] = None
    diameter_mm: Optional[float] = None
    log_attention: Optional[bool] = None
    clear_attention: Optional[bool] = None


def _verify_iot_ingest_key(x_maayan_key: Optional[str] = Header(None)):
    """Optional API key guard for the telemetry ingest endpoint."""
    expected = os.getenv("IOT_INGEST_API_KEY", "")
    if expected and x_maayan_key != expected:
        raise HTTPException(401, "Invalid or missing X-Maayan-Key header")


def _verify_flowing_points_key(x_maayan_key: Optional[str] = Header(None)):
    """
    Optional API key for machine-to-machine flowing-points reads.
    Prefer FLOWING_POINTS_API_KEY; fall back to IOT_INGEST_API_KEY.
    When neither is set, the endpoint stays open (local/dev).
    """
    expected = os.getenv("FLOWING_POINTS_API_KEY") or os.getenv("IOT_INGEST_API_KEY", "")
    if expected and x_maayan_key != expected:
        raise HTTPException(401, "Invalid or missing X-Maayan-Key header")


def _normalize_search_text(value: str) -> str:
    """Lowercase + strip accents for city/quarter matching."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


PUBLIC_MAP_BASE_URL = os.getenv(
    "PUBLIC_MAP_BASE_URL", "https://maayantech1.up.railway.app"
).rstrip("/")


def _google_maps_point_url(lat: Optional[float], lng: Optional[float]) -> Optional[str]:
    if lat is None or lng is None:
        return None
    return f"https://maps.google.com/?q={lat},{lng}"


def _google_maps_overview_url(points: List[Dict[str, Any]]) -> Optional[str]:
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


def _share_map_url(city: Optional[str], points: List[Dict[str, Any]]) -> str:
    city_key = city or (str(points[0]["city"]) if points else "")
    node_ids = [str(p.get("node_id")) for p in points if p.get("node_id")]
    qs = []
    if city_key:
        qs.append(f"city={city_key}")
    if node_ids:
        qs.append(f"nodes={','.join(node_ids)}")
    suffix = f"?{'&'.join(qs)}" if qs else ""
    return f"{PUBLIC_MAP_BASE_URL}/share/flowing{suffix}"


def _map_center(points: List[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    coords = [
        (float(p["latitude"]), float(p["longitude"]))
        for p in points
        if p.get("latitude") is not None and p.get("longitude") is not None
    ]
    if not coords:
        return None
    lat = sum(c[0] for c in coords) / len(coords)
    lng = sum(c[1] for c in coords) / len(coords)
    return {"lat": round(lat, 6), "lng": round(lng, 6)}


def _is_node_flowing(node: Dict[str, Any], leak_node_id: Optional[str]) -> bool:
    """
    Phase-1 flowing rule: junction is flowing when it is not the active leak
    target and not flagged anomalous / leak / burst.
    """
    status = (node.get("status") or "").lower()
    if status in ("leak", "burst", "offline"):
        return False
    if node.get("has_sensor") is False:
        return False
    if node.get("online") is False:
        return False
    if bool(node.get("is_anomaly")):
        return False
    if leak_node_id and node.get("id") == leak_node_id:
        return False
    return True


def _snapshot_flowing_points(city: str) -> List[Dict[str, Any]]:
    """Build flowing-point payloads from the live cache — never switch EPANET cities."""
    from backend.epanet.simulator import NETWORKS
    from backend.gov.live_cache import get_live

    city_key = city.lower().strip()
    if city_key not in NETWORKS:
        raise HTTPException(400, f"Unknown network: {city}")

    live = get_live(city_key)
    network = (live or {}).get("network") or {}
    nodes = network.get("nodes") or []
    if not nodes:
        return []

    leak = (live or {}).get("leak_analysis") or {}
    leak_node_id = leak.get("node_id") if leak.get("detected") else None
    updated_at = (live or {}).get("updated_at") or datetime.utcnow().isoformat() + "Z"
    city_label = network.get("city_label") or NETWORKS[city_key]["label"]
    points: List[Dict[str, Any]] = []
    for node in nodes:
        lat = node.get("lat")
        lng = node.get("lng")
        points.append({
            "external_id": f"{city_key}:{node.get('id')}",
            "city": city_key,
            "city_label": city_label,
            "node_id": node.get("id"),
            "name": node.get("name"),
            "flowing": _is_node_flowing(node, leak_node_id),
            "pressure": node.get("pressure"),
            "status": node.get("status"),
            "is_anomaly": bool(node.get("is_anomaly")),
            "latitude": lat,
            "longitude": lng,
            "google_maps_url": _google_maps_point_url(lat, lng),
            "updated_at": updated_at,
        })
    return points


def _collect_flowing_points(city: Optional[str] = None) -> List[Dict[str, Any]]:
    from backend.epanet.simulator import NETWORKS

    if city:
        return _snapshot_flowing_points(city)

    all_points: List[Dict[str, Any]] = []
    for city_key in NETWORKS.keys():
        all_points.extend(_snapshot_flowing_points(city_key))
    return all_points


#
# Public flowing-points API (Venda sync / machine clients)
#


@public_router.get("/flowing-points")
async def get_flowing_points(
    city: Optional[str] = Query(None, description="douala | bafoussam; omit for all"),
    flowing_only: bool = Query(False, description="If true, return only flowing=true points"),
    _: None = Depends(_verify_flowing_points_key),
):
    """
    Read-only junction list with a phase-1 flowing flag for WhatsApp / sync clients.
    Does not alter leak detection or dashboard behavior beyond a brief city switch
    when a non-active city is requested (restored afterwards).
    """
    points = _collect_flowing_points(city)
    if flowing_only:
        points = [p for p in points if p.get("flowing")]
    return JSONResponse(content=_safe_json({
        "count": len(points),
        "points": points,
        "share_map_url": _share_map_url(city, points),
        "google_maps_overview_url": _google_maps_overview_url(points),
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }))


@public_router.get("/flowing-points/search")
async def search_flowing_points(
    q: str = Query(..., min_length=1, description="City or quarter name substring"),
    flowing_only: bool = Query(True, description="Default true: only flowing points"),
    limit: int = Query(5, ge=1, le=50),
    _: None = Depends(_verify_flowing_points_key),
):
    """Case-insensitive match on city id, city label, or quarter name."""
    needle = _normalize_search_text(q)
    if not needle:
        raise HTTPException(400, "Query q is required")

    points = _collect_flowing_points(None)
    matches: List[Dict[str, Any]] = []
    for point in points:
        if flowing_only and not point.get("flowing"):
            continue
        haystacks = [
            _normalize_search_text(str(point.get("city") or "")),
            _normalize_search_text(str(point.get("city_label") or "")),
            _normalize_search_text(str(point.get("name") or "")),
            _normalize_search_text(str(point.get("node_id") or "")),
        ]
        if any(needle in h or h in needle for h in haystacks if h):
            matches.append(point)

    # Prefer exact quarter name matches first
    def sort_key(p: Dict[str, Any]):
        name_n = _normalize_search_text(str(p.get("name") or ""))
        city_n = _normalize_search_text(str(p.get("city") or ""))
        exact = 0 if name_n == needle else (1 if needle in name_n else 2)
        city_boost = 0 if city_n == needle or needle in city_n else 1
        return (exact, city_boost, name_n)

    matches.sort(key=sort_key)
    trimmed = matches[:limit]
    city_key = trimmed[0]["city"] if trimmed else None
    return JSONResponse(content=_safe_json({
        "query": q,
        "count": len(trimmed),
        "points": trimmed,
        "share_map_url": _share_map_url(city_key, trimmed),
        "google_maps_overview_url": _google_maps_overview_url(trimmed),
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }))


@public_router.get("/public/flowing-map")
async def get_public_flowing_map(
    city: Optional[str] = Query(None, description="douala | bafoussam; omit for all"),
    nodes: Optional[str] = Query(None, description="Comma-separated node ids to highlight"),
    flowing_only: bool = Query(True),
):
    """
    Unauthenticated map payload for WhatsApp share links.
    Returns names, flowing flag, and WGS84 coordinates only.
    """
    wanted_nodes = {
        part.strip().upper()
        for part in (nodes or "").split(",")
        if part.strip()
    }
    points = _collect_flowing_points(city)
    if flowing_only:
        points = [
            p for p in points
            if p.get("flowing") or (
                wanted_nodes and str(p.get("node_id") or "").upper() in wanted_nodes
            )
        ]
    if wanted_nodes:
        highlighted = [
            p for p in points
            if str(p.get("node_id") or "").upper() in wanted_nodes
        ]
        others = [
            p for p in points
            if str(p.get("node_id") or "").upper() not in wanted_nodes
        ]
        # Keep requested junctions first so the shared map matches the WAHA list
        points = highlighted + others

    display = []
    for point in points:
        node_id = str(point.get("node_id") or "")
        display.append({
            "external_id": point.get("external_id"),
            "city": point.get("city"),
            "city_label": point.get("city_label"),
            "node_id": node_id,
            "name": point.get("name"),
            "flowing": bool(point.get("flowing")),
            "latitude": point.get("latitude"),
            "longitude": point.get("longitude"),
            "google_maps_url": point.get("google_maps_url") or _google_maps_point_url(
                point.get("latitude"), point.get("longitude")
            ),
            "highlighted": node_id.upper() in wanted_nodes if wanted_nodes else bool(point.get("flowing")),
        })

    city_key = city or (display[0]["city"] if display else None)
    city_label = display[0]["city_label"] if display else city_key
    return JSONResponse(content=_safe_json({
        "city": city_key,
        "city_label": city_label,
        "count": len(display),
        "points": display,
        "center": _map_center(display),
        "share_map_url": _share_map_url(city_key, display),
        "google_maps_overview_url": _google_maps_overview_url(display),
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }))


# ── Network Endpoints ──────────────────────────────────────────────────────────

@router.get("/network")
async def get_network():
    """Return the full network topology (nodes + pipes)."""
    return JSONResponse(content=_safe_json(_display_snapshot()))


@router.get("/network/state")
async def get_network_state():
    """Current snapshot — same as /network, aliased for clarity."""
    return await get_network()


@router.get("/nodes")
async def get_nodes():
    """Return all node states."""
    snap_dict = _display_snapshot()
    return JSONResponse(content=_safe_json({"nodes": snap_dict.get("nodes", [])}))


@router.get("/nodes/{node_id}")
async def get_node(node_id: str):
    """Return detailed state for a single node."""
    snap_dict = _display_snapshot()
    wanted = node_id.upper()
    for node in snap_dict.get("nodes", []):
        if node.get("id") == wanted:
            return JSONResponse(content=_safe_json(node))
    raise HTTPException(404, f"Node {node_id} not found")


@router.get("/pressures")
async def get_pressures():
    """Return current pressure readings for all nodes."""
    snap_dict = _display_snapshot()
    return JSONResponse(content=_safe_json({
        "timestamp": snap_dict.get("timestamp"),
        "scenario": snap_dict.get("scenario"),
        "engine": snap_dict.get("engine"),
        "readings": [
            {
                "node_id": n.get("id"),
                "name": n.get("name"),
                "pressure": n.get("pressure"),
                "baseline": n.get("pressure_baseline"),
                "pressure_drop": n.get("pressure_drop"),
                "is_anomaly": bool(n.get("is_anomaly")),
                "status": n.get("status"),
                "has_sensor": n.get("has_sensor"),
                "online": n.get("online"),
            }
            for n in snap_dict.get("nodes", [])
        ],
    }))


@router.get("/networks")
async def list_networks():
    """
    List available simulated city networks (Douala, Bafoussam...) and which
    one is currently active. Each maps to a real, independently-editable
    EPANET .inp file under simulation/ that can be opened directly in
    EPANET Desktop.
    """
    if _simulator is None:
        raise HTTPException(503, "Simulator not ready")
    from backend.epanet.simulator import NETWORKS
    return {
        "active": _simulator.city,
        "networks": [
            {"id": key, "label": cfg["label"], "inp_file": cfg["inp"]}
            for key, cfg in NETWORKS.items()
        ],
    }


@router.post("/networks/select")
async def select_network(request: NetworkSelectRequest, _: UserInfo = Depends(require_operator)):
    """
    Switch the active EPANET city network live. Takes effect on the next
    simulation tick — no restart required.
    """
    if _simulator is None:
        raise HTTPException(503, "Simulator not ready")
    ok = _simulator.set_network(request.city.lower())
    if not ok:
        raise HTTPException(400, f"Unknown network: {request.city}")
    return {"success": True, "active": _simulator.city}


# ── Pipe assets + leak tendency ───────────────────────────────────────────────

_ALLOWED_MATERIALS = {"pvc", "hdpe", "di", "ci", "ac", "steel"}


@router.get("/pipes/assets")
async def get_pipe_assets(city: Optional[str] = Query(None)):
    """Utility pipe register keyed to EPANET pipe IDs (age, material, thickness)."""
    from backend.ai.pipe_assets import list_pipe_assets
    from backend.epanet.simulator import NETWORKS

    city_key = (city or (_simulator.city if _simulator else "douala")).lower().strip()
    if city_key not in NETWORKS:
        raise HTTPException(400, f"Unknown city: {city_key}")
    assets = list_pipe_assets(city_key)
    return JSONResponse(content=_safe_json({
        "city": city_key,
        "count": len(assets),
        "assets": assets,
        "materials": sorted(_ALLOWED_MATERIALS),
        "note": "Seeded defaults until the utility replaces them with surveyed records.",
    }))


@router.put("/pipes/assets/{city}/{pipe_id}")
async def update_pipe_asset(
    city: str,
    pipe_id: str,
    payload: PipeAssetUpdate,
    _: UserInfo = Depends(require_operator),
):
    """Operator update of surveyed pipe condition data."""
    from backend.ai.pipe_assets import upsert_pipe_asset, get_pipe_asset
    from backend.epanet.simulator import NETWORKS

    city_key = city.lower().strip()
    if city_key not in NETWORKS:
        raise HTTPException(400, f"Unknown city: {city_key}")
    if payload.material and payload.material.lower() not in _ALLOWED_MATERIALS:
        raise HTTPException(400, f"material must be one of {sorted(_ALLOWED_MATERIALS)}")
    existing = get_pipe_asset(city_key, pipe_id)
    if not existing:
        raise HTTPException(404, f"Unknown pipe {pipe_id} in {city_key}")
    fields = payload.model_dump(exclude_unset=True)
    if fields.get("material"):
        fields["material"] = fields["material"].lower()
    updated = upsert_pipe_asset(city_key, pipe_id, fields)
    return JSONResponse(content=_safe_json(updated))


@router.get("/pipes/tendencies")
async def get_pipe_tendencies(city: Optional[str] = Query(None)):
    """Live leak-tendency ranking for every EPANET pipe in a city."""
    from backend.ai.leak_tendency import score_live_tendencies
    from backend.gov.live_cache import get_live
    from backend.epanet.simulator import NETWORKS

    city_key = (city or (_simulator.city if _simulator else "douala")).lower().strip()
    if city_key not in NETWORKS:
        raise HTTPException(400, f"Unknown city: {city_key}")
    live = get_live(city_key)
    if live and live.get("network"):
        tendencies = live.get("leak_tendencies") or score_live_tendencies(
            city_key, live["network"], live.get("leak_analysis"), _detector
        )
        return JSONResponse(content=_safe_json(tendencies))
    if _simulator is None or _detector is None:
        raise HTTPException(503, "Simulator not ready")
    if _simulator.city != city_key:
        raise HTTPException(404, f"No live field data yet for {city_key}")
    snap_dict = _display_snapshot()
    report = _detector.analyze(snap_dict)
    report_dict = _detector.to_dict(report)
    return JSONResponse(content=_safe_json(
        score_live_tendencies(city_key, snap_dict, report_dict, _detector)
    ))


# ── Leak Detection Endpoints ──────────────────────────────────────────────────

@router.get("/leaks")
async def get_leaks():
    """Run full leak detection analysis and return LeakReport."""
    if _simulator is None or _detector is None:
        raise HTTPException(503, "Services not ready")
    snap_dict = _display_snapshot()
    report = _detector.analyze(snap_dict)
    result = _safe_json(_detector.to_dict(report))

    # Store in history if a leak is detected
    if report.detected:
        _store_history(result)

    return JSONResponse(content=result)


@router.get("/leaks/latest")
async def get_latest_leak():
    """Return the last detected leak report."""
    if _detector is None:
        raise HTTPException(503, "Detector not ready")
    if _detector.last_report:
        return _detector.to_dict(_detector.last_report)
    return {"detected": False, "message": "No analysis run yet"}


# ── Scenario Control ──────────────────────────────────────────────────────────

@router.post("/scenario", response_model=ScenarioResponse)
async def set_scenario(request: ScenarioRequest, _: UserInfo = Depends(require_operator)):
    """Switch the active simulation scenario."""
    from backend.iot.firebase_rtdb import firebase_enabled

    if _simulator is None:
        raise HTTPException(503, "Simulator not ready")
    if firebase_enabled():
        raise HTTPException(400, "Live Firebase mode — simulated leak scenarios are disabled")

    valid_scenarios = ["normal", "small", "medium", "burst"]
    scenario = request.scenario.lower()

    if scenario not in valid_scenarios:
        raise HTTPException(400, f"Invalid scenario. Choose from: {valid_scenarios}")

    success = _simulator.set_scenario(scenario)
    if not success:
        raise HTTPException(500, "Failed to set scenario")

    # Zone names come from the currently active network definition (Douala,
    # Bafoussam, ...) so the description always matches the live dashboard.
    leak_zone = _simulator.network_def.NODES.get("J7", {}).get("name", "J7")
    upstream_zone = _simulator.network_def.NODES.get("J6", {}).get("name", "J6")
    scenario_descriptions = {
        "normal": "Normal network operation — all pressures baseline",
        "small":  f"Small leak at {leak_zone} (J7) — 1.5 L/s loss",
        "medium": f"Medium leak at {leak_zone} (J7) — 4.5 L/s loss",
        "burst":  f"Pipe burst between {upstream_zone}–{leak_zone} — 12 L/s loss",
    }

    return ScenarioResponse(
        success=True,
        scenario=scenario,
        message=scenario_descriptions[scenario],
    )


# ── AI Report ────────────────────────────────────────────────────────────────

@router.get("/report")
async def get_report(language: str = Query("en", regex="^(en|fr)$"), _: UserInfo = Depends(require_operator)):
    """Generate LLM-powered hydraulic engineering report."""
    if _simulator is None or _detector is None or _reporter is None:
        raise HTTPException(503, "Services not ready")

    snap_dict = _display_snapshot()
    leak_report = _detector.analyze(snap_dict)
    leak_dict = _detector.to_dict(leak_report)

    report_text = _reporter.generate_report(leak_dict, language=language)
    archive_ai_report(
        city=snap_dict.get("city") or getattr(_simulator, "city", "douala"),
        report_text=report_text,
        language=language,
        leak=_safe_json(leak_dict),
        network=snap_dict,
        provider=_reporter.provider or "template",
    )

    return JSONResponse(content={
        "report": report_text,
        "language": language,
        "provider": _reporter.provider or "template",
        "leak_data": _safe_json(leak_dict),
        "generated_at": datetime.utcnow().isoformat(),
    })


@router.post("/report")
async def post_report(request: ReportRequest, _: UserInfo = Depends(require_operator)):
    """Generate report with operator context."""
    if _simulator is None or _detector is None or _reporter is None:
        raise HTTPException(503, "Services not ready")

    snap_dict = _display_snapshot()
    leak_report = _detector.analyze(snap_dict)
    leak_dict = _detector.to_dict(leak_report)

    report_text = _reporter.generate_report(
        leak_dict,
        language=request.language,
        additional_context=request.context,
    )
    archive_ai_report(
        city=snap_dict.get("city") or getattr(_simulator, "city", "douala"),
        report_text=report_text,
        language=request.language,
        leak=_safe_json(leak_dict),
        network=snap_dict,
        provider=_reporter.provider or "template",
    )

    return JSONResponse(content={
        "report": report_text,
        "language": request.language,
        "provider": _reporter.provider or "template",
        "leak_data": _safe_json(leak_dict),
        "generated_at": datetime.utcnow().isoformat(),
    })


# ── History ───────────────────────────────────────────────────────────────────

@router.get("/history")
async def get_history(
    limit: int = Query(50, ge=1, le=200),
    severity: Optional[str] = Query(None),
):
    """Return timeline of detected leak events."""
    history = list(_history)

    if severity:
        history = [h for h in history if h.get("severity") == severity]

    history.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return {
        "total": len(history),
        "events": history[:limit],
    }


@router.delete("/history")
async def clear_history(_: UserInfo = Depends(require_operator)):
    """Clear all recorded history."""
    _history.clear()
    return {"message": "History cleared"}


# ── System Status ─────────────────────────────────────────────────────────────

@router.get("/status")
async def get_status():
    """Return overall system health and metadata."""
    if _simulator is None:
        return JSONResponse(content={"status": "initializing", "ready": False})

    snap_dict = _display_snapshot()
    nodes = snap_dict.get("nodes") or []
    return JSONResponse(content=_safe_json({
        "status": "operational",
        "ready": True,
        "scenario": snap_dict.get("scenario"),
        "engine": snap_dict.get("engine"),
        "system_health": snap_dict.get("system_health"),
        "total_demand": snap_dict.get("total_demand"),
        "total_leakage": snap_dict.get("total_leakage"),
        "active_leaks": sum(1 for n in nodes if n.get("status") in ("leak", "burst")),
        "nodes_count": len(nodes),
        "pipes_count": len(snap_dict.get("pipes") or []),
        "simulation_time": snap_dict.get("simulation_time"),
        "history_count": len(_history),
    }))


# ── Machine Learning / Continuous Learning ────────────────────────────────────

class MLFeedbackRequest(BaseModel):
    """Operator-verified label for continuous learning (Phase 2 field use)."""
    node_id: Optional[str] = None
    severity_class: int = Field(..., ge=0, le=3, description="0=normal, 1=small, 2=medium, 3=burst")
    pressures: Optional[Dict[str, float]] = None


@router.get("/ml/status")
async def get_ml_status():
    """Return continuous learning stats and latest model metrics."""
    if _detector is None:
        raise HTTPException(503, "Detector not ready")
    return _detector.learning_status()


@router.post("/ml/retrain")
async def trigger_ml_retrain(_: UserInfo = Depends(require_operator)):
    """Manually schedule a background model retrain on all accumulated data."""
    if _detector is None:
        raise HTTPException(503, "Detector not ready")
    return _detector.learner.force_retrain()


@router.post("/ml/feedback")
async def submit_ml_feedback(request: MLFeedbackRequest, _: UserInfo = Depends(require_operator)):
    """
    Submit operator-verified ground truth to improve models.
    If pressures are omitted, uses the current live network snapshot.
    """
    if _detector is None or _simulator is None:
        raise HTTPException(503, "Services not ready")

    if request.pressures:
        pressures = request.pressures
        city = _simulator.city
    else:
        snap_dict = _display_snapshot()
        pressures = {
            n["id"]: n["pressure"]
            for n in snap_dict.get("nodes", [])
            if n.get("has_sensor") and n.get("status") != "offline"
        }
        city = snap_dict.get("city", "douala")

    _detector.learner.record_feedback(
        pressures,
        request.node_id,
        request.severity_class,
        city=city,
    )
    return {"success": True, "message": "Feedback recorded — retrain scheduled"}


# ── IoT Node Registry (Phase 2 ready) ────────────────────────────────────────

@router.get("/iot/status")
async def get_iot_status():
    """Return IoT ingest connection status (MQTT + live node count)."""
    return iot_registry.status()


@public_router.post("/iot/telemetry")
async def ingest_iot_telemetry(
    payload: IoTTelemetryRequest,
    _: None = Depends(_verify_iot_ingest_key),
):
    """
    Accept a live pressure reading from a physical sensor node or LoRa gateway.

  Phase 2 hardware posts here (or publishes to MQTT — see docs/hardware.md).
  Fresh readings override that junction's pressure on the live dashboard
  within the next WebSocket tick (~2s).
    """
    reading = iot_registry.ingest(
        payload.node_id,
        payload.pressure,
        device_type=payload.device_type,
        battery_level=payload.battery_level,
        rssi=payload.rssi,
        latitude=payload.latitude,
        longitude=payload.longitude,
        firmware_version=payload.firmware_version,
        status=payload.status,
    )
    return {"success": True, "reading": reading.to_dict()}


@router.get("/iot/nodes")
async def get_iot_nodes():
    """Return live Firebase sensor nodes only — no simulated fillers."""
    from backend.iot.firebase_rtdb import firebase_enabled, client as firebase_client

    if firebase_enabled():
        firebase_client.refresh()
        snap_dict = _display_snapshot() if _simulator is not None else {"nodes": []}
        names = {n.get("id"): n.get("name") for n in snap_dict.get("nodes", [])}
        coords = {
            n.get("id"): (n.get("lat"), n.get("lng"))
            for n in snap_dict.get("nodes", [])
        }
        iot_nodes = []
        for reading in firebase_client.list_nodes():
            lat, lng = coords.get(reading.node_id, (None, None))
            status = "normal"
            if reading.fault:
                status = "warning"
            elif not reading.display_online:
                status = "offline"
            iot_nodes.append({
                "node_id": reading.node_id,
                "firebase_id": reading.firebase_id,
                "name": names.get(reading.node_id, reading.node_id),
                "device_type": "mecitech-pressure",
                "pressure": reading.pressure,
                "voltage": reading.voltage,
                "status": status,
                "last_seen": reading.to_dict().get("last_seen"),
                "cfg_ok": reading.cfg_ok,
                "fault": reading.fault,
                "online": reading.display_online,
                "latitude": lat,
                "longitude": lng,
                "is_live": reading.display_online,
            })
        status = firebase_client.status()
        return {
            "nodes": iot_nodes,
            "total": len(iot_nodes),
            "live_count": status.get("live_nodes", 0),
            "gateway": status.get("gateway"),
            "ingest": status,
        }

    live = {r.node_id: r for r in iot_registry.list_fresh()}
    iot_nodes = []
    for reading in live.values():
        iot_nodes.append({
            "node_id": reading.node_id,
            "name": reading.node_id,
            "device_type": reading.device_type,
            "battery_level": reading.battery_level,
            "rssi": reading.rssi,
            "pressure": reading.pressure,
            "status": reading.status,
            "last_seen": reading.to_dict()["last_seen"],
            "firmware_version": reading.firmware_version or "unknown",
            "latitude": reading.latitude,
            "longitude": reading.longitude,
            "is_live": True,
        })
    return {
        "nodes": iot_nodes,
        "total": len(iot_nodes),
        "live_count": len(live),
        "ingest": iot_registry.status(),
    }


@router.get("/iot/history")
async def get_iot_history(
    node: str = Query(..., description="Junction id (J1) or Firebase id (node1)"),
    day: Optional[str] = Query(None, description="UTC day YYYY-MM-DD"),
):
    """One node, one UTC day of Firebase history — never the full tree."""
    from backend.iot.firebase_rtdb import (
        client as firebase_client,
        firebase_enabled,
        junction_to_firebase_id,
    )

    if not firebase_enabled():
        raise HTTPException(400, "Firebase live ingest is not enabled")
    firebase_id = node if node.lower().startswith("node") else junction_to_firebase_id(node)
    if not firebase_id:
        raise HTTPException(400, f"Cannot map {node} to a Firebase node id")
    day_key = day or datetime.utcnow().strftime("%Y-%m-%d")
    try:
        history = firebase_client.fetch_day_history(firebase_id, day_key)
    except Exception as exc:
        raise HTTPException(502, f"Firebase history read failed: {exc}")
    return {
        "node": node,
        "firebase_id": firebase_id,
        "day": day_key,
        "points": history or {},
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _store_history(event: Dict):
    """Store a leak event in the in-memory history ring buffer."""
    event["recorded_at"] = datetime.utcnow().isoformat()
    _history.append(event)
    # Keep last 500 events
    while len(_history) > 500:
        _history.pop(0)
