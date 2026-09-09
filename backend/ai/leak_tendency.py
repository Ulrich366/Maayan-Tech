"""
Proactive leak-tendency scores per EPANET pipe.

Combines utility asset condition (age, material, thickness, diameter)
with live hydraulic stress (pressure drop, falling slope, velocity).
This is a relative ranking for crew targeting — not a calendar forecast
until historical break records are available.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from loguru import logger

from backend.ai.pipe_assets import list_pipe_assets

MATERIAL_RISK = {
    "ac": 1.00,
    "ci": 0.88,
    "steel": 0.58,
    "di": 0.42,
    "pvc": 0.32,
    "hdpe": 0.26,
}

BANDS = (
    (80, "critical"),
    (60, "high"),
    (40, "elevated"),
    (0, "watch"),
)


def expected_thickness_mm(diameter_mm: Optional[float], material: Optional[str]) -> float:
    diameter = float(diameter_mm or 150)
    base = max(3.2, diameter / 40.0)
    mat = (material or "pvc").lower()
    if mat in ("ci", "ac"):
        return round(base * 1.1, 2)
    if mat in ("pvc", "hdpe"):
        return round(base * 0.85, 2)
    return round(base, 2)


def _age_score(install_year: Optional[int]) -> float:
    if not install_year:
        return 35.0
    age = max(0, datetime.utcnow().year - int(install_year))
    return min(100.0, age / 80.0 * 100.0)


def _diameter_mm(value: Any) -> float:
    diameter = float(value or 150)
    if diameter < 20:
        diameter *= 1000.0
    return diameter


def _condition_score(asset: Dict[str, Any]) -> float:
    material = (asset.get("material") or "pvc").lower()
    material_term = MATERIAL_RISK.get(material, 0.5) * 100.0
    age_term = _age_score(asset.get("install_year"))
    diameter = _diameter_mm(asset.get("diameter_mm"))
    size_term = 25.0 if diameter <= 125 else (12.0 if diameter <= 150 else 0.0)
    expected = expected_thickness_mm(diameter, material)
    thickness = asset.get("wall_thickness_mm")
    thin_term = 0.0
    if thickness is not None and expected > 0:
        ratio = float(thickness) / expected
        if ratio < 0.75:
            thin_term = 28.0
        elif ratio < 0.9:
            thin_term = 14.0
    return min(100.0, 0.40 * age_term + 0.35 * material_term + size_term + thin_term)


def _hydraulic_score(
    pipe: Dict[str, Any],
    nodes_by_id: Dict[str, Dict[str, Any]],
    slopes: Dict[str, float],
    leak_pipe_id: Optional[str],
) -> float:
    start = nodes_by_id.get(pipe.get("start_node") or "")
    end = nodes_by_id.get(pipe.get("end_node") or "")
    drop = max(
        float((start or {}).get("pressure_drop") or 0.0),
        float((end or {}).get("pressure_drop") or 0.0),
    )
    slope = min(
        float(slopes.get((pipe.get("start_node") or ""), 0.0)),
        float(slopes.get((pipe.get("end_node") or ""), 0.0)),
    )
    velocity = abs(float(pipe.get("velocity") or 0.0))
    headloss = abs(float(pipe.get("headloss") or 0.0))
    drop_term = min(45.0, (drop / 0.12) * 45.0)
    slope_term = min(25.0, max(0.0, -slope) * 9000.0)
    velocity_term = 12.0 if velocity >= 1.8 else (6.0 if velocity >= 1.2 else 0.0)
    headloss_term = min(10.0, headloss * 8.0)
    leak_term = 40.0 if leak_pipe_id and pipe.get("id") == leak_pipe_id else 0.0
    return min(100.0, drop_term + slope_term + velocity_term + headloss_term + leak_term)


def _band(score: float) -> str:
    for threshold, name in BANDS:
        if score >= threshold:
            return name
    return "watch"


def score_pipe_tendencies(
    city: str,
    snapshot: Dict[str, Any],
    leak_report: Optional[Dict[str, Any]] = None,
    slopes: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    pipes = snapshot.get("pipes") or []
    nodes_by_id = {n.get("id"): n for n in (snapshot.get("nodes") or [])}
    assets = {row["pipe_id"]: row for row in list_pipe_assets(city)}
    leak_pipe_id = (leak_report or {}).get("pipe_id") if (leak_report or {}).get("detected") else None
    slopes = slopes or {}

    scored: List[Dict[str, Any]] = []
    for pipe in pipes:
        pipe_id = pipe.get("id")
        asset = assets.get(pipe_id) or {
            "pipe_id": pipe_id,
            "diameter_mm": _diameter_mm(pipe.get("diameter")),
            "material": "pvc",
            "install_year": None,
            "wall_thickness_mm": None,
        }
        condition = _condition_score(asset)
        hydraulic = _hydraulic_score(pipe, nodes_by_id, slopes, leak_pipe_id)
        score = round(min(100.0, 0.55 * condition + 0.45 * hydraulic), 1)
        if leak_pipe_id and pipe_id == leak_pipe_id:
            score = max(score, 92.0)
        band = _band(score)
        scored.append({
            "pipe_id": pipe_id,
            "city": city,
            "start_node": pipe.get("start_node"),
            "end_node": pipe.get("end_node"),
            "diameter_mm": _diameter_mm(asset.get("diameter_mm") or pipe.get("diameter")),
            "material": asset.get("material"),
            "install_year": asset.get("install_year"),
            "age_years": asset.get("age_years"),
            "wall_thickness_mm": asset.get("wall_thickness_mm"),
            "expected_thickness_mm": expected_thickness_mm(
                _diameter_mm(asset.get("diameter_mm") or pipe.get("diameter")),
                asset.get("material"),
            ),
            "condition_score": round(condition, 1),
            "hydraulic_score": round(hydraulic, 1),
            "tendency_pct": score,
            "band": band,
            "attention_logged_at": asset.get("attention_logged_at"),
            "confirmed_leak": bool(leak_pipe_id and pipe_id == leak_pipe_id),
        })

    scored.sort(key=lambda row: row["tendency_pct"], reverse=True)
    high = [row for row in scored if row["tendency_pct"] >= 60]
    return {
        "city": city,
        "pipe_count": len(scored),
        "high_count": len(high),
        "critical_count": sum(1 for row in scored if row["band"] == "critical"),
        "top_pipe_id": scored[0]["pipe_id"] if scored else None,
        "pipes": scored,
        "scored_at": datetime.utcnow().isoformat() + "Z",
        "note": "Relative ranking from asset condition + live EPANET stress. Not a calendar probability.",
    }


def score_live_tendencies(
    city: str,
    snapshot: Dict[str, Any],
    leak_report: Optional[Dict[str, Any]] = None,
    detector: Any = None,
) -> Dict[str, Any]:
    slopes = getattr(detector, "last_slopes", None) or {}
    try:
        return score_pipe_tendencies(city, snapshot, leak_report, slopes)
    except Exception as exc:
        logger.warning(f"Leak-tendency scoring failed for {city}: {exc}")
        return {
            "city": city,
            "pipe_count": 0,
            "high_count": 0,
            "critical_count": 0,
            "top_pipe_id": None,
            "pipes": [],
            "scored_at": datetime.utcnow().isoformat() + "Z",
            "note": "Tendency scoring unavailable",
        }
