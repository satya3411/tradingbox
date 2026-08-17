import asyncio
import os
import sqlite3
from collections.abc import Callable
from datetime import datetime, time, timedelta, timezone
from typing import TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.database import get_connection


CREDITS_RESET_TIMEZONE = os.getenv("CREDITS_RESET_TIMEZONE", "Asia/Kolkata")
FREE_DAILY_CREDITS = int(os.getenv("FREE_DAILY_CREDITS", "10"))
CREDIT_PRICE_INR = int(os.getenv("CREDIT_PRICE_INR", "1"))
DEFAULT_CREDIT_USER_ID = os.getenv("DEFAULT_CREDIT_USER_ID", "demo-user")
PAYMENT_PROVIDER = os.getenv("PAYMENT_PROVIDER", "manual")
PAYMENT_CHECKOUT_URL = os.getenv("PAYMENT_CHECKOUT_URL", "")

T = TypeVar("T")


def _reset_timezone():
    try:
        return ZoneInfo(CREDITS_RESET_TIMEZONE)
    except ZoneInfoNotFoundError:
        if CREDITS_RESET_TIMEZONE in {"Asia/Kolkata", "Asia/Calcutta"}:
            return timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
        return timezone.utc


def _now() -> datetime:
    return datetime.now(_reset_timezone())


def _midnight_for(value: datetime) -> datetime:
    local_value = value.astimezone(_reset_timezone())
    return datetime.combine(local_value.date(), time.min, tzinfo=_reset_timezone())


def _next_midnight(value: datetime) -> datetime:
    return _midnight_for(value) + timedelta(days=1)


def get_current_reset_date(now: datetime | None = None) -> str:
    current_time = now or _now()
    return current_time.astimezone(_reset_timezone()).date().isoformat()


def reset_expired_user_credits(now: datetime | None = None) -> int:
    current_time = now or _now()
    today_midnight = _midnight_for(current_time)
    today_date = get_current_reset_date(current_time)

    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE UserCredits
            SET credits_used = 0,
                last_reset = ?
            WHERE substr(last_reset, 1, 10) != ?
            """,
            (today_midnight.isoformat(), today_date),
        )
        return cursor.rowcount


def normalize_user_id(user_id: str | None) -> str:
    normalized_user_id = (user_id or DEFAULT_CREDIT_USER_ID).strip()
    if not normalized_user_id:
        raise ValueError("user_id is required")

    return normalized_user_id


def get_or_create_user_credits(user_id: str) -> dict[str, object]:
    reset_expired_user_credits()
    reset_at = _midnight_for(_now()).isoformat()
    normalized_user_id = normalize_user_id(user_id)

    with get_connection() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO UserCredits (user_id, credits_used, last_reset, paid_credits)
            VALUES (?, 0, ?, 0)
            """,
            (normalized_user_id, reset_at),
        )
        row = connection.execute(
            """
            SELECT user_id, credits_used, last_reset, paid_credits
            FROM UserCredits
            WHERE user_id = ?
            """,
            (normalized_user_id,),
        ).fetchone()

    return {
        "user_id": row["user_id"],
        "credits_used": row["credits_used"],
        "last_reset": row["last_reset"],
        "paid_credits": row["paid_credits"],
    }


def _build_credit_summary(row: dict[str, object]) -> dict[str, object]:
    credits_used = int(row["credits_used"])
    paid_credits = int(row.get("paid_credits", 0))
    chargeable_credits_today = max(0, credits_used - FREE_DAILY_CREDITS)

    return {
        "user_id": row["user_id"],
        "credits_used": credits_used,
        "credits_used_today": credits_used,
        "free_daily_credits": FREE_DAILY_CREDITS,
        "free_limit": FREE_DAILY_CREDITS,
        "remaining_free_credits": max(0, FREE_DAILY_CREDITS - credits_used),
        "paid_credits": paid_credits,
        "purchased_credits": paid_credits,
        "available_paid_credits": paid_credits,
        "chargeable_credits_today": chargeable_credits_today,
        "amount_due": chargeable_credits_today * CREDIT_PRICE_INR,
        "currency": "INR",
        "last_reset": row["last_reset"],
    }


def get_credit_balance(user_id: str) -> dict[str, object]:
    return _build_credit_summary(get_or_create_user_credits(user_id))


def add_paid_credits(user_id: str, credits: int) -> dict[str, object]:
    if credits < 1:
        raise ValueError("credits must be greater than zero")

    normalized_user_id = normalize_user_id(user_id)
    get_or_create_user_credits(normalized_user_id)

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE UserCredits
            SET paid_credits = paid_credits + ?
            WHERE user_id = ?
            """,
            (credits, normalized_user_id),
        )
        row = connection.execute(
            """
            SELECT user_id, credits_used, last_reset, paid_credits
            FROM UserCredits
            WHERE user_id = ?
            """,
            (normalized_user_id,),
        ).fetchone()

    return _build_credit_summary(
        {
            "user_id": row["user_id"],
            "credits_used": row["credits_used"],
            "last_reset": row["last_reset"],
            "paid_credits": row["paid_credits"],
        }
    )


add_purchased_credits = add_paid_credits


def reserve_payment_event(provider: str, event_id: str) -> bool:
    normalized_provider = provider.strip().lower()
    normalized_event_id = event_id.strip()

    if not normalized_provider:
        raise ValueError("provider is required")
    if not normalized_event_id:
        raise ValueError("event_id is required")

    try:
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO PaymentEvents (provider, event_id, created_at)
                VALUES (?, ?, ?)
                """,
                (normalized_provider, normalized_event_id, _now().isoformat()),
            )
    except sqlite3.IntegrityError:
        return False

    return True

