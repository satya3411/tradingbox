from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, status

from app.services.data_service import DataService
from app.services.indicator_service import IndicatorService

router = APIRouter(tags=["indicators"])
data_service = DataService()
indicator_service = IndicatorService()


def _safe_json_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()

    return value


def _dataframe_to_records(dataframe: pd.DataFrame) -> list[dict[str, Any]]:
    records_dataframe = dataframe.reset_index()
    index_column = records_dataframe.columns[0]
    records_dataframe = records_dataframe.rename(columns={index_column: "timestamp"})

    return [
        {str(key): _safe_json_value(value) for key, value in record.items()}
        for record in records_dataframe.to_dict(orient="records")
    ]


@router.get("/indicators")
def get_indicators(
    symbol: str = Query("NIFTY", min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    period: str = Query("5d", examples=["5d"]),
    rsi_length: int = Query(14, ge=2, le=100),
    macd_fast: int = Query(12, ge=1, le=100),
    macd_slow: int = Query(26, ge=2, le=200),
    macd_signal: int = Query(9, ge=1, le=100),
    ema_fast: int = Query(9, ge=1, le=100),
    ema_slow: int = Query(21, ge=2, le=200),
    limit: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    try:
        stock_data = data_service.get_stock_data(symbol, interval, period)
        indicator_data = indicator_service.calculate_configurable_indicators(
            stock_data,
            rsi_length=rsi_length,
            macd_fast=macd_fast,
            macd_slow=macd_slow,
            macd_signal=macd_signal,
            ema_fast=ema_fast,
            ema_slow=ema_slow,
        )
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

    records = _dataframe_to_records(indicator_data.tail(limit))
    latest = records[-1] if records else None

    return {
        "symbol": symbol.strip().upper(),
        "interval": interval,
        "period": period,
        "indicator_library": indicator_data.attrs.get("indicator_library", "unknown"),
        "parameters": {
            "rsi_length": rsi_length,
            "macd_fast": macd_fast,
            "macd_slow": macd_slow,
            "macd_signal": macd_signal,
            "ema_fast": ema_fast,
            "ema_slow": ema_slow,
            "limit": limit,
        },
        "count": len(records),
        "latest": latest,
        "data": records,
    }
