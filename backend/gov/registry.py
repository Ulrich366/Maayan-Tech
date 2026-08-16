"""Seed and query the water-utility registry for the national portal."""

from typing import Dict, List, Optional

from loguru import logger

from backend.database.connection import SyncSessionLocal
from backend.database.models import WaterUtility
from backend.epanet.simulator import NETWORKS

SEED_UTILITIES = [
    {
        "slug": "douala",
        "name": "Douala Water Utility",
        "city": "douala",
        "region": "Littoral",
        "operator_name": "Municipal water operator — Douala",
    },
    {
        "slug": "bafoussam",
        "name": "Bafoussam Water Utility",
        "city": "bafoussam",
        "region": "West",
        "operator_name": "Municipal water operator — Bafoussam",
    },
]


def _utility_to_dict(row: WaterUtility) -> Dict:
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "city": row.city,
        "region": row.region,
        "operator_name": row.operator_name,
        "is_active": bool(row.is_active),
        "network_label": NETWORKS.get(row.city, {}).get("label") or row.name,
    }


def seed_utilities() -> int:
    """Insert Douala / Bafoussam if they are not already registered."""
    db = SyncSessionLocal()
    created = 0
    try:
        for spec in SEED_UTILITIES:
            existing = db.query(WaterUtility).filter(WaterUtility.slug == spec["slug"]).first()
            if existing:
                continue
            db.add(WaterUtility(**spec, is_active=True))
            created += 1
        db.commit()
        if created:
            logger.info(f"Seeded {created} water utilities for the government portal")
        return created
    except Exception:
        db.rollback()
        logger.exception("Failed to seed water utilities")
        raise
    finally:
        db.close()


def list_utilities(active_only: bool = True) -> List[Dict]:
    db = SyncSessionLocal()
    try:
        query = db.query(WaterUtility).order_by(WaterUtility.name.asc())
        if active_only:
            query = query.filter(WaterUtility.is_active.is_(True))
        return [_utility_to_dict(row) for row in query.all()]
    finally:
        db.close()


def get_utility(slug: str) -> Optional[Dict]:
    key = (slug or "").lower().strip()
    db = SyncSessionLocal()
    try:
        row = db.query(WaterUtility).filter(WaterUtility.slug == key).first()
        return _utility_to_dict(row) if row else None
    finally:
        db.close()
