import asyncio
import csv
import io
import json
import os
import struct
from dataclasses import dataclass
from time import monotonic
from typing import Any
from urllib.parse import urlencode

import requests

from app.services.mstock_auth_service import (
    MStockAuthenticationError,
    build_mstock_trading_headers,
    get_runtime_broker_access_token,
)

try:
    import websockets
except ImportError:  # pragma: no cover - handled at runtime with a clear error
    websockets = None


DEFAULT_MSTOCK_WS_URL = "wss://ws.mstock.trade"
DEFAULT_MSTOCK_REST_BASE_URL = "https://api.mstock.trade/openapi/typeb"
MSTOCK_SCRIPTMASTER_PATH = "/instruments/OpenAPIScripMaster"
VALID_MSTOCK_MODES = {"ltp", "quote", "full"}
DEFAULT_SCRIPTMASTER_CACHE_SECONDS = 60 * 60
DEFAULT_HEARTBEAT_SECONDS = 20.0
EXCHANGE_SUFFIXES = {
    ".NS": "NSE",
    ".BO": "BSE",
}
INDEX_SYMBOL_ALIASES = {
    "NIFTY": ("NIFTY", "NIFTY50", "NIFTY 50"),
    "NIFTY50": ("NIFTY", "NIFTY50", "NIFTY 50"),
    "BANKNIFTY": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK"),
    "NIFTYBANK": ("BANKNIFTY", "NIFTYBANK", "NIFTY BANK"),
    "SENSEX": ("SENSEX", "SENSEX30"),
}

_SCRIPTMASTER_CACHE: dict[str, Any] = {
    "expires_at": 0.0,
    "rows": [],
}


class BrokerWebSocketConfigurationError(RuntimeError):
    """Raised when broker WebSocket credentials/configuration are missing."""


class BrokerWebSocketProtocolError(RuntimeError):
    """Raised when broker WebSocket payloads cannot be parsed."""


@dataclass(frozen=True)
class MStockWebSocketSettings:
    api_key: str
    access_token: str
    endpoint: str = DEFAULT_MSTOCK_WS_URL
    rest_base_url: str = DEFAULT_MSTOCK_REST_BASE_URL
    scriptmaster_url: str | None = None
    price_divisor: float = 100.0
    endian: str = "little"
    login_wait_seconds: float = 0.25
    heartbeat_interval_seconds: float = DEFAULT_HEARTBEAT_SECONDS
    scriptmaster_cache_seconds: int = DEFAULT_SCRIPTMASTER_CACHE_SECONDS

    @property
    def struct_prefix(self) -> str:
        return "<" if self.endian.lower() != "big" else ">"

    @property
    def resolved_scriptmaster_url(self) -> str:
        if self.scriptmaster_url:
            return self.scriptmaster_url

        return f"{self.rest_base_url.rstrip('/')}{MSTOCK_SCRIPTMASTER_PATH}"

    def websocket_url(self) -> str:
        query = urlencode(
            {
                "API_KEY": self.api_key,
                "ACCESS_TOKEN": self.access_token,
            }
        )
        separator = "&" if "?" in self.endpoint else "?"
        return f"{self.endpoint}{separator}{query}"


def _number_from_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError as exc:
        raise BrokerWebSocketConfigurationError(f"{name} must be a number.") from exc


