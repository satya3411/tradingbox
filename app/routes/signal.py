from typing import Any

import requests
from fastapi import APIRouter, HTTPException, Query, status

from app.models.schema import SignalResponse
from app.services.ai_service import AIService
from app.services.credit_service import DEFAULT_CREDIT_USER_ID, run_with_credit_check
from app.services.data_service import DataService
from app.services.indicator_service import IndicatorService

router = APIRouter(prefix="/signal", tags=["signal"])
fibonacci_router = APIRouter(prefix="/signals", tags=["signal"])
fib_trade_router = APIRouter(tags=["signal"])
data_service = DataService()
ai_service = AIService()
indicator_service = IndicatorService()

SUPPORTED_TIMEFRAMES = ("5m", "15m", "1h")
DEFAULT_SIGNAL_PERIOD = "5d"


def _validate_timeframe(interval: str) -> str:
    normalized_interval = interval.strip()
    if normalized_interval not in SUPPORTED_TIMEFRAMES:
        raise ValueError(
            "interval must be one of: " f"{', '.join(SUPPORTED_TIMEFRAMES)}"
        )

    return normalized_interval


def _build_basic_signal(
    symbol: str, interval: str, period: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    normalized_interval = _validate_timeframe(interval)
    stock_data = data_service.get_stock_data(symbol, normalized_interval, period)
    indicators = indicator_service.get_latest_indicators(stock_data)
    signal = ai_service.generate_indicator_signal(indicators)

    basic_signal = {
        "symbol": symbol.strip().upper(),
        "interval": normalized_interval,
        "period": period,
        "latest_price": indicators["latest_price"],
        "rsi": indicators["rsi"],
        "macd": indicators["macd"],
        "trend": indicators["trend"],
        "signal": signal["signal"],
        "reason": signal["reason"],
    }

    return basic_signal, indicators


def _build_timeframe_signals(symbol: str, period: str) -> dict[str, dict[str, Any]]:
    signals: dict[str, dict[str, Any]] = {}

    for interval in SUPPORTED_TIMEFRAMES:
        basic_signal, _ = _build_basic_signal(symbol, interval, period)
        signals[interval] = basic_signal

    return signals


def _extract_fibonacci_targets(signal: dict[str, Any]) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    trade_setup = signal.get("fibonacci_trade_setup")
    selected_target = None

    if isinstance(trade_setup, dict) and isinstance(trade_setup.get("target"), (int, float)):
        selected_target = round(float(trade_setup["target"]), 2)
        targets.append({"ratio": "161.8%", "level": selected_target})

    raw_targets = signal.get("profit_targets")
    if isinstance(raw_targets, list):
        for item in raw_targets:
            if not isinstance(item, dict):
                continue

            ratio = item.get("ratio")
            level = item.get("level")
            if ratio == "161.8%" or not isinstance(level, (int, float)):
                continue

            targets.append(
                {
                    "ratio": ratio,
                    "level": round(float(level), 2),
                }
            )

    return targets


def _extract_fibonacci_target_levels(signal: dict[str, Any]) -> list[float]:
    return [
        round(float(target["level"]), 2)
        for target in _extract_fibonacci_targets(signal)
        if isinstance(target.get("level"), (int, float))
    ]


def _build_unavailable_option_confirmation(
    indicator_signal: str, reason: str
) -> dict[str, Any]:
    return {
        "available": False,
        "confirmed": False,
        "indicator_signal": indicator_signal,
        "confirmed_signal": "HOLD",
        "option_bias": "UNKNOWN",
        "market_mood": "UNKNOWN",
        "pcr": None,
        "api_endpoint": None,
        "api_params": None,
        "strategies": [],
        "suggested_strategy": None,
        "max_pain": None,
        "reason": reason,
    }


def _select_suggested_strategy(strategies: list[Any]) -> str | None:
    normalized_strategies = [str(strategy) for strategy in strategies if strategy]
    if not normalized_strategies:
        return None

    return next(
        (
            strategy
            for strategy in normalized_strategies
            if "Spread" in strategy or "Condor" in strategy
        ),
        normalized_strategies[0],
    )


def _build_option_confirmation(
    signal: dict[str, Any],
    symbol: str,
    expiry: str | None = None,
) -> dict[str, Any]:
    indicator_signal = str(signal.get("signal", "HOLD")).upper()

    try:
        option_chain = data_service.get_option_chain(symbol, expiry)
    except ValueError as exc:
        return _build_unavailable_option_confirmation(
            indicator_signal,
            f"Option-chain confirmation is unavailable: {exc}",
        )

    oi_metrics = option_chain["oi_metrics"]
    strategy_signal = oi_metrics.get("strategy_signal", {})
    market_mood = oi_metrics.get("market_mood", {})
    strategies = strategy_signal.get("strategies", [])
    option_bias = str(strategy_signal.get("bias", "Neutral"))
    mood_name = (
        str(market_mood.get("mood", "NEUTRAL"))
        if isinstance(market_mood, dict)
        else "NEUTRAL"
    )
    expected_bias_by_signal = {
        "BUY": "Bullish",
        "SELL": "Bearish",
    }
    expected_bias = expected_bias_by_signal.get(indicator_signal)
    confirmed = expected_bias is not None and option_bias == expected_bias

    if confirmed:
        reason = (
            f"{indicator_signal} is confirmed because option-chain bias is "
            f"{option_bias.lower()}."
        )
    elif indicator_signal == "HOLD":
        reason = "Technical indicators are holding, so no trade is confirmed."
    else:
        reason = (
            f"{indicator_signal} is not confirmed because option-chain bias is "
            f"{option_bias.lower()}."
        )

    return {
        "available": True,
        "confirmed": confirmed,
        "indicator_signal": indicator_signal,
        "confirmed_signal": indicator_signal if confirmed else "HOLD",
        "option_symbol": option_chain["symbol"],
        "data_source": option_chain.get("data_source", "NSE"),
        "api_endpoint": option_chain.get("api_endpoint"),
        "api_params": option_chain.get("api_params"),
        "nse_symbol": option_chain.get("nse_symbol"),
        "instrument_type": option_chain.get("instrument_type"),
        "expiry": option_chain["expiry"],
        "option_bias": option_bias,
        "market_mood": mood_name,
        "pcr": oi_metrics.get("pcr"),
        "strategies": strategies,
        "suggested_strategy": _select_suggested_strategy(strategies),
        "max_pain": oi_metrics.get("max_pain"),
        "reason": reason,
        "market_mood_summary": (
            market_mood.get("summary")
            if isinstance(market_mood, dict)
            else None
        ),
    }


def _get_option_context(symbol: str, expiry: str | None = None) -> dict[str, Any]:
    try:
        option_chain = data_service.get_option_chain(symbol, expiry)
    except ValueError as exc:
        return {
            "available": False,
            "symbol": symbol.strip().upper(),
            "expiry": expiry,
            "api_endpoint": None,
            "api_params": None,
            "pcr": None,
            "max_pain": None,
            "market_mood": None,
            "strategy_signal": None,
            "suggested_strategy": None,
            "reason": str(exc),
        }

    oi_metrics = option_chain["oi_metrics"]
    strategy_signal = oi_metrics.get("strategy_signal") or {}

    return {
        "available": True,
        "symbol": option_chain["symbol"],
        "data_source": option_chain.get("data_source", "NSE"),
        "api_endpoint": option_chain.get("api_endpoint"),
        "api_params": option_chain.get("api_params"),
        "nse_symbol": option_chain.get("nse_symbol"),
        "instrument_type": option_chain.get("instrument_type"),
        "expiry": option_chain["expiry"],
        "pcr": oi_metrics.get("pcr"),
        "max_pain": oi_metrics.get("max_pain"),
        "market_mood": oi_metrics.get("market_mood"),
        "strategy_signal": strategy_signal,
        "suggested_strategy": _select_suggested_strategy(
            strategy_signal.get("strategies", [])
        ),
    }


def _fallback_strategy_for_trade_setup(setup: dict[str, Any]) -> str:
    setup_signal = str(setup.get("signal", "HOLD")).upper()

    if setup_signal == "BUY":
        return "Bull Call Spread"
    if setup_signal == "SELL":
        return "Bear Put Spread"

    return "Wait for confirmation"


def _select_trade_setup_strategy(
    setup: dict[str, Any],
    option_context: dict[str, Any],
) -> str:
    setup_signal = str(setup.get("signal", "HOLD")).upper()
    strategy_signal = option_context.get("strategy_signal")

    if not isinstance(strategy_signal, dict):
        return _fallback_strategy_for_trade_setup(setup)

    option_bias = str(strategy_signal.get("bias", "Neutral"))
    suggested_strategy = _select_suggested_strategy(
        strategy_signal.get("strategies", [])
    )

    if setup_signal == "BUY":
        return (
            suggested_strategy
            if option_bias == "Bullish" and suggested_strategy
            else "Bull Call Spread"
        )
    if setup_signal == "SELL":
        return (
            suggested_strategy
            if option_bias == "Bearish" and suggested_strategy
            else "Bear Put Spread"
        )
    if option_bias == "Neutral" and suggested_strategy:
        return suggested_strategy

    return "Wait for confirmation"


def _attach_strategy_suggestions(
    trade_signals: dict[str, object],
    option_context: dict[str, Any],
) -> dict[str, object]:
    enriched_signals = dict(trade_signals)

    for setup_key in ("short_term", "long_term"):
        setup = trade_signals.get(setup_key)
        if isinstance(setup, dict):
            enriched_signals[setup_key] = {
                **setup,
                "strategy_suggestion": _select_trade_setup_strategy(
                    setup,
                    option_context,
                ),
            }

    return enriched_signals


def _sentiment_score(sentiment: str | None) -> int:
    if sentiment in {"Bullish", "BUY", "BULLISH"}:
        return 1
    if sentiment in {"Bearish", "SELL", "BEARISH"}:
        return -1

    return 0


def _score_to_mood(score: int) -> str:
    if score > 0:
        return "Bullish"
    if score < 0:
        return "Bearish"

    return "Neutral"


def _mood_to_signal(mood: str) -> str:
    if mood == "Bullish":
        return "BUY"
    if mood == "Bearish":
        return "SELL"

    return "HOLD"


def _rsi_sentiment(rsi: object) -> str:
    if not isinstance(rsi, (int, float)):
        return "Neutral"
    if rsi < 30:
        return "Bullish"
    if rsi > 70:
        return "Bearish"

    return "Neutral"


def _macd_sentiment(macd: object, macd_signal: object) -> str:
    if not isinstance(macd, (int, float)) or not isinstance(macd_signal, (int, float)):
        return "Neutral"
    if macd > macd_signal:
        return "Bullish"
    if macd < macd_signal:
        return "Bearish"

    return "Neutral"


def _fibonacci_sentiment(latest_price: object, fibonacci: object) -> str:
    if not isinstance(latest_price, (int, float)) or not isinstance(fibonacci, dict):
        return "Neutral"

    support = fibonacci.get("support")
    resistance = fibonacci.get("resistance")
    tolerance = latest_price * 0.0035

    if isinstance(support, (int, float)) and abs(latest_price - support) <= tolerance:
        return "Bullish"
    if (
        isinstance(resistance, (int, float))
        and abs(latest_price - resistance) <= tolerance
    ):
        return "Bearish"

    return "Neutral"


def _oi_sentiment(option_context: dict[str, Any]) -> str:
    strategy_signal = option_context.get("strategy_signal")
    if isinstance(strategy_signal, dict):
        bias = strategy_signal.get("bias")
        if bias in {"Bullish", "Bearish", "Neutral"}:
            return str(bias)

    market_mood = option_context.get("market_mood")
    if isinstance(market_mood, dict):
        pcr_bias = market_mood.get("pcr_bias")
        if pcr_bias == "BULLISH":
            return "Bullish"
        if pcr_bias == "BEARISH":
            return "Bearish"

    return "Neutral"


def _build_timeframe_sentiment(
    timeframe_name: str,
    signal_features: dict[str, Any],
    option_context: dict[str, Any],
) -> dict[str, Any]:
    rsi_view = _rsi_sentiment(signal_features.get("rsi"))
    macd_view = _macd_sentiment(
        signal_features.get("macd"),
        signal_features.get("macd_signal"),
    )
    fibonacci_view = _fibonacci_sentiment(
        signal_features.get("entry"),
        signal_features.get("fibonacci"),
    )
    oi_view = _oi_sentiment(option_context)
    component_scores = {
        "rsi": _sentiment_score(rsi_view),
        "macd": _sentiment_score(macd_view),
        "fibonacci": _sentiment_score(fibonacci_view),
        "oi": _sentiment_score(oi_view),
    }
    total_score = sum(component_scores.values())
    mood = _score_to_mood(total_score)
    signal = _mood_to_signal(mood)
    aligned_components = [
        name
        for name, score in component_scores.items()
        if score != 0 and score == _sentiment_score(mood)
    ]

    return {
        "timeframe": timeframe_name,
        "mood": mood,
        "signal": signal,
        "score": total_score,
        "components": {
            "rsi": rsi_view,
            "macd": macd_view,
            "fibonacci": fibonacci_view,
            "oi": oi_view,
        },
        "aligned_components": aligned_components,
        "summary": (
            f"{timeframe_name} merged signal is {mood.lower()} "
            f"with score {total_score}."
        ),
    }


def _build_merged_sentiment(
    short_term_signal: dict[str, Any],
    long_term_signal: dict[str, Any],
    option_context: dict[str, Any],
) -> dict[str, Any]:
    short_term = _build_timeframe_sentiment(
        "short_term",
        short_term_signal,
        option_context,
    )
    long_term = _build_timeframe_sentiment(
        "long_term",
        long_term_signal,
        option_context,
    )
    combined_score = int(short_term["score"]) + int(long_term["score"])
    overall_mood = _score_to_mood(combined_score)

    return {
        "overall_mood": overall_mood,
        "overall_signal": _mood_to_signal(overall_mood),
        "combined_score": combined_score,
        "short_term": short_term,
        "long_term": long_term,
        "summary": (
            "OI sentiment, RSI, MACD, and Fibonacci are merged before Gemini "
            f"analysis. Overall merged mood is {overall_mood.lower()}."
        ),
    }


def _build_feature_bundle(
    symbol: str,
    short_term: dict[str, str],
    long_term: dict[str, str],
    short_term_signal: dict[str, Any],
    long_term_signal: dict[str, Any],
    option_context: dict[str, Any],
) -> dict[str, Any]:
    merged_sentiment = _build_merged_sentiment(
        short_term_signal,
        long_term_signal,
        option_context,
    )

    return {
        "symbol": symbol.strip().upper(),
        "short_term": {
            "interval": short_term["interval"],
            "period": short_term["period"],
            "latest_price": short_term_signal.get("entry"),
            "rsi": short_term_signal.get("rsi"),
            "macd": short_term_signal.get("macd"),
            "macd_signal": short_term_signal.get("macd_signal"),
            "macd_crossover": short_term_signal.get("macd_crossover"),
            "fibonacci": short_term_signal.get("fibonacci"),
        },
        "long_term": {
            "interval": long_term["interval"],
            "period": long_term["period"],
            "latest_price": long_term_signal.get("entry"),
            "rsi": long_term_signal.get("rsi"),
            "macd": long_term_signal.get("macd"),
            "macd_signal": long_term_signal.get("macd_signal"),
            "macd_crossover": long_term_signal.get("macd_crossover"),
            "fibonacci": long_term_signal.get("fibonacci"),
        },
        "option_chain": {
            "available": option_context.get("available"),
            "data_source": option_context.get("data_source"),
            "api_endpoint": option_context.get("api_endpoint"),
            "api_params": option_context.get("api_params"),
            "symbol": option_context.get("symbol"),
            "nse_symbol": option_context.get("nse_symbol"),
            "expiry": option_context.get("expiry"),
            "pcr": option_context.get("pcr"),
            "max_pain": option_context.get("max_pain"),
            "market_mood": option_context.get("market_mood"),
            "strategy_signal": option_context.get("strategy_signal"),
            "suggested_strategy": option_context.get("suggested_strategy"),
        },
        "merged_sentiment": merged_sentiment,
    }


def _attach_credit_usage(
    payload: dict[str, Any],
    credit_usage: dict[str, object],
) -> dict[str, Any]:
    return {
        **payload,
        "credit_usage": credit_usage,
    }


def _run_stock_analyzer(
    symbol: str,
    interval: str,
    period: str,
    option_symbol: str | None,
    expiry: str | None,
    include_options: bool,
) -> dict[str, Any]:
    normalized_interval = _validate_timeframe(interval)
    stock_data = data_service.get_stock_data(symbol, normalized_interval, period)
    indicator_data = indicator_service.calculate_indicators(stock_data)
    signal = ai_service.generate_dataframe_signal(indicator_data)
    option_confirmation = (
        _build_option_confirmation(signal, option_symbol or symbol, expiry)
        if include_options
        else _build_unavailable_option_confirmation(
            str(signal.get("signal", "HOLD")).upper(),
            "Option-chain confirmation was disabled for this request.",
        )
    )

    return {
        "symbol": symbol.strip().upper(),
        "interval": normalized_interval,
        "period": period,
        "signal": signal,
        "option_confirmation": option_confirmation,
    }


@fibonacci_router.get("/fibonacci")
def get_fibonacci_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    timeframe: str = Query("15m", examples=["5m", "15m", "1h"]),
    include_extensions: bool = Query(False),
) -> dict[str, Any]:
    try:
        normalized_timeframe = _validate_timeframe(timeframe)
        stock_data = data_service.get_stock_data(
            symbol,
            normalized_timeframe,
            DEFAULT_SIGNAL_PERIOD,
        )
        ohlcv_context = data_service.build_fibonacci_ohlcv_context(stock_data)
        swing_points = indicator_service.find_swing_points(stock_data)
        swing_high = float(swing_points["swing_high"])
        swing_low = float(swing_points["swing_low"])
        swing_trend = str(swing_points.get("trend") or "up")
        ohlcv_context = {
            **ohlcv_context,
            "swing_high": round(swing_high, 2),
            "swing_low": round(swing_low, 2),
            "swing_points": swing_points,
        }
        retracement_levels = indicator_service.calculate_retracement_levels(
            swing_high,
            swing_low,
            swing_trend,
        )
        extension_levels = indicator_service.calculate_extension_levels(
            swing_high,
            swing_low,
            swing_trend,
        )
        swing_trade_setup = indicator_service.fibonacci_trade_setup(stock_data)
        indicator_data = indicator_service.calculate_indicators(stock_data)
        indicator_data.attrs.update(stock_data.attrs)
        signal = ai_service.generate_dataframe_signal(indicator_data)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    trade_setup = signal.get("fibonacci_trade_setup")
    entry = None
    stop_loss = None
    selected_target = None

    if isinstance(trade_setup, dict):
        setup_entry = trade_setup.get("entry")
        setup_stop = trade_setup.get("stop")
        setup_target = trade_setup.get("target")

        if isinstance(setup_entry, (int, float)):
            entry = round(float(setup_entry), 2)
        if isinstance(setup_stop, (int, float)):
            stop_loss = round(float(setup_stop), 2)
        if isinstance(setup_target, (int, float)):
            selected_target = round(float(setup_target), 2)

    if entry is None:
        setup_entry = swing_trade_setup.get("entry_level")
        if isinstance(setup_entry, (int, float)):
            entry = round(float(setup_entry), 2)
    if stop_loss is None:
        setup_stop = swing_trade_setup.get("stop_loss")
        if isinstance(setup_stop, (int, float)):
            stop_loss = round(float(setup_stop), 2)
    if selected_target is None:
        setup_target = swing_trade_setup.get("target_level")
        if isinstance(setup_target, (int, float)):
            selected_target = round(float(setup_target), 2)

    raw_profit_targets = extension_levels.get("profit_targets", [])
    profit_targets = [
        {
            "ratio": target.get("ratio"),
            "level": round(float(target["level"]), 2),
            "description": target.get("description"),
        }
        for target in raw_profit_targets
        if isinstance(target, dict) and isinstance(target.get("level"), (int, float))
    ]
    extension_targets = [
        {"ratio": target["ratio"], "level": target["level"]}
        for target in profit_targets
    ] if include_extensions else []

    return {
        "symbol": symbol.strip().upper(),
        "timeframe": normalized_timeframe,
        "entry": entry,
        "stop": stop_loss,
        "target": selected_target,
        "stop_loss": stop_loss,
        "targets": (
            [target["level"] for target in profit_targets]
            if include_extensions
            else _extract_fibonacci_targets(signal)
        ),
        "extension_targets": extension_targets,
        "source": "swing_high_low",
        "swing_points": swing_points,
        "swing_trade_setup": swing_trade_setup,
        "ohlcv_context": ohlcv_context,
        "retracement_levels": retracement_levels.get("levels", {}),
        "entry_zones": retracement_levels.get("entry_zones", []),
        "extension_levels": extension_levels.get("levels", {}),
        "profit_targets": profit_targets,
        "selected_target": selected_target,
        "signal": signal.get("signal", "HOLD"),
        "reason": signal.get("reason"),
    }


