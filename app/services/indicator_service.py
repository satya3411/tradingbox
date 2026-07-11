from collections.abc import Sequence

import pandas as pd
from ta.momentum import RSIIndicator
from ta.trend import EMAIndicator, MACD


def _number_or_none(value: object) -> float | None:
    if pd.isna(value):
        return None

    return float(value)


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
        data[f"ema_{ema_fast}"] = EMAIndicator(
            close=close, window=ema_fast
        ).ema_indicator()
        data[f"ema_{ema_slow}"] = EMAIndicator(
            close=close, window=ema_slow
        ).ema_indicator()
        data[f"rsi_{rsi_length}"] = RSIIndicator(
            close=close, window=rsi_length
        ).rsi()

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

    def get_latest_indicators(
        self, dataframe: pd.DataFrame
    ) -> dict[str, float | str | None]:
        return get_latest_indicators(dataframe)
