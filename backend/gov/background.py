"""
Background ticks for inactive city networks so the national portal
sees every linked utility in near real time without switching the
operator's live EPANET network.
"""

import asyncio
from typing import Dict

from loguru import logger

from backend.ai.leak_detector import LeakDetectionEngine
from backend.epanet.simulator import NETWORKS, EpanetSimulator
from backend.ai.leak_tendency import score_live_tendencies
from backend.gov.live_cache import update_live
from backend.gov.reports import archive_incident_if_changed


def _tick_inactive_city(sim: EpanetSimulator, detector: LeakDetectionEngine, city: str) -> None:
    from backend.iot.live_snapshot import get_display_snapshot

    snap_dict = get_display_snapshot(sim)
    report = detector.analyze(snap_dict)
    report_dict = detector.to_dict(report)
    tendencies = score_live_tendencies(city, snap_dict, report_dict, detector)
    update_live(
        city, snap_dict, report_dict,
        source="background", leak_tendencies=tendencies,
    )
    archive_incident_if_changed(city, report_dict, snap_dict)


async def inactive_utility_tick_loop(primary_simulator: EpanetSimulator, interval: float = 10.0):
    extras: Dict[str, EpanetSimulator] = {}
    for city in NETWORKS:
        extras[city] = EpanetSimulator(city=city)
    detector = LeakDetectionEngine()
    logger.info(
        f"Government inactive-utility tick loop started "
        f"({len(extras)} networks, interval={interval}s)"
    )

    while True:
        try:
            active = getattr(primary_simulator, "city", None)
            for city, sim in extras.items():
                if city == active:
                    continue
                await asyncio.to_thread(_tick_inactive_city, sim, detector, city)
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(f"Inactive utility tick error: {exc}")
            await asyncio.sleep(5)
