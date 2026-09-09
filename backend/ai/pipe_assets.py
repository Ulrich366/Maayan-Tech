"""
Utility pipe asset register, keyed to EPANET pipe IDs.

Age, material, and wall thickness are not first-class EPANET fields.
They live here and are joined to live hydraulics for leak-tendency scoring.
"""

from datetime import datetime
from threading import Lock
from typing import Any, Dict, List, Optional

from loguru import logger

from backend.database.connection import SyncSessionLocal
from backend.database.models import PipeAsset
from backend.epanet.simulator import NETWORKS

_cache_lock = Lock()
_asset_cache: Dict[str, List[Dict[str, Any]]] = {}

# Seeded defaults so Douala/Bafoussam show differentiated tendency immediately.
# Operators should replace these with surveyed utility records.
_SEED: Dict[str, Dict[str, Dict[str, Any]]] = {
    "douala": {
        "P1":  {"material": "di",   "install_year": 2008, "wall_thickness_mm": 8.0},
        "P2":  {"material": "di",   "install_year": 2006, "wall_thickness_mm": 7.2},
        "P3":  {"material": "pvc",  "install_year": 2012, "wall_thickness_mm": 5.4},
        "P4":  {"material": "pvc",  "install_year": 2010, "wall_thickness_mm": 5.4},
        "P5":  {"material": "ci",   "install_year": 1996, "wall_thickness_mm": 5.0},
        "P6":  {"material": "ci",   "install_year": 1994, "wall_thickness_mm": 4.8},
        "P7":  {"material": "ci",   "install_year": 1991, "wall_thickness_mm": 4.0},
        "P8":  {"material": "ac",   "install_year": 1988, "wall_thickness_mm": 3.6},
        "P9":  {"material": "pvc",  "install_year": 2015, "wall_thickness_mm": 5.6},
        "P10": {"material": "pvc",  "install_year": 2014, "wall_thickness_mm": 5.0},
        "P11": {"material": "steel","install_year": 2001, "wall_thickness_mm": 4.6},
        "P12": {"material": "ac",   "install_year": 1989, "wall_thickness_mm": 3.5},
        "P13": {"material": "ci",   "install_year": 1998, "wall_thickness_mm": 4.8},
        "P14": {"material": "ci",   "install_year": 1997, "wall_thickness_mm": 4.8},
        "P15": {"material": "di",   "install_year": 2009, "wall_thickness_mm": 6.5},
        "P16": {"material": "pvc",  "install_year": 2016, "wall_thickness_mm": 4.2},
        "P17": {"material": "di",   "install_year": 2011, "wall_thickness_mm": 8.2},
        "P18": {"material": "steel","install_year": 2003, "wall_thickness_mm": 4.8},
    },
    "bafoussam": {
        "P1":  {"material": "di",   "install_year": 2010, "wall_thickness_mm": 8.0},
        "P2":  {"material": "pvc",  "install_year": 2014, "wall_thickness_mm": 6.8},
        "P3":  {"material": "pvc",  "install_year": 2013, "wall_thickness_mm": 5.5},
        "P4":  {"material": "ci",   "install_year": 1995, "wall_thickness_mm": 5.2},
        "P5":  {"material": "ci",   "install_year": 1993, "wall_thickness_mm": 4.6},
        "P6":  {"material": "ac",   "install_year": 1987, "wall_thickness_mm": 3.8},
        "P7":  {"material": "ac",   "install_year": 1986, "wall_thickness_mm": 3.4},
        "P8":  {"material": "ci",   "install_year": 1990, "wall_thickness_mm": 4.0},
        "P9":  {"material": "pvc",  "install_year": 2017, "wall_thickness_mm": 5.6},
        "P10": {"material": "di",   "install_year": 2007, "wall_thickness_mm": 5.8},
        "P11": {"material": "steel","install_year": 2000, "wall_thickness_mm": 4.5},
        "P12": {"material": "ci",   "install_year": 1992, "wall_thickness_mm": 4.0},
        "P13": {"material": "pvc",  "install_year": 2011, "wall_thickness_mm": 4.8},
        "P14": {"material": "ci",   "install_year": 1996, "wall_thickness_mm": 4.8},
        "P15": {"material": "di",   "install_year": 2008, "wall_thickness_mm": 6.4},
        "P16": {"material": "ac",   "install_year": 1989, "wall_thickness_mm": 3.5},
        "P17": {"material": "di",   "install_year": 2012, "wall_thickness_mm": 8.0},
        "P18": {"material": "steel","install_year": 2002, "wall_thickness_mm": 4.7},
    },
}


