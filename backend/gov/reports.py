"""
Automatic official reports for the national administration.

Leak detections become incident bulletins (deduped per city/location/severity).
Operator-generated AI reports are copied into the same feed.
"""

from datetime import datetime
from threading import Lock
from typing import Any, Dict, List, Optional

from loguru import logger

from backend.database.connection import SyncSessionLocal
from backend.database.models import LeakEvent, OfficialReport

_signature_lock = Lock()
_last_incident_signature: Dict[str, str] = {}


def _incident_signature(city: str, leak: Dict[str, Any]) -> str:
    detected = "1" if leak.get("detected") else "0"
    location = str(leak.get("location") or "")
    severity = str(leak.get("severity") or "")
    node_id = str(leak.get("node_id") or "")
    return f"{city}:{detected}:{location}:{severity}:{node_id}"


def archive_incident_if_changed(city: str, leak: Dict[str, Any], network: Optional[Dict[str, Any]] = None) -> bool:
    """
    Persist a government incident bulletin when leak state changes for a city.
    Returns True if a new report was written.
    """
    key = (city or "").lower().strip()
    if not key:
        return False

    signature = _incident_signature(key, leak)
    with _signature_lock:
        if _last_incident_signature.get(key) == signature:
            return False
        _last_incident_signature[key] = signature

    if not leak.get("detected"):
        return False

    location = leak.get("location") or "Unknown location"
    severity = leak.get("severity") or "unknown"
    probability = leak.get("probability")
    flow_loss = leak.get("estimated_flow_loss")
    pressure_drop = leak.get("pressure_drop")
    title = f"Field incident — {location} ({severity})"
    body_lines = [
        f"Automatic bulletin from Maayan live field data for {key}.",
        f"Location: {location}",
        f"Severity: {severity}",
        f"Detection probability: {probability}",
        f"Estimated flow loss: {flow_loss} L/s",
        f"Pressure drop: {pressure_drop} bar",
        f"Alert level: {leak.get('alert_level')}",
        f"Affected nodes: {', '.join(leak.get('affected_nodes') or []) or 'n/a'}",
    ]
    kpis = None
    if network:
        kpis = {
            "system_health": network.get("system_health"),
            "total_leakage": network.get("total_leakage"),
            "total_demand": network.get("total_demand"),
            "city_label": network.get("city_label"),
        }

    db = SyncSessionLocal()
    try:
        event = LeakEvent(
            location=str(location)[:100],
            node_id=leak.get("node_id"),
            pipe_id=leak.get("pipe_id"),
            severity=str(severity)[:20],
            probability=float(probability or 0),
            pressure_drop=pressure_drop,
            estimated_flow_loss=flow_loss,
            scenario=(network or {}).get("scenario"),
            affected_nodes=leak.get("affected_nodes"),
        )
        db.add(event)
        db.add(OfficialReport(
            utility_slug=key,
            report_type="incident",
            title=title[:300],
            body="\n".join(body_lines),
            language="en",
            severity=str(severity)[:20],
            location=str(location)[:200],
            leak_data=leak,
            kpis=kpis,
        ))
        db.commit()
        logger.info(f"Archived government incident bulletin for {key}: {location}")
        return True
    except Exception:
        db.rollback()
        logger.exception("Failed to archive incident bulletin")
        return False
    finally:
        db.close()


def archive_ai_report(
    city: str,
    report_text: str,
    language: str,
    leak: Optional[Dict[str, Any]] = None,
    network: Optional[Dict[str, Any]] = None,
    provider: Optional[str] = None,
) -> None:
    """Copy an operator-generated AI report into the government feed."""
    key = (city or "").lower().strip() or "unknown"
    leak = leak or {}
    location = leak.get("location") or (network or {}).get("city_label") or key
    detected = bool(leak.get("detected"))
    title = (
        f"AI hydraulic report — {location}"
        if detected
        else f"AI network status report — {location}"
    )
    db = SyncSessionLocal()
    try:
        db.add(OfficialReport(
            utility_slug=key,
            report_type="ai",
            title=title[:300],
            body=report_text,
            language=language or "en",
            severity=leak.get("severity"),
            location=str(location)[:200] if location else None,
            leak_data=leak,
            kpis={
                "provider": provider,
                "system_health": (network or {}).get("system_health"),
                "total_leakage": (network or {}).get("total_leakage"),
                "city_label": (network or {}).get("city_label"),
            },
        ))
        db.commit()
        logger.info(f"Archived AI report for government feed ({key}, {language})")
    except Exception:
        db.rollback()
        logger.exception("Failed to archive AI report")
    finally:
        db.close()


def list_official_reports(
    utility_slug: Optional[str] = None,
    language: Optional[str] = None,
    report_type: Optional[str] = None,
    limit: int = 100,
) -> List[Dict]:
    db = SyncSessionLocal()
    try:
        query = db.query(OfficialReport).order_by(OfficialReport.created_at.desc())
        if utility_slug:
            query = query.filter(OfficialReport.utility_slug == utility_slug.lower().strip())
        if language:
            query = query.filter(OfficialReport.language == language)
        if report_type:
            query = query.filter(OfficialReport.report_type == report_type)
        rows = query.limit(max(1, min(limit, 200))).all()
        return [
            {
                "id": row.id,
                "utility_slug": row.utility_slug,
                "created_at": row.created_at.isoformat() if isinstance(row.created_at, datetime) else str(row.created_at),
                "report_type": row.report_type,
                "title": row.title,
                "body": row.body,
                "language": row.language,
                "severity": row.severity,
                "location": row.location,
                "leak_data": row.leak_data,
                "kpis": row.kpis,
            }
            for row in rows
        ]
    finally:
        db.close()
