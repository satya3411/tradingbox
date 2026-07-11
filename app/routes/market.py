from typing import Any

import pandas as pd
import requests
from fastapi import APIRouter, HTTPException, Query, status

from app.models.schema import MarketSnapshot
from app.services.data_service import DataService

router = APIRouter(prefix="/market", tags=["market"])
market_news_router = APIRouter(tags=["market"])
data_service = DataService()


def _safe_json_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()

    return value


def _dataframe_to_records(
    dataframe: pd.DataFrame, include_index: bool = True
) -> list[dict[str, Any]]:
    records_dataframe = dataframe.reset_index() if include_index else dataframe
    if include_index:
        index_column = records_dataframe.columns[0]
        records_dataframe = records_dataframe.rename(columns={index_column: "timestamp"})

    return [
        {str(key): _safe_json_value(value) for key, value in record.items()}
        for record in records_dataframe.to_dict(orient="records")
    ]


@router.get("/sample", response_model=MarketSnapshot)
def get_sample_market_snapshot() -> MarketSnapshot:
    return data_service.get_sample_snapshot()


@router.get("/data")
def get_market_data(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    interval: str = Query("15m", examples=["15m"]),
    period: str = Query("5d", examples=["5d"]),
) -> dict[str, Any]:
    try:
        stock_data = data_service.get_stock_data(symbol, interval, period)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "interval": interval,
        "period": period,
        "count": len(stock_data),
        "data": _dataframe_to_records(stock_data),
    }


@router.get("/news")
def get_market_news(
    symbol: str = Query("NIFTY", min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    limit: int = Query(10, ge=1, le=25),
) -> dict[str, Any]:
    try:
        articles = data_service.get_stock_news(symbol, limit)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "count": len(articles),
        "articles": articles,
    }


@market_news_router.get("/market_news")
def get_finnhub_market_news(
    category: str = Query("general", min_length=1, examples=["general", "forex", "crypto"]),
    ticker: str | None = Query(None, examples=["NIFTY", "RELIANCE.NS"]),
) -> list[dict[str, Any]]:
    try:
        return data_service.get_finnhub_market_news(category, ticker)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except requests.RequestException as exc:
        status_code = None
        if exc.response is not None:
            status_code = exc.response.status_code

        detail = "Finnhub market news request failed."
        if status_code is not None:
            detail = f"{detail} Provider returned HTTP {status_code}."

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        ) from exc


@router.get("/options")
def get_market_options(
    symbol: str = Query("NIFTY", min_length=1, examples=["NIFTY", "AAPL"]),
    expiry: str | None = Query(None, examples=["2026-07-30"]),
) -> dict[str, Any]:
    try:
        option_chain = data_service.get_option_chain(symbol, expiry)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    calls = _dataframe_to_records(option_chain["calls"], include_index=False)
    puts = _dataframe_to_records(option_chain["puts"], include_index=False)

    return {
        "symbol": option_chain["symbol"],
        "data_source": option_chain.get("data_source", "NSE"),
        "api_endpoint": option_chain.get("api_endpoint"),
        "api_params": option_chain.get("api_params"),
        "nse_symbol": option_chain.get("nse_symbol"),
        "instrument_type": option_chain.get("instrument_type"),
        "expiry": option_chain["expiry"],
        "expiries": option_chain["expiries"],
        "call_count": len(calls),
        "put_count": len(puts),
        "oi_metrics": option_chain["oi_metrics"],
        "calls": calls,
        "puts": puts,
    }