def get_mstock_settings(access_token: str | None = None) -> MStockWebSocketSettings:
    api_key = os.getenv("MSTOCK_API_KEY", "").strip()
    runtime_access_token = get_runtime_broker_access_token() if access_token is None else access_token
    resolved_access_token = runtime_access_token.strip()
    endpoint = os.getenv("MSTOCK_WS_URL", DEFAULT_MSTOCK_WS_URL).strip() or DEFAULT_MSTOCK_WS_URL
    rest_base_url = (
        os.getenv("MSTOCK_REST_BASE_URL", DEFAULT_MSTOCK_REST_BASE_URL).strip()
        or DEFAULT_MSTOCK_REST_BASE_URL
    )
    scriptmaster_url = os.getenv("MSTOCK_SCRIPTMASTER_URL", "").strip() or None
    endian = os.getenv("MSTOCK_WS_ENDIAN", "little").strip().lower() or "little"
    price_divisor = _number_from_env("MSTOCK_PRICE_DIVISOR", 100)
    login_wait_seconds = _number_from_env("MSTOCK_WS_LOGIN_WAIT_SECONDS", 0.25)
    heartbeat_interval_seconds = _number_from_env(
        "MSTOCK_WS_HEARTBEAT_SECONDS",
        DEFAULT_HEARTBEAT_SECONDS,
    )

    try:
        scriptmaster_cache_seconds = int(
            os.getenv("MSTOCK_SCRIPTMASTER_CACHE_SECONDS", str(DEFAULT_SCRIPTMASTER_CACHE_SECONDS))
        )
    except ValueError as exc:
        raise BrokerWebSocketConfigurationError(
            "MSTOCK_SCRIPTMASTER_CACHE_SECONDS must be an integer."
        ) from exc

    if resolved_access_token.lower().startswith("your_"):
        resolved_access_token = ""

    if not api_key or not resolved_access_token:
        raise BrokerWebSocketConfigurationError(
            "MSTOCK_API_KEY and an mStock access token are required. Login from Profile > Broker Settings."
        )

    if endpoint.startswith("http://") or endpoint.startswith("https://"):
        endpoint = endpoint.replace("http://", "ws://", 1).replace("https://", "wss://", 1)

    return MStockWebSocketSettings(
        api_key=api_key,
        access_token=resolved_access_token,
        endpoint=endpoint,
        rest_base_url=rest_base_url,
        scriptmaster_url=scriptmaster_url,
        price_divisor=price_divisor,
        endian=endian,
        login_wait_seconds=login_wait_seconds,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
        scriptmaster_cache_seconds=max(scriptmaster_cache_seconds, 0),
    )


def get_mstock_configuration_status(access_token: str | None = None) -> dict[str, Any]:
    endpoint = os.getenv("MSTOCK_WS_URL", DEFAULT_MSTOCK_WS_URL).strip() or DEFAULT_MSTOCK_WS_URL
    rest_base_url = (
        os.getenv("MSTOCK_REST_BASE_URL", DEFAULT_MSTOCK_REST_BASE_URL).strip()
        or DEFAULT_MSTOCK_REST_BASE_URL
    )
    runtime_access_token = get_runtime_broker_access_token() if access_token is None else access_token
    resolved_access_token = runtime_access_token.strip()
    symbol_map = parse_mstock_symbol_token_map(require_values=False)

    return {
        "provider": "mStock Mirae",
        "endpoint": endpoint,
        "rest_base_url": rest_base_url,
        "scriptmaster_url": os.getenv(
            "MSTOCK_SCRIPTMASTER_URL",
            f"{rest_base_url.rstrip('/')}{MSTOCK_SCRIPTMASTER_PATH}",
        ),
        "api_key_configured": bool(os.getenv("MSTOCK_API_KEY", "").strip()),
        "access_token_configured": bool(resolved_access_token),
        "symbol_token_map_count": len(symbol_map),
        "price_divisor": os.getenv("MSTOCK_PRICE_DIVISOR", "100"),
        "endian": os.getenv("MSTOCK_WS_ENDIAN", "little"),
        "heartbeat_seconds": os.getenv("MSTOCK_WS_HEARTBEAT_SECONDS", str(DEFAULT_HEARTBEAT_SECONDS)),
        "docs": "https://tradingapi.mstock.com/docs/v1/typeB/market-data/",
        "instrument_docs": "https://tradingapi.mstock.com/docs/v1/typeB/market-quote-and-instrument/",
    }


def _normalize_lookup_key(value: str) -> str:
    return "".join(character for character in value.upper() if character.isalnum())


def _clean_symbol(value: str) -> str:
    return value.strip().upper()


def normalize_symbol_list(symbols: str | list[str] | tuple[str, ...]) -> list[str]:
    if isinstance(symbols, str):
        values = [symbol.strip() for symbol in symbols.split(",")]
    else:
        values = [str(symbol).strip() for symbol in symbols]

    normalized_symbols = [symbol for symbol in values if symbol]
    if not normalized_symbols:
        raise ValueError("At least one symbol is required.")

    return list(dict.fromkeys(normalized_symbols))


def normalize_token_list(tokens: str | list[int] | tuple[int, ...]) -> list[int]:
    if isinstance(tokens, str):
        raw_tokens = [token.strip() for token in tokens.split(",")]
        token_values = [int(token) for token in raw_tokens if token]
    else:
        token_values = [int(token) for token in tokens]

    token_values = [token for token in token_values if token > 0]
    if not token_values:
        raise ValueError("At least one positive instrument token is required.")

    return list(dict.fromkeys(token_values))


