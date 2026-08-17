from collections.abc import Mapping
import json
from math import isnan
import os
import re
from typing import Any

import pandas as pd
import requests

from app.models.schema import MarketSnapshot, SignalResponse
from app.services.indicator_service import (
    calculate_indicators,
    detect_crossover,
    generate_retracement_signal,
)

FIBONACCI_OHLCV_CONTEXT_ATTR = "fibonacci_ohlcv_context"

REQUIRED_AI_ANALYSIS_KEYS = {"signal", "confidence", "reasoning", "risk"}
REQUIRED_AI_TRADE_ANALYSIS_KEYS = {
    "market_mood",
    "suggested_strategy",
    "short_term",
    "long_term",
    "reasoning",
    "risk",
}


def _number_or_none(value: object) -> float | None:
    if isinstance(value, pd.Series):
        non_null_values = value.dropna()
        if non_null_values.empty:
            return None
        value = non_null_values.iloc[-1]

    if pd.isna(value):
        return None

    return float(value)


def _round_price(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None

def _context_number(context: dict[str, object], *path: str) -> float | None:
    current: object = context
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)

    try:
        return _number_or_none(current)
    except (TypeError, ValueError):
        return None


def _get_fibonacci_ohlcv_context(data: pd.DataFrame) -> dict[str, object] | None:
    context = data.attrs.get(FIBONACCI_OHLCV_CONTEXT_ATTR)
    return context if isinstance(context, dict) else None


def _get_latest_value(row: pd.Series, *columns: str) -> float | None:
    for column in columns:
        if column in row:
            return _number_or_none(row[column])

    return None


