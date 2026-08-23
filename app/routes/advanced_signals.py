from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from app.services.advanced_signal_service import (
    DEFAULT_ADVANCED_SIGNAL_INTERVAL,
    DEFAULT_ADVANCED_SIGNAL_PERIOD,
    get_advanced_signal,
    get_cached_advanced_signal,
)

router = APIRouter(prefix="/signals", tags=["advanced signals"])


@router.get("/advanced/{symbol}")
def read_advanced_signal(
    symbol: str,
    interval: str = Query(DEFAULT_ADVANCED_SIGNAL_INTERVAL, min_length=1),
    period: str = Query(DEFAULT_ADVANCED_SIGNAL_PERIOD, min_length=1),
    use_cache: bool = Query(False, description="Return the latest stored signal without recomputing."),
) -> dict[str, Any]:
    try:
        if use_cache:
            cached_signal = get_cached_advanced_signal(symbol)
            if cached_signal is not None:
                return cached_signal

        return get_advanced_signal(symbol, interval=interval, period=period)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        cached_signal = get_cached_advanced_signal(symbol)
        if cached_signal is not None:
            cached_signal["source_error"] = str(exc)
            return cached_signal

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Advanced signal calculation failed: {exc}",
        ) from exc