def _build_today_fibonacci_payload(
    symbol: str,
    timeframe: str,
    include_intraday: bool,
) -> dict[str, Any]:
    try:
        normalized_timeframe = _validate_timeframe(timeframe)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    response: dict[str, Any] = {
        "symbol": symbol.strip().upper(),
        "timeframe": normalized_timeframe,
        "include_intraday": include_intraday,
        "source": "swing_high_low",
        "retracements": [],
        "extensions": [],
    }

    if not include_intraday:
        return response

    try:
        stock_data = data_service.get_stock_data(
            symbol,
            normalized_timeframe,
            DEFAULT_SIGNAL_PERIOD,
        )
        ohlcv_context = data_service.build_fibonacci_ohlcv_context(stock_data)
        swing_points = indicator_service.find_swing_points(stock_data)
        swing_high = float(swing_points["swing_high"])
        swing_low = float(swing_points["swing_low"])
        swing_trend = str(swing_points.get("trend") or "up")
        ohlcv_context = {
            **ohlcv_context,
            "swing_high": round(swing_high, 2),
            "swing_low": round(swing_low, 2),
            "swing_points": swing_points,
        }
        retracement_levels = indicator_service.calculate_retracement_levels(
            swing_high,
            swing_low,
            swing_trend,
        )
        extension_levels = indicator_service.calculate_extension_levels(
            swing_high,
            swing_low,
            swing_trend,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        **response,
        "ohlcv_context": ohlcv_context,
        "swing_points": swing_points,
        "retracements": retracement_levels.get("entry_zones", []),
        "extension_levels": extension_levels.get("levels", {}),
        "extensions": extension_levels.get("profit_targets", []),
    }


