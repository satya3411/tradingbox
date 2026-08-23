from __future__ import annotations

import json
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any


MAX_TICK_HISTORY = 300
_PRICE_KEYS = ("last_price", "lastPrice", "ltp", "LTP", "price", "last", "last_traded_price")
_VOLUME_KEYS = ("volume", "volume_traded_today", "volumeTradedToday", "volumeTraded", "totalVolume")
_TOKEN_KEYS = ("token", "symbolToken", "symboltoken", "instrument_token", "instrumentToken", "exchange_token", "exchangeToken")
_SYMBOL_KEYS = ("symbol", "tradingsymbol", "tradingSymbol", "name", "instrument")
_TIMESTAMP_KEYS = (
    "exchange_timestamp",
    "exchangeTimestamp",
    "last_traded_timestamp",
    "lastTradedTimestamp",
    "timestamp",
    "time",
)

_CACHE_LOCK = RLock()
_LATEST_BY_TOKEN: dict[str, dict[str, Any]] = {}
_LATEST_BY_SYMBOL: dict[str, dict[str, Any]] = {}
_HISTORY_BY_TOKEN: dict[str, deque[dict[str, Any]]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _first_present(container: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = container.get(key)
        if value is not None and value != "":
            return value

    return None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.replace(",", "").strip()
        if not value or value in {"-", "--"}:
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    if number is None:
        return None

    return int(number)


def _normalize_depth_side(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []

    normalized_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue

        price = _as_float(_first_present(row, ("price", "bid_price", "ask_price", "rate")))
        quantity = _as_int(_first_present(row, ("quantity", "qty", "bid_quantity", "ask_quantity")))
        orders = _as_int(_first_present(row, ("orders", "order_count", "number_of_orders")))
        if price is None and quantity is None:
            continue

        normalized_rows.append(
            {
                "price": price,
                "quantity": quantity,
                "orders": orders,
            }
        )

    return normalized_rows


def _extract_order_book(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    depth = payload.get("market_depth") or payload.get("marketDepth") or payload.get("depth")
    if isinstance(depth, dict):
        bids = _normalize_depth_side(depth.get("bids") or depth.get("buy") or depth.get("bid"))
        asks = _normalize_depth_side(depth.get("asks") or depth.get("sell") or depth.get("ask"))
        return {"bids": bids, "asks": asks}

    bids = _normalize_depth_side(payload.get("bids") or payload.get("buy") or payload.get("bid"))
    asks = _normalize_depth_side(payload.get("asks") or payload.get("sell") or payload.get("ask"))
    return {"bids": bids, "asks": asks}


def _top_price(order_book: dict[str, list[dict[str, Any]]], side: str) -> float | None:
    rows = order_book.get(side) or []
    if not rows:
        return None

    return _as_float(rows[0].get("price"))


def _top_quantity(order_book: dict[str, list[dict[str, Any]]], side: str) -> int | None:
    rows = order_book.get(side) or []
    if not rows:
        return None

    return _as_int(rows[0].get("quantity"))


def _nested_ohlc(payload: dict[str, Any], key: str) -> float | None:
    direct_value = _as_float(payload.get(key))
    if direct_value is not None:
        return direct_value

    ohlc = payload.get("ohlc")
    if isinstance(ohlc, dict):
        return _as_float(ohlc.get(key))

    return None


def _token_symbol(token: int | None, token_symbol_map: dict[int, str] | None) -> str | None:
    if token is None or token_symbol_map is None:
        return None

    return token_symbol_map.get(token)


def normalize_tick_payload(
    payload: dict[str, Any],
    token_symbol_map: dict[int, str] | None = None,
    provider: str = "mStock Mirae",
) -> dict[str, Any] | None:
    token = _as_int(_first_present(payload, _TOKEN_KEYS))
    symbol = _first_present(payload, _SYMBOL_KEYS)
    if symbol is None:
        symbol = _token_symbol(token, token_symbol_map)

    last_price = _as_float(_first_present(payload, _PRICE_KEYS))
    order_book = _extract_order_book(payload)
    bid_price = _as_float(
        _first_present(payload, ("bid_price", "best_bid", "bestBid", "bid"))
    ) or _top_price(order_book, "bids")
    ask_price = _as_float(
        _first_present(payload, ("ask_price", "best_ask", "bestAsk", "ask"))
    ) or _top_price(order_book, "asks")

    normalized = {
        "provider": provider,
        "token": token,
        "symbol": str(symbol).upper() if symbol is not None else None,
        "last_price": last_price,
        "bid_price": bid_price,
        "bid_quantity": _as_int(
            _first_present(payload, ("bid_quantity", "best_bid_quantity", "bestBidQuantity"))
        ) or _top_quantity(order_book, "bids"),
        "ask_price": ask_price,
        "ask_quantity": _as_int(
            _first_present(payload, ("ask_quantity", "best_ask_quantity", "bestAskQuantity"))
        ) or _top_quantity(order_book, "asks"),
        "total_buy_quantity": _as_int(_first_present(payload, ("total_buy_quantity", "totalBuyQuantity"))),
        "total_sell_quantity": _as_int(_first_present(payload, ("total_sell_quantity", "totalSellQuantity"))),
        "volume": _as_int(_first_present(payload, _VOLUME_KEYS)),
        "open": _nested_ohlc(payload, "open"),
        "high": _nested_ohlc(payload, "high"),
        "low": _nested_ohlc(payload, "low"),
        "close": _nested_ohlc(payload, "close"),
        "exchange_timestamp": _first_present(payload, _TIMESTAMP_KEYS),
        "order_book": order_book,
        "received_at": _now_iso(),
    }

    if normalized["token"] is None and normalized["symbol"] is None and normalized["last_price"] is None:
        return None

    return normalized


def _iter_json_tick_candidates(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []

    if isinstance(payload, list):
        candidates: list[dict[str, Any]] = []
        for item in payload:
            candidates.extend(_iter_json_tick_candidates(item))
        return candidates

    if not isinstance(payload, dict):
        return []

    data = payload.get("data")
    if isinstance(data, list):
        return _iter_json_tick_candidates(data)

    if isinstance(data, dict):
        candidates = []
        for symbol, value in data.items():
            if isinstance(value, dict):
                item = dict(value)
                item.setdefault("symbol", symbol)
                candidates.append(item)
        if candidates:
            return candidates

    packets = payload.get("packets")
    if isinstance(packets, list):
        return _iter_json_tick_candidates(packets)

    ticks = payload.get("ticks")
    if isinstance(ticks, list):
        return _iter_json_tick_candidates(ticks)

    return [payload]


def normalize_json_ticks(
    payload: Any,
    token_symbol_map: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    ticks: list[dict[str, Any]] = []
    for candidate in _iter_json_tick_candidates(payload):
        normalized = normalize_tick_payload(candidate, token_symbol_map)
        if normalized is not None:
            ticks.append(normalized)

    return ticks


def update_tick_cache(tick: dict[str, Any]) -> dict[str, Any]:
    stored_tick = deepcopy(tick)
    token = stored_tick.get("token")
    symbol = stored_tick.get("symbol")
    token_key = str(token) if token is not None else None

    with _CACHE_LOCK:
        if token_key is not None:
            _LATEST_BY_TOKEN[token_key] = stored_tick
            history = _HISTORY_BY_TOKEN.setdefault(token_key, deque(maxlen=MAX_TICK_HISTORY))
            history.append(stored_tick)
        if symbol:
            _LATEST_BY_SYMBOL[str(symbol).upper()] = stored_tick

    return stored_tick


def update_ticks_cache(ticks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [update_tick_cache(tick) for tick in ticks]


def process_broker_event_for_cache(
    event: dict[str, Any],
    token_symbol_map: dict[int, str] | None = None,
) -> dict[str, Any]:
    ticks: list[dict[str, Any]] = []

    if event.get("event") == "market_data":
        packets = event.get("packets")
        if isinstance(packets, list):
            for packet in packets:
                if isinstance(packet, dict):
                    normalized = normalize_tick_payload(packet, token_symbol_map)
                    if normalized is not None:
                        ticks.append(normalized)
    elif event.get("event") == "broker_message":
        ticks.extend(normalize_json_ticks(event.get("payload"), token_symbol_map))
    else:
        ticks.extend(normalize_json_ticks(event, token_symbol_map))

    if not ticks:
        return event

    cached_ticks = update_ticks_cache(ticks)
    enriched_event = dict(event)
    enriched_event["normalized_ticks"] = cached_ticks
    return enriched_event


def get_latest_ticks(
    symbols: list[str] | None = None,
    tokens: list[int] | None = None,
) -> list[dict[str, Any]]:
    with _CACHE_LOCK:
        if symbols:
            return [
                deepcopy(_LATEST_BY_SYMBOL[str(symbol).upper()])
                for symbol in symbols
                if str(symbol).upper() in _LATEST_BY_SYMBOL
            ]

        if tokens:
            return [
                deepcopy(_LATEST_BY_TOKEN[str(token)])
                for token in tokens
                if str(token) in _LATEST_BY_TOKEN
            ]

        return [deepcopy(value) for value in _LATEST_BY_TOKEN.values()]


def get_latest_tick(identifier: str) -> dict[str, Any] | None:
    lookup = str(identifier).strip()
    if not lookup:
        return None

    with _CACHE_LOCK:
        if lookup in _LATEST_BY_TOKEN:
            return deepcopy(_LATEST_BY_TOKEN[lookup])

        return deepcopy(_LATEST_BY_SYMBOL.get(lookup.upper()))


def get_tick_history(identifier: str, limit: int = 50) -> list[dict[str, Any]]:
    lookup = str(identifier).strip()
    if not lookup:
        return []

    with _CACHE_LOCK:
        token_key = lookup
        if token_key not in _HISTORY_BY_TOKEN:
            symbol_tick = _LATEST_BY_SYMBOL.get(lookup.upper())
            if symbol_tick and symbol_tick.get("token") is not None:
                token_key = str(symbol_tick["token"])

        history = _HISTORY_BY_TOKEN.get(token_key)
        if not history:
            return []

        return [deepcopy(item) for item in list(history)[-limit:]]


def get_tick_cache_stats() -> dict[str, Any]:
    with _CACHE_LOCK:
        return {
            "latest_token_count": len(_LATEST_BY_TOKEN),
            "latest_symbol_count": len(_LATEST_BY_SYMBOL),
            "history_token_count": len(_HISTORY_BY_TOKEN),
            "history_limit_per_token": MAX_TICK_HISTORY,
            "tokens": sorted(_LATEST_BY_TOKEN.keys()),
            "symbols": sorted(_LATEST_BY_SYMBOL.keys()),
        }
