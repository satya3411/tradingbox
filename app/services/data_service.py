from datetime import datetime, timedelta, timezone
import os
from threading import RLock
from time import monotonic, sleep
from typing import Any, Callable

import pandas as pd
import requests
import yfinance as yf

from app.models.schema import MarketSnapshot
from app.services.symbol_service import SYMBOLS

FIBONACCI_OHLCV_CONTEXT_ATTR = "fibonacci_ohlcv_context"

YFINANCE_SYMBOL_ALIASES = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
}

NSE_BASE_URL = "https://www.nseindia.com"
FINNHUB_NEWS_URL = "https://finnhub.io/api/v1/news"
NSE_CONTRACT_INFO_URL = f"{NSE_BASE_URL}/api/option-chain-contract-info"
NSE_OPTION_CHAIN_V3_URL = f"{NSE_BASE_URL}/api/option-chain-v3"
NSE_OPTION_CHAIN_V3_TYPES = {
    "index": "Indices",
    "equity": "Equity",
}
NSE_OPTION_CHAIN_URLS = {
    "index": f"{NSE_BASE_URL}/api/option-chain-indices",
    "equity": f"{NSE_BASE_URL}/api/option-chain-equities",
}
NSE_QUOTE_EQUITY_URL = f"{NSE_BASE_URL}/api/quote-equity"
NSE_INDEX_MARKETFEED_URL = f"{NSE_BASE_URL}/api/equity-stockIndices"
NSE_ALL_INDICES_URL = f"{NSE_BASE_URL}/api/allIndices"
NSE_HISTORICAL_EQUITY_URL = f"{NSE_BASE_URL}/api/historical/cm/equity"
NSE_HISTORICAL_INDEX_URL = f"{NSE_BASE_URL}/api/historical/indicesHistory"
NSE_INDEX_FEED_NAMES = {
    "NIFTY": "NIFTY 50",
    "BANKNIFTY": "NIFTY BANK",
    "FINNIFTY": "NIFTY FIN SERVICE",
    "MIDCPNIFTY": "NIFTY MID SELECT",
}
NSE_MAX_RETRIES = 3
NSE_REQUEST_TIMEOUT_SECONDS = 20
NSE_SESSION_TTL_SECONDS = 15 * 60
NSE_WARMUP_TIMEOUT_SECONDS = 10
NSE_RETRYABLE_STATUS_CODES = {401, 403, 429}
INDIAN_MARKET_KEYWORDS = (
    "INDIA",
    "INDIAN",
    "NSE",
    "BSE",
    "NIFTY",
    "BANK NIFTY",
    "BANKNIFTY",
    "SENSEX",
    "RBI",
    "SEBI",
    "RUPEE",
    "INR",
    "MUMBAI",
    "DALAL STREET",
    "NATIONAL STOCK EXCHANGE",
    "BOMBAY STOCK EXCHANGE",
)
NSE_INDEX_SYMBOL_ALIASES = {
    "NIFTY": "NIFTY",
    "NIFTY50": "NIFTY",
    "NIFTY 50": "NIFTY",
    "^NSEI": "NIFTY",
    "BANKNIFTY": "BANKNIFTY",
    "NIFTYBANK": "BANKNIFTY",
    "NIFTY BANK": "BANKNIFTY",
    "^NSEBANK": "BANKNIFTY",
    "FINNIFTY": "FINNIFTY",
    "MIDCPNIFTY": "MIDCPNIFTY",
}
NSE_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "Referer": f"{NSE_BASE_URL}/option-chain",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "X-Requested-With": "XMLHttpRequest",
}

_OPTION_OI_SNAPSHOTS: dict[str, dict[str, dict[float, float]]] = {}
_NSE_SESSION: requests.Session | None = None
_NSE_SESSION_CREATED_AT = 0.0
_NSE_SESSION_LOCK = RLock()


def _get_yahoo_symbol(symbol: str) -> tuple[str, str]:
    normalized_symbol = symbol.strip().upper()
    if not normalized_symbol:
        raise ValueError("symbol must not be empty")

    return normalized_symbol, YFINANCE_SYMBOL_ALIASES.get(
        normalized_symbol, normalized_symbol
    )


def _get_nse_symbol(symbol: str) -> tuple[str, str, str]:
    normalized_symbol = symbol.strip().upper()
    if not normalized_symbol:
        raise ValueError("symbol must not be empty")

    if normalized_symbol in {"SENSEX", "^BSESN"} or normalized_symbol.endswith(".BO"):
        raise ValueError(
            "NSE option-chain data is available only for NSE indices/equities. "
            "Use an NSE option symbol such as NIFTY, BANKNIFTY, or RELIANCE.NS."
        )

    symbol_without_suffix = normalized_symbol
    if symbol_without_suffix.endswith(".NS"):
        symbol_without_suffix = symbol_without_suffix[:-3]

    alias_key = symbol_without_suffix.replace("-", " ").strip()
    nse_index_symbol = NSE_INDEX_SYMBOL_ALIASES.get(alias_key)
    if nse_index_symbol is not None:
        return normalized_symbol, nse_index_symbol, "index"

    return normalized_symbol, symbol_without_suffix, "equity"


def _build_nse_request_headers(nse_symbol: str) -> dict[str, str]:
    headers = dict(NSE_REQUEST_HEADERS)
    headers["Origin"] = NSE_BASE_URL
    headers["Referer"] = f"{NSE_BASE_URL}/option-chain?symbol={nse_symbol}"

    return headers