def charge_user(user_id: str, amount: int) -> dict[str, object]:
    return {
        "status": "placeholder",
        "user_id": user_id,
        "amount": amount,
        "currency": "INR",
        "message": "Payment gateway integration pending.",
    }


def _prepare_charge(user_id: str, credits: int) -> tuple[int, dict[str, object], int]:
    current = get_credit_balance(user_id)
    credits_used_before = int(current["credits_used"])
    paid_credit_balance = int(current.get("paid_credits", 0))

    free_credits_remaining = max(0, FREE_DAILY_CREDITS - credits_used_before)
    credits_after_free_limit = max(0, credits - free_credits_remaining)
    paid_credits_to_consume = min(credits_after_free_limit, paid_credit_balance)
    credits_to_charge = credits_after_free_limit - paid_credits_to_consume
    charge_amount = credits_to_charge * CREDIT_PRICE_INR

    if charge_amount <= 0:
        return 0, {
            "status": "not_required",
            "user_id": user_id,
            "amount": 0,
            "currency": "INR",
            "paid_credits_consumed": paid_credits_to_consume,
            "message": (
                "Credit usage is covered by paid credits."
                if paid_credits_to_consume > 0
                else "Credit usage is within the daily free limit."
            ),
        }, paid_credits_to_consume

    charge_result = charge_user(user_id, charge_amount)
    return charge_amount, {
        **charge_result,
        "paid_credits_consumed": paid_credits_to_consume,
    }, paid_credits_to_consume


def record_credit_usage(
    user_id: str,
    credits: int = 1,
    paid_credits_to_consume: int = 0,
) -> dict[str, object]:
    if credits < 1:
        raise ValueError("credits must be greater than zero")
    if paid_credits_to_consume < 0:
        raise ValueError("paid_credits_to_consume cannot be negative")

    current = get_or_create_user_credits(user_id)

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE UserCredits
            SET credits_used = credits_used + ?,
                paid_credits = CASE
                    WHEN paid_credits >= ? THEN paid_credits - ?
                    ELSE 0
                END
            WHERE user_id = ?
            """,
            (
                credits,
                paid_credits_to_consume,
                paid_credits_to_consume,
                current["user_id"],
            ),
        )
        row = connection.execute(
            """
            SELECT user_id, credits_used, last_reset, paid_credits
            FROM UserCredits
            WHERE user_id = ?
            """,
            (current["user_id"],),
        ).fetchone()

    return {
        "user_id": row["user_id"],
        "credits_used": row["credits_used"],
        "last_reset": row["last_reset"],
        "paid_credits": row["paid_credits"],
    }


def use_credit(user_id: str, credits: int = 1) -> dict[str, object]:
    normalized_user_id = normalize_user_id(user_id)
    charge_amount, charge_result, paid_credits_consumed = _prepare_charge(
        normalized_user_id,
        credits,
    )
    status = (
        f"Credit used (INR {charge_amount} charged)"
        if charge_amount > 0
        else "Credit used (paid credit)"
        if paid_credits_consumed > 0
        else "Credit used (free)"
    )

    updated = record_credit_usage(
        normalized_user_id,
        credits,
        paid_credits_to_consume=paid_credits_consumed,
    )
    balance = _build_credit_summary(updated)

    return {
        **balance,
        "status": status,
        "credits_charged": credits,
        "paid_credits_consumed": paid_credits_consumed,
        "charge_required": charge_amount > 0,
        "charge_amount": charge_amount,
        "charge": charge_result,
    }


def purchase_credits(user_id: str, credits: int = 100) -> dict[str, object]:
    if credits < 1:
        raise ValueError("credits must be greater than zero")

    normalized_user_id = normalize_user_id(user_id)
    charge_amount = credits * CREDIT_PRICE_INR
    charge_result = charge_user(normalized_user_id, charge_amount)
    checkout_url = PAYMENT_CHECKOUT_URL

    return {
        "user_id": normalized_user_id,
        "purchased_credits": credits,
        "paid_credits": credits,
        "charge_amount": charge_amount,
        "currency": "INR",
        "payment_provider": PAYMENT_PROVIDER,
        "checkout_url": checkout_url,
        "charge": charge_result,
        "message": "Purchase request accepted by internal credit flow.",
    }


def run_with_credit_check(
    user_id: str | None,
    analyzer: str,
    analyzer_function: Callable[[], T],
    credits: int = 1,
) -> tuple[T, dict[str, object]]:
    if credits < 1:
        raise ValueError("credits must be greater than zero")

    normalized_user_id = normalize_user_id(user_id)
    charge_amount, charge_result, paid_credits_consumed = _prepare_charge(
        normalized_user_id,
        credits,
    )
    result = analyzer_function()
    updated = record_credit_usage(
        normalized_user_id,
        credits,
        paid_credits_to_consume=paid_credits_consumed,
    )
    balance = _build_credit_summary(updated)

    return result, {
        **balance,
        "status": (
            f"Credit used (INR {charge_amount} charged)"
            if charge_amount > 0
            else "Credit used (paid credit)"
            if paid_credits_consumed > 0
            else "Credit used (free)"
        ),
        "analyzer": analyzer,
        "credits_charged": credits,
        "paid_credits_consumed": paid_credits_consumed,
        "charge_required": charge_amount > 0,
        "charge_amount": charge_amount,
        "charge": charge_result,
    }


async def run_daily_credit_reset_scheduler() -> None:
    while True:
        current_time = _now()
        wait_seconds = max(1.0, (_next_midnight(current_time) - current_time).total_seconds())
        await asyncio.sleep(wait_seconds)
        reset_expired_user_credits()