def _get_latest_valid_close_row(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    close_column = "close" if "close" in data.columns else "Close" if "Close" in data.columns else None
    if close_column is None:
        raise ValueError("dataframe must include a close column")

    numeric_close = pd.to_numeric(data[close_column], errors="coerce")
    valid_data = data.loc[numeric_close.notna()].copy()
    if valid_data.empty:
        raise ValueError("latest close price is unavailable")

    return valid_data, valid_data.iloc[-1]


def _prepare_signal_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    data = df.copy()

    if "close" not in data.columns and "Close" in data.columns:
        data["close"] = data["Close"]
    if "volume" not in data.columns and "Volume" in data.columns:
        data["volume"] = data["Volume"]
    if "high" not in data.columns and "High" in data.columns:
        data["high"] = data["High"]
    if "low" not in data.columns and "Low" in data.columns:
        data["low"] = data["Low"]
    if "rsi" not in data.columns and "RSI" in data.columns:
        data["rsi"] = data["RSI"]
    if "ema_9" not in data.columns and "EMA_9" in data.columns:
        data["ema_9"] = data["EMA_9"]
    if "ema_21" not in data.columns and "EMA_21" in data.columns:
        data["ema_21"] = data["EMA_21"]

    return data


def _calculate_volume_spike(
    data: pd.DataFrame,
    latest: pd.Series,
    window: int = 20,
) -> dict[str, float | bool | None]:
    latest_volume = _number_or_none(latest.get("volume"))
    if latest_volume is None or "volume" not in data.columns:
        return {
            "volume": latest_volume,
            "volume_sma": None,
            "volume_spike": False,
        }

    volume_values = pd.to_numeric(data["volume"], errors="coerce").dropna()
    if volume_values.empty:
        return {
            "volume": latest_volume,
            "volume_sma": None,
            "volume_spike": False,
        }

    volume_sma = _number_or_none(volume_values.tail(window).mean())

    return {
        "volume": latest_volume,
        "volume_sma": volume_sma,
        "volume_spike": volume_sma is not None and latest_volume > volume_sma,
    }



def _empty_retracement_signal(reason: str) -> dict[str, object]:
    return {
        "signal": "HOLD",
        "trend": None,
        "entry": None,
        "entry_zone": None,
        "stop_loss": None,
        "stop_loss_ratio": None,
        "retracement_levels": None,
        "reason": reason,
    }


def _detect_retracement_trend(data: pd.DataFrame, latest: pd.Series) -> str:
    latest_close = _get_latest_value(latest, "close", "Close")
    ema_fast = _get_latest_value(latest, "ema_9", "EMA_9")
    ema_slow = _get_latest_value(latest, "ema_21", "EMA_21")

    if latest_close is not None and ema_fast is not None and ema_slow is not None:
        if ema_fast > ema_slow and latest_close >= ema_slow:
            return "up"
        if ema_fast < ema_slow and latest_close <= ema_slow:
            return "down"

    close_values = pd.to_numeric(data["close"], errors="coerce").dropna()
    if len(close_values) < 2:
        return "up"

    return "up" if float(close_values.iloc[-1]) >= float(close_values.iloc[0]) else "down"


def _build_fibonacci_retracement_signal(
    data: pd.DataFrame,
    latest: pd.Series,
    entry_price: float,
) -> dict[str, object]:
    ohlcv_context = _get_fibonacci_ohlcv_context(data)
    swing_high = None
    swing_low = None
    candle_high = None
    candle_low = None

    if ohlcv_context is not None:
        swing_high = _context_number(ohlcv_context, "swing_high")
        swing_low = _context_number(ohlcv_context, "swing_low")
        candle_high = _context_number(ohlcv_context, "today", "current_high")
        candle_low = _context_number(ohlcv_context, "today", "current_low")

    if swing_high is None or swing_low is None or swing_high <= swing_low:
        recent_data, _ = _get_latest_valid_close_row(data)
        recent_data = recent_data.tail(100)
        high_column = "high" if "high" in recent_data.columns else "close"
        low_column = "low" if "low" in recent_data.columns else "close"
        high_values = pd.to_numeric(recent_data[high_column], errors="coerce").dropna()
        low_values = pd.to_numeric(recent_data[low_column], errors="coerce").dropna()

        if high_values.empty or low_values.empty:
            return _empty_retracement_signal("Swing high/low are unavailable for Fibonacci retracement rules.")

        swing_high = _number_or_none(high_values.max())
        swing_low = _number_or_none(low_values.min())

    if candle_high is None:
        candle_high = _get_latest_value(latest, "high", "High")
    if candle_low is None:
        candle_low = _get_latest_value(latest, "low", "Low")

    trend = _detect_retracement_trend(data, latest)

    if swing_high is None or swing_low is None or swing_high <= swing_low:
        return _empty_retracement_signal("Swing high must be greater than swing low for Fibonacci retracement rules.")

    try:
        retracement_signal = generate_retracement_signal(
            entry_price,
            swing_high,
            swing_low,
            trend,
            candle_high=candle_high,
            candle_low=candle_low,
        )
        if ohlcv_context is not None:
            retracement_signal["ohlcv_context"] = ohlcv_context
        return retracement_signal
    except ValueError as exc:
        return _empty_retracement_signal(str(exc))

def _generate_rsi_signal(indicators: Mapping[str, object]) -> dict[str, str]:
    rsi = indicators.get("rsi")
    if rsi is None:
        return {
            "signal": "HOLD",
            "reason": "RSI is unavailable; holding position.",
        }

    try:
        rsi_value = float(rsi)
    except (TypeError, ValueError) as exc:
        raise ValueError("indicators must include a numeric 'rsi' value") from exc

    if isnan(rsi_value):
        return {
            "signal": "HOLD",
            "reason": "RSI is unavailable; holding position.",
        }
    if rsi_value < 30:
        return {
            "signal": "BUY",
            "reason": "RSI below 30 indicates oversold conditions.",
        }
    if rsi_value > 70:
        return {
            "signal": "SELL",
            "reason": "RSI above 70 indicates overbought conditions.",
        }

    return {
        "signal": "HOLD",
        "reason": "RSI is between 30 and 70; no clear signal.",
    }


def _calculate_fibonacci_levels(
    data: pd.DataFrame, entry_price: float
) -> dict[str, object]:
    recent_data, _ = _get_latest_valid_close_row(data)
    recent_data = recent_data.tail(100)
    high_source = recent_data["high"] if "high" in recent_data else recent_data["close"]
    low_source = recent_data["low"] if "low" in recent_data else recent_data["close"]
    high_price = _number_or_none(high_source.max())
    low_price = _number_or_none(low_source.min())

    if high_price is None or low_price is None or high_price <= low_price:
        return {
            "levels": {},
            "support": None,
            "resistance": None,
        }

    price_range = high_price - low_price
    is_up_move = float(recent_data["close"].iloc[-1]) >= float(
        recent_data["close"].iloc[0]
    )
    ratios = (0, 0.236, 0.382, 0.5, 0.618, 0.786, 1)

    levels = {
        f"{ratio:.3f}".rstrip("0").rstrip("."): (
            high_price - price_range * ratio
            if is_up_move
            else low_price + price_range * ratio
        )
        for ratio in ratios
    }
    sorted_levels = sorted(levels.values())
    support = next(
        (level for level in reversed(sorted_levels) if level <= entry_price),
        sorted_levels[0],
    )
    resistance = next(
        (level for level in sorted_levels if level >= entry_price),
        sorted_levels[-1],
    )

    return {
        "levels": {key: round(value, 2) for key, value in levels.items()},
        "support": round(support, 2),
        "resistance": round(resistance, 2),
    }


def _calculate_fibonacci_trade_levels(
    data: pd.DataFrame,
    entry_price: float,
    side: str,
    fallback_target_pct: float,
    fallback_stop_pct: float,
) -> dict[str, object]:
    fibonacci = _calculate_fibonacci_levels(data, entry_price)
    raw_levels = fibonacci.get("levels", {})
    levels = sorted(
        float(level)
        for level in raw_levels.values()
        if isinstance(level, (int, float))
    )

    normalized_side = side.upper()
    if normalized_side == "BUY":
        target = next((level for level in levels if level > entry_price), None)
        stop_loss = next(
            (level for level in reversed(levels) if level < entry_price),
            None,
        )
        if target is None:
            target = entry_price * (1 + fallback_target_pct)
        if stop_loss is None:
            stop_loss = entry_price * (1 - fallback_stop_pct)
    elif normalized_side == "SELL":
        target = next(
            (level for level in reversed(levels) if level < entry_price),
            None,
        )
        stop_loss = next((level for level in levels if level > entry_price), None)
        if target is None:
            target = entry_price * (1 - fallback_target_pct)
        if stop_loss is None:
            stop_loss = entry_price * (1 + fallback_stop_pct)
    else:
        target = None
        stop_loss = None

    return {
        "target": _round_price(target),
        "stop_loss": _round_price(stop_loss),
        "sl": _round_price(stop_loss),
        "fibonacci": fibonacci,
        "risk_model": "fibonacci",
    }


def _build_signal_reason(
    signal: str,
    rsi_action: str,
    macd_action: str,
    volume_spike: bool,
) -> str:
    if rsi_action == "BUY":
        reason = "RSI below 30 indicates oversold conditions."
    elif rsi_action == "SELL":
        reason = "RSI above 70 indicates overbought conditions."
    elif macd_action == "BUY":
        reason = "RSI is neutral and MACD is above the signal line."
    elif macd_action == "SELL":
        reason = "RSI is neutral and MACD is below the signal line."
    else:
        reason = "Indicator values are unavailable; holding position."

    if signal != "HOLD":
        confirmation = (
            "Volume is above its SMA, confirming the move."
            if volume_spike
            else "Volume is not above its SMA, so confirmation is weak."
        )
        return f"{reason} {confirmation}"

    return reason


def _empty_trade_signal(
    signal_type: str,
    reason: str,
    volume_confirmation: Mapping[str, object] | None = None,
) -> dict[str, object]:
    signal = {
        "mood": "Neutral",
        "signal": "HOLD",
        "type": signal_type,
        "entry": None,
        "target": None,
        "stop_loss": None,
        "sl": None,
        "strategy_suggestion": "Wait for confirmation",
        "reason": reason,
    }

    if volume_confirmation is not None:
        signal.update(
            {
                "volume": volume_confirmation.get("volume"),
                "volume_sma": volume_confirmation.get("volume_sma"),
                "volume_spike": bool(volume_confirmation.get("volume_spike")),
            }
        )

    return signal


def trade_signal(df: pd.DataFrame, pcr: float | None) -> dict[str, object]:
    """Generate short-term intraday/swing trade signal from RSI and PCR."""
    if df.empty:
        raise ValueError("df must contain at least one row")

    prepared_data = _prepare_signal_dataframe(df)
    data = (
        prepared_data
        if "rsi" in prepared_data.columns
        else calculate_indicators(prepared_data)
    )
    data, latest = _get_latest_valid_close_row(data)
    latest_close = _get_latest_value(latest, "close", "Close")
    latest_rsi = _get_latest_value(latest, "rsi", "RSI")
    volume_confirmation = _calculate_volume_spike(data, latest)

    if latest_close is None:
        raise ValueError("latest close price is unavailable")
    if latest_rsi is None or isnan(latest_rsi):
        return _empty_trade_signal(
            "Short-term Hold",
            "RSI is unavailable; no short-term trade setup.",
            volume_confirmation,
        )
    if pcr is None:
        return _empty_trade_signal(
            "Short-term Hold",
            "PCR is unavailable; option-chain confirmation is required.",
            volume_confirmation,
        )

    if latest_rsi < 30 and pcr > 1:
        if not volume_confirmation["volume_spike"]:
            return _empty_trade_signal(
                "Short-term Hold",
                "Short-term buy setup found, but latest volume is not above its 20-candle SMA.",
                volume_confirmation,
            )

        levels = _calculate_fibonacci_trade_levels(
            data,
            latest_close,
            "BUY",
            fallback_target_pct=0.05,
            fallback_stop_pct=0.03,
        )

        return {
            "mood": "Bullish",
            "signal": "BUY",
            "type": "Short-term Buy",
            "entry": _round_price(latest_close),
            "target": levels["target"],
            "stop_loss": levels["stop_loss"],
            "sl": levels["sl"],
            "strategy_suggestion": "Bull Call Spread",
            "volume": volume_confirmation["volume"],
            "volume_sma": volume_confirmation["volume_sma"],
            "volume_spike": True,
            "fibonacci": levels["fibonacci"],
            "risk_model": levels["risk_model"],
            "reason": "RSI below 30 and PCR above 1 support an oversold bullish setup. Target and stop loss use nearest Fibonacci resistance/support levels.",
        }
    if latest_rsi > 70 and pcr < 0.7:
        if not volume_confirmation["volume_spike"]:
            return _empty_trade_signal(
                "Short-term Hold",
                "Short-term sell setup found, but latest volume is not above its 20-candle SMA.",
                volume_confirmation,
            )

        levels = _calculate_fibonacci_trade_levels(
            data,
            latest_close,
            "SELL",
            fallback_target_pct=0.05,
            fallback_stop_pct=0.03,
        )

        return {
            "mood": "Bearish",
            "signal": "SELL",
            "type": "Short-term Sell",
            "entry": _round_price(latest_close),
            "target": levels["target"],
            "stop_loss": levels["stop_loss"],
            "sl": levels["sl"],
            "strategy_suggestion": "Bear Put Spread",
            "volume": volume_confirmation["volume"],
            "volume_sma": volume_confirmation["volume_sma"],
            "volume_spike": True,
            "fibonacci": levels["fibonacci"],
            "risk_model": levels["risk_model"],
            "reason": "RSI above 70 and PCR below 0.7 support an overbought bearish setup. Target and stop loss use nearest Fibonacci support/resistance levels.",
        }

    return _empty_trade_signal(
        "Short-term Hold",
        "Short-term RSI and PCR conditions are not aligned.",
        volume_confirmation,
    )


def positional_trade_signal(df: pd.DataFrame, pcr: float | None) -> dict[str, object]:
    """Generate longer-term positional signal using trend plus PCR bias."""
    if df.empty:
        raise ValueError("df must contain at least one row")

    prepared_data = _prepare_signal_dataframe(df)
    data = (
        prepared_data
        if {"ema_9", "ema_21", "rsi"}.issubset(prepared_data.columns)
        else calculate_indicators(prepared_data)
    )
    data, latest = _get_latest_valid_close_row(data)
    latest_close = _get_latest_value(latest, "close", "Close")
    latest_rsi = _get_latest_value(latest, "rsi", "RSI")
    ema_fast = _get_latest_value(latest, "ema_9", "EMA_9")
    ema_slow = _get_latest_value(latest, "ema_21", "EMA_21")
    volume_confirmation = _calculate_volume_spike(data, latest)

    if latest_close is None:
        raise ValueError("latest close price is unavailable")
    if pcr is None:
        return _empty_trade_signal(
            "Positional Hold",
            "PCR is unavailable; positional option-chain bias cannot be confirmed.",
            volume_confirmation,
        )
    if ema_fast is None or ema_slow is None:
        return _empty_trade_signal(
            "Positional Hold",
            "EMA trend is unavailable; positional trend cannot be confirmed.",
            volume_confirmation,
        )

    bullish_trend = ema_fast > ema_slow and latest_close > ema_slow
    bearish_trend = ema_fast < ema_slow and latest_close < ema_slow

    if bullish_trend and pcr > 1:
        if not volume_confirmation["volume_spike"]:
            return _empty_trade_signal(
                "Positional Hold",
                "Positional buy setup found, but latest volume is not above its 20-candle SMA.",
                volume_confirmation,
            )

        levels = _calculate_fibonacci_trade_levels(
            data,
            latest_close,
            "BUY",
            fallback_target_pct=0.12,
            fallback_stop_pct=0.06,
        )

        return {
            "mood": "Bullish",
            "signal": "BUY",
            "type": "Positional Buy",
            "entry": _round_price(latest_close),
            "target": levels["target"],
            "stop_loss": levels["stop_loss"],
            "sl": levels["sl"],
            "strategy_suggestion": "Bull Call Spread",
            "volume": volume_confirmation["volume"],
            "volume_sma": volume_confirmation["volume_sma"],
            "volume_spike": True,
            "fibonacci": levels["fibonacci"],
            "risk_model": levels["risk_model"],
            "reason": (
                "EMA trend is bullish and PCR above 1 supports positional "
                f"upside. RSI is {latest_rsi:.2f}. Target and stop loss use Fibonacci levels."
                if latest_rsi is not None and not isnan(latest_rsi)
                else "EMA trend is bullish and PCR above 1 supports positional upside. Target and stop loss use Fibonacci levels."
            ),
        }
    if bearish_trend and pcr < 0.7:
        if not volume_confirmation["volume_spike"]:
            return _empty_trade_signal(
                "Positional Hold",
                "Positional sell setup found, but latest volume is not above its 20-candle SMA.",
                volume_confirmation,
            )

        levels = _calculate_fibonacci_trade_levels(
            data,
            latest_close,
            "SELL",
            fallback_target_pct=0.12,
            fallback_stop_pct=0.06,
        )

        return {
            "mood": "Bearish",
            "signal": "SELL",
            "type": "Positional Sell",
            "entry": _round_price(latest_close),
            "target": levels["target"],
            "stop_loss": levels["stop_loss"],
            "sl": levels["sl"],
            "strategy_suggestion": "Bear Put Spread",
            "volume": volume_confirmation["volume"],
            "volume_sma": volume_confirmation["volume_sma"],
            "volume_spike": True,
            "fibonacci": levels["fibonacci"],
            "risk_model": levels["risk_model"],
            "reason": (
                "EMA trend is bearish and PCR below 0.7 supports positional "
                f"downside. RSI is {latest_rsi:.2f}. Target and stop loss use Fibonacci levels."
                if latest_rsi is not None and not isnan(latest_rsi)
                else "EMA trend is bearish and PCR below 0.7 supports positional downside. Target and stop loss use Fibonacci levels."
            ),
        }

    return _empty_trade_signal(
        "Positional Hold",
        "Long-term trend and option-chain bias are not aligned.",
        volume_confirmation,
    )


def generate_trade_signals(
    short_term_df: pd.DataFrame,
    long_term_df: pd.DataFrame,
    pcr: float | None,
) -> dict[str, object]:
    return {
        "pcr": pcr,
        "short_term": trade_signal(short_term_df, pcr),
        "long_term": positional_trade_signal(long_term_df, pcr),
    }


def generate_signal(df: pd.DataFrame) -> dict[str, object]:
    if df.empty:
        raise ValueError("df must contain at least one row")

    required_columns = {"ema_9", "ema_21", "rsi", "macd", "macd_signal"}
    prepared_data = _prepare_signal_dataframe(df)
    data = (
        prepared_data
        if required_columns.issubset(prepared_data.columns)
        else calculate_indicators(prepared_data)
    )
    data, latest = _get_latest_valid_close_row(data)

    entry_price = _number_or_none(latest["close"])
    if entry_price is None:
        raise ValueError("latest close price is unavailable")

    rsi = _number_or_none(latest["rsi"])
    macd = _number_or_none(latest["macd"])
    macd_signal = _number_or_none(latest["macd_signal"])
    volume_confirmation = _calculate_volume_spike(data, latest)
    latest_volume = volume_confirmation["volume"]
    volume_sma = volume_confirmation["volume_sma"]
    volume_spike = bool(volume_confirmation["volume_spike"])
    retracement_signal = _build_fibonacci_retracement_signal(
        data,
        latest,
        entry_price,
    )

    rsi_action = "HOLD"
    if rsi is not None and not isnan(rsi):
        if rsi < 30:
            rsi_action = "BUY"
        elif rsi > 70:
            rsi_action = "SELL"

    macd_action = "HOLD"
    if macd is not None and macd_signal is not None:
        macd_action = "BUY" if macd > macd_signal else "SELL"

    signal = "HOLD"
    signal_source = "indicator"
    target: float | None = None
    stop_loss: float | None = None
    fibonacci_trade_setup: dict[str, float] | None = None

    if rsi_action in {"BUY", "SELL"}:
        signal = rsi_action
        signal_source = "rsi"
    elif macd_action in {"BUY", "SELL"}:
        signal = macd_action
        signal_source = "macd"

    retracement_action = str(retracement_signal.get("signal", "HOLD")).upper()
    if retracement_action in {"BUY", "SELL"}:
        signal = retracement_action
        signal_source = "fibonacci_retracement"

    fibonacci = _calculate_fibonacci_levels(data, entry_price)

    if signal == "BUY":
        levels = _calculate_fibonacci_trade_levels(
            data,
            entry_price,
            "BUY",
            fallback_target_pct=0.02,
            fallback_stop_pct=0.01,
        )
        fibonacci = levels["fibonacci"]
        target = levels["target"]
        stop_loss = levels["stop_loss"]
    elif signal == "SELL":
        levels = _calculate_fibonacci_trade_levels(
            data,
            entry_price,
            "SELL",
            fallback_target_pct=0.02,
            fallback_stop_pct=0.01,
        )
        fibonacci = levels["fibonacci"]
        target = levels["target"]
        stop_loss = levels["stop_loss"]

    if signal_source == "fibonacci_retracement":
        raw_trade_setup = retracement_signal.get("trade_setup")
        if isinstance(raw_trade_setup, dict):
            setup_entry = raw_trade_setup.get("entry")
            setup_stop = raw_trade_setup.get("stop")
            setup_target = raw_trade_setup.get("target")
            if all(
                isinstance(value, (int, float))
                for value in (setup_entry, setup_stop, setup_target)
            ):
                entry_price = float(setup_entry)
                stop_loss = float(setup_stop)
                target = float(setup_target)
                fibonacci_trade_setup = {
                    "entry": round(entry_price, 2),
                    "stop": round(stop_loss, 2),
                    "target": round(target, 2),
                }

        if fibonacci_trade_setup is None:
            retracement_stop_loss = retracement_signal.get("stop_loss")
            if isinstance(retracement_stop_loss, (int, float)):
                stop_loss = float(retracement_stop_loss)

            profit_targets = retracement_signal.get("profit_targets")
            if isinstance(profit_targets, list) and profit_targets:
                first_target = profit_targets[0]
                if isinstance(first_target, dict) and isinstance(first_target.get("level"), (int, float)):
                    target = float(first_target["level"])

    signal_reason = (
        str(retracement_signal.get("reason"))
        if signal_source == "fibonacci_retracement"
        else _build_signal_reason(
            signal,
            rsi_action,
            macd_action,
            volume_spike,
        )
    )

    return {
        "signal": signal,
        "entry": round(entry_price, 2),
        "target": round(target, 2) if target is not None else None,
        "stop_loss": round(stop_loss, 2) if stop_loss is not None else None,
        "rsi": rsi,
        "macd": macd,
        "macd_signal": macd_signal,
        "macd_crossover": (
            "BULLISH"
            if macd_action == "BUY"
            else "BEARISH"
            if macd_action == "SELL"
            else "NONE"
        ),
        "volume": latest_volume,
        "volume_sma": volume_sma,
        "volume_spike": volume_spike,
        "trend_confirmed": signal != "HOLD" and volume_spike,
        "signal_source": signal_source,
        "fibonacci": fibonacci,
        "fibonacci_retracement": retracement_signal,
        "fibonacci_extensions": retracement_signal.get("extension_levels"),
        "fibonacci_ohlcv_context": data.attrs.get(FIBONACCI_OHLCV_CONTEXT_ATTR),
        "fibonacci_trade_setup": fibonacci_trade_setup,
        "profit_targets": retracement_signal.get("profit_targets"),
        "retracement_entry_zone": retracement_signal.get("entry_zone"),
        "retracement_stop_loss_ratio": retracement_signal.get("stop_loss_ratio"),
        "reason": signal_reason,
    }


def _build_ai_analysis_prompt(
    indicators: Mapping[str, object], base_signal: Mapping[str, object] | str
) -> str:
    return (
        "Analyze this trading setup and return only valid JSON.\n\n"
        "Indicators:\n"
        f"- RSI: {indicators.get('rsi')}\n"
        f"- MACD: {indicators.get('macd')}\n"
        f"- Trend: {indicators.get('trend')}\n\n"
        f"Base signal: {base_signal}\n\n"
        "Return a JSON object with exactly these fields:\n"
        "- signal: BUY, SELL, or HOLD\n"
        "- confidence: number from 0 to 1\n"
        "- reasoning: short explanation\n"
        "- risk: short risk note"
    )


def _parse_json_response(
    content: str,
    required_keys: set[str] | None = None,
) -> dict[str, Any]:
    try:
        parsed_response = json.loads(content)
    except json.JSONDecodeError:
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match is None:
            raise ValueError("AI response did not contain valid JSON") from None
        parsed_response = json.loads(json_match.group(0))

    if not isinstance(parsed_response, dict):
        raise ValueError("AI response JSON must be an object")

    keys_to_check = required_keys or REQUIRED_AI_ANALYSIS_KEYS
    missing_keys = keys_to_check - parsed_response.keys()
    if missing_keys:
        raise ValueError(
            "AI response JSON is missing required keys: "
            f"{', '.join(sorted(missing_keys))}"
        )

    return parsed_response


def _parse_ai_json_response(content: str) -> dict[str, Any]:
    return _parse_json_response(content, REQUIRED_AI_ANALYSIS_KEYS)


def _call_openai(prompt: str) -> dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY environment variable is not set")

    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a cautious trading analysis assistant. "
                        "Return only valid JSON."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        },
        timeout=30,
    )
    response.raise_for_status()

    content = response.json()["choices"][0]["message"]["content"]
    return _parse_ai_json_response(content)