@fibonacci_router.get("/fibonacci_today")
def get_fibonacci_today_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    timeframe: str = Query("15m", examples=["5m", "15m", "1h"]),
    include_intraday: bool = Query(False),
) -> dict[str, Any]:
    return _build_today_fibonacci_payload(symbol, timeframe, include_intraday)


@fibonacci_router.get("/fibonacci_intraday")
def get_fibonacci_intraday_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    timeframe: str = Query("15m", examples=["5m", "15m", "1h"]),
    include_intraday: bool = Query(False),
) -> dict[str, Any]:
    return _build_today_fibonacci_payload(symbol, timeframe, include_intraday)


@fibonacci_router.get("/pivot_levels")
def get_pivot_levels(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    timeframe: str = Query("15m", examples=["5m", "15m", "1h"]),
) -> dict[str, Any]:
    try:
        normalized_timeframe = _validate_timeframe(timeframe)
        stock_data = data_service.get_stock_data(
            symbol,
            normalized_timeframe,
            DEFAULT_SIGNAL_PERIOD,
        )
        ohlcv_context = data_service.build_fibonacci_ohlcv_context(stock_data)
        previous_day = ohlcv_context.get("previous_day", {})
        if not isinstance(previous_day, dict):
            raise ValueError("Previous-day OHLC data is unavailable for pivot levels.")

        previous_high = float(previous_day["high"])
        previous_low = float(previous_day["low"])
        previous_close = float(previous_day["close"])
        pivot_levels = indicator_service.calculate_pivot_levels(
            previous_high,
            previous_low,
            previous_close,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "timeframe": normalized_timeframe,
        "source": "previous_day",
        "previous_day": previous_day,
        **pivot_levels,
    }