def normalize_mode(mode: str) -> str:
    normalized_mode = mode.strip().lower()
    if normalized_mode not in VALID_MSTOCK_MODES:
        raise ValueError("mode must be one of: ltp, quote, full")

    return normalized_mode


def parse_mstock_symbol_token_map(require_values: bool = True) -> dict[str, int]:
    raw_mapping = os.getenv("MSTOCK_SYMBOL_TOKENS", "").strip()
    if not raw_mapping:
        return {}

    parsed: dict[str, Any]
    try:
        decoded = json.loads(raw_mapping)
        if isinstance(decoded, dict):
            parsed = decoded
        elif isinstance(decoded, list):
            parsed = {
                str(item.get("symbol") or item.get("tradingsymbol") or item.get("name")): item.get("token")
                for item in decoded
                if isinstance(item, dict)
            }
        else:
            raise ValueError("JSON mapping must be an object or list of objects.")
    except json.JSONDecodeError:
        parsed = {}
        for chunk in raw_mapping.replace(";", ",").split(","):
            if not chunk.strip():
                continue
            separator = "=" if "=" in chunk else ":"
            key, separator_value, value = chunk.partition(separator)
            if not separator_value:
                if require_values:
                    raise ValueError(
                        "MSTOCK_SYMBOL_TOKENS must use SYMBOL=TOKEN pairs or JSON."
                    )
                continue
            parsed[key.strip()] = value.strip()

    normalized: dict[str, int] = {}
    for symbol, token in parsed.items():
        symbol_key = _normalize_lookup_key(str(symbol))
        if not symbol_key:
            continue
        try:
            token_value = int(token)
        except (TypeError, ValueError):
            if require_values:
                raise ValueError(f"Invalid token configured for symbol '{symbol}'.")
            continue
        if token_value > 0:
            normalized[symbol_key] = token_value

    return normalized


def _mstock_auth_headers(settings: MStockWebSocketSettings) -> dict[str, str]:
    try:
        return build_mstock_trading_headers(
            access_token=settings.access_token,
            api_key=settings.api_key,
        )
    except MStockAuthenticationError as exc:
        raise BrokerWebSocketConfigurationError(str(exc)) from exc

def _normalize_instrument_row(row: dict[str, Any]) -> dict[str, Any] | None:
    token = row.get("instrument_token") or row.get("token") or row.get("exchange_token")
    try:
        instrument_token = int(str(token).strip())
    except (TypeError, ValueError):
        return None

    tradingsymbol = str(row.get("tradingsymbol") or row.get("symbol") or row.get("name") or "").strip()
    name = str(row.get("name") or row.get("tradingsymbol") or row.get("symbol") or "").strip()
    exchange = str(row.get("exchange") or row.get("exch_seg") or "").strip().upper()
    segment = str(row.get("segment") or row.get("exch_seg") or "").strip().upper()
    instrument_type = str(row.get("instrument_type") or row.get("instrumenttype") or "").strip().upper()

    if not tradingsymbol and not name:
        return None

    return {
        "token": instrument_token,
        "tradingsymbol": tradingsymbol,
        "name": name,
        "exchange": exchange,
        "segment": segment,
        "instrument_type": instrument_type,
    }


def _parse_scriptmaster_payload(text: str) -> list[dict[str, Any]]:
    stripped_text = text.strip()
    if not stripped_text:
        return []

    if stripped_text.startswith("["):
        decoded = json.loads(stripped_text)
        if not isinstance(decoded, list):
            return []
        return [
            normalized
            for item in decoded
            if isinstance(item, dict)
            for normalized in [_normalize_instrument_row(item)]
            if normalized is not None
        ]

    reader = csv.DictReader(io.StringIO(stripped_text))
    return [
        normalized
        for row in reader
        for normalized in [_normalize_instrument_row(row)]
        if normalized is not None
    ]


