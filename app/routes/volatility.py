from datetime import datetime
from typing import Any

import pandas as pd
import requests
from fastapi import APIRouter, HTTPException, Query, status

from app.services.data_service import DataService
from app.services.volatility_service import calculate_advanced_volatility

router = APIRouter(prefix="/volatility", tags=["volatility"])
data_service = DataService()


def _manual_inputs_present(*values: float | None) -> bool:
    return any(value is not None for value in values)


def _require_manual_inputs(
    day1: float | None,
    day2: float | None,
    day3: float | None,
    day4: float | None,
    day5: float | None,
    today_open_ltp: float | None,
) -> tuple[list[float], float]:
    values = (day1, day2, day3, day4, day5, today_open_ltp)
    if any(value is None for value in values):
        raise ValueError(
            "Provide all manual inputs: day1, day2, day3, day4, day5, "
            "and today_open_ltp."
        )

    newest_to_oldest = [float(day1), float(day2), float(day3), float(day4), float(day5)]
    return newest_to_oldest, float(today_open_ltp)


def _to_iso_date(value: object) -> str | None:
    timestamp = pd.to_datetime(value, errors="coerce")
    if pd.isna(timestamp):
        return None

    return timestamp.date().isoformat()


def _build_daily_close_rows(stock_data: pd.DataFrame) -> list[dict[str, Any]]:
    data = stock_data.sort_index().dropna(subset=["close"])
    if len(data) < 5:
        raise ValueError("At least 5 daily candles are required for volatility levels.")

    latest_date = pd.to_datetime(data.index[-1], errors="coerce")
    today = datetime.now().date()
    should_exclude_latest = not pd.isna(latest_date) and latest_date.date() == today
    completed_data = data.iloc[:-1] if should_exclude_latest and len(data) >= 6 else data

    if len(completed_data) < 5:
        completed_data = data

    previous_rows = completed_data.iloc[-5:]
    close_rows: list[dict[str, Any]] = []

    for index, (_, row) in enumerate(reversed(list(previous_rows.iterrows())), start=1):
        close_rows.append(
            {
                "label": f"Day {index}" + (" (Prev Day)" if index == 1 else ""),
                "date": _to_iso_date(row.name),
                "close": round(float(row["close"]), 2),
            }
        )

    return close_rows


def _get_today_open_ltp(symbol: str, stock_data: pd.DataFrame) -> tuple[float, dict[str, Any]]:
    try:
        marketfeed = data_service.get_nse_marketfeed_snapshot(symbol)
        today = marketfeed.get("today", {})
        if not isinstance(today, dict):
            raise ValueError("Marketfeed today snapshot is unavailable.")

        today_price = today.get("latest_price") or today.get("open_or_wap") or today.get("open")
        if today_price is None:
            raise ValueError("Marketfeed did not include current open/LTP.")

        return float(today_price), {
            "source": marketfeed.get("current_source") or marketfeed.get("data_source"),
            "open": today.get("open"),
            "ltp": today.get("latest_price"),
            "open_or_wap": today.get("open_or_wap"),
            "fallback_reason": marketfeed.get("current_fallback_reason"),
        }
    except (requests.RequestException, ValueError):
        latest = stock_data.sort_index().iloc[-1]
        today_price = latest.get("close") or latest.get("open")
        if today_price is None:
            raise ValueError("Unable to determine today's open/LTP.")

        return float(today_price), {
            "source": "yfinance_fallback",
            "open": float(latest.get("open")) if latest.get("open") is not None else None,
            "ltp": float(today_price),
            "open_or_wap": float(today_price),
            "fallback_reason": "NSE marketfeed unavailable.",
        }


def _build_auto_volatility_context(symbol: str) -> dict[str, Any]:
    stock_data = data_service.get_stock_data(symbol, "1d", "20d")
    close_rows = _build_daily_close_rows(stock_data)
    today_price, today_snapshot = _get_today_open_ltp(symbol, stock_data)

    return {
        "symbol": symbol.strip().upper(),
        "data_source": today_snapshot["source"],
        "closing_days": close_rows,
        "closing_prices": [row["close"] for row in close_rows],
        "today": {
            **today_snapshot,
            "open_ltp": round(today_price, 2),
        },
    }


@router.get("/advanced")
def get_advanced_volatility(
    symbol: str = Query("NIFTY", min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    day1: float | None = Query(None, gt=0, description="Previous trading day close"),
    day2: float | None = Query(None, gt=0),
    day3: float | None = Query(None, gt=0),
    day4: float | None = Query(None, gt=0),
    day5: float | None = Query(None, gt=0),
    today_open_ltp: float | None = Query(None, gt=0),
) -> dict[str, Any]:
    try:
        if _manual_inputs_present(day1, day2, day3, day4, day5, today_open_ltp):
            closes, today_price = _require_manual_inputs(
                day1,
                day2,
                day3,
                day4,
                day5,
                today_open_ltp,
            )
            context = {
                "symbol": symbol.strip().upper(),
                "data_source": "manual",
                "closing_days": [
                    {
                        "label": f"Day {index}" + (" (Prev Day)" if index == 1 else ""),
                        "date": None,
                        "close": round(value, 2),
                    }
                    for index, value in enumerate(closes, start=1)
                ],
                "closing_prices": closes,
                "today": {
                    "source": "manual",
                    "open": round(today_price, 2),
                    "ltp": round(today_price, 2),
                    "open_or_wap": round(today_price, 2),
                    "open_ltp": round(today_price, 2),
                    "fallback_reason": None,
                },
            }
        else:
            context = _build_auto_volatility_context(symbol)
            closes = context["closing_prices"]
            today_price = float(context["today"]["open_ltp"])

        volatility = calculate_advanced_volatility(closes, today_price)
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": context["symbol"],
        "data_source": context["data_source"],
        "context": context,
        "volatility": volatility,
    }