@fib_trade_router.get("/fib_trade/{symbol}")
def get_fib_trade_setup(
    symbol: str,
    timeframe: str = Query("15m", examples=["5m", "15m", "1h"]),
    period: str = Query(DEFAULT_SIGNAL_PERIOD, examples=["5d"]),
) -> dict[str, Any]:
    try:
        # Validate timeframe before fetching data from yfinance.
        normalized_timeframe = _validate_timeframe(timeframe)

        # Fetch recent OHLCV candles for the requested stock/index symbol.
        stock_data = data_service.get_stock_data(
            symbol,
            normalized_timeframe,
            period,
        )

        # Build the Fibonacci swing-based trade setup from the OHLCV DataFrame.
        trade_setup = indicator_service.fibonacci_trade_setup(stock_data)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "timeframe": normalized_timeframe,
        "period": period,
        **trade_setup,
    }

@router.get("")
@router.get("/", include_in_schema=False)
def get_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    period: str = Query(DEFAULT_SIGNAL_PERIOD, examples=["5d"]),
    option_symbol: str | None = Query(None, examples=["NIFTY"]),
    expiry: str | None = Query(None, examples=["2026-07-30"]),
    include_options: bool = Query(True),
    user_id: str = Query(DEFAULT_CREDIT_USER_ID, min_length=1, examples=["demo-user"]),
    consume_credit: bool = Query(False),
) -> dict[str, Any]:
    try:
        if consume_credit:
            payload, credit_usage = run_with_credit_check(
                user_id,
                "stock_analyzer",
                lambda: _run_stock_analyzer(
                    symbol,
                    interval,
                    period,
                    option_symbol,
                    expiry,
                    include_options,
                ),
            )
            return _attach_credit_usage(payload, credit_usage)

        payload = _run_stock_analyzer(
            symbol,
            interval,
            period,
            option_symbol,
            expiry,
            include_options,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return payload


@router.get("/sample", response_model=SignalResponse)
def get_sample_signal() -> SignalResponse:
    market_snapshot = data_service.get_sample_snapshot()
    return ai_service.generate_signal(market_snapshot)


@router.get("/basic")
def get_basic_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    period: str = Query(DEFAULT_SIGNAL_PERIOD, examples=["5d"]),
) -> dict[str, Any]:
    try:
        basic_signal, _ = _build_basic_signal(symbol, interval, period)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return basic_signal


