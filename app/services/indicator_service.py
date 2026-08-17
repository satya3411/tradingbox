from collections.abc import Sequence

import pandas as pd
from ta.momentum import RSIIndicator
from ta.trend import EMAIndicator, MACD


def _number_or_none(value: object) -> float | None:
    if pd.isna(value):
        return None

    return float(value)


FIBONACCI_RETRACEMENT_RATIOS = (
    ("23.6%", 0.236),
    ("38.2%", 0.382),
    ("50%", 0.5),
    ("61.8%", 0.618),
    ("78.6%", 0.786),
)
FIBONACCI_EXTENSION_RATIOS = (
    ("161.8%", 1.618),
    ("261.8%", 2.618),
    ("423.6%", 4.236),
)
FIBONACCI_SIGNAL_RATIOS = ("38.2%", "50%", "61.8%")
NEXT_DEEPER_RETRACEMENT = {
    "38.2%": "50%",
    "50%": "61.8%",
    "61.8%": "78.6%",
}


def _price_or_error(value: object, name: str) -> float:
    try:
        price = _number_or_none(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None

    if price is None:
        raise ValueError(f"{name} must be a number")

    return price


def _normalize_retracement_trend(trend: str) -> str:
    normalized_trend = trend.strip().lower()
    if normalized_trend in {"up", "uptrend", "bullish"}:
        return "up"
    if normalized_trend in {"down", "downtrend", "bearish"}:
        return "down"

    raise ValueError("trend must be 'up' or 'down'")


def _normalize_ohlcv_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    # Accept both yfinance lowercase columns and user-supplied OHLCV columns.
    column_lookup = {str(column).strip().lower(): column for column in df.columns}
    required_columns = ("open", "high", "low", "close", "volume")
    missing_columns = [name for name in required_columns if name not in column_lookup]
    if missing_columns:
        raise ValueError(f"OHLCV data is missing columns: {', '.join(missing_columns)}")

    # Convert OHLCV columns to numeric values and remove unusable candles.
    normalized = pd.DataFrame(index=df.index)
    for name in required_columns:
        normalized[name] = pd.to_numeric(df[column_lookup[name]], errors="coerce")

    normalized = normalized.dropna(subset=["open", "high", "low", "close", "volume"])
    if len(normalized) < 5:
        raise ValueError("At least five valid OHLCV candles are required for Fibonacci setup.")

    return normalized


def find_swing_points(df: pd.DataFrame) -> dict[str, object]:
    data = _normalize_ohlcv_dataframe(df)
    lookback = 2
    pivot_highs: list[tuple[int, float]] = []
    pivot_lows: list[tuple[int, float]] = []

    # Identify local swing highs/lows by comparing each candle to nearby candles.
    for index in range(lookback, len(data) - lookback):
        high_window = data["high"].iloc[index - lookback : index + lookback + 1]
        low_window = data["low"].iloc[index - lookback : index + lookback + 1]
        candle_high = float(data["high"].iloc[index])
        candle_low = float(data["low"].iloc[index])

        if candle_high >= float(high_window.max()):
            pivot_highs.append((index, candle_high))
        if candle_low <= float(low_window.min()):
            pivot_lows.append((index, candle_low))

    # Fall back to the recent visible range when local pivots are not available.
    recent_data = data.tail(min(len(data), 80))
    fallback_offset = len(data) - len(recent_data)
    swing_high_index = fallback_offset + int(recent_data["high"].reset_index(drop=True).idxmax())
    swing_low_index = fallback_offset + int(recent_data["low"].reset_index(drop=True).idxmin())

    high_index, swing_high = pivot_highs[-1] if pivot_highs else (
        swing_high_index,
        float(recent_data["high"].max()),
    )
    low_index, swing_low = pivot_lows[-1] if pivot_lows else (
        swing_low_index,
        float(recent_data["low"].min()),
    )

    if swing_high <= swing_low:
        raise ValueError("Swing high must be greater than swing low.")

    first_close = float(data["close"].iloc[0])
    latest_close = float(data["close"].iloc[-1])
    trend = "bullish" if latest_close >= first_close else "bearish"

    return {
        "swing_high": round(swing_high, 2),
        "swing_low": round(swing_low, 2),
        "swing_high_index": int(high_index),
        "swing_low_index": int(low_index),
        "latest_close": round(latest_close, 2),
        "trend": trend,
    }


def calculate_fibonacci_levels(high: float, low: float) -> dict[str, object]:
    swing_high = _price_or_error(high, "high")
    swing_low = _price_or_error(low, "low")
    if swing_high <= swing_low:
        raise ValueError("high must be greater than low")

    price_range = swing_high - swing_low
    ratios = (0.382, 0.5, 0.618, 0.786)

    # Measure retracements from swing high down toward swing low.
    retracement_levels = {
        str(ratio): round(swing_high - (price_range * ratio), 2)
        for ratio in ratios
    }

    # Project 1.618 targets beyond the swing for long and short plans.
    extension_levels = {
        "1.618_long": round(swing_low + (price_range * 1.618), 2),
        "1.618_short": round(swing_high - (price_range * 1.618), 2),
    }

    return {
        "swing_high": round(swing_high, 2),
        "swing_low": round(swing_low, 2),
        "range": round(price_range, 2),
        "retracements": retracement_levels,
        "extensions": extension_levels,
    }


def generate_trade_plan(fib_levels: dict[str, object], trend: str) -> dict[str, object]:
    normalized_trend = trend.strip().lower()
    retracements = fib_levels.get("retracements")
    extensions = fib_levels.get("extensions")
    price_range = _price_or_error(fib_levels.get("range"), "range")

    if not isinstance(retracements, dict) or not isinstance(extensions, dict):
        raise ValueError("fib_levels must include retracements and extensions")

    # Use the golden ratio as the primary planned entry level.
    entry = _price_or_error(retracements.get("0.618"), "0.618 retracement")
    buffer = max(price_range * 0.005, abs(entry) * 0.001)

    if normalized_trend in {"bullish", "up", "long"}:
        trade_direction = "Long"
        # For longs, the stop sits just below the deeper 0.786 retracement.
        stop_loss = _price_or_error(retracements.get("0.786"), "0.786 retracement") - buffer
        target_level = _price_or_error(extensions.get("1.618_long"), "1.618 long extension")
        risk = entry - stop_loss
        reward = target_level - entry
    elif normalized_trend in {"bearish", "down", "short"}:
        trade_direction = "Short"
        # For shorts, the stop sits just above the shallower 0.382 retracement.
        stop_loss = _price_or_error(retracements.get("0.382"), "0.382 retracement") + buffer
        target_level = _price_or_error(extensions.get("1.618_short"), "1.618 short extension")
        risk = stop_loss - entry
        reward = entry - target_level
    else:
        raise ValueError("trend must be bullish or bearish")

    if risk <= 0 or reward <= 0:
        raise ValueError("Invalid Fibonacci plan: risk and reward must be positive")

    return {
        "trade_direction": trade_direction,
        "entry_level": round(entry, 2),
        "stop_loss": round(stop_loss, 2),
        "target_level": round(target_level, 2),
        "risk_reward_ratio": round(reward / risk, 2),
    }


def fibonacci_trade_setup(df: pd.DataFrame) -> dict[str, object]:
    data = _normalize_ohlcv_dataframe(df)
    swing_points = find_swing_points(data)
    fib_levels = calculate_fibonacci_levels(
        float(swing_points["swing_high"]),
        float(swing_points["swing_low"]),
    )
    plan = generate_trade_plan(fib_levels, str(swing_points["trend"]))

    latest_close = float(data["close"].iloc[-1])
    entry_level = float(plan["entry_level"])
    entry_tolerance = max(abs(entry_level) * 0.005, 0.01)

    # Flag whether price is currently near the planned 0.618 entry.
    is_near_entry = abs(latest_close - entry_level) <= entry_tolerance
    plan["setup_status"] = "active" if is_near_entry else "waiting_for_retracement"
    plan["current_price"] = round(latest_close, 2)
    plan["swing_high"] = swing_points["swing_high"]
    plan["swing_low"] = swing_points["swing_low"]
    plan["trend"] = swing_points["trend"]
    plan["fibonacci_levels"] = fib_levels

    return plan


def calculate_retracement_levels(
    swing_high: float,
    swing_low: float,
    trend: str = "up",
) -> dict[str, object]:
    high = _price_or_error(swing_high, "swing_high")
    low = _price_or_error(swing_low, "swing_low")
    normalized_trend = _normalize_retracement_trend(trend)

    if high <= low:
        raise ValueError("swing_high must be greater than swing_low")

    price_range = high - low
    levels = {
        label: round(
            high - (price_range * ratio)
            if normalized_trend == "up"
            else low + (price_range * ratio),
            2,
        )
        for label, ratio in FIBONACCI_RETRACEMENT_RATIOS
    }

    return {
        "swing_high": round(high, 2),
        "swing_low": round(low, 2),
        "trend": normalized_trend,
        "levels": levels,
        "entry_zones": [
            {
                "ratio": label,
                "level": level,
                "description": f"Potential entry zone near {label} retracement",
            }
            for label, level in levels.items()
        ],
    }


def calculate_extension_levels(
    swing_high: float,
    swing_low: float,
    trend: str = "up",
) -> dict[str, object]:
    high = _price_or_error(swing_high, "swing_high")
    low = _price_or_error(swing_low, "swing_low")
    normalized_trend = _normalize_retracement_trend(trend)

    if high <= low:
        raise ValueError("swing_high must be greater than swing_low")

    price_range = high - low
    levels = {
        label: round(
            low + (price_range * ratio)
            if normalized_trend == "up"
            else high - (price_range * ratio),
            2,
        )
        for label, ratio in FIBONACCI_EXTENSION_RATIOS
    }

    return {
        "swing_high": round(high, 2),
        "swing_low": round(low, 2),
        "trend": normalized_trend,
        "levels": levels,
        "profit_targets": [
            {
                "ratio": label,
                "level": level,
                "description": f"Profit target near {label} Fibonacci extension",
            }
            for label, level in levels.items()
        ],
    }


def calculate_pivot_levels(
    high: float,
    low: float,
    close: float,
) -> dict[str, float]:
    high_value = _price_or_error(high, "high")
    low_value = _price_or_error(low, "low")
    close_value = _price_or_error(close, "close")

    if high_value <= low_value:
        raise ValueError("high must be greater than low")

    pivot = (high_value + low_value + close_value) / 3
    price_range = high_value - low_value

    return {
        "pivot": round(pivot, 2),
        "R1": round((2 * pivot) - low_value, 2),
        "S1": round((2 * pivot) - high_value, 2),
        "R2": round(pivot + price_range, 2),
        "S2": round(pivot - price_range, 2),
    }


def calculate_fibonacci_trade_setup(
    swing_high: float,
    swing_low: float,
    trend: str = "up",
    entry_retracement: str = "50%",
    target_extension: str = "161.8%",
) -> dict[str, float]:
    retracements = calculate_retracement_levels(swing_high, swing_low, trend)
    extensions = calculate_extension_levels(swing_high, swing_low, trend)
    retracement_levels = retracements["levels"]
    extension_levels = extensions["levels"]

    if entry_retracement not in NEXT_DEEPER_RETRACEMENT:
        raise ValueError("entry_retracement must be one of: 38.2%, 50%, 61.8%")
    if target_extension not in extension_levels:
        raise ValueError("target_extension must be one of: 161.8%, 261.8%, 423.6%")

    stop_retracement = NEXT_DEEPER_RETRACEMENT[entry_retracement]
    trend = str(retracements["trend"])
    entry = float(retracement_levels[entry_retracement])
    stop_level = float(retracement_levels[stop_retracement])
    stop = stop_level * 0.99 if trend == "up" else stop_level * 1.01
    price_range = float(retracements["swing_high"]) - float(retracements["swing_low"])
    target = (
        entry + price_range
        if trend == "up" and target_extension == "161.8%"
        else entry - price_range
        if trend == "down" and target_extension == "161.8%"
        else float(extension_levels[target_extension])
    )

    return {
        "entry": round(entry, 2),
        "stop": round(stop, 2),
        "target": round(target, 2),
    }


def _price_touches_level(
    price: float,
    level: float,
    candle_high: float | None,
    candle_low: float | None,
    tolerance_pct: float,
) -> bool:
    tolerance = max(abs(price) * tolerance_pct, 0.01)
    if abs(price - level) <= tolerance:
        return True
    if candle_high is None or candle_low is None:
        return False

    return candle_low <= level <= candle_high


def generate_retracement_signal(
    current_price: float,
    swing_high: float,
    swing_low: float,
    trend: str,
    candle_high: float | None = None,
    candle_low: float | None = None,
    tolerance_pct: float = 0.003,
) -> dict[str, object]:
    price = _price_or_error(current_price, "current_price")
    levels = calculate_retracement_levels(swing_high, swing_low, trend)
    extensions = calculate_extension_levels(swing_high, swing_low, trend)
    retracement_levels = levels["levels"]
    normalized_trend = str(levels["trend"])

    touched_zones = [
        {
            "ratio": ratio,
            "level": retracement_levels[ratio],
        }
        for ratio in FIBONACCI_SIGNAL_RATIOS
        if _price_touches_level(
            price,
            float(retracement_levels[ratio]),
            candle_high,
            candle_low,
            tolerance_pct,
        )
    ]

    if not touched_zones:
        return {
            "signal": "HOLD",
            "entry": round(price, 2),
            "entry_zone": None,
            "stop_loss": None,
            "retracement_levels": levels,
            "extension_levels": extensions,
            "profit_targets": extensions["profit_targets"],
            "reason": "Price has not retraced to the 38.2%, 50%, or 61.8% Fibonacci entry zones.",
        }

    entry_zone = min(touched_zones, key=lambda zone: abs(price - float(zone["level"])))
    entry_ratio = str(entry_zone["ratio"])
    deeper_ratio = NEXT_DEEPER_RETRACEMENT[entry_ratio]
    stop_loss = float(retracement_levels[deeper_ratio])
    trade_setup = calculate_fibonacci_trade_setup(
        swing_high,
        swing_low,
        trend,
        entry_retracement=entry_ratio,
    )
    signal = "BUY" if normalized_trend == "up" else "SELL"
    trend_phrase = "an uptrend" if normalized_trend == "up" else "a downtrend"

    return {
        "signal": signal,
        "entry": round(price, 2),
        "entry_zone": entry_zone,
        "target": trade_setup["target"],
        "stop_loss": trade_setup["stop"],
        "stop_loss_ratio": deeper_ratio,
        "retracement_levels": levels,
        "extension_levels": extensions,
        "profit_targets": extensions["profit_targets"],
        "trade_setup": trade_setup,
        "reason": (
            f"Price retraced to the {entry_zone['ratio']} Fibonacci zone in "
            f"{trend_phrase}. Generated {signal}; stop loss is the "
            f"next deeper {deeper_ratio} retracement level with a buffer."
        ),
    }


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if "close" not in df.columns:
        raise ValueError("df must include a 'close' column")

    data = df.copy()
    close = data["close"]

    data["ema_9"] = EMAIndicator(close=close, window=9).ema_indicator()
    data["ema_21"] = EMAIndicator(close=close, window=21).ema_indicator()
    data["rsi"] = RSIIndicator(close=close, window=14).rsi()

    macd = MACD(close=close)
    data["macd"] = macd.macd()
    data["macd_signal"] = macd.macd_signal()
    data["signal_line"] = data["macd_signal"]

    return data


def _try_load_pandas_ta():
    try:
        import pandas_ta as pandas_ta
    except ImportError:
        return None

    return pandas_ta


def calculate_configurable_indicators(
    df: pd.DataFrame,
    rsi_length: int = 14,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal: int = 9,
    ema_fast: int = 9,
    ema_slow: int = 21,
) -> pd.DataFrame:
    if "close" not in df.columns:
        raise ValueError("df must include a 'close' column")
    if macd_fast >= macd_slow:
        raise ValueError("macd_fast must be less than macd_slow")
    if ema_fast >= ema_slow:
        raise ValueError("ema_fast must be less than ema_slow")

    data = df.copy()
    close = data["close"]
    pandas_ta = _try_load_pandas_ta()

    if pandas_ta is None:
        data[f"ema_{ema_fast}"] = EMAIndicator(close=close, window=ema_fast).ema_indicator()
        data[f"ema_{ema_slow}"] = EMAIndicator(close=close, window=ema_slow).ema_indicator()
        data[f"rsi_{rsi_length}"] = RSIIndicator(close=close, window=rsi_length).rsi()

        macd = MACD(
            close=close,
            window_fast=macd_fast,
            window_slow=macd_slow,
            window_sign=macd_signal,
        )
        data["macd"] = macd.macd()
        data["macd_histogram"] = macd.macd_diff()
        data["macd_signal"] = macd.macd_signal()
        data.attrs["indicator_library"] = "ta"

        return data

    data[f"ema_{ema_fast}"] = pandas_ta.ema(close, length=ema_fast)
    data[f"ema_{ema_slow}"] = pandas_ta.ema(close, length=ema_slow)
    data[f"rsi_{rsi_length}"] = pandas_ta.rsi(close, length=rsi_length)

    macd_frame = pandas_ta.macd(
        close,
        fast=macd_fast,
        slow=macd_slow,
        signal=macd_signal,
    )
    if macd_frame is None or macd_frame.empty:
        raise ValueError("Unable to calculate MACD values")

    macd_columns = list(macd_frame.columns)
    macd_column = next(
        (column for column in macd_columns if str(column).startswith("MACD_")),
        macd_columns[0],
    )
    histogram_column = next(
        (column for column in macd_columns if str(column).startswith("MACDh_")),
        macd_columns[1] if len(macd_columns) > 1 else macd_columns[0],
    )
    signal_column = next(
        (column for column in macd_columns if str(column).startswith("MACDs_")),
        macd_columns[2] if len(macd_columns) > 2 else macd_columns[-1],
    )

    data["macd"] = macd_frame[macd_column]
    data["macd_histogram"] = macd_frame[histogram_column]
    data["macd_signal"] = macd_frame[signal_column]
    data.attrs["indicator_library"] = "pandas-ta"

    return data


def detect_crossover(df: pd.DataFrame) -> str:
    if len(df) < 2:
        return "NONE"

    data = df if {"ema_9", "ema_21"}.issubset(df.columns) else calculate_indicators(df)
    previous = data.iloc[-2]
    latest = data.iloc[-1]

    if pd.isna(previous["ema_9"]) or pd.isna(previous["ema_21"]):
        return "NONE"
    if pd.isna(latest["ema_9"]) or pd.isna(latest["ema_21"]):
        return "NONE"

    previous_ema_9 = float(previous["ema_9"])
    previous_ema_21 = float(previous["ema_21"])
    latest_ema_9 = float(latest["ema_9"])
    latest_ema_21 = float(latest["ema_21"])

    if previous_ema_9 <= previous_ema_21 and latest_ema_9 > latest_ema_21:
        return "BULLISH"
    if previous_ema_9 >= previous_ema_21 and latest_ema_9 < latest_ema_21:
        return "BEARISH"

    return "NONE"


def get_latest_indicators(dataframe: pd.DataFrame) -> dict[str, float | str | None]:
    if dataframe.empty:
        raise ValueError("dataframe must contain at least one row")

    data = calculate_indicators(dataframe)
    latest = data.iloc[-1]
    latest_price = float(latest["close"])

    last_20_candles = data.tail(20)
    trend_start_price = float(last_20_candles["close"].iloc[0])
    trend = "up" if latest_price >= trend_start_price else "down"

    return {
        "latest_price": latest_price,
        "rsi": _number_or_none(latest["rsi"]),
        "macd": _number_or_none(latest["macd"]),
        "trend": trend,
    }


class IndicatorService:
    def simple_moving_average(self, values: Sequence[float]) -> float:
        if not values:
            raise ValueError("values must contain at least one item")

        return sum(values) / len(values)

    def calculate_indicators(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        return calculate_indicators(dataframe)

    def calculate_configurable_indicators(
        self,
        dataframe: pd.DataFrame,
        rsi_length: int = 14,
        macd_fast: int = 12,
        macd_slow: int = 26,
        macd_signal: int = 9,
        ema_fast: int = 9,
        ema_slow: int = 21,
    ) -> pd.DataFrame:
        return calculate_configurable_indicators(
            dataframe,
            rsi_length=rsi_length,
            macd_fast=macd_fast,
            macd_slow=macd_slow,
            macd_signal=macd_signal,
            ema_fast=ema_fast,
            ema_slow=ema_slow,
        )

    def detect_crossover(self, dataframe: pd.DataFrame) -> str:
        return detect_crossover(dataframe)

    def find_swing_points(self, dataframe: pd.DataFrame) -> dict[str, object]:
        return find_swing_points(dataframe)

    def calculate_fibonacci_levels(
        self,
        high: float,
        low: float,
    ) -> dict[str, object]:
        return calculate_fibonacci_levels(high, low)

    def generate_trade_plan(
        self,
        fib_levels: dict[str, object],
        trend: str,
    ) -> dict[str, object]:
        return generate_trade_plan(fib_levels, trend)

    def fibonacci_trade_setup(self, dataframe: pd.DataFrame) -> dict[str, object]:
        return fibonacci_trade_setup(dataframe)

    def calculate_retracement_levels(
        self,
        swing_high: float,
        swing_low: float,
        trend: str = "up",
    ) -> dict[str, object]:
        return calculate_retracement_levels(swing_high, swing_low, trend)

    def calculate_extension_levels(
        self,
        swing_high: float,
        swing_low: float,
        trend: str = "up",
    ) -> dict[str, object]:
        return calculate_extension_levels(swing_high, swing_low, trend)

    def calculate_pivot_levels(
        self,
        high: float,
        low: float,
        close: float,
    ) -> dict[str, float]:
        return calculate_pivot_levels(high, low, close)

    def calculate_fibonacci_trade_setup(
        self,
        swing_high: float,
        swing_low: float,
        trend: str = "up",
        entry_retracement: str = "50%",
        target_extension: str = "161.8%",
    ) -> dict[str, float]:
        return calculate_fibonacci_trade_setup(
            swing_high,
            swing_low,
            trend,
            entry_retracement=entry_retracement,
            target_extension=target_extension,
        )

    def generate_retracement_signal(
        self,
        current_price: float,
        swing_high: float,
        swing_low: float,
        trend: str,
        candle_high: float | None = None,
        candle_low: float | None = None,
        tolerance_pct: float = 0.003,
    ) -> dict[str, object]:
        return generate_retracement_signal(
            current_price,
            swing_high,
            swing_low,
            trend,
            candle_high=candle_high,
            candle_low=candle_low,
            tolerance_pct=tolerance_pct,
        )

    def get_latest_indicators(
        self, dataframe: pd.DataFrame
    ) -> dict[str, float | str | None]:
        return get_latest_indicators(dataframe)