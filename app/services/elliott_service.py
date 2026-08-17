from typing import Any


def _round_price(value: float | int | None) -> float | None:
    if value is None:
        return None

    return round(float(value), 2)


def _ratio_price(base: float, price_range: float, ratio: float, direction: int) -> float:
    return round(base + (price_range * ratio * direction), 2)


def _build_wave(
    name: str,
    start: float,
    end: float,
    wave_type: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "type": wave_type,
        "start": _round_price(start),
        "end": _round_price(end),
        "move": _round_price(end - start),
    }


def _build_recommendation(
    side: str,
    trigger: float,
    target: float,
    stop_loss: float,
    validity: str,
    condition: str,
) -> dict[str, Any]:
    return {
        "side": side,
        "trigger": _round_price(trigger),
        "target": _round_price(target),
        "stop_loss": _round_price(stop_loss),
        "validity": validity,
        "condition": condition,
    }


def calculate_advanced_elliott(
    previous_high: float,
    previous_low: float,
    previous_close: float,
    today_open_or_wap: float,
) -> dict[str, Any]:
    """Build intraday Elliott-style wave levels from previous HLC and open/WAP.

    The public reference calculator exposes the inputs and output shape, but not
    the exact formula. This implementation uses common Fibonacci Elliott ratios
    so the rule set remains inspectable and maintainable.
    """
    previous_high = float(previous_high)
    previous_low = float(previous_low)
    previous_close = float(previous_close)
    today_open_or_wap = float(today_open_or_wap)

    if previous_high <= previous_low:
        raise ValueError("Previous-day high must be greater than previous-day low.")

    price_range = previous_high - previous_low
    pivot = (previous_high + previous_low + previous_close) / 3
    weighted_pivot = (previous_high + previous_low + previous_close + today_open_or_wap) / 4
    direction = 1 if today_open_or_wap >= weighted_pivot else -1
    bias = "Bullish" if direction > 0 else "Bearish"

    wave_0 = weighted_pivot
    wave_1 = _ratio_price(wave_0, price_range, 0.382, direction)
    wave_2 = _ratio_price(wave_1, price_range, 0.236, -direction)
    wave_3 = _ratio_price(wave_2, price_range, 0.618, direction)
    wave_4 = _ratio_price(wave_3, price_range, 0.382, -direction)
    wave_5 = _ratio_price(wave_4, price_range, 1.0, direction)
    wave_a = _ratio_price(wave_5, price_range, 0.382, -direction)
    wave_b = _ratio_price(wave_a, price_range, 0.236, direction)
    wave_c = _ratio_price(wave_b, price_range, 0.618, -direction)

    waves = [
        _build_wave("Wave 1", wave_0, wave_1, "impulse"),
        _build_wave("Wave 2", wave_1, wave_2, "retracement"),
        _build_wave("Wave 3", wave_2, wave_3, "impulse"),
        _build_wave("Wave 4", wave_3, wave_4, "retracement"),
        _build_wave("Wave 5", wave_4, wave_5, "impulse"),
        _build_wave("Wave A", wave_5, wave_a, "correction"),
        _build_wave("Wave B", wave_a, wave_b, "correction"),
        _build_wave("Wave C", wave_b, wave_c, "correction"),
    ]

    buy_first = weighted_pivot + (price_range * 0.118)
    buy_full = weighted_pivot + (price_range * 0.382)
    buy_extension = previous_high + (price_range * 0.118)
    sell_first = weighted_pivot - (price_range * 0.118)
    sell_full = weighted_pivot - (price_range * 0.382)
    sell_extension = previous_low - (price_range * 0.118)

    recommendations = [
        _build_recommendation(
            "BUY",
            buy_first,
            buy_first + (price_range * 0.25),
            pivot,
            "first 3 hours",
            "Price trades at or above the early bullish trigger.",
        ),
        _build_recommendation(
            "BUY",
            buy_full,
            buy_full + (price_range * 0.618),
            weighted_pivot,
            "full day",
            "Price sustains above the full-day bullish wave trigger.",
        ),
        _build_recommendation(
            "BUY",
            buy_extension,
            buy_extension + (price_range * 0.382),
            previous_high,
            "full day",
            "Breakout continuation above previous-day high zone.",
        ),
        _build_recommendation(
            "SELL",
            sell_first,
            sell_first - (price_range * 0.25),
            pivot,
            "first 3 hours",
            "Price trades at or below the early bearish trigger.",
        ),
        _build_recommendation(
            "SELL",
            sell_full,
            sell_full - (price_range * 0.618),
            weighted_pivot,
            "full day",
            "Price sustains below the full-day bearish wave trigger.",
        ),
        _build_recommendation(
            "SELL",
            sell_extension,
            sell_extension - (price_range * 0.382),
            previous_low,
            "full day",
            "Breakdown continuation below previous-day low zone.",
        ),
    ]

    active_recommendations = [
        item for item in recommendations if item["side"] == ("BUY" if direction > 0 else "SELL")
    ]

    return {
        "bias": bias,
        "range": _round_price(price_range),
        "pivot": _round_price(pivot),
        "weighted_pivot": _round_price(weighted_pivot),
        "input": {
            "previous_high": _round_price(previous_high),
            "previous_low": _round_price(previous_low),
            "previous_close": _round_price(previous_close),
            "today_open_or_wap": _round_price(today_open_or_wap),
        },
        "waves": waves,
        "recommendations": recommendations,
        "active_recommendations": active_recommendations,
        "calculation_note": (
            "Advanced Elliott levels are calculated with Fibonacci wave ratios "
            "from previous-day HLC and today's open/WAP."
        ),
    }
