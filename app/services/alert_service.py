from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from fastapi import WebSocket

from app.database import get_connection
from app.services.data_service import get_stock_data
from app.services.mail_service import (
    GmailConfigurationError,
    GmailSendError,
    send_gmail_message,
)

ALERT_DIRECTIONS = {"above", "below"}
ALERT_STATUSES = {"active", "triggered"}
DEFAULT_ALERT_CHECK_INTERVAL_SECONDS = 30


def _frontend_base_url() -> str:
    for env_name in ("FRONTEND_BASE_URL", "WEB_APP_BASE_URL", "NEXT_PUBLIC_APP_URL"):
        value = os.getenv(env_name, "").strip()
        if value:
            return value.rstrip("/")

    azure_hostname = os.getenv("WEBSITE_HOSTNAME", "").strip()
    if azure_hostname:
        web_hostname = azure_hostname.replace("-api-", "-web-")
        return f"https://{web_hostname}".rstrip("/")

    return "http://localhost:3000"


def _frontend_symbol_url(path: str, symbol: str) -> str:
    return f"{_frontend_base_url()}{path}?{urlencode({'symbol': symbol})}"

def _clean_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper()
    if not cleaned:
        raise ValueError("symbol must not be empty")
    return cleaned


def _clean_direction(direction: str) -> str:
    cleaned = direction.strip().lower()
    if cleaned not in ALERT_DIRECTIONS:
        raise ValueError("direction must be 'above' or 'below'")
    return cleaned


def _row_to_alert(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "symbol": row["symbol"],
        "alert_price": float(row["alert_price"]),
        "direction": row["direction"],
        "status": row["status"],
        "user_id": (
            int(row["user_id"])
            if "user_id" in row.keys() and row["user_id"] is not None
            else None
        ),
    }


def create_alert(
    symbol: str,
    alert_price: float,
    direction: str,
    user_id: int | None = None,
) -> dict[str, Any]:
    cleaned_symbol = _clean_symbol(symbol)
    cleaned_direction = _clean_direction(direction)
    price = float(alert_price)
    if price <= 0:
        raise ValueError("alert_price must be greater than 0")

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO alerts (symbol, user_id, alert_price, direction, status)
            VALUES (?, ?, ?, ?, 'active')
            """,
            (cleaned_symbol, user_id, price, cleaned_direction),
        )
        row = connection.execute(
            "SELECT id, symbol, user_id, alert_price, direction, status FROM alerts WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()

    return _row_to_alert(row)


def list_alerts(
    symbols: list[str] | None = None,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    params: list[Any] = []
    where_parts: list[str] = []
    where_clause = ""
    if symbols:
        cleaned_symbols = [_clean_symbol(symbol) for symbol in symbols if symbol.strip()]
        if cleaned_symbols:
            placeholders = ", ".join("?" for _ in cleaned_symbols)
            where_parts.append(f"symbol IN ({placeholders})")
            params.extend(cleaned_symbols)

    if user_id is not None:
        where_parts.append("user_id = ?")
        params.append(int(user_id))

    if where_parts:
        where_clause = "WHERE " + " AND ".join(where_parts)

    with get_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT id, symbol, user_id, alert_price, direction, status
            FROM alerts
            {where_clause}
            ORDER BY id DESC
            """,
            params,
        ).fetchall()

    return [_row_to_alert(row) for row in rows]


def delete_alert(alert_id: int, user_id: int | None = None) -> bool:
    with get_connection() as connection:
        if user_id is None:
            cursor = connection.execute(
                "DELETE FROM alerts WHERE id = ?",
                (int(alert_id),),
            )
        else:
            cursor = connection.execute(
                "DELETE FROM alerts WHERE id = ? AND user_id = ?",
                (int(alert_id), int(user_id)),
            )

    return cursor.rowcount > 0

def active_alerts_by_symbol(
    symbols: list[str],
    user_id: int | None = None,
) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = {}
    for alert in list_alerts(symbols, user_id=user_id):
        symbol_summary = summary.setdefault(
            alert["symbol"],
            {"active": 0, "triggered": 0},
        )
        if alert["status"] in ALERT_STATUSES:
            symbol_summary[alert["status"]] += 1

    return summary


def fetch_price(symbol: str) -> float:
    cleaned_symbol = _clean_symbol(symbol)
    data = get_stock_data(cleaned_symbol, "1d", "5d")
    if data.empty:
        raise ValueError(f"No market price found for {cleaned_symbol}")

    latest = data.sort_index().iloc[-1]
    close = latest.get("close")
    if close is None:
        raise ValueError(f"Latest close price is unavailable for {cleaned_symbol}")

    return round(float(close), 2)


