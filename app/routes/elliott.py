from typing import Any

import requests
from fastapi import APIRouter, HTTPException, Query, status

from app.services.data_service import DataService
from app.services.elliott_service import calculate_advanced_elliott

router = APIRouter(prefix="/elliott", tags=["elliott"])
data_service = DataService()


def _manual_inputs_present(*values: float | None) -> bool:
    return any(value is not None for value in values)


def _require_manual_inputs(
    previous_high: float | None,
    previous_low: float | None,
    previous_close: float | None,
    today_open_or_wap: float | None,
) -> tuple[float, float, float, float]:
    values = (previous_high, previous_low, previous_close, today_open_or_wap)
    if any(value is None for value in values):
        raise ValueError(
            "Provide all manual inputs: previous_high, previous_low, "
            "previous_close, and today_open_or_wap."
        )

    return (
        float(previous_high),
        float(previous_low),
        float(previous_close),
        float(today_open_or_wap),
    )


@router.get("/advanced")
def get_advanced_elliott(
    symbol: str = Query("NIFTY", min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    previous_high: float | None = Query(None, gt=0),
    previous_low: float | None = Query(None, gt=0),
    previous_close: float | None = Query(None, gt=0),
    today_open_or_wap: float | None = Query(None, gt=0),
) -> dict[str, Any]:
    try:
        if _manual_inputs_present(
            previous_high,
            previous_low,
            previous_close,
            today_open_or_wap,
        ):
            high, low, close, open_or_wap = _require_manual_inputs(
                previous_high,
                previous_low,
                previous_close,
                today_open_or_wap,
            )
            marketfeed = {
                "symbol": symbol.strip().upper(),
                "data_source": "manual",
                "previous_day": {
                    "high": round(high, 2),
                    "low": round(low, 2),
                    "close": round(close, 2),
                },
                "today": {
                    "open_or_wap": round(open_or_wap, 2),
                    "open": round(open_or_wap, 2),
                    "wap": None,
                    "latest_price": None,
                    "high": None,
                    "low": None,
                },
            }
        else:
            marketfeed = data_service.get_nse_marketfeed_snapshot(symbol)
            previous_day = marketfeed["previous_day"]
            today = marketfeed["today"]
            high = float(previous_day["high"])
            low = float(previous_day["low"])
            close = float(previous_day["close"])
            open_or_wap = float(today["open_or_wap"])

        elliott = calculate_advanced_elliott(high, low, close, open_or_wap)
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="NSE marketfeed request failed.",
        ) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": marketfeed["symbol"],
        "data_source": marketfeed.get("data_source", "NSE"),
        "marketfeed": marketfeed,
        "elliott": elliott,
    }
