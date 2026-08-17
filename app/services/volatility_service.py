from math import log
from statistics import pstdev
from typing import Any


TARGET_MULTIPLIERS = (0.618, 0.949, 1.382, 1.618)
TRIGGER_MULTIPLIER = 0.382
STOP_MULTIPLIER = 0.191
MONTHS_PER_YEAR = 12
LEGACY_VOLATILITY_FACTOR = 1.00010417


def _round_price(value: float | int | None) -> float | None:
    if value is None:
        return None

    return round(float(value), 2)


def _round_volatility(value: float | int | None) -> float | None:
    if value is None:
        return None

    return round(float(value), 4)


def _validate_positive_prices(values: list[float], label: str) -> None:
    if any(value <= 0 for value in values):
        raise ValueError(f"{label} must contain only positive prices.")


def _calculate_log_returns(day_closes: list[float], today_open_ltp: float) -> list[float]:
    comparable_prices = [today_open_ltp, *day_closes[1:]]
    return [
        log(comparable_prices[index] / comparable_prices[index + 1]) * 100
        for index in range(len(comparable_prices) - 1)
    ]


def calculate_advanced_volatility(
    closing_prices: list[float],
    today_open_ltp: float,
) -> dict[str, Any]:
    """Calculate screenshot-style intraday volatility levels.

    closing_prices must be supplied newest to oldest:
    Day 1 (previous close), Day 2, Day 3, Day 4, Day 5.
    """
    if len(closing_prices) != 5:
        raise ValueError("Advanced volatility requires exactly 5 closing prices.")

    closes = [float(price) for price in closing_prices]
    today_price = float(today_open_ltp)
    _validate_positive_prices(closes, "Closing prices")
    _validate_positive_prices([today_price], "Today open/LTP")

    returns = _calculate_log_returns(closes, today_price)
    raw_daily_volatility = pstdev(returns) if len(returns) > 1 else 0.0
    # Matches the legacy PivotTrading calculator rounding used in its published examples.
    daily_volatility = raw_daily_volatility * LEGACY_VOLATILITY_FACTOR
    annual_volatility = daily_volatility * MONTHS_PER_YEAR
    volatility_move = closes[0] * daily_volatility / 100
    trigger_distance = volatility_move * TRIGGER_MULTIPLIER
    stop_distance = volatility_move * STOP_MULTIPLIER

    buy_trigger = today_price + trigger_distance
    sell_trigger = today_price - trigger_distance

    buy_targets = [today_price + (volatility_move * multiplier) for multiplier in TARGET_MULTIPLIERS]
    sell_targets = [today_price - (volatility_move * multiplier) for multiplier in TARGET_MULTIPLIERS]

    return {
        "today_open_ltp": _round_price(today_price),
        "closing_prices": [_round_price(price) for price in closes],
        "return_series": [_round_volatility(value) for value in returns],
        "daily_volatility": _round_volatility(daily_volatility),
        "daily_volatility_percent": _round_volatility(daily_volatility),
        "annual_volatility": _round_volatility(annual_volatility),
        "annual_volatility_percent": _round_volatility(annual_volatility),
        "volatility_move": _round_price(volatility_move),
        "buy": {
            "trigger": _round_price(buy_trigger),
            "targets": [_round_price(target) for target in buy_targets],
            "stop_loss": _round_price(today_price - stop_distance),
        },
        "sell": {
            "trigger": _round_price(sell_trigger),
            "targets": [_round_price(target) for target in sell_targets],
            "stop_loss": _round_price(today_price + stop_distance),
        },
        "calculation_note": (
            "Daily volatility uses population standard deviation of four log-return "
            "moves from today open/LTP through Day 2-Day 5. Day 1 is used as the "
            "volatility move base; annual volatility is daily volatility x 12."
        ),
    }