def _call_gemini(
    prompt: str,
    required_keys: set[str] | None = None,
) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        json={
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "You are a cautious trading analysis assistant. "
                                "Return only valid JSON.\n\n"
                                f"{prompt}"
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "response_mime_type": "application/json",
            },
        },
        timeout=30,
    )
    response.raise_for_status()

    content = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    return _parse_json_response(content, required_keys or REQUIRED_AI_ANALYSIS_KEYS)


def _build_gemini_trade_analysis_prompt(
    features: Mapping[str, object],
    trade_signals: Mapping[str, object],
) -> str:
    return (
        "Analyze this market setup using only the computed features below. "
        "Write concise natural-language explanations, but return only valid JSON.\n\n"
        f"Computed features:\n{json.dumps(features, default=str, indent=2)}\n\n"
        f"Rule-based trade signals:\n{json.dumps(trade_signals, default=str, indent=2)}\n\n"
        "The computed features include RSI, MACD, PCR, Max Pain, and Fibonacci levels. "
        "Use PCR and Max Pain for option-chain context, RSI/MACD for momentum, "
        "and Fibonacci levels for support/resistance. The computed features also "
        "include merged_sentiment, which combines OI sentiment, RSI, MACD, and "
        "Fibonacci into short-term, long-term, and overall mood/signal scores. "
        "Use merged_sentiment as the primary combined context, then explain any "
        "important conflict between raw indicators and OI sentiment.\n\n"
        "Return a JSON object with exactly these top-level fields:\n"
        "- market_mood: Bullish, Bearish, or Neutral\n"
        "- suggested_strategy: concise option strategy name, such as Bull Call Spread, Bear Put Spread, Iron Condor, or Straddle\n"
        "- short_term: object with signal, type, entry, target, stop_loss, strategy_suggestion, reasoning\n"
        "- long_term: object with signal, type, entry, target, stop_loss, strategy_suggestion, reasoning\n"
        "- reasoning: short natural-language explanation of the overall view\n"
        "- risk: short risk note\n\n"
        "For short_term and long_term, preserve numeric entry/target/stop_loss "
        "and strategy_suggestion from the rule-based signal when available. "
        "If no trade is valid, use signal HOLD and null entry, target, and "
        "stop_loss."
    )


