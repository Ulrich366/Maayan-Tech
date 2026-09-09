"""
In-memory live snapshot cache keyed by city / utility slug.

The operator dashboard still drives one active EPANET city. This cache
holds the latest tick for every registered utility so the government
portal can show national real-time status without switching the
operator's live network.
"""

from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, List, Optional

_lock = Lock()
_live: Dict[str, Dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _summarize(network: Dict[str, Any], leak: Dict[str, Any]) -> Dict[str, Any]:
    nodes = network.get("nodes") or []
    leaking = sum(1 for n in nodes if (n.get("status") or "") in ("leak", "burst"))
    warning = sum(1 for n in nodes if n.get("status") == "warning")
    flowing = sum(
        1
        for n in nodes
        if (n.get("status") or "") not in ("leak", "burst") and not n.get("is_anomaly")
    )
    return {
        "system_health": network.get("system_health"),
        "total_leakage": network.get("total_leakage"),
        "total_demand": network.get("total_demand"),
        "leak_detected": bool(leak.get("detected")),
        "severity": leak.get("severity"),
        "location": leak.get("location"),
        "probability": leak.get("probability"),
        "alert_level": leak.get("alert_level"),
        "node_count": len(nodes),
        "leaking_nodes": leaking,
        "warning_nodes": warning,
        "flowing_nodes": flowing,
        "scenario": network.get("scenario"),
        "city": network.get("city"),
        "city_label": network.get("city_label"),
        "engine": network.get("engine"),
        "high_tendency_count": 0,
        "critical_tendency_count": 0,
        "top_tendency_pipe": None,
    }


def update_live(
    city: str,
    network: Dict[str, Any],
    leak_analysis: Dict[str, Any],
    source: str = "primary",
    leak_tendencies: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Store the latest snapshot for a city and return the cached payload."""
    key = (city or "").lower().strip()
    if not key:
        return {}
    summary = _summarize(network, leak_analysis)
    if leak_tendencies:
        summary["high_tendency_count"] = leak_tendencies.get("high_count", 0)
        summary["critical_tendency_count"] = leak_tendencies.get("critical_count", 0)
        summary["top_tendency_pipe"] = leak_tendencies.get("top_pipe_id")
    payload = {
        "city": key,
        "updated_at": _utc_now(),
        "source": source,
        "network": network,
        "leak_analysis": leak_analysis,
        "leak_tendencies": leak_tendencies,
        "summary": summary,
    }
    with _lock:
        _live[key] = payload
    return payload


def get_live(city: str) -> Optional[Dict[str, Any]]:
    key = (city or "").lower().strip()
    with _lock:
        cached = _live.get(key)
        return dict(cached) if cached else None


def list_live() -> List[Dict[str, Any]]:
    with _lock:
        return [dict(item) for item in _live.values()]