@router.get("/trade")
def get_trade_signals(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    option_symbol: str | None = Query(None, examples=["NIFTY"]),
    expiry: str | None = Query(None, examples=["2026-07-30"]),
    short_interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    short_period: str = Query("5d", examples=["5d"]),
    long_interval: str = Query("1d", examples=["1d"]),
    long_period: str = Query("6mo", examples=["6mo", "1y"]),
) -> dict[str, Any]:
    try:
        normalized_short_interval = _validate_timeframe(short_interval)
        short_term_data = data_service.get_stock_data(
            symbol,
            normalized_short_interval,
            short_period,
        )
        long_term_data = data_service.get_stock_data(symbol, long_interval, long_period)
        short_term_indicators = indicator_service.calculate_indicators(
            short_term_data
        )
        long_term_indicators = indicator_service.calculate_indicators(long_term_data)
        option_context = _get_option_context(option_symbol or symbol, expiry)
        trade_signals = ai_service.generate_trade_signals(
            short_term_indicators,
            long_term_indicators,
            option_context["pcr"],
        )
        trade_signals = _attach_strategy_suggestions(trade_signals, option_context)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "short_term": {
            "interval": normalized_short_interval,
            "period": short_period,
        },
        "long_term": {
            "interval": long_interval,
            "period": long_period,
        },
        "option_context": option_context,
        "trade_signals": trade_signals,
    }