def _row_to_dict(row: PipeAsset) -> Dict[str, Any]:
    return {
        "city": row.city,
        "pipe_id": row.pipe_id,
        "start_node": row.start_node,
        "end_node": row.end_node,
        "length_m": row.length_m,
        "diameter_mm": row.diameter_mm,
        "material": row.material,
        "install_year": row.install_year,
        "wall_thickness_mm": row.wall_thickness_mm,
        "notes": row.notes,
        "source": row.source,
        "attention_logged_at": row.attention_logged_at.isoformat() if row.attention_logged_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "age_years": (datetime.utcnow().year - row.install_year) if row.install_year else None,
    }


def seed_pipe_assets() -> int:
    """Insert missing EPANET pipes for each registered city."""
    created = 0
    db = SyncSessionLocal()
    try:
        for city, cfg in NETWORKS.items():
            pipes = cfg["definition"].PIPES
            seeds = _SEED.get(city, {})
            for pipe_id, meta in pipes.items():
                exists = (
                    db.query(PipeAsset)
                    .filter(PipeAsset.city == city, PipeAsset.pipe_id == pipe_id)
                    .first()
                )
                if exists:
                    continue
                seed = seeds.get(pipe_id, {})
                db.add(PipeAsset(
                    city=city,
                    pipe_id=pipe_id,
                    start_node=meta.get("from"),
                    end_node=meta.get("to"),
                    length_m=meta.get("length"),
                    diameter_mm=round(float(meta.get("diameter") or 0) * 1000, 1),
                    material=seed.get("material", "pvc"),
                    install_year=seed.get("install_year", 2005),
                    wall_thickness_mm=seed.get("wall_thickness_mm", 5.0),
                    source="seed",
                ))
                created += 1
        db.commit()
        if created:
            with _cache_lock:
                _asset_cache.clear()
            logger.info(f"Seeded {created} pipe assets for leak-tendency scoring")
        return created
    except Exception:
        db.rollback()
        logger.exception("Failed to seed pipe assets")
        raise
    finally:
        db.close()


def list_pipe_assets(city: str) -> List[Dict[str, Any]]:
    key = city.lower().strip()
    with _cache_lock:
        cached = _asset_cache.get(key)
        if cached is not None:
            return cached
    db = SyncSessionLocal()
    try:
        rows = (
            db.query(PipeAsset)
            .filter(PipeAsset.city == key)
            .order_by(PipeAsset.pipe_id.asc())
            .all()
        )
        result = [_row_to_dict(row) for row in rows]
        with _cache_lock:
            _asset_cache[key] = result
        return result
    finally:
        db.close()


def get_pipe_asset(city: str, pipe_id: str) -> Optional[Dict[str, Any]]:
    db = SyncSessionLocal()
    try:
        row = (
            db.query(PipeAsset)
            .filter(PipeAsset.city == city.lower().strip(), PipeAsset.pipe_id == pipe_id)
            .first()
        )
        return _row_to_dict(row) if row else None
    finally:
        db.close()


def upsert_pipe_asset(city: str, pipe_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    db = SyncSessionLocal()
    try:
        row = (
            db.query(PipeAsset)
            .filter(PipeAsset.city == city.lower().strip(), PipeAsset.pipe_id == pipe_id)
            .first()
        )
        if not row:
            row = PipeAsset(city=city.lower().strip(), pipe_id=pipe_id)
            db.add(row)
        for key in (
            "material", "install_year", "wall_thickness_mm", "notes",
            "diameter_mm", "length_m", "start_node", "end_node",
        ):
            if key in fields and fields[key] is not None:
                setattr(row, key, fields[key])
        if fields.get("clear_attention"):
            row.attention_logged_at = None
        elif fields.get("log_attention"):
            row.attention_logged_at = datetime.utcnow()
        row.source = "utility"
        row.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(row)
        result = _row_to_dict(row)
        with _cache_lock:
            _asset_cache.pop(city.lower().strip(), None)
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
