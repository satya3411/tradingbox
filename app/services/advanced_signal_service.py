from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from app.database import get_connection
from app.services.data_service import get_stock_data
from app.services.elliott_service import calculate_advanced_elliott

DEFAULT_ADVANCED_SIGNAL_INTERVAL = "1d"
DEFAULT_ADVANCED_SIGNAL_PERIOD = "1mo"
DEFAULT_ATR_LENGTH = 14
DEFAULT_HISTORICAL_VOLATILITY_LENGTH = 20
HIGH_ATR_PERCENT_THRESHOLD = 2.0
HIGH_HISTORICAL_VOLATILITY_THRESHOLD = 30.0


def _clean_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper()
    if not cleaned:
        raise ValueError("symbol must not be empty")
    return cleaned


def _number(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    return round(float(value), 2)


def _normalize_ohlcv(dataframe: pd.DataFrame) -> pd.DataFrame:
    required_columns = {"open", "high", "low", "close", "volume"}
    missing_columns = sorted(required_columns.difference(dataframe.columns))
    if missing_columns:
        raise ValueError(
            "OHLCV data is missing required columns for advanced signals: "
            f"{', '.join(missing_columns)}"
        )

    data = dataframe.loc[:, ["open", "high", "low", "close", "volume"]].copy()
    data = data.apply(pd.to_numeric, errors="coerce")
    data = data.dropna(subset=["open", "high", "low", "close"])
    data = data.sort_index()

    if len(data) < 2:
        raise ValueError("At least two OHLCV candles are required for advanced signals.")

    return data


def _extract_elliott_wave(elliott: dict[str, Any], wave_name: str) -> dict[str, Any] | None:
    waves = elliott.get("waves")
    if not isinstance(waves, list):
        return None

    for wave in waves:
        if isinstance(wave, dict) and wave.get("name") == wave_name:
            return wave
    return None


def _build_elliott_levels(data: pd.DataFrame) -> dict[str, Any]:
    previous_candle = data.iloc[-2]
    latest_candle = data.iloc[-1]

    previous_high = float(previous_candle["high"])
    previous_low = float(previous_candle["low"])
    previous_close = float(previous_candle["close"])
    today_open_or_wap = float(latest_candle.get("open") or latest_candle["close"])

    if previous_high <= previous_low:
        raise ValueError("Previous candle high/low are invalid for Elliott levels.")

    elliott = calculate_advanced_elliott(
        previous_high,
        previous_low,
        previous_close,
        today_open_or_wap,
    )
    wave_3 = _extract_elliott_wave(elliott, "Wave 3")
    wave_4 = _extract_elliott_wave(elliott, "Wave 4")
    wave_5 = _extract_elliott_wave(elliott, "Wave 5")

    return {
        "bias": elliott.get("bias"),
        "wave_3_target": _number(wave_3.get("end") if wave_3 else None),
        "wave_5_projection": _number(wave_5.get("end") if wave_5 else None),
        "retracement_support": _number(wave_4.get("end") if wave_4 else None),
        "pivot": _number(elliott.get("pivot")),
        "weighted_pivot": _number(elliott.get("weighted_pivot")),
        "waves": elliott.get("waves", []),
        "recommendations": elliott.get("recommendations", []),
        "active_recommendations": elliott.get("active_recommendations", []),
    }


def _calculate_atr(data: pd.DataFrame, length: int = DEFAULT_ATR_LENGTH) -> float | None:
    previous_close = data["close"].shift(1)
    true_range = pd.concat(
        [
            data["high"] - data["low"],
            (data["high"] - previous_close).abs(),
            (data["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    true_range = true_range.dropna()
    if true_range.empty:
        return None

    window = min(length, len(true_range))
    atr = true_range.rolling(window=window, min_periods=1).mean().iloc[-1]
    return _number(atr)


def _calculate_historical_volatility(
    data: pd.DataFrame,
    length: int = DEFAULT_HISTORICAL_VOLATILITY_LENGTH,
) -> float | None:
    returns = data["close"].pct_change().dropna()
    if returns.empty:
        return None

    sample = returns.tail(min(length, len(returns)))
    historical_volatility = float(sample.std(ddof=0)) * math.sqrt(252) * 100
    return _number(historical_volatility)


def _build_volatility_signal(data: pd.DataFrame) -> dict[str, Any]:
    latest_close = float(data.iloc[-1]["close"])
    atr = _calculate_atr(data)
    atr_percent = _number((atr / latest_close) * 100) if atr is not None and latest_close else None
    historical_volatility = _calculate_historical_volatility(data)

    high_by_atr = atr_percent is not None and atr_percent >= HIGH_ATR_PERCENT_THRESHOLD
    high_by_hv = (
        historical_volatility is not None
        and historical_volatility >= HIGH_HISTORICAL_VOLATILITY_THRESHOLD
    )
    signal = "High" if high_by_atr or high_by_hv else "Low"

    reasons: list[str] = []
    if high_by_atr:
        reasons.append(f"ATR is {atr_percent:.2f}% of latest close")
    if high_by_hv:
        reasons.append(f"historical volatility is {historical_volatility:.2f}%")
    if not reasons:
        reasons.append("ATR and historical volatility are below high-volatility thresholds")

    return {
        "signal": signal,
        "atr": atr,
        "atr_percent": atr_percent,
        "historical_volatility": historical_volatility,
        "latest_close": _number(latest_close),
        "thresholds": {
            "high_atr_percent": HIGH_ATR_PERCENT_THRESHOLD,
            "high_historical_volatility": HIGH_HISTORICAL_VOLATILITY_THRESHOLD,
        },
        "reason": "; ".join(reasons),
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def upsert_advanced_signal(
    symbol: str,
    elliott_levels: dict[str, Any],
    volatility_signal: dict[str, Any],
) -> str:
    updated_at = _utc_now_iso()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO AdvancedSignals (symbol, elliott_levels, volatility_signal, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                elliott_levels = excluded.elliott_levels,
                volatility_signal = excluded.volatility_signal,
                updated_at = excluded.updated_at
            """,
            (
                symbol,
                json.dumps(elliott_levels, separators=(",", ":")),
                json.dumps(volatility_signal, separators=(",", ":")),
                updated_at,
            ),
        )
    return updated_at


def get_cached_advanced_signal(symbol: str) -> dict[str, Any] | None:
    cleaned_symbol = _clean_symbol(symbol)
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT symbol, elliott_levels, volatility_signal, updated_at
            FROM AdvancedSignals
            WHERE symbol = ?
            """,
            (cleaned_symbol,),
        ).fetchone()

    if row is None:
        return None

    return {
        "symbol": row["symbol"],
        "elliott_levels": json.loads(row["elliott_levels"]),
        "volatility_signal": json.loads(row["volatility_signal"]),
        "updated_at": row["updated_at"],
        "cached": True,
    }


def get_advanced_signal(
    symbol: str,
    interval: str = DEFAULT_ADVANCED_SIGNAL_INTERVAL,
    period: str = DEFAULT_ADVANCED_SIGNAL_PERIOD,
) -> dict[str, Any]:
    cleaned_symbol = _clean_symbol(symbol)
    data = _normalize_ohlcv(get_stock_data(cleaned_symbol, interval, period))
    elliott_levels = _build_elliott_levels(data)
    volatility_signal = _build_volatility_signal(data)
    updated_at = upsert_advanced_signal(cleaned_symbol, elliott_levels, volatility_signal)

    return {
        "symbol": cleaned_symbol,
        "interval": interval,
        "period": period,
        "elliott_levels": elliott_levels,
        "volatility_signal": volatility_signal,
        "updated_at": updated_at,
        "cached": False,
    }