@router.get("/ai-trade")
def get_ai_trade_analysis(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    option_symbol: str | None = Query(None, examples=["NIFTY"]),
    expiry: str | None = Query(None, examples=["2026-07-30"]),
    short_interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    short_period: str = Query("5d", examples=["5d"]),
    long_interval: str = Query("1d", examples=["1d"]),
    long_period: str = Query("6mo", examples=["6mo", "1y"]),
) -> dict[str, Any]:
    try:
        normalized_short_interval = _validate_timeframe(short_interval)
        short_term = {
            "interval": normalized_short_interval,
            "period": short_period,
        }
        long_term = {
            "interval": long_interval,
            "period": long_period,
        }
        short_term_data = data_service.get_stock_data(
            symbol,
            normalized_short_interval,
            short_period,
        )
        long_term_data = data_service.get_stock_data(symbol, long_interval, long_period)
        short_term_indicators = indicator_service.calculate_indicators(
            short_term_data
        )
        long_term_indicators = indicator_service.calculate_indicators(long_term_data)
        option_context = _get_option_context(option_symbol or symbol, expiry)
        trade_signals = ai_service.generate_trade_signals(
            short_term_indicators,
            long_term_indicators,
            option_context["pcr"],
        )
        trade_signals = _attach_strategy_suggestions(trade_signals, option_context)
        short_term_signal = ai_service.generate_dataframe_signal(
            short_term_indicators
        )
        long_term_signal = ai_service.generate_dataframe_signal(long_term_indicators)
        features = _build_feature_bundle(
            symbol,
            short_term,
            long_term,
            short_term_signal,
            long_term_signal,
            option_context,
        )
        ai_analysis = ai_service.get_gemini_trade_analysis(features, trade_signals)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except requests.RequestException as exc:
        status_code = None
        if exc.response is not None:
            status_code = exc.response.status_code

        detail = "Gemini trade analysis request failed."
        if status_code is not None:
            detail = f"{detail} Provider returned HTTP {status_code}."

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        ) from exc

    return {
        "symbol": symbol.strip().upper(),
        "features": features,
        "trade_signals": trade_signals,
        "ai_analysis": ai_analysis,
    }