def _alert_triggered(cmp: float, alert_price: float, direction: str) -> bool:
    if direction == "above":
        return cmp >= alert_price
    if direction == "below":
        return cmp <= alert_price
    return False



def _alert_email_destination(alert: dict[str, Any]) -> str | None:
    user_id = alert.get("user_id")
    if user_id is None:
        return None

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT email, alert_email, alert_send_email
            FROM users
            WHERE id = ?
            """,
            (int(user_id),),
        ).fetchone()

    if row is None or not bool(row["alert_send_email"]):
        return None

    recipient = (row["alert_email"] or row["email"] or "").strip()
    return recipient or None


def _alert_email_body(alert: dict[str, Any], cmp: float) -> str:
    triggered_at = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    direction_text = "above" if alert["direction"] == "above" else "below"
    symbol = str(alert["symbol"])
    marketwatch_url = _frontend_symbol_url("/marketwatch", symbol)
    elliott_url = _frontend_symbol_url("/advanced-elliott", symbol)
    return "\n".join(
        [
            "TradingBox price alert triggered.",
            "",
            f"Symbol: {symbol}",
            f"Current price: {cmp:.2f}",
            f"Alert condition: price {direction_text} {float(alert['alert_price']):.2f}",
            f"Triggered at: {triggered_at}",
            "",
            "Open these links to review before trading:",
            f"MarketWatch: {marketwatch_url}",
            f"Advanced Elliott Wave: {elliott_url}",
        ]
    )


def _send_alert_email(alert: dict[str, Any], cmp: float) -> dict[str, Any]:
    recipient = _alert_email_destination(alert)
    if recipient is None:
        return {"sent": False, "reason": "No configured email destination."}

    subject = f"TradingBox Alert: {alert['symbol']} hit {cmp:.2f}"
    try:
        send_gmail_message(
            recipient=recipient,
            subject=subject,
            body=_alert_email_body(alert, cmp),
        )
    except (GmailConfigurationError, GmailSendError) as exc:
        return {"sent": False, "recipient": recipient, "error": str(exc)}

    return {"sent": True, "recipient": recipient}


def _notification_payload(alert: dict[str, Any], cmp: float) -> dict[str, Any]:
    return {
        "id": alert["id"],
        "symbol": alert["symbol"],
        "cmp": cmp,
        "alert_price": alert["alert_price"],
        "direction": alert["direction"],
        "status": "triggered",
        "message": "CMP reached target",
    }


def check_active_alerts() -> list[dict[str, Any]]:
    active_alerts = [alert for alert in list_alerts() if alert["status"] == "active"]
    notifications: list[dict[str, Any]] = []
    price_cache: dict[str, float] = {}

    for alert in active_alerts:
        symbol = alert["symbol"]
        try:
            if symbol not in price_cache:
                price_cache[symbol] = fetch_price(symbol)
            cmp = price_cache[symbol]
        except Exception:
            continue

        if not _alert_triggered(cmp, alert["alert_price"], alert["direction"]):
            continue

        with get_connection() as connection:
            connection.execute(
                "UPDATE alerts SET status = 'triggered' WHERE id = ? AND status = 'active'",
                (alert["id"],),
            )
        notification = _notification_payload(alert, cmp)
        notification["email_notification"] = _send_alert_email(alert, cmp)
        notifications.append(notification)

    return notifications


def _alert_check_interval_seconds() -> int:
    raw_value = os.getenv(
        "ALERT_CHECK_INTERVAL_SECONDS",
        str(DEFAULT_ALERT_CHECK_INTERVAL_SECONDS),
    ).strip()
    try:
        interval = int(raw_value)
    except ValueError:
        return DEFAULT_ALERT_CHECK_INTERVAL_SECONDS

    return max(interval, 5)


class AlertConnectionManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            connections = list(self._connections)

        stale_connections: list[WebSocket] = []
        for websocket in connections:
            try:
                await websocket.send_json(payload)
            except Exception:
                stale_connections.append(websocket)

        if stale_connections:
            async with self._lock:
                for websocket in stale_connections:
                    self._connections.discard(websocket)


alert_manager = AlertConnectionManager()


async def run_alert_checker() -> None:
    interval_seconds = _alert_check_interval_seconds()
    while True:
        notifications = await asyncio.to_thread(check_active_alerts)
        for notification in notifications:
            await alert_manager.broadcast(notification)
        await asyncio.sleep(interval_seconds)