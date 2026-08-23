from datetime import datetime, timezone
import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.routes.auth import get_optional_current_user
from app.services.broker_websocket_service import (
    BrokerWebSocketConfigurationError,
    get_mstock_market_quotes,
    get_mstock_settings,
    normalize_symbol_list,
    normalize_token_list,
)
from app.services.data_service import get_nse_marketfeed_snapshot, get_stock_data
from app.services.live_tick_cache import get_latest_ticks, normalize_tick_payload, update_ticks_cache

router = APIRouter(tags=["marketwatch"])

DEFAULT_MARKETWATCH_CACHE_SECONDS = 15
MARKETWATCH_INDEX_ALIASES = {
    "NIFTY": ("NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"),
    "NIFTY50": ("NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"),
    "NIFTY 50": ("NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"),
    "^NSEI": ("NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"),
    "BANKNIFTY": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"),
    "NIFTYBANK": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"),
    "NIFTY BANK": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"),
    "^NSEBANK": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"),
    "FINNIFTY": ("FINNIFTY", "NIFTY FIN SERVICE"),
    "NIFTY FIN SERVICE": ("FINNIFTY", "NIFTY FIN SERVICE"),
    "MIDCPNIFTY": ("MIDCPNIFTY", "NIFTY MID SELECT"),
    "NIFTY MID SELECT": ("MIDCPNIFTY", "NIFTY MID SELECT"),
}


def _marketwatch_cache_seconds() -> int:
    raw_value = os.getenv("MARKETWATCH_CACHE_SECONDS", str(DEFAULT_MARKETWATCH_CACHE_SECONDS)).strip()
    try:
        cache_seconds = int(raw_value)
    except ValueError:
        return DEFAULT_MARKETWATCH_CACHE_SECONDS

    return max(cache_seconds, 0)


def _calculate_percent_change(last_price: float | None, close: float | None) -> float | None:
    if last_price is None or close in (None, 0):
        return None

    return round(((last_price - close) / close) * 100, 2)


def _empty_market_depth() -> dict[str, list[dict[str, Any]]]:
    return {"bids": [], "asks": []}