@router.get("/all")
def get_all_timeframe_signals(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    period: str = Query(DEFAULT_SIGNAL_PERIOD, examples=["5d"]),
    user_id: str = Query(DEFAULT_CREDIT_USER_ID, min_length=1, examples=["demo-user"]),
    consume_credit: bool = Query(False),
) -> dict[str, Any]:
    try:
        payload = {
            "symbol": symbol.strip().upper(),
            "period": period,
            "supported_timeframes": list(SUPPORTED_TIMEFRAMES),
            "timeframes": _build_timeframe_signals(symbol, period),
        }

        if consume_credit:
            payload, credit_usage = run_with_credit_check(
                user_id,
                "market_analyzer",
                lambda: payload,
            )
            return _attach_credit_usage(payload, credit_usage)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return payload


@router.get("/ai")
def get_ai_signal(
    symbol: str = Query(..., min_length=1, examples=["NIFTY", "RELIANCE.NS"]),
    interval: str = Query("15m", examples=["5m", "15m", "1h"]),
    period: str = Query(DEFAULT_SIGNAL_PERIOD, examples=["5d"]),
) -> dict[str, dict[str, Any]]:
    try:
        basic_signal, indicators = _build_basic_signal(symbol, interval, period)
        ai_signal = ai_service.get_ai_analysis(indicators, basic_signal)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except requests.RequestException as exc:
        status_code = None
        if exc.response is not None:
            status_code = exc.response.status_code

        detail = "AI provider request failed."
        if status_code is not None:
            detail = f"{detail} Provider returned HTTP {status_code}."

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        ) from exc

    return {
        "basic_signal": basic_signal,
        "ai_signal": ai_signal,
    }
