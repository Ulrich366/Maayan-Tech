"""
National administration API — read-only live field data and official reports.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from backend.api.auth import require_auth
from backend.api.routes import _safe_json
from backend.gov.live_cache import get_live, list_live
from backend.gov.registry import get_utility, list_utilities
from backend.gov.reports import list_official_reports

gov_router = APIRouter(
    prefix="/api/gov",
    tags=["government"],
    dependencies=[Depends(require_auth)],
)


def _merge_utility(utility: dict) -> dict:
    live = get_live(utility["slug"]) or get_live(utility["city"])
    summary = (live or {}).get("summary") or {}
    return {
        **utility,
        "live": {
            "updated_at": (live or {}).get("updated_at"),
            "source": (live or {}).get("source"),
            **summary,
        } if live else None,
    }


@gov_router.get("/utilities")
async def gov_list_utilities():
    """National overview: every linked water utility plus latest live KPIs."""
    utilities = [_merge_utility(item) for item in list_utilities()]
    live_count = sum(1 for item in utilities if item.get("live"))
    alerts = sum(1 for item in utilities if (item.get("live") or {}).get("leak_detected"))
    return JSONResponse(content=_safe_json({
        "count": len(utilities),
        "live_count": live_count,
        "alert_count": alerts,
        "utilities": utilities,
    }))


@gov_router.get("/utilities/{slug}")
async def gov_get_utility(slug: str):
    utility = get_utility(slug)
    if not utility:
        raise HTTPException(404, f"Unknown utility: {slug}")
    return JSONResponse(content=_safe_json(_merge_utility(utility)))


@gov_router.get("/utilities/{slug}/live")
async def gov_utility_live(slug: str):
    """Full live network snapshot + leak analysis for one utility."""
    utility = get_utility(slug)
    if not utility:
        raise HTTPException(404, f"Unknown utility: {slug}")
    live = get_live(slug) or get_live(utility["city"])
    if not live:
        raise HTTPException(404, f"No live field data yet for {slug}")
    return JSONResponse(content=_safe_json({
        "utility": utility,
        **live,
    }))


@gov_router.get("/live")
async def gov_all_live():
    """Latest cached snapshots for every utility currently ticking."""
    return JSONResponse(content=_safe_json({
        "utilities": list_live(),
    }))


@gov_router.get("/reports")
async def gov_reports(
    utility: Optional[str] = Query(None, description="Utility slug, e.g. douala"),
    language: Optional[str] = Query(None, regex="^(en|fr)$"),
    report_type: Optional[str] = Query(None, regex="^(incident|ai)$"),
    limit: int = Query(80, ge=1, le=200),
):
    """Automatic official reports: incident bulletins + generated AI reports."""
    reports = list_official_reports(
        utility_slug=utility,
        language=language,
        report_type=report_type,
        limit=limit,
    )
    return JSONResponse(content=_safe_json({
        "total": len(reports),
        "reports": reports,
    }))