def get_gemini_trade_analysis(
    features: Mapping[str, object],
    trade_signals: Mapping[str, object],
) -> dict[str, Any]:
    prompt = _build_gemini_trade_analysis_prompt(features, trade_signals)
    return _call_gemini(prompt, REQUIRED_AI_TRADE_ANALYSIS_KEYS)


def get_ai_analysis(
    indicators: Mapping[str, object], base_signal: Mapping[str, object] | str
) -> dict[str, Any]:
    prompt = _build_ai_analysis_prompt(indicators, base_signal)
    provider = os.getenv("AI_PROVIDER", "").strip().lower()

    if not provider:
        provider = "openai" if os.getenv("OPENAI_API_KEY") else "gemini"

    if provider == "openai":
        return _call_openai(prompt)
    if provider == "gemini":
        return _call_gemini(prompt)

    raise ValueError("AI_PROVIDER must be 'openai' or 'gemini'")


class AIService:
    def generate_signal(self, market_snapshot: MarketSnapshot) -> SignalResponse:
        action = "buy" if market_snapshot.price > 0 else "hold"

        return SignalResponse(
            symbol=market_snapshot.symbol,
            action=action,
            confidence=0.72,
            reason="Sample signal generated from placeholder market data.",
        )

    def generate_indicator_signal(self, indicators: Mapping[str, object]) -> dict[str, str]:
        return _generate_rsi_signal(indicators)

    def generate_dataframe_signal(
        self, dataframe: pd.DataFrame
    ) -> dict[str, float | str | None]:
        return generate_signal(dataframe)

    def generate_trade_signals(
        self,
        short_term_dataframe: pd.DataFrame,
        long_term_dataframe: pd.DataFrame,
        pcr: float | None,
    ) -> dict[str, object]:
        return generate_trade_signals(
            short_term_dataframe,
            long_term_dataframe,
            pcr,
        )

    def get_ai_analysis(
        self, indicators: Mapping[str, object], base_signal: Mapping[str, object] | str
    ) -> dict[str, Any]:
        return get_ai_analysis(indicators, base_signal)

    def get_gemini_trade_analysis(
        self,
        features: Mapping[str, object],
        trade_signals: Mapping[str, object],
    ) -> dict[str, Any]:
        return get_gemini_trade_analysis(features, trade_signals)