def _warm_nse_session(
    session: requests.Session,
    nse_symbol: str,
    instrument_type: str,
) -> None:
    warmup_requests: list[tuple[str, dict[str, str] | None]] = [
        (NSE_BASE_URL, None),
        (f"{NSE_BASE_URL}/option-chain", {"symbol": nse_symbol}),
    ]

    if instrument_type == "equity":
        warmup_requests.append(
            (f"{NSE_BASE_URL}/get-quotes/equity", {"symbol": nse_symbol})
        )

    for url, params in warmup_requests:
        try:
            session.get(
                url,
                params=params,
                headers=_build_nse_request_headers(nse_symbol),
                timeout=NSE_WARMUP_TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            continue


def _create_nse_session(nse_symbol: str, instrument_type: str) -> requests.Session:
    session = requests.Session()
    session.headers.update(NSE_REQUEST_HEADERS)
    _warm_nse_session(session, nse_symbol, instrument_type)

    return session


def _get_nse_session(
    nse_symbol: str,
    instrument_type: str,
    force_new: bool = False,
) -> requests.Session:
    global _NSE_SESSION, _NSE_SESSION_CREATED_AT

    session_expired = monotonic() - _NSE_SESSION_CREATED_AT > NSE_SESSION_TTL_SECONDS
    if force_new or _NSE_SESSION is None or session_expired:
        _NSE_SESSION = _create_nse_session(nse_symbol, instrument_type)
        _NSE_SESSION_CREATED_AT = monotonic()

    _NSE_SESSION.headers.update(_build_nse_request_headers(nse_symbol))

    return _NSE_SESSION


def _parse_nse_json_response(response: requests.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        preview = response.text.strip().replace("\n", " ")[:160]
        raise ValueError(
            "NSE option-chain response was not JSON. NSE may have returned an "
            f"HTML block page or temporary error page. Response preview: {preview!r}"
        ) from exc

    if not isinstance(payload, dict):
        raise ValueError("NSE option-chain response was not a JSON object")

    return payload


def _attach_nse_metadata(
    payload: dict[str, Any],
    endpoint: str,
    params: dict[str, str],
) -> dict[str, Any]:
    payload_with_metadata = dict(payload)
    payload_with_metadata["_nse_meta"] = {
        "api_endpoint": endpoint,
        "request_params": params,
    }

    return payload_with_metadata


def _has_nse_contract_info_payload(payload: dict[str, Any]) -> bool:
    return bool(payload.get("expiryDates"))


def _has_nse_option_chain_payload(payload: dict[str, Any]) -> bool:
    return bool(_extract_nse_expiries(payload) or _get_nse_option_rows(payload))


def _request_nse_json(
    endpoint: str,
    params: dict[str, str],
    nse_symbol: str,
    instrument_type: str,
    payload_validator: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    last_error: Exception | None = None
    last_payload: dict[str, Any] | None = None

    with _NSE_SESSION_LOCK:
        for attempt in range(NSE_MAX_RETRIES):
            force_new_session = attempt > 0
            session = _get_nse_session(
                nse_symbol,
                instrument_type,
                force_new=force_new_session,
            )

            try:
                response = session.get(
                    endpoint,
                    params=params,
                    headers=_build_nse_marketfeed_headers(nse_symbol, instrument_type, endpoint),
                    timeout=NSE_REQUEST_TIMEOUT_SECONDS,
                )

                if response.status_code in NSE_RETRYABLE_STATUS_CODES:
                    last_error = ValueError(
                        "NSE option-chain request was rejected with "
                        f"HTTP {response.status_code}."
                    )
                    sleep(0.4 * (attempt + 1))
                    continue

                response.raise_for_status()
                payload = _parse_nse_json_response(response)

                if payload_validator is None or payload_validator(payload):
                    return _attach_nse_metadata(payload, endpoint, params)

                last_payload = _attach_nse_metadata(payload, endpoint, params)
                last_error = ValueError(
                    f"NSE option-chain JSON was empty for {nse_symbol}."
                )
                sleep(0.4 * (attempt + 1))
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                sleep(0.4 * (attempt + 1))

    if last_payload is not None:
        return last_payload

    if last_error is not None:
        raise last_error

    raise ValueError(f"Unable to fetch NSE option chain for '{nse_symbol}'.")


def _fetch_nse_contract_info_json(
    nse_symbol: str,
    instrument_type: str,
) -> dict[str, Any]:
    return _request_nse_json(
        NSE_CONTRACT_INFO_URL,
        {"symbol": nse_symbol},
        nse_symbol,
        instrument_type,
        payload_validator=_has_nse_contract_info_payload,
    )


def _fetch_nse_option_chain_json(
    nse_symbol: str,
    instrument_type: str,
    expiry: str | None = None,
) -> dict[str, Any]:
    v3_params = {
        "type": NSE_OPTION_CHAIN_V3_TYPES[instrument_type],
        "symbol": nse_symbol,
    }
    if expiry:
        v3_params["expiry"] = expiry

    payload = _request_nse_json(
        NSE_OPTION_CHAIN_V3_URL,
        v3_params,
        nse_symbol,
        instrument_type,
        payload_validator=_has_nse_option_chain_payload,
    )
    if _has_nse_option_chain_payload(payload):
        return payload

    legacy_endpoint = NSE_OPTION_CHAIN_URLS[instrument_type]
    legacy_params = {"symbol": nse_symbol}
    return _request_nse_json(
        legacy_endpoint,
        legacy_params,
        nse_symbol,
        instrument_type,
        payload_validator=_has_nse_option_chain_payload,
    )


def _build_nse_marketfeed_headers(
    nse_symbol: str,
    instrument_type: str,
    endpoint: str,
) -> dict[str, str]:
    headers = _build_nse_request_headers(nse_symbol)

    if endpoint == NSE_QUOTE_EQUITY_URL:
        headers["Referer"] = f"{NSE_BASE_URL}/get-quotes/equity?symbol={nse_symbol}"
    elif endpoint in {NSE_INDEX_MARKETFEED_URL, NSE_ALL_INDICES_URL}:
        headers["Referer"] = f"{NSE_BASE_URL}/market-data/live-equity-market"
    elif endpoint in {NSE_HISTORICAL_EQUITY_URL, NSE_HISTORICAL_INDEX_URL}:
        headers["Referer"] = f"{NSE_BASE_URL}/reports/historical-data"

    return headers


def _request_nse_marketfeed_json(
    endpoint: str,
    params: dict[str, str],
    nse_symbol: str,
    instrument_type: str,
    payload_validator: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    last_error: Exception | None = None
    last_payload: dict[str, Any] | None = None

    with _NSE_SESSION_LOCK:
        for attempt in range(NSE_MAX_RETRIES):
            session = _get_nse_session(
                nse_symbol,
                instrument_type,
                force_new=attempt > 0,
            )

            try:
                response = session.get(
                    endpoint,
                    params=params,
                    headers=_build_nse_marketfeed_headers(nse_symbol, instrument_type, endpoint),
                    timeout=NSE_REQUEST_TIMEOUT_SECONDS,
                )

                if response.status_code in NSE_RETRYABLE_STATUS_CODES:
                    last_error = ValueError(
                        f"NSE marketfeed request was rejected with HTTP {response.status_code}."
                    )
                    sleep(0.4 * (attempt + 1))
                    continue

                response.raise_for_status()
                payload = _parse_nse_json_response(response)

                if payload_validator is None or payload_validator(payload):
                    return _attach_nse_metadata(payload, endpoint, params)

                last_payload = _attach_nse_metadata(payload, endpoint, params)
                last_error = ValueError(
                    f"NSE marketfeed JSON was empty for {nse_symbol}."
                )
                sleep(0.4 * (attempt + 1))
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                sleep(0.4 * (attempt + 1))

    if last_payload is not None:
        return last_payload

    if last_error is not None:
        raise last_error

    raise ValueError(f"Unable to fetch NSE marketfeed for '{nse_symbol}'.")


def _has_quote_payload(payload: dict[str, Any]) -> bool:
    return isinstance(payload.get("priceInfo"), dict) or bool(payload.get("data"))


def _nse_number(value: Any) -> float | None:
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


def _pick_nse_number(container: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = _nse_number(container.get(key))
        if value is not None:
            return value

    return None


def _parse_nse_history_date(value: Any) -> datetime | None:
    if value is None:
        return None

    text = str(value).strip()
    for date_format in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, date_format)
        except ValueError:
            continue

    try:
        return pd.to_datetime(text).to_pydatetime()
    except (TypeError, ValueError):
        return None


def _nse_history_date_params() -> dict[str, str]:
    today = datetime.now()
    start_date = today - timedelta(days=21)

    return {
        "from": start_date.strftime("%d-%m-%Y"),
        "to": today.strftime("%d-%m-%Y"),
    }


def _normalize_nse_history_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized_rows: list[dict[str, Any]] = []

    for row in rows:
        high = _pick_nse_number(
            row,
            (
                "CH_TRADE_HIGH_PRICE",
                "EOD_HIGH_INDEX_VAL",
                "HIGH_INDEX_VAL",
                "high",
                "High",
            ),
        )
        low = _pick_nse_number(
            row,
            (
                "CH_TRADE_LOW_PRICE",
                "EOD_LOW_INDEX_VAL",
                "LOW_INDEX_VAL",
                "low",
                "Low",
            ),
        )
        close = _pick_nse_number(
            row,
            (
                "CH_CLOSING_PRICE",
                "EOD_CLOSE_INDEX_VAL",
                "CLOSE_INDEX_VAL",
                "close",
                "Close",
            ),
        )
        trade_date = _parse_nse_history_date(
            _first_present(
                row.get("mTIMESTAMP"),
                row.get("TIMESTAMP"),
                row.get("EOD_TIMESTAMP"),
                row.get("CH_TIMESTAMP"),
                row.get("Date"),
            )
        )

        if high is None or low is None or close is None:
            continue

        normalized_rows.append(
            {
                "date": trade_date.date().isoformat() if trade_date else None,
                "_sort_date": trade_date or datetime.min,
                "high": round(high, 2),
                "low": round(low, 2),
                "close": round(close, 2),
            }
        )

    return sorted(normalized_rows, key=lambda item: item["_sort_date"])


def _latest_nse_history_row(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    normalized_rows = _normalize_nse_history_rows(rows)
    if not normalized_rows:
        return None

    latest = dict(normalized_rows[-1])
    latest.pop("_sort_date", None)
    return latest


def _fetch_nse_equity_history_snapshot(
    nse_symbol: str,
    instrument_type: str,
) -> dict[str, Any] | None:
    params = {
        "symbol": nse_symbol,
        "series": '["EQ"]',
        **_nse_history_date_params(),
    }
    payload = _request_nse_marketfeed_json(
        NSE_HISTORICAL_EQUITY_URL,
        params,
        nse_symbol,
        instrument_type,
    )
    rows = payload.get("data")

    return _latest_nse_history_row(rows if isinstance(rows, list) else [])


def _fetch_nse_index_history_snapshot(
    nse_symbol: str,
    instrument_type: str,
) -> dict[str, Any] | None:
    index_name = NSE_INDEX_FEED_NAMES.get(nse_symbol)
    if index_name is None:
        return None

    params = {"indexType": index_name, **_nse_history_date_params()}
    payload = _request_nse_marketfeed_json(
        NSE_HISTORICAL_INDEX_URL,
        params,
        nse_symbol,
        instrument_type,
    )
    data = payload.get("data")
    rows: list[dict[str, Any]] = []

    if isinstance(data, list):
        rows = [item for item in data if isinstance(item, dict)]
    elif isinstance(data, dict):
        for key in ("indexCloseOnlineRecords", "records", "data"):
            candidate_rows = data.get(key)
            if isinstance(candidate_rows, list):
                rows = [item for item in candidate_rows if isinstance(item, dict)]
                break

    return _latest_nse_history_row(rows)


def _extract_nse_equity_current_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
    intraday = (
        price_info.get("intraDayHighLow")
        if isinstance(price_info.get("intraDayHighLow"), dict)
        else {}
    )

    return {
        "open": _pick_nse_number(price_info, ("open", "openPrice", "dayOpen")),
        "wap": _pick_nse_number(price_info, ("vwap", "VWAP", "averagePrice")),
        "latest_price": _first_present(
            _pick_nse_number(price_info, ("lastPrice", "last", "close")),
            _pick_nse_number(intraday, ("value",)),
        ),
        "today_high": _first_present(
            _pick_nse_number(intraday, ("max",)),
            _pick_nse_number(price_info, ("dayHigh", "high")),
        ),
        "today_low": _first_present(
            _pick_nse_number(intraday, ("min",)),
            _pick_nse_number(price_info, ("dayLow", "low")),
        ),
        "previous_close": _pick_nse_number(
            price_info,
            ("previousClose", "prevClose", "basePrice"),
        ),
    }


def _extract_nse_index_current_snapshot(
    payload: dict[str, Any],
    nse_symbol: str,
    index_name: str | None = None,
) -> dict[str, Any]:
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    data = payload.get("data")
    first_index_row: dict[str, Any] = {}

    target_index_name = (index_name or NSE_INDEX_FEED_NAMES.get(nse_symbol) or nse_symbol).upper()
    fallback_row: dict[str, Any] = {}

    if isinstance(data, list):
        for row in data:
            if not isinstance(row, dict):
                continue

            row_index = str(_first_present(row.get("index"), row.get("indexName"), "")).upper()
            if row_index == target_index_name:
                first_index_row = row
                break
            if not fallback_row and nse_symbol in row_index:
                fallback_row = row

    if not first_index_row:
        first_index_row = fallback_row

    source = metadata or first_index_row

    return {
        "open": _pick_nse_number(source, ("open", "openPrice", "Open")),
        "wap": None,
        "latest_price": _pick_nse_number(
            source,
            ("last", "lastPrice", "Last", "close", "Close"),
        ),
        "today_high": _pick_nse_number(
            source,
            ("high", "dayHigh", "High", "intraDayHigh"),
        ),
        "today_low": _pick_nse_number(
            source,
            ("low", "dayLow", "Low", "intraDayLow"),
        ),
        "previous_close": _pick_nse_number(
            source,
            ("previousClose", "prevClose", "Previous Close"),
        ),
    }


def _fetch_current_ohlcv_fallback(symbol: str) -> dict[str, Any] | None:
    try:
        stock_data = get_stock_data(symbol, "1d", "10d")
    except ValueError:
        return None

    if stock_data.empty:
        return None

    latest = stock_data.sort_index().iloc[-1]
    open_price = _nse_number(latest.get("open"))
    close_price = _nse_number(latest.get("close"))
    high_price = _nse_number(latest.get("high"))
    low_price = _nse_number(latest.get("low"))

    return {
        "open": open_price,
        "wap": None,
        "latest_price": close_price,
        "today_high": high_price,
        "today_low": low_price,
        "previous_close": None,
        "source": "yfinance_fallback",
    }


def _fetch_previous_day_ohlcv_fallback(symbol: str) -> dict[str, Any] | None:
    try:
        stock_data = get_stock_data(symbol, "1d", "10d")
        context = build_fibonacci_ohlcv_context(stock_data)
    except ValueError:
        return None

    previous_day = context.get("previous_day")
    if not isinstance(previous_day, dict):
        return None

    return {
        "date": previous_day.get("date"),
        "high": previous_day.get("high"),
        "low": previous_day.get("low"),
        "close": previous_day.get("close"),
        "source": "yfinance_fallback",
    }



def _round_snapshot_price(value: Any) -> float | None:
    number = _nse_number(value)
    return round(number, 2) if number is not None else None


def _is_bse_marketfeed_symbol(symbol: str) -> bool:
    normalized_symbol = symbol.strip().upper()
    return (
        normalized_symbol in {"SENSEX", "^BSESN"}
        or normalized_symbol.endswith(".BO")
        or normalized_symbol.startswith("BSE:")
    )


def _build_ohlcv_marketfeed_snapshot(symbol: str) -> dict[str, Any]:
    normalized_symbol = symbol.strip().upper()
    current = _fetch_current_ohlcv_fallback(normalized_symbol)
    previous_day = _fetch_previous_day_ohlcv_fallback(normalized_symbol)

    if not current:
        raise ValueError(f"Unable to fetch current OHLCV marketfeed for '{normalized_symbol}'.")
    if not previous_day:
        raise ValueError(f"Unable to fetch previous-day HLC for '{normalized_symbol}'.")

    today_open = current.get("open")
    today_wap = current.get("wap")
    today_open_or_wap = today_wap if today_wap is not None else today_open
    if today_open_or_wap is None:
        today_open_or_wap = current.get("latest_price")
    if today_open_or_wap is None:
        raise ValueError(f"OHLCV fallback did not return today's open/WAP for '{normalized_symbol}'.")

    return {
        "symbol": normalized_symbol,
        "nse_symbol": None,
        "instrument_type": "index" if normalized_symbol in {"SENSEX", "^BSESN"} else "equity",
        "data_source": "yfinance_fallback",
        "current_source": "yfinance_fallback",
        "current_fallback_reason": "NSE marketfeed is unavailable for BSE/SENSEX symbols; using Yahoo Finance OHLCV.",
        "api_endpoint": None,
        "api_params": None,
        "previous_day": previous_day,
        "today": {
            "open": _round_snapshot_price(today_open),
            "wap": _round_snapshot_price(today_wap),
            "open_or_wap": _round_snapshot_price(today_open_or_wap),
            "source": "yfinance_fallback",
            "latest_price": _round_snapshot_price(current.get("latest_price")),
            "high": _round_snapshot_price(current.get("today_high")),
            "low": _round_snapshot_price(current.get("today_low")),
        },
    }

def get_nse_marketfeed_snapshot(symbol: str) -> dict[str, Any]:
    """Fetch current marketfeed data plus previous-day HLC."""
    requested_symbol = symbol.strip().upper()
    if requested_symbol and _is_bse_marketfeed_symbol(requested_symbol):
        return _build_ohlcv_marketfeed_snapshot(requested_symbol)

    normalized_symbol, nse_symbol, instrument_type = _get_nse_symbol(symbol)

    if instrument_type == "index":
        index_name = NSE_INDEX_FEED_NAMES.get(nse_symbol)
        if index_name is None:
            raise ValueError(f"NSE index marketfeed is not configured for '{normalized_symbol}'.")
        current_source = "NSE"
        current_error = None
        try:
            try:
                current_payload = _request_nse_marketfeed_json(
                    NSE_INDEX_MARKETFEED_URL,
                    {"index": index_name},
                    nse_symbol,
                    instrument_type,
                    payload_validator=_has_quote_payload,
                )
            except (requests.RequestException, ValueError):
                current_payload = _request_nse_marketfeed_json(
                    NSE_ALL_INDICES_URL,
                    {},
                    nse_symbol,
                    instrument_type,
                    payload_validator=_has_quote_payload,
                )
            current = _extract_nse_index_current_snapshot(current_payload, nse_symbol, index_name)
        except (requests.RequestException, ValueError) as exc:
            current_error = str(exc)
            current = _fetch_current_ohlcv_fallback(normalized_symbol)
            current_payload = {"_nse_meta": {}}
            current_source = "yfinance_fallback"
            if not current:
                raise
        history_error = None
        try:
            previous_day = _fetch_nse_index_history_snapshot(nse_symbol, instrument_type)
        except (requests.RequestException, ValueError) as exc:
            previous_day = None
            history_error = str(exc)
    else:
        current_source = "NSE"
        current_error = None
        try:
            current_payload = _request_nse_marketfeed_json(
                NSE_QUOTE_EQUITY_URL,
                {"symbol": nse_symbol},
                nse_symbol,
                instrument_type,
                payload_validator=_has_quote_payload,
            )
            current = _extract_nse_equity_current_snapshot(current_payload)
        except (requests.RequestException, ValueError) as exc:
            current_error = str(exc)
            current = _fetch_current_ohlcv_fallback(normalized_symbol)
            current_payload = {"_nse_meta": {}}
            current_source = "yfinance_fallback"
            if not current:
                raise
        history_error = None
        try:
            previous_day = _fetch_nse_equity_history_snapshot(nse_symbol, instrument_type)
        except (requests.RequestException, ValueError) as exc:
            previous_day = None
            history_error = str(exc)

    if not previous_day:
        previous_day = _fetch_previous_day_ohlcv_fallback(normalized_symbol)
        if previous_day and history_error:
            previous_day["fallback_reason"] = history_error[:180]

    if not previous_day:
        raise ValueError(f"Marketfeed did not return previous-day HLC for '{normalized_symbol}'.")

    today_open = current.get("open")
    today_wap = current.get("wap")
    today_open_or_wap = today_wap if today_wap is not None else today_open
    if today_open_or_wap is None:
        raise ValueError(f"NSE marketfeed did not return today's open/WAP for '{normalized_symbol}'.")

    nse_metadata = current_payload.get("_nse_meta", {})

    return {
        "symbol": normalized_symbol,
        "nse_symbol": nse_symbol,
        "instrument_type": instrument_type,
        "data_source": "NSE" if current_source == "NSE" else "yfinance_fallback",
        "current_source": current_source,
        "current_fallback_reason": current_error[:180] if current_error else None,
        "api_endpoint": nse_metadata.get("api_endpoint"),
        "api_params": nse_metadata.get("request_params"),
        "previous_day": previous_day,
        "today": {
            "open": round(today_open, 2) if today_open is not None else None,
            "wap": round(today_wap, 2) if today_wap is not None else None,
            "open_or_wap": round(today_open_or_wap, 2),
            "source": current_source,
            "latest_price": round(current["latest_price"], 2)
            if current.get("latest_price") is not None
            else None,
            "high": round(current["today_high"], 2)
            if current.get("today_high") is not None
            else None,
            "low": round(current["today_low"], 2)
            if current.get("today_low") is not None
            else None,
        },
    }


def _get_nse_section(payload: dict[str, Any], section_name: str) -> dict[str, Any]:
    section = payload.get(section_name)
    return section if isinstance(section, dict) else {}


def _get_nse_option_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    records = _get_nse_section(payload, "records")
    filtered = _get_nse_section(payload, "filtered")
    rows = records.get("data")

    if not isinstance(rows, list) or not rows:
        rows = filtered.get("data")

    if not isinstance(rows, list):
        return []

    return [row for row in rows if isinstance(row, dict)]


def _add_unique_expiry(expiries: list[str], seen: set[str], expiry: object) -> None:
    if not expiry:
        return

    expiry_text = str(expiry)
    if expiry_text not in seen:
        seen.add(expiry_text)
        expiries.append(expiry_text)


def _extract_nse_expiries(payload: dict[str, Any]) -> list[str]:
    records = _get_nse_section(payload, "records")
    expiries: list[str] = []
    seen: set[str] = set()

    for expiry in records.get("expiryDates", []):
        _add_unique_expiry(expiries, seen, expiry)

    for item in _get_nse_option_rows(payload):
        _add_unique_expiry(expiries, seen, item.get("expiryDate"))
        _add_unique_expiry(expiries, seen, item.get("expiryDates"))

        call_data = item.get("CE")
        if isinstance(call_data, dict):
            _add_unique_expiry(expiries, seen, call_data.get("expiryDate"))

        put_data = item.get("PE")
        if isinstance(put_data, dict):
            _add_unique_expiry(expiries, seen, put_data.get("expiryDate"))

    return expiries


def _extract_nse_contract_info_expiries(payload: dict[str, Any]) -> list[str]:
    expiries: list[str] = []
    seen: set[str] = set()

    for expiry in payload.get("expiryDates", []):
        _add_unique_expiry(expiries, seen, expiry)

    return expiries


def _format_nse_empty_payload_error(
    normalized_symbol: str,
    nse_symbol: str,
    instrument_type: str,
    payload: dict[str, Any],
) -> str:
    records = _get_nse_section(payload, "records")
    filtered = _get_nse_section(payload, "filtered")
    records_count = len(records.get("data", [])) if isinstance(records.get("data"), list) else 0
    filtered_count = len(filtered.get("data", [])) if isinstance(filtered.get("data"), list) else 0
    message = payload.get("message") or payload.get("msg") or payload.get("error")
    details = [
        f"NSE option-chain returned no expiries for '{normalized_symbol}' "
        f"(NSE symbol '{nse_symbol}', {instrument_type}).",
        "This usually means NSE returned an empty/blocked payload, or the "
        "symbol is not option-enabled on NSE.",
        "Try option_symbol=NIFTY or option_symbol=BANKNIFTY first, then try a "
        "valid NSE F&O equity symbol such as RELIANCE.NS.",
        f"Payload counts: records.data={records_count}, filtered.data={filtered_count}.",
    ]

    if message:
        details.append(f"NSE message: {message}")

    return " ".join(details)


def _parse_expiry_date(expiry: str) -> datetime | None:
    for date_format in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(expiry.title(), date_format)
        except ValueError:
            continue

    return None


def _select_nse_expiry(expiries: list[str], requested_expiry: str | None) -> str:
    if not expiries:
        raise ValueError("NSE option-chain response did not include expiries")
    if requested_expiry is None:
        return expiries[0]

    requested = requested_expiry.strip()
    if requested in expiries:
        return requested

    requested_date = _parse_expiry_date(requested)
    if requested_date is not None:
        for expiry in expiries:
            expiry_date = _parse_expiry_date(expiry)
            if expiry_date is not None and expiry_date.date() == requested_date.date():
                return expiry

    raise ValueError(
        f"Expiry '{requested_expiry}' is not available. Available expiries: "
        f"{', '.join(expiries)}"
    )


def _nse_expiry_matches(row_expiry: object, selected_expiry: str) -> bool:
    if not row_expiry:
        return False

    row_expiry_text = str(row_expiry)
    if row_expiry_text == selected_expiry:
        return True

    row_expiry_date = _parse_expiry_date(row_expiry_text)
    selected_expiry_date = _parse_expiry_date(selected_expiry)

    return (
        row_expiry_date is not None
        and selected_expiry_date is not None
        and row_expiry_date.date() == selected_expiry_date.date()
    )


def _normalize_nse_option_row(
    option_data: dict[str, Any],
    strike: object,
    expiry: str,
) -> dict[str, Any]:
    row = dict(option_data)
    row["strike"] = _number_or_zero(row.get("strikePrice", strike))
    row["strikePrice"] = row["strike"]
    row["rawExpiryDate"] = row.get("expiryDate")
    row["expiryDate"] = expiry
    row["openInterest"] = _number_or_zero(row.get("openInterest"))
    row["changeinOpenInterest"] = _number_or_zero(row.get("changeinOpenInterest"))
    row["totalTradedVolume"] = _number_or_zero(row.get("totalTradedVolume"))
    row["impliedVolatility"] = _number_or_zero(row.get("impliedVolatility"))
    row["lastPrice"] = _number_or_zero(row.get("lastPrice"))

    return row


def _nse_option_chain_to_dataframes(
    payload: dict[str, Any],
    selected_expiry: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    option_rows = _get_nse_option_rows(payload)
    calls: list[dict[str, Any]] = []
    puts: list[dict[str, Any]] = []

    for item in option_rows:
        if not isinstance(item, dict):
            continue

        strike = item.get("strikePrice")
        call_data = item.get("CE")
        put_data = item.get("PE")
        expiry_candidates = [
            item.get("expiryDate"),
            item.get("expiryDates"),
        ]
        if isinstance(call_data, dict):
            expiry_candidates.append(call_data.get("expiryDate"))
        if isinstance(put_data, dict):
            expiry_candidates.append(put_data.get("expiryDate"))

        if not any(
            _nse_expiry_matches(candidate, selected_expiry)
            for candidate in expiry_candidates
        ):
            continue

        if isinstance(call_data, dict):
            calls.append(_normalize_nse_option_row(call_data, strike, selected_expiry))
        if isinstance(put_data, dict):
            puts.append(_normalize_nse_option_row(put_data, strike, selected_expiry))

    if not calls and not puts:
        raise ValueError(f"No NSE option-chain rows found for expiry '{selected_expiry}'")

    return pd.DataFrame(calls), pd.DataFrame(puts)


def get_stock_data(symbol: str, interval: str, period: str) -> pd.DataFrame:
    """Fetch OHLCV stock data from Yahoo Finance.

    Example:
        get_stock_data("RELIANCE.NS", interval="15m", period="5d")
    """
    normalized_symbol, yahoo_symbol = _get_yahoo_symbol(symbol)

    try:
        data = yf.Ticker(yahoo_symbol).history(
            interval=interval,
            period=period,
            auto_adjust=False,
        )
    except Exception as exc:
        raise ValueError(
            f"Unable to fetch stock data for symbol '{normalized_symbol}'."
        ) from exc

    if data.empty:
        raise ValueError(
            f"No stock data found for symbol '{normalized_symbol}'. "
            "Check the symbol, interval, and period."
        )

    required_columns = ["Open", "High", "Low", "Close", "Volume"]
    missing_columns = [column for column in required_columns if column not in data.columns]
    if missing_columns:
        raise ValueError(
            "Stock data response is missing required columns: "
            f"{', '.join(missing_columns)}"
        )

    stock_data = data.loc[:, required_columns].copy()
    stock_data.columns = ["open", "high", "low", "close", "volume"]
    stock_data = stock_data.dropna(subset=["open", "high", "low", "close"])

    if stock_data.empty:
        raise ValueError(
            f"No usable OHLCV candles found for symbol '{normalized_symbol}'. "
            "Yahoo Finance returned rows without valid open/high/low/close prices."
        )
    return stock_data

def _snapshot_number(value: object, *, integer: bool = False) -> float | int | None:
    if value is None or pd.isna(value):
        return None

    number = float(value)
    if integer:
        return int(number)

    return round(number, 2)


def _snapshot_timestamp(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None

    return pd.Timestamp(value).isoformat()


def build_fibonacci_ohlcv_context(dataframe: pd.DataFrame) -> dict[str, Any]:
    """Build previous-day and current-candle OHLCV values for Fibonacci rules."""
    required_columns = {"open", "high", "low", "close", "volume"}
    missing_columns = sorted(required_columns.difference(dataframe.columns))
    if missing_columns:
        raise ValueError(
            "OHLCV data is missing required columns for Fibonacci context: "
            f"{', '.join(missing_columns)}"
        )

    data = dataframe.loc[:, ["open", "high", "low", "close", "volume"]].copy()
    data = data.dropna(subset=["high", "low"])
    if data.empty:
        raise ValueError("OHLCV data is unavailable for Fibonacci context.")

    data = data.sort_index()
    data["_timestamp"] = pd.to_datetime(data.index, errors="coerce")
    data = data.dropna(subset=["_timestamp"])
    if data.empty:
        raise ValueError("OHLCV timestamps are unavailable for Fibonacci context.")

    data["_session_date"] = data["_timestamp"].dt.date
    session_dates = list(data["_session_date"].drop_duplicates())
    if len(session_dates) < 2:
        raise ValueError(
            "At least two trading sessions are required to calculate previous-day "
            "Fibonacci context."
        )

    today_date = session_dates[-1]
    previous_date = session_dates[-2]
    previous_day = data.loc[data["_session_date"] == previous_date]
    today = data.loc[data["_session_date"] == today_date]
    latest_candle = today.iloc[-1]

    previous_high = _snapshot_number(previous_day["high"].max())
    previous_low = _snapshot_number(previous_day["low"].min())
    previous_close_values = previous_day["close"].dropna()
    previous_close = (
        _snapshot_number(previous_close_values.iloc[-1])
        if not previous_close_values.empty
        else None
    )
    today_high = _snapshot_number(today["high"].max())
    today_low = _snapshot_number(today["low"].min())
    current_high = _snapshot_number(latest_candle["high"])
    current_low = _snapshot_number(latest_candle["low"])

    if previous_high is None or previous_low is None or previous_high <= previous_low:
        raise ValueError("Previous-day high/low are invalid for Fibonacci context.")
    if previous_close is None:
        raise ValueError("Previous-day close is invalid for pivot context.")
    if today_high is None or today_low is None or today_high <= today_low:
        raise ValueError("Today high/low are invalid for Fibonacci context.")
    if current_high is None or current_low is None:
        raise ValueError("Latest candle high/low are unavailable for Fibonacci context.")

    return {
        "previous_day": {
            "date": previous_date.isoformat(),
            "high": previous_high,
            "low": previous_low,
            "close": previous_close,
        },
        "today": {
            "date": today_date.isoformat(),
            "high": today_high,
            "low": today_low,
            "latest_candle_time": _snapshot_timestamp(latest_candle["_timestamp"]),
            "current_high": current_high,
            "current_low": current_low,
            "open": _snapshot_number(latest_candle["open"]),
            "close": _snapshot_number(latest_candle["close"]),
            "volume": _snapshot_number(latest_candle["volume"], integer=True),
        },
        "swing_high": previous_high,
        "swing_low": previous_low,
        "today_high": today_high,
        "today_low": today_low,
        "current_high": current_high,
        "current_low": current_low,
    }


def attach_fibonacci_ohlcv_context(dataframe: pd.DataFrame) -> dict[str, Any]:
    context = build_fibonacci_ohlcv_context(dataframe)
    dataframe.attrs[FIBONACCI_OHLCV_CONTEXT_ATTR] = context
    return context


def _get_nested_value(data: dict[str, Any], *path: str) -> Any:
    current: Any = data

    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)

    return current


def _first_present(*values: Any) -> Any:
    return next(
        (
            value
            for value in values
            if value is not None and not (isinstance(value, str) and not value.strip())
        ),
        None,
    )


def _normalize_yfinance_news_item(item: dict[str, Any]) -> dict[str, Any]:
    content = item.get("content") if isinstance(item.get("content"), dict) else {}

    return {
        "title": _first_present(item.get("title"), content.get("title")),
        "publisher": _first_present(
            item.get("publisher"),
            _get_nested_value(content, "provider", "displayName"),
            content.get("providerDisplayName"),
        ),
        "link": _first_present(
            item.get("link"),
            _get_nested_value(content, "clickThroughUrl", "url"),
            _get_nested_value(content, "canonicalUrl", "url"),
        ),
        "providerPublishTime": _first_present(
            item.get("providerPublishTime"),
            item.get("pubDate"),
            content.get("pubDate"),
            content.get("displayTime"),
        ),
    }


def get_stock_news(symbol: str, limit: int = 10) -> list[dict[str, Any]]:
    """Fetch latest Yahoo Finance news articles using yfinance Ticker.news."""
    normalized_symbol, yahoo_symbol = _get_yahoo_symbol(symbol)

    try:
        news_items = yf.Ticker(yahoo_symbol).news
    except Exception as exc:
        raise ValueError(
            f"Unable to fetch yfinance news for symbol '{normalized_symbol}'."
        ) from exc

    if not isinstance(news_items, list):
        raise ValueError(
            f"yfinance news response for symbol '{normalized_symbol}' was invalid."
        )

    return [
        _normalize_yfinance_news_item(item)
        for item in news_items[:limit]
        if isinstance(item, dict)
    ]


def _normalize_news_token(value: str) -> str:
    return "".join(character for character in value.upper() if character.isalnum())


def _article_search_text(article: dict[str, Any]) -> str:
    return " ".join(
        str(article.get(field) or "")
        for field in ("headline", "summary", "source", "category", "related")
    ).upper()


def _article_related_symbols(article: dict[str, Any]) -> set[str]:
    related_symbols = str(article.get("related") or "").upper()

    return {
        symbol.strip()
        for symbol in related_symbols.replace(";", ",").split(",")
        if symbol.strip()
    }


def _ticker_filter_values(ticker: str) -> set[str]:
    normalized_ticker = ticker.strip().upper()
    if not normalized_ticker:
        return set()

    values = {normalized_ticker}
    ticker_without_exchange = normalized_ticker
    for suffix in (".NS", ".BO"):
        if ticker_without_exchange.endswith(suffix):
            ticker_without_exchange = ticker_without_exchange[: -len(suffix)]
            values.add(ticker_without_exchange)

    for symbol_info in SYMBOLS:
        symbol = str(symbol_info["symbol"]).upper()
        symbol_base = symbol.removesuffix(".NS").removesuffix(".BO")
        aliases = {str(alias).upper() for alias in symbol_info.get("aliases", [])}
        candidates = {symbol, symbol_base, *aliases}

        if normalized_ticker in candidates or ticker_without_exchange in candidates:
            values.update(candidates)
            values.add(str(symbol_info["name"]).upper())

    return {value for value in values if value}


def _article_matches_ticker(article: dict[str, Any], ticker: str) -> bool:
    ticker_values = _ticker_filter_values(ticker)
    if not ticker_values:
        return True

    related_set = _article_related_symbols(article)
    if related_set & ticker_values:
        return True

    searchable_text = _article_search_text(article)
    normalized_search_text = _normalize_news_token(searchable_text)

    return any(
        ticker_value in searchable_text
        or _normalize_news_token(ticker_value) in normalized_search_text
        for ticker_value in ticker_values
    )


def _indian_market_score(article: dict[str, Any]) -> int:
    searchable_text = _article_search_text(article)
    normalized_search_text = _normalize_news_token(searchable_text)
    related_symbols = _article_related_symbols(article)
    score = 0

    for keyword in INDIAN_MARKET_KEYWORDS:
        if keyword in searchable_text:
            score += 8

    for symbol_info in SYMBOLS:
        symbol = str(symbol_info["symbol"]).upper()
        symbol_base = symbol.removesuffix(".NS").removesuffix(".BO")
        aliases = {str(alias).upper() for alias in symbol_info.get("aliases", [])}
        candidates = {symbol, symbol_base, *aliases}

        if related_symbols & candidates:
            score += 12

        searchable_values = {
            symbol_base,
            str(symbol_info["name"]).upper(),
            *aliases,
        }
        if any(
            _normalize_news_token(value) in normalized_search_text
            for value in searchable_values
            if value
        ):
            score += 4

    return score


def _prioritize_indian_market_news(
    articles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return sorted(
        articles,
        key=lambda article: (
            -_indian_market_score(article),
            -int(article.get("datetime") or 0),
        ),
    )


def get_finnhub_market_news(
    category: str = "general",
    ticker: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch latest market headlines from Finnhub."""
    api_key = os.getenv("FINNHUB_API_KEY")
    if not api_key:
        raise RuntimeError("FINNHUB_API_KEY environment variable is not set")

    normalized_category = category.strip().lower() or "general"
    response = requests.get(
        FINNHUB_NEWS_URL,
        params={
            "category": normalized_category,
            "token": api_key,
        },
        timeout=20,
    )
    response.raise_for_status()

    payload = response.json()
    if not isinstance(payload, list):
        provider_error = (
            payload.get("error")
            if isinstance(payload, dict) and isinstance(payload.get("error"), str)
            else "unexpected response shape"
        )
        raise ValueError(f"Finnhub news response was invalid: {provider_error}")

    if ticker and ticker.strip():
        return _prioritize_indian_market_news(
            [
                article
                for article in payload
                if isinstance(article, dict) and _article_matches_ticker(article, ticker)
            ]
        )

    return _prioritize_indian_market_news(
        [
            article
            for article in payload
            if isinstance(article, dict)
        ]
    )


def _number_or_zero(value: object) -> float:
    if pd.isna(value):
        return 0.0

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _sum_open_interest(options: pd.DataFrame) -> float:
    if "openInterest" not in options.columns:
        return 0.0

    return float(options["openInterest"].fillna(0).sum())


def _strike_oi_map(options: pd.DataFrame) -> dict[float, float]:
    if "strike" not in options.columns or "openInterest" not in options.columns:
        return {}

    return {
        float(row["strike"]): _number_or_zero(row["openInterest"])
        for row in options.loc[:, ["strike", "openInterest"]].to_dict(
            orient="records"
        )
    }


def _combined_open_interest(
    calls: pd.DataFrame, puts: pd.DataFrame
) -> list[dict[str, float]]:
    call_oi_by_strike = _strike_oi_map(calls)
    put_oi_by_strike = _strike_oi_map(puts)
    strikes = sorted(set(call_oi_by_strike) | set(put_oi_by_strike))

    return [
        {
            "strike": strike,
            "call_oi": call_oi_by_strike.get(strike, 0.0),
            "put_oi": put_oi_by_strike.get(strike, 0.0),
            "combined_oi": call_oi_by_strike.get(strike, 0.0)
            + put_oi_by_strike.get(strike, 0.0),
        }
        for strike in strikes
    ]


def _max_oi_strike(options: pd.DataFrame) -> dict[str, float] | None:
    if "strike" not in options.columns or "openInterest" not in options.columns:
        return None

    rows = options.loc[:, ["strike", "openInterest"]].to_dict(orient="records")
    if not rows:
        return None

    max_row = max(rows, key=lambda row: _number_or_zero(row["openInterest"]))

    return {
        "strike": float(max_row["strike"]),
        "open_interest": _number_or_zero(max_row["openInterest"]),
    }


def _calculate_oi_changes(
    snapshot_key: str, calls: pd.DataFrame, puts: pd.DataFrame
) -> dict[str, Any]:
    current_snapshot = {
        "calls": _strike_oi_map(calls),
        "puts": _strike_oi_map(puts),
    }
    previous_snapshot = _OPTION_OI_SNAPSHOTS.get(snapshot_key)
    _OPTION_OI_SNAPSHOTS[snapshot_key] = current_snapshot

    if previous_snapshot is None:
        return {
            "has_previous_snapshot": False,
            "call_oi_change": None,
            "put_oi_change": None,
            "net_oi_change": None,
            "sentiment": "NEUTRAL",
            "by_strike": [],
        }

    strikes = sorted(
        set(current_snapshot["calls"])
        | set(current_snapshot["puts"])
        | set(previous_snapshot["calls"])
        | set(previous_snapshot["puts"])
    )
    by_strike = []

    for strike in strikes:
        call_change = current_snapshot["calls"].get(strike, 0.0) - previous_snapshot[
            "calls"
        ].get(strike, 0.0)
        put_change = current_snapshot["puts"].get(strike, 0.0) - previous_snapshot[
            "puts"
        ].get(strike, 0.0)
        by_strike.append(
            {
                "strike": strike,
                "call_oi_change": call_change,
                "put_oi_change": put_change,
                "net_oi_change": put_change - call_change,
            }
        )

    call_oi_change = sum(item["call_oi_change"] for item in by_strike)
    put_oi_change = sum(item["put_oi_change"] for item in by_strike)
    net_oi_change = put_oi_change - call_oi_change

    if put_oi_change > call_oi_change:
        sentiment = "BULLISH"
    elif call_oi_change > put_oi_change:
        sentiment = "BEARISH"
    else:
        sentiment = "NEUTRAL"

    return {
        "has_previous_snapshot": True,
        "call_oi_change": call_oi_change,
        "put_oi_change": put_oi_change,
        "net_oi_change": net_oi_change,
        "sentiment": sentiment,
        "by_strike": by_strike,
    }


def _change_at_strike(
    oi_change: dict[str, Any], strike: float | None, change_key: str
) -> float | None:
    if strike is None or not oi_change["has_previous_snapshot"]:
        return None

    for item in oi_change["by_strike"]:
        if float(item["strike"]) == strike:
            return float(item[change_key])

    return None


def _get_pcr_bias(pcr: float | None) -> str:
    if pcr is None:
        return "NEUTRAL"
    if pcr > 1:
        return "BULLISH"
    if pcr < 0.7:
        return "BEARISH"

    return "NEUTRAL"


def market_mood(pcr: float | None) -> str:
    if pcr is None:
        return "Neutral"
    if pcr > 1:
        return "Bullish"
    if pcr < 0.7:
        return "Bearish"

    return "Neutral"


def generate_option_strategy_signal(
    pcr: float | None, mood: dict[str, Any]
) -> dict[str, Any]:
    pcr_mood = market_mood(pcr)
    detailed_mood = str(mood["mood"])

    if detailed_mood in {"RANGE_BOUND", "NEUTRAL"}:
        strategy_bias = "Neutral"
        strategies = ["Iron Condor", "Short Straddle", "Short Strangle"]
        reason = "Market mood is neutral or range-bound."
    elif detailed_mood in {"BULLISH", "BULLISH_CAPPED"} or pcr_mood == "Bullish":
        strategy_bias = "Bullish"
        strategies = ["Buy Call", "Bull Call Spread"]
        reason = "PCR indicates bullish bias."
        if mood.get("resistance_capped"):
            strategies = ["Bull Call Spread", "Call Debit Spread"]
            reason = "Bullish bias is present, but rising call OI suggests capped upside."
    elif detailed_mood in {"BEARISH", "BEARISH_SUPPORTED"} or pcr_mood == "Bearish":
        strategy_bias = "Bearish"
        strategies = ["Buy Put", "Bear Put Spread"]
        reason = "PCR indicates bearish bias."
        if mood.get("support_held"):
            strategies = ["Bear Put Spread", "Put Debit Spread"]
            reason = "Bearish bias is present, but rising put OI suggests downside support."
    else:
        strategy_bias = "Neutral"
        strategies = ["Iron Condor", "Short Straddle", "Short Strangle"]
        reason = "PCR is near neutral."

    return {
        "bias": strategy_bias,
        "strategies": strategies,
        "reason": reason,
        "risk_note": (
            "Educational signal only. Check liquidity, volatility, expiry, "
            "and risk before placing any trade."
        ),
    }


def _build_market_mood(
    pcr: float | None,
    max_call_oi: dict[str, float] | None,
    max_put_oi: dict[str, float] | None,
    oi_change: dict[str, Any],
) -> dict[str, Any]:
    resistance = max_call_oi
    support = max_put_oi
    resistance_strike = resistance["strike"] if resistance is not None else None
    support_strike = support["strike"] if support is not None else None
    call_change_at_resistance = _change_at_strike(
        oi_change, resistance_strike, "call_oi_change"
    )
    put_change_at_support = _change_at_strike(
        oi_change, support_strike, "put_oi_change"
    )
    resistance_capped = (
        call_change_at_resistance is not None and call_change_at_resistance > 0
    )
    support_held = put_change_at_support is not None and put_change_at_support > 0
    pcr_bias = _get_pcr_bias(pcr)

    observations = [f"PCR bias is {pcr_bias.lower()}."]
    if resistance_capped:
        observations.append(
            f"Rising call OI at {resistance_strike:g} suggests upside may be capped."
        )
    if support_held:
        observations.append(
            f"Rising put OI at {support_strike:g} suggests downside support."
        )
    if not oi_change["has_previous_snapshot"]:
        observations.append(
            "Need one more option-chain snapshot to evaluate rising OI."
        )

    if resistance_capped and support_held:
        mood = "RANGE_BOUND"
    elif resistance_capped and pcr_bias == "BULLISH":
        mood = "BULLISH_CAPPED"
    elif support_held and pcr_bias == "BEARISH":
        mood = "BEARISH_SUPPORTED"
    elif pcr_bias == "BULLISH" or support_held:
        mood = "BULLISH"
    elif pcr_bias == "BEARISH" or resistance_capped:
        mood = "BEARISH"
    else:
        mood = "NEUTRAL"

    return {
        "mood": mood,
        "pcr_bias": pcr_bias,
        "support": support,
        "resistance": resistance,
        "call_oi_change_at_resistance": call_change_at_resistance,
        "put_oi_change_at_support": put_change_at_support,
        "resistance_capped": resistance_capped,
        "support_held": support_held,
        "summary": " ".join(observations),
    }


def calculate_option_oi_metrics(
    symbol: str, source_symbol: str, expiry: str, calls: pd.DataFrame, puts: pd.DataFrame
) -> dict[str, Any]:
    total_call_oi = _sum_open_interest(calls)
    total_put_oi = _sum_open_interest(puts)
    pcr = total_put_oi / total_call_oi if total_call_oi > 0 else None
    combined_oi = _combined_open_interest(calls, puts)
    max_pain_row = max(
        combined_oi,
        key=lambda item: item["combined_oi"],
        default=None,
    )

    pcr_bias = _get_pcr_bias(pcr)
    max_call_oi = _max_oi_strike(calls)
    max_put_oi = _max_oi_strike(puts)
    intraday_oi_change = _calculate_oi_changes(
        f"{source_symbol}:{expiry}", calls, puts
    )
    market_mood = _build_market_mood(
        pcr,
        max_call_oi,
        max_put_oi,
        intraday_oi_change,
    )
    strategy_signal = generate_option_strategy_signal(pcr, market_mood)

    return {
        "total_call_oi": total_call_oi,
        "total_put_oi": total_put_oi,
        "pcr": round(pcr, 4) if pcr is not None else None,
        "pcr_sentiment": pcr_bias,
        "market_mood": market_mood,
        "strategy_signal": strategy_signal,
        "max_call_oi": max_call_oi,
        "max_put_oi": max_put_oi,
        "max_pain": max_pain_row,
        "combined_oi_by_strike": combined_oi,
        "intraday_oi_change": intraday_oi_change,
        "tracking_note": (
            "Intraday OI change is calculated from the previous API snapshot "
            "held in this backend process."
        ),
    }


def get_option_chain(symbol: str, expiry: str | None = None) -> dict[str, Any]:
    """Fetch option expiries and option chain data from NSE."""
    normalized_symbol, nse_symbol, instrument_type = _get_nse_symbol(symbol)

    try:
        contract_info = _fetch_nse_contract_info_json(nse_symbol, instrument_type)
        expiries = _extract_nse_contract_info_expiries(contract_info)
        if not expiries:
            raise ValueError(
                "NSE contract-info response did not include expiries for "
                f"'{normalized_symbol}' (NSE symbol '{nse_symbol}', "
                f"{instrument_type}). NSE may have returned an empty/blocked "
                "payload, or the symbol is not option-enabled."
            )
        selected_expiry = _select_nse_expiry(expiries, expiry)
        payload = _fetch_nse_option_chain_json(
            nse_symbol,
            instrument_type,
            selected_expiry,
        )
    except requests.RequestException as exc:
        raise ValueError(
            f"Unable to fetch NSE option chain for symbol '{normalized_symbol}'."
        ) from exc

    payload_expiries = _extract_nse_expiries(payload)
    if payload_expiries:
        expiries = [
            expiry_value
            for expiry_value in expiries
            if any(
                _nse_expiry_matches(payload_expiry, expiry_value)
                for payload_expiry in payload_expiries
            )
        ] or expiries

    if not expiries:
        raise ValueError(
            _format_nse_empty_payload_error(
                normalized_symbol,
                nse_symbol,
                instrument_type,
                payload,
            )
        )

    calls, puts = _nse_option_chain_to_dataframes(payload, selected_expiry)
    nse_metadata = payload.get("_nse_meta", {})

    return {
        "symbol": normalized_symbol,
        "data_source": "NSE",
        "api_endpoint": nse_metadata.get(
            "api_endpoint",
            NSE_OPTION_CHAIN_V3_URL,
        ),
        "api_params": nse_metadata.get("request_params"),
        "nse_symbol": nse_symbol,
        "instrument_type": instrument_type,
        "expiry": selected_expiry,
        "expiries": expiries,
        "calls": calls,
        "puts": puts,
        "oi_metrics": calculate_option_oi_metrics(
            normalized_symbol,
            nse_symbol,
            selected_expiry,
            calls,
            puts,
        ),
    }


class DataService:
    def get_sample_snapshot(self) -> MarketSnapshot:
        return MarketSnapshot(
            symbol="AAPL",
            price=198.25,
            volume=1_250_000,
            timestamp=datetime.now(timezone.utc),
        )

    def get_stock_data(self, symbol: str, interval: str, period: str) -> pd.DataFrame:
        return get_stock_data(symbol, interval, period)

    def build_fibonacci_ohlcv_context(
        self, dataframe: pd.DataFrame
    ) -> dict[str, Any]:
        return attach_fibonacci_ohlcv_context(dataframe)

    def get_stock_news(self, symbol: str, limit: int = 10) -> list[dict[str, Any]]:
        return get_stock_news(symbol, limit)

    def get_finnhub_market_news(
        self,
        category: str = "general",
        ticker: str | None = None,
    ) -> list[dict[str, Any]]:
        return get_finnhub_market_news(category, ticker)

    def get_option_chain(
        self, symbol: str, expiry: str | None = None
    ) -> dict[str, Any]:
        return get_option_chain(symbol, expiry)

    def get_nse_marketfeed_snapshot(self, symbol: str) -> dict[str, Any]:
        return get_nse_marketfeed_snapshot(symbol)