def get_mstock_scriptmaster(settings: MStockWebSocketSettings | None = None) -> list[dict[str, Any]]:
    resolved_settings = settings or get_mstock_settings()
    now = monotonic()
    cached_rows = _SCRIPTMASTER_CACHE.get("rows") or []
    if cached_rows and now < float(_SCRIPTMASTER_CACHE.get("expires_at") or 0):
        return list(cached_rows)

    response = requests.get(
        resolved_settings.resolved_scriptmaster_url,
        headers=_mstock_auth_headers(resolved_settings),
        timeout=30,
    )
    response.raise_for_status()
    rows = _parse_scriptmaster_payload(response.text)
    _SCRIPTMASTER_CACHE["rows"] = rows
    _SCRIPTMASTER_CACHE["expires_at"] = now + resolved_settings.scriptmaster_cache_seconds

    return list(rows)



def _mstock_payload_succeeded(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False

    status_value = payload.get("status", True)
    if isinstance(status_value, bool):
        return status_value

    return str(status_value).strip().lower() in {"true", "success", "ok"}


def _mstock_payload_message(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None

    message = payload.get("message") or payload.get("error") or payload.get("errorcode")
    if isinstance(message, str) and message.strip():
        return message.strip()

    return None


def _token_text(value: Any) -> str | None:
    if value is None:
        return None

    text = str(value).strip()
    return text if text and text != "0" else None


def _add_exchange_token(groups: dict[str, list[str]], exchange: str, token: Any) -> None:
    token_text = _token_text(token)
    if token_text is None:
        return

    normalized_exchange = (exchange or "NSE").strip().upper() or "NSE"
    exchange_tokens = groups.setdefault(normalized_exchange, [])
    if token_text not in exchange_tokens:
        exchange_tokens.append(token_text)


def _quote_tick_from_fetched(item: dict[str, Any]) -> dict[str, Any] | None:
    token = item.get("symbolToken") or item.get("symboltoken") or item.get("instrument_token") or item.get("token")
    symbol = item.get("tradingSymbol") or item.get("tradingsymbol") or item.get("symbol") or item.get("name")
    if token is None and symbol is None:
        return None

    return {
        "provider": "mStock Mirae",
        "token": token,
        "symbol": str(symbol).upper() if symbol is not None else None,
        "last_price": item.get("ltp") or item.get("last_price") or item.get("lastPrice"),
        "open": item.get("open"),
        "high": item.get("high"),
        "low": item.get("low"),
        "close": item.get("close"),
        "volume": item.get("volume") or item.get("volumeTradeForTheDay") or item.get("volume_traded_today"),
        "bid_price": item.get("bid_price") or item.get("bestBid") or item.get("best_bid"),
        "bid_quantity": item.get("bid_quantity") or item.get("bestBidQuantity") or item.get("best_bid_quantity"),
        "ask_price": item.get("ask_price") or item.get("bestAsk") or item.get("best_ask"),
        "ask_quantity": item.get("ask_quantity") or item.get("bestAskQuantity") or item.get("best_ask_quantity"),
        "market_depth": item.get("market_depth") or item.get("marketDepth") or item.get("depth"),
    }


def get_mstock_market_quotes(
    symbols: str | list[str] | tuple[str, ...] | None = None,
    tokens: str | list[int] | tuple[int, ...] | None = None,
    mode: str = "OHLC",
    settings: MStockWebSocketSettings | None = None,
    default_exchange: str = "NSE",
) -> dict[str, Any]:
    quote_mode = mode.strip().upper()
    if quote_mode not in {"OHLC", "LTP"}:
        raise ValueError("mode must be OHLC or LTP")

    resolved_settings = settings or get_mstock_settings()
    requested_symbols = normalize_symbol_list(symbols) if symbols else []
    requested_tokens = normalize_token_list(tokens) if tokens else []
    normalized_default_exchange = default_exchange.strip().upper() or "NSE"

    symbol_resolution: dict[str, Any] | None = None
    exchange_tokens: dict[str, list[str]] = {}
    if requested_symbols:
        symbol_resolution = resolve_mstock_symbols(requested_symbols, resolved_settings)
        for item in symbol_resolution.get("resolved", []):
            if not isinstance(item, dict):
                continue
            _add_exchange_token(
                exchange_tokens,
                str(item.get("exchange") or normalized_default_exchange),
                item.get("token"),
            )

    for token in requested_tokens:
        _add_exchange_token(exchange_tokens, normalized_default_exchange, token)

    if not any(exchange_tokens.values()):
        detail = "No broker tokens were available for MarketWatch quote lookup."
        if symbol_resolution and symbol_resolution.get("unresolved"):
            detail = f"Unable to resolve symbols: {', '.join(symbol_resolution['unresolved'])}."
        if symbol_resolution and symbol_resolution.get("scriptmaster_error"):
            detail = f"{detail} Script Master lookup failed: {symbol_resolution['scriptmaster_error']}"
        raise BrokerWebSocketConfigurationError(detail)

    payload = {
        "mode": quote_mode,
        "exchangeTokens": exchange_tokens,
    }
    quote_url = f"{resolved_settings.rest_base_url.rstrip('/')}/instruments/quote"

    try:
        response = requests.get(
            quote_url,
            headers=_mstock_auth_headers(resolved_settings),
            json=payload,
            timeout=30,
        )
        decoded_payload = response.json()
    except requests.RequestException as exc:
        raise BrokerWebSocketConfigurationError(f"mStock quote request failed: {exc}") from exc
    except ValueError as exc:
        raise BrokerWebSocketConfigurationError("mStock quote request returned non-JSON data.") from exc

    if response.status_code >= 400 or not _mstock_payload_succeeded(decoded_payload):
        message = _mstock_payload_message(decoded_payload)
        raise BrokerWebSocketConfigurationError(
            message or f"mStock quote request failed with {response.status_code}."
        )

    data = decoded_payload.get("data") if isinstance(decoded_payload, dict) else None
    fetched = data.get("fetched") if isinstance(data, dict) else []
    unfetched = data.get("unfetched") if isinstance(data, dict) else []
    if not isinstance(fetched, list):
        fetched = []
    if not isinstance(unfetched, list):
        unfetched = []

    ticks = [
        tick
        for item in fetched
        if isinstance(item, dict)
        for tick in [_quote_tick_from_fetched(item)]
        if tick is not None
    ]

    return {
        "provider": "mStock Mirae",
        "mode": quote_mode,
        "quote_url": quote_url,
        "exchange_tokens": exchange_tokens,
        "symbols": symbol_resolution,
        "requested_tokens": requested_tokens,
        "fetched_count": len(fetched),
        "unfetched": unfetched,
        "ticks": ticks,
    }
def _symbol_exchange_hint(symbol: str) -> str | None:
    cleaned_symbol = _clean_symbol(symbol)
    for suffix, exchange in EXCHANGE_SUFFIXES.items():
        if cleaned_symbol.endswith(suffix):
            return exchange

    if ":" in cleaned_symbol:
        exchange, _, _ = cleaned_symbol.partition(":")
        return exchange or None

    return None


def _symbol_match_candidates(symbol: str) -> set[str]:
    cleaned_symbol = _clean_symbol(symbol)
    exchange, separator, tradingsymbol = cleaned_symbol.partition(":")
    base_symbol = tradingsymbol if separator else cleaned_symbol

    for suffix in EXCHANGE_SUFFIXES:
        if base_symbol.endswith(suffix):
            base_symbol = base_symbol[: -len(suffix)]

    candidates = {cleaned_symbol, base_symbol, base_symbol.replace(" ", "")}
    candidates.update(INDEX_SYMBOL_ALIASES.get(base_symbol, ()))

    if not base_symbol.endswith("-EQ"):
        candidates.add(f"{base_symbol}-EQ")

    if separator:
        candidates.add(f"{exchange}:{base_symbol}")
        candidates.add(f"{exchange}:{base_symbol}-EQ")
    else:
        candidates.add(f"NSE:{base_symbol}")
        candidates.add(f"NSE:{base_symbol}-EQ")
        candidates.add(f"BSE:{base_symbol}")

    return {_normalize_lookup_key(candidate) for candidate in candidates if candidate}


def _instrument_lookup_keys(instrument: dict[str, Any]) -> set[str]:
    tradingsymbol = str(instrument.get("tradingsymbol") or "")
    name = str(instrument.get("name") or "")
    exchange = str(instrument.get("exchange") or "")
    values = {tradingsymbol, name}
    if exchange:
        values.add(f"{exchange}:{tradingsymbol}")
        values.add(f"{exchange}:{name}")

    return {_normalize_lookup_key(value) for value in values if value}


def _resolve_symbol_from_map(symbol: str, token_map: dict[str, int]) -> dict[str, Any] | None:
    candidates = _symbol_match_candidates(symbol)
    for candidate in candidates:
        token = token_map.get(candidate)
        if token is not None:
            return {
                "symbol": symbol,
                "token": token,
                "source": "MSTOCK_SYMBOL_TOKENS",
                "tradingsymbol": symbol,
                "exchange": None,
            }

    return None


def _resolve_symbol_from_scriptmaster(symbol: str, instruments: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = _symbol_match_candidates(symbol)
    exchange_hint = _symbol_exchange_hint(symbol)

    best_match: dict[str, Any] | None = None
    best_score = -1
    for instrument in instruments:
        if exchange_hint and instrument.get("exchange") and instrument["exchange"] != exchange_hint:
            continue

        overlap = candidates & _instrument_lookup_keys(instrument)
        if not overlap:
            continue

        score = 1
        if instrument.get("exchange") == "NSE":
            score += 2
        if instrument.get("instrument_type") in {"EQ", "INDEX", "INDICES"}:
            score += 1
        if _normalize_lookup_key(str(instrument.get("tradingsymbol") or "")) in candidates:
            score += 2

        if score > best_score:
            best_score = score
            best_match = instrument

    if best_match is None:
        return None

    return {
        "symbol": symbol,
        "token": int(best_match["token"]),
        "source": "scriptmaster",
        "tradingsymbol": best_match.get("tradingsymbol"),
        "exchange": best_match.get("exchange"),
        "segment": best_match.get("segment"),
        "instrument_type": best_match.get("instrument_type"),
    }


def resolve_mstock_symbols(
    symbols: str | list[str] | tuple[str, ...],
    settings: MStockWebSocketSettings | None = None,
) -> dict[str, Any]:
    requested_symbols = normalize_symbol_list(symbols)
    token_map = parse_mstock_symbol_token_map()
    resolved: list[dict[str, Any]] = []
    unresolved: list[str] = []

    for symbol in requested_symbols:
        mapped_symbol = _resolve_symbol_from_map(symbol, token_map)
        if mapped_symbol is not None:
            resolved.append(mapped_symbol)
        else:
            unresolved.append(symbol)

    scriptmaster_error: str | None = None
    if unresolved:
        try:
            instruments = get_mstock_scriptmaster(settings)
            remaining: list[str] = []
            for symbol in unresolved:
                resolved_symbol = _resolve_symbol_from_scriptmaster(symbol, instruments)
                if resolved_symbol is None:
                    remaining.append(symbol)
                else:
                    resolved.append(resolved_symbol)
            unresolved = remaining
        except Exception as exc:
            scriptmaster_error = str(exc)

    tokens = list(dict.fromkeys(int(item["token"]) for item in resolved))
    return {
        "requested_symbols": requested_symbols,
        "resolved": resolved,
        "unresolved": unresolved,
        "tokens": tokens,
        "scriptmaster_error": scriptmaster_error,
    }


def build_mstock_subscription(
    tokens: str | list[int] | tuple[int, ...] | None = None,
    symbols: str | list[str] | tuple[str, ...] | None = None,
    mode: str = "ltp",
    settings: MStockWebSocketSettings | None = None,
) -> dict[str, Any]:
    normalized_mode = normalize_mode(mode)
    token_values: list[int] = []
    symbol_resolution: dict[str, Any] | None = None

    if tokens is not None and tokens != "":
        token_values.extend(normalize_token_list(tokens))

    if symbols is not None and symbols != "":
        symbol_resolution = resolve_mstock_symbols(symbols, settings)
        token_values.extend(symbol_resolution["tokens"])

    token_values = list(dict.fromkeys(token_values))
    if not token_values:
        detail = "Provide at least one broker token or resolvable symbol."
        if symbol_resolution and symbol_resolution.get("unresolved"):
            detail = f"Unable to resolve symbols: {', '.join(symbol_resolution['unresolved'])}."
        if symbol_resolution and symbol_resolution.get("scriptmaster_error"):
            detail = f"{detail} Script master lookup failed: {symbol_resolution['scriptmaster_error']}"
        raise ValueError(detail)

    if symbol_resolution and symbol_resolution.get("unresolved"):
        raise ValueError(
            "Unable to resolve symbols: "
            f"{', '.join(symbol_resolution['unresolved'])}. Add them to MSTOCK_SYMBOL_TOKENS "
            "or verify they exist in mStock Script Master."
        )

    return {
        "provider": "mStock Mirae",
        "mode": normalized_mode,
        "tokens": token_values,
        "symbols": symbol_resolution,
        "subscribe_message": {"a": "subscribe", "v": token_values},
        "mode_message": {"a": "mode", "v": [normalized_mode]},
    }


def _unpack_short(packet: bytes, offset: int, prefix: str) -> int:
    return struct.unpack_from(f"{prefix}h", packet, offset)[0]


def _unpack_int(packet: bytes, offset: int, prefix: str) -> int:
    return struct.unpack_from(f"{prefix}i", packet, offset)[0]


def _price(value: int, divisor: float) -> float:
    return round(float(value) / divisor, 2)


def _parse_depth_level(packet: bytes, offset: int, prefix: str, divisor: float) -> dict[str, Any]:
    return {
        "quantity": _unpack_int(packet, offset, prefix),
        "price": _price(_unpack_int(packet, offset + 4, prefix), divisor),
        "orders": _unpack_short(packet, offset + 8, prefix),
    }


def _parse_market_depth(packet: bytes, prefix: str, divisor: float) -> dict[str, Any]:
    if len(packet) < 184:
        return {"bids": [], "asks": []}

    return {
        "bids": [
            _parse_depth_level(packet, offset, prefix, divisor)
            for offset in (64, 76, 88, 100, 112)
        ],
        "asks": [
            _parse_depth_level(packet, offset, prefix, divisor)
            for offset in (124, 136, 148, 160, 172)
        ],
    }


def parse_mstock_index_packet(packet: bytes, settings: MStockWebSocketSettings) -> dict[str, Any]:
    prefix = settings.struct_prefix
    divisor = settings.price_divisor

    if len(packet) < 48:
        raise BrokerWebSocketProtocolError("Index packet must be at least 48 bytes.")

    return {
        "packet_type": "index",
        "token": _unpack_int(packet, 0, prefix),
        "ltp": _price(_unpack_int(packet, 4, prefix), divisor),
        "high": _price(_unpack_int(packet, 8, prefix), divisor),
        "low": _price(_unpack_int(packet, 12, prefix), divisor),
        "open": _price(_unpack_int(packet, 16, prefix), divisor),
        "close": _price(_unpack_int(packet, 20, prefix), divisor),
        "price_change": _price(_unpack_int(packet, 24, prefix), divisor),
        "exchange_timestamp": _unpack_int(packet, 28, prefix),
        "upper_circuit": _price(_unpack_int(packet, 32, prefix), divisor),
        "lower_circuit": _price(_unpack_int(packet, 36, prefix), divisor),
        "year_high": _price(_unpack_int(packet, 40, prefix), divisor),
        "year_low": _price(_unpack_int(packet, 44, prefix), divisor),
    }


def parse_mstock_quote_packet(packet: bytes, settings: MStockWebSocketSettings) -> dict[str, Any]:
    prefix = settings.struct_prefix
    divisor = settings.price_divisor

    if len(packet) < 64:
        raise BrokerWebSocketProtocolError("Quote packet must be at least 64 bytes.")

    parsed: dict[str, Any] = {
        "packet_type": "quote",
        "token": _unpack_int(packet, 0, prefix),
        "ltp": _price(_unpack_int(packet, 4, prefix), divisor),
        "last_traded_quantity": _unpack_int(packet, 8, prefix),
        "average_traded_price": _price(_unpack_int(packet, 12, prefix), divisor),
        "volume_traded_today": _unpack_int(packet, 16, prefix),
        "total_buy_quantity": _unpack_int(packet, 20, prefix),
        "total_sell_quantity": _unpack_int(packet, 24, prefix),
        "open": _price(_unpack_int(packet, 28, prefix), divisor),
        "high": _price(_unpack_int(packet, 32, prefix), divisor),
        "low": _price(_unpack_int(packet, 36, prefix), divisor),
        "close": _price(_unpack_int(packet, 40, prefix), divisor),
        "last_traded_timestamp": _unpack_int(packet, 44, prefix),
        "open_interest": _unpack_int(packet, 48, prefix),
        "open_interest_high": _unpack_int(packet, 52, prefix),
        "open_interest_low": _unpack_int(packet, 56, prefix),
        "exchange_timestamp": _unpack_int(packet, 60, prefix),
    }

    if len(packet) >= 184:
        parsed["market_depth"] = _parse_market_depth(packet, prefix, divisor)

    if len(packet) >= 200:
        parsed.update(
            {
                "upper_circuit": _price(_unpack_int(packet, 184, prefix), divisor),
                "lower_circuit": _price(_unpack_int(packet, 188, prefix), divisor),
                "year_high": _price(_unpack_int(packet, 192, prefix), divisor),
                "year_low": _price(_unpack_int(packet, 196, prefix), divisor),
            }
        )

    return parsed


def parse_mstock_binary_message(message: bytes, settings: MStockWebSocketSettings) -> dict[str, Any]:
    prefix = settings.struct_prefix
    if len(message) < 4:
        raise BrokerWebSocketProtocolError("Market data message header must be at least 4 bytes.")

    packet_count = _unpack_short(message, 0, prefix)
    packet_size = _unpack_short(message, 2, prefix)
    offset = 4
    packets: list[dict[str, Any]] = []

    if packet_count <= 0 or packet_size <= 0:
        return {
            "packet_count": 0,
            "packet_size": packet_size,
            "packets": [],
            "raw_size": len(message),
        }

    remaining_size = max(len(message) - offset, 0)
    if packet_size * packet_count > remaining_size and packet_count > 0:
        packet_size = remaining_size // packet_count

    for index in range(packet_count):
        packet = message[offset : offset + packet_size]
        offset += packet_size
        if not packet:
            continue

        try:
            parsed_packet = (
                parse_mstock_index_packet(packet, settings)
                if packet_size < 64
                else parse_mstock_quote_packet(packet, settings)
            )
            parsed_packet["packet_index"] = index
            packets.append(parsed_packet)
        except BrokerWebSocketProtocolError as exc:
            packets.append(
                {
                    "packet_index": index,
                    "packet_type": "unknown",
                    "raw_size": len(packet),
                    "error": str(exc),
                }
            )

    return {
        "packet_count": packet_count,
        "packet_size": packet_size,
        "packets": packets,
        "raw_size": len(message),
    }


class MStockWebSocketClient:
    def __init__(self, settings: MStockWebSocketSettings | None = None):
        self.settings = settings or get_mstock_settings()
        self._socket: Any | None = None

    async def connect(self) -> None:
        if websockets is None:
            raise BrokerWebSocketConfigurationError(
                "Install the 'websockets' package to use the mStock live feed."
            )

        self._socket = await websockets.connect(
            self.settings.websocket_url(),
            ping_interval=self.settings.heartbeat_interval_seconds,
            ping_timeout=20,
            close_timeout=5,
        )
        await self.send_text(f"LOGIN:{self.settings.access_token}")
        if self.settings.login_wait_seconds > 0:
            await asyncio.sleep(self.settings.login_wait_seconds)

    async def send_text(self, message: str) -> None:
        if self._socket is None:
            raise BrokerWebSocketConfigurationError("Broker WebSocket is not connected.")

        await self._socket.send(message)

    async def send_json(self, payload: dict[str, Any]) -> None:
        await self.send_text(json.dumps(payload, separators=(",", ":")))

    async def subscribe(self, tokens: list[int]) -> None:
        await self.send_json({"a": "subscribe", "v": tokens})

    async def unsubscribe(self, tokens: list[int]) -> None:
        await self.send_json({"a": "unsubscribe", "v": tokens})

    async def set_mode(self, mode: str) -> None:
        await self.send_json({"a": "mode", "v": [normalize_mode(mode)]})

    async def ping(self) -> None:
        if self._socket is None:
            raise BrokerWebSocketConfigurationError("Broker WebSocket is not connected.")

        pong_waiter = await self._socket.ping()
        await asyncio.wait_for(pong_waiter, timeout=10)

    async def receive(self) -> dict[str, Any]:
        if self._socket is None:
            raise BrokerWebSocketConfigurationError("Broker WebSocket is not connected.")

        message = await self._socket.recv()
        if isinstance(message, bytes):
            return {
                "event": "market_data",
                **parse_mstock_binary_message(message, self.settings),
            }

        try:
            payload = json.loads(message)
        except json.JSONDecodeError:
            payload = message

        return {
            "event": "broker_message",
            "payload": payload,
        }

    async def close(self) -> None:
        if self._socket is not None:
            await self._socket.close()
            self._socket = None
