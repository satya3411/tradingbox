from typing import Any

from fastapi import APIRouter, Query

from app.services.symbol_service import search_symbols

router = APIRouter(tags=["search"])


@router.get("/search_stock")
def search_stock(
    query: str = Query("", examples=["reliance", "tcs", "nifty"]),
    limit: int = Query(10, ge=1, le=25),
) -> dict[str, Any]:
    matches = search_symbols(query, limit)

    return {
        "query": query,
        "count": len(matches),
        "matches": matches,
    }