def _market_depth_from_tick(tick: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    if not tick:
        return _empty_market_depth()

    order_book = tick.get("order_book") or tick.get("market_depth") or tick.get("marketDepth") or tick.get("depth")
    if isinstance(order_book, dict):
        bids = order_book.get("bids") or order_book.get("buy") or order_book.get("bid") or []
        asks = order_book.get("asks") or order_book.get("sell") or order_book.get("ask") or []
        return {
            "bids": bids if isinstance(bids, list) else [],
            "asks": asks if isinstance(asks, list) else [],
        }

    bids: list[dict[str, Any]] = []
    asks: list[dict[str, Any]] = []
    if tick.get("bid_price") is not None or tick.get("bid_quantity") is not None:
        bids.append(
            {
                "price": tick.get("bid_price"),
                "quantity": tick.get("bid_quantity"),
                "orders": tick.get("bid_orders"),
            }
        )
    if tick.get("ask_price") is not None or tick.get("ask_quantity") is not None:
        asks.append(
            {
                "price": tick.get("ask_price"),
                "quantity": tick.get("ask_quantity"),
                "orders": tick.get("ask_orders"),
            }
        )

    return {"bids": bids, "asks": asks}


def _marketwatch_row(tick: dict[str, Any]) -> dict[str, Any]:
    last_price = tick.get("last_price")
    close = tick.get("close")
    return {
        "symbol": tick.get("symbol") or str(tick.get("token") or ""),
        "token": tick.get("token"),
        "ltp": last_price,
        "cmp": last_price,
        "high": tick.get("high"),
        "low": tick.get("low"),
        "close": close,
        "change_pct": _calculate_percent_change(last_price, close),
        "percent_change": _calculate_percent_change(last_price, close),
        "volume": tick.get("volume"),
        "bid_price": tick.get("bid_price"),
        "ask_price": tick.get("ask_price"),
        "market_depth": _market_depth_from_tick(tick),
        "received_at": tick.get("received_at"),
        "status": tick.get("status") or "live",
        "provider": tick.get("provider"),
        "ohlcv_fallback_source": tick.get("ohlcv_fallback_source"),
    }


def _placeholder_row(symbol: str | None = None, token: int | None = None) -> dict[str, Any]:
    return {
        "symbol": symbol or str(token or ""),
        "token": token,
        "ltp": None,
        "cmp": None,
        "high": None,
        "low": None,
        "close": None,
        "change_pct": None,
        "percent_change": None,
        "volume": None,
        "bid_price": None,
        "ask_price": None,
        "market_depth": _empty_market_depth(),
        "received_at": None,
        "status": "waiting_for_market_data",
    }


def _lookup_key(value: str) -> str:
    return "".join(character for character in value.upper() if character.isalnum())


def _symbol_alias_keys(symbol: str) -> set[str]:
    cleaned_symbol = symbol.strip().upper()
    _, separator, exchange_symbol = cleaned_symbol.partition(":")
    base_symbol = exchange_symbol if separator else cleaned_symbol

    for suffix in (".NS", ".BO"):
        if base_symbol.endswith(suffix):
            base_symbol = base_symbol[: -len(suffix)]

    without_eq = base_symbol[:-3] if base_symbol.endswith("-EQ") else base_symbol
    candidates = {
        cleaned_symbol,
        base_symbol,
        without_eq,
        without_eq.replace(" ", ""),
        f"{without_eq}-EQ",
        f"NSE:{without_eq}",
        f"NSE:{without_eq}-EQ",
    }

    for alias_source in (cleaned_symbol, base_symbol, without_eq, without_eq.replace(" ", "")):
        candidates.update(MARKETWATCH_INDEX_ALIASES.get(alias_source, ()))

    return {_lookup_key(candidate) for candidate in candidates if candidate}


def _row_matches_requested_symbol(row: dict[str, Any], symbol: str) -> bool:
    row_symbol = str(row.get("symbol") or "")
    if not row_symbol:
        return False

    return bool(_symbol_alias_keys(row_symbol) & _symbol_alias_keys(symbol))


def _normalize_quote_ticks(raw_ticks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized_ticks: list[dict[str, Any]] = []
    for tick in raw_ticks:
        normalized_tick = normalize_tick_payload(tick)
        if normalized_tick is not None:
            normalized_ticks.append(normalized_tick)

    return normalized_ticks


def _current_user_broker_token(current_user: Any | None) -> str | None:
    token = getattr(current_user, "broker_access_token", None) if current_user is not None else None
    return str(token).strip() if token else None


def _parse_received_at(value: Any) -> datetime | None:
    if not value:
        return None

    try:
        received_at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None

    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=timezone.utc)

    return received_at.astimezone(timezone.utc)


def _tick_is_fresh(tick: dict[str, Any], cache_seconds: int) -> bool:
    if cache_seconds <= 0:
        return False

    received_at = _parse_received_at(tick.get("received_at"))
    if received_at is None:
        return False

    age_seconds = (datetime.now(timezone.utc) - received_at).total_seconds()
    return age_seconds <= cache_seconds


def _unique_ticks(ticks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique_ticks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tick in ticks:
        token = tick.get("token")
        symbol = tick.get("symbol")
        key = f"token:{token}" if token is not None else f"symbol:{str(symbol).upper()}"
        if key in seen:
            continue
        seen.add(key)
        unique_ticks.append(tick)

    return unique_ticks


def _filter_fresh_ticks(ticks: list[dict[str, Any]], cache_seconds: int) -> list[dict[str, Any]]:
    return [tick for tick in ticks if _tick_is_fresh(tick, cache_seconds)]


def _cached_ticks_for_request(
    symbol_list: list[str] | None,
    token_list: list[int] | None,
    cache_seconds: int,
    *,
    fresh_only: bool,
) -> list[dict[str, Any]]:
    ticks: list[dict[str, Any]] = []
    all_cached_ticks = get_latest_ticks()
    if fresh_only:
        all_cached_ticks = _filter_fresh_ticks(all_cached_ticks, cache_seconds)

    if token_list:
        requested_token_keys = {str(token) for token in token_list}
        ticks.extend(
            tick
            for tick in all_cached_ticks
            if tick.get("token") is not None and str(tick["token"]) in requested_token_keys
        )

    if symbol_list:
        for symbol in symbol_list:
            if any(_row_matches_requested_symbol(tick, symbol) for tick in ticks):
                continue
            match = _find_symbol_tick(all_cached_ticks, symbol)
            if match is not None:
                ticks.append(match)

    if not symbol_list and not token_list:
        ticks.extend(all_cached_ticks)

    return _unique_ticks(ticks)


def _fallback_tick_from_marketfeed(symbol: str) -> dict[str, Any] | None:
    try:
        snapshot = get_nse_marketfeed_snapshot(symbol)
    except Exception:
        return None

    today = snapshot.get("today") or {}
    previous_day = snapshot.get("previous_day") or {}
    latest_price = today.get("latest_price") or today.get("open_or_wap")
    if latest_price is None:
        return None

    payload = {
        "symbol": str(snapshot.get("symbol") or symbol).upper(),
        "last_price": latest_price,
        "open": today.get("open") or today.get("open_or_wap"),
        "high": today.get("high"),
        "low": today.get("low"),
        "close": previous_day.get("close"),
        "volume": today.get("volume"),
    }
    provider = str(snapshot.get("data_source") or snapshot.get("current_source") or "NSE marketfeed")
    fallback_tick = normalize_tick_payload(payload, provider=provider)
    if fallback_tick is not None:
        fallback_tick["ohlcv_fallback_source"] = provider

    return fallback_tick


def _fallback_tick_from_ohlcv(symbol: str) -> dict[str, Any] | None:
    try:
        dataframe = get_stock_data(symbol, "1d", "5d")
    except Exception:
        return None

    if dataframe.empty:
        return None

    latest = dataframe.sort_index().iloc[-1]
    payload = {
        "symbol": symbol.upper(),
        "last_price": latest.get("close"),
        "open": latest.get("open"),
        "high": latest.get("high"),
        "low": latest.get("low"),
        "close": latest.get("close"),
        "volume": latest.get("volume"),
    }
    fallback_tick = normalize_tick_payload(payload, provider="Yahoo Finance")
    if fallback_tick is not None:
        fallback_tick["ohlcv_fallback_source"] = "Yahoo Finance"

    return fallback_tick


def _fallback_tick_for_symbol(symbol: str) -> dict[str, Any] | None:
    return _fallback_tick_from_ohlcv(symbol) or _fallback_tick_from_marketfeed(symbol)


def _value_is_meaningful(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (dict, list)) and not value:
        return False
    return True


def _requested_symbol_for_tick(tick: dict[str, Any], symbol_list: list[str] | None) -> str | None:
    if symbol_list:
        for symbol in symbol_list:
            if _row_matches_requested_symbol(tick, symbol):
                return symbol

    symbol = tick.get("symbol")
    return str(symbol) if symbol else None


def _enrich_tick_with_ohlcv_fallback(
    tick: dict[str, Any],
    symbol_list: list[str] | None,
) -> dict[str, Any]:
    requested_symbol = _requested_symbol_for_tick(tick, symbol_list)
    if requested_symbol is None:
        return tick

    required_fields = ("last_price", "high", "low", "close", "volume")
    if all(tick.get(field) is not None for field in required_fields):
        return tick

    fallback_tick = _fallback_tick_for_symbol(requested_symbol)
    if fallback_tick is None:
        return tick

    enriched_tick = dict(fallback_tick)
    for key, value in tick.items():
        if _value_is_meaningful(value):
            enriched_tick[key] = value

    enriched_tick["ohlcv_fallback_source"] = fallback_tick.get("provider")
    return enriched_tick


def _enrich_ticks_with_ohlcv_fallback(
    ticks: list[dict[str, Any]],
    symbol_list: list[str] | None,
) -> list[dict[str, Any]]:
    return [_enrich_tick_with_ohlcv_fallback(tick, symbol_list) for tick in ticks]


def _fetch_provider_ticks(
    symbol_list: list[str] | None,
    token_list: list[int] | None,
    mode: str,
    broker_token: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    settings = get_mstock_settings(access_token=broker_token) if broker_token else None
    quote_result = get_mstock_market_quotes(
        symbols=symbol_list,
        tokens=token_list,
        mode=mode,
        settings=settings,
    )
    quote_ticks = _normalize_quote_ticks(quote_result.get("ticks", []))
    return _enrich_ticks_with_ohlcv_fallback(quote_ticks, symbol_list), quote_result


def _fallback_ticks_for_symbols(symbol_list: list[str] | None) -> list[dict[str, Any]]:
    if not symbol_list:
        return []

    return [
        tick
        for symbol in symbol_list
        for tick in [_fallback_tick_for_symbol(symbol)]
        if tick is not None
    ]


def _load_marketwatch_ticks(
    symbol_list: list[str] | None,
    token_list: list[int] | None,
    mode: str,
    broker_token: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str | None, str, int]:
    cache_seconds = _marketwatch_cache_seconds()
    quote_result: dict[str, Any] | None = None
    source_error: str | None = None

    ticks = _cached_ticks_for_request(symbol_list, token_list, cache_seconds, fresh_only=True)
    if ticks:
        return ticks, quote_result, source_error, "market_data_cache", cache_seconds

    fallback_ticks = _fallback_ticks_for_symbols(symbol_list)
    if fallback_ticks:
        fallback_source = (
            "nse_marketfeed_fallback"
            if any(str(tick.get("provider") or "").upper() == "NSE" for tick in fallback_ticks)
            else "yfinance_ohlcv_fallback"
        )
        return update_ticks_cache(fallback_ticks), quote_result, source_error, fallback_source, cache_seconds

    try:
        ticks, quote_result = _fetch_provider_ticks(symbol_list, token_list, mode, broker_token)
        if ticks:
            return update_ticks_cache(ticks), quote_result, source_error, "mstock_quote_api", cache_seconds
    except (BrokerWebSocketConfigurationError, ValueError) as exc:
        source_error = str(exc)

    stale_ticks = _cached_ticks_for_request(symbol_list, token_list, cache_seconds, fresh_only=False)
    return stale_ticks, quote_result, source_error, "broker_tick_cache", cache_seconds


def _find_symbol_tick(ticks: list[dict[str, Any]], symbol: str) -> dict[str, Any] | None:
    for tick in ticks:
        if _row_matches_requested_symbol(tick, symbol):
            return tick

    return ticks[0] if ticks else None


def _marketwatch_detail_response(
    symbol: str,
    tick: dict[str, Any] | None,
    data_source: str,
    source_error: str | None,
    broker_token_source: str,
    cache_seconds: int,
) -> dict[str, Any]:
    cmp = tick.get("last_price") if tick else None
    close = tick.get("close") if tick else None
    return {
        "symbol": (tick.get("symbol") if tick and tick.get("symbol") else symbol).upper(),
        "token": tick.get("token") if tick else None,
        "cmp": cmp,
        "high": tick.get("high") if tick else None,
        "low": tick.get("low") if tick else None,
        "close": close,
        "change_pct": _calculate_percent_change(cmp, close),
        "volume": tick.get("volume") if tick else None,
        "market_depth": _market_depth_from_tick(tick),
        "received_at": tick.get("received_at") if tick else None,
        "data_source": data_source,
        "source_error": source_error,
        "status": (tick.get("status") or "live") if tick else "waiting_for_market_data",
        "provider": tick.get("provider") if tick else None,
        "ohlcv_fallback_source": tick.get("ohlcv_fallback_source") if tick else None,
        "cache_seconds": cache_seconds,
        "broker_token_source": broker_token_source,
    }


@router.get("/marketwatch")
def get_marketwatch(
    symbols: str | None = Query("NIFTY", description="Comma separated watch symbols"),
    tokens: str | None = Query(None, description="Comma separated broker tokens"),
    mode: str = Query("OHLC", description="mStock quote mode: OHLC or LTP"),
    current_user: Any | None = Depends(get_optional_current_user),
) -> dict[str, Any]:
    try:
        symbol_list = normalize_symbol_list(symbols) if symbols else None
        token_list = normalize_token_list(tokens) if tokens else None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    broker_token = _current_user_broker_token(current_user)
    ticks, quote_result, source_error, data_source, cache_seconds = _load_marketwatch_ticks(
        symbol_list,
        token_list,
        mode,
        broker_token,
    )

    rows = [_marketwatch_row(tick) for tick in ticks]
    token_keys = {
        int(row["token"])
        for row in rows
        if row.get("token") is not None
    }

    if symbol_list:
        for symbol in symbol_list:
            if not any(_row_matches_requested_symbol(row, symbol) for row in rows):
                rows.append(_placeholder_row(symbol=symbol.upper()))

    if token_list:
        for token in token_list:
            if token not in token_keys:
                rows.append(_placeholder_row(token=token))

    return {
        "symbols": symbol_list or [],
        "tokens": token_list or [],
        "count": len(rows),
        "rows": rows,
        "data_source": data_source,
        "source_error": source_error,
        "cache_seconds": cache_seconds,
        "unfetched": quote_result.get("unfetched", []) if quote_result else [],
        "symbol_resolution": quote_result.get("symbols") if quote_result else None,
        "broker_token_source": "user_login" if broker_token else "environment_or_runtime",
    }


@router.get("/marketwatch/{symbol}")
def get_marketwatch_symbol(
    symbol: str,
    mode: str = Query("OHLC", description="mStock quote mode: OHLC or LTP"),
    current_user: Any | None = Depends(get_optional_current_user),
) -> dict[str, Any]:
    try:
        symbol_list = normalize_symbol_list(symbol)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    requested_symbol = symbol_list[0]
    broker_token = _current_user_broker_token(current_user)
    ticks, quote_result, source_error, data_source, cache_seconds = _load_marketwatch_ticks(
        [requested_symbol],
        None,
        mode,
        broker_token,
    )
    tick = _find_symbol_tick(ticks, requested_symbol)

    return _marketwatch_detail_response(
        requested_symbol,
        tick,
        data_source,
        source_error,
        "user_login" if broker_token else "environment_or_runtime",
        cache_seconds,
    )