import base64
import hashlib
import hmac
import json
import os
from typing import Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from app.services.credit_service import (
    add_paid_credits,
    get_credit_balance,
    normalize_user_id,
    reserve_payment_event,
)


router = APIRouter(prefix="/payment", tags=["payment"])
SUPPORTED_PAYMENT_PROVIDERS = {"paytm"}
PAYTM_MERCHANT_KEY = os.getenv("PAYTM_MERCHANT_KEY", "")
PAYTM_IV = "@@@@&&&&####$$$$"


def _payment_error(status_code: int = status.HTTP_400_BAD_REQUEST) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"status": "error", "message": "Payment validation failed"},
    )


def _payment_success(new_total: int, message: str = "Credits added") -> dict[str, object]:
    return {
        "status": "success",
        "message": message,
        "credits": new_total,
    }


def _validate_callback_params(
    payment: str,
    provider: str,
    credits: int,
    user_id: str | None,
) -> tuple[str, str, str]:
    payment_status = payment.strip().lower()
    payment_provider = provider.strip().lower()

    if payment_provider not in SUPPORTED_PAYMENT_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="provider must be 'paytm'",
        )

    if credits <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="credits must be a positive integer",
        )

    try:
        normalized_user_id = normalize_user_id(user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return payment_status, payment_provider, normalized_user_id


def _normalize_flat_payload(payload: dict[str, Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}

    for key, value in payload.items():
        if isinstance(value, (dict, list, tuple, set)):
            continue
        normalized[str(key)] = "" if value is None else str(value)

    return normalized


def _get_case_insensitive(payload: dict[str, str], *names: str) -> str | None:
    wanted = {name.lower() for name in names}

    for key, value in payload.items():
        if key.lower() in wanted:
            return value

    return None


def _get_paytm_checksum(payload: dict[str, str]) -> str | None:
    return _get_case_insensitive(payload, "CHECKSUMHASH", "checksumhash")


def _paytm_param_value(value: str | None) -> str:
    if value is None or value.lower() == "null":
        return ""
    return value


def _paytm_param_string(payload: dict[str, str]) -> str:
    values = []

    for key in sorted(payload.keys()):
        if key.lower() == "checksumhash":
            continue
        values.append(_paytm_param_value(payload[key]))

    return "|".join(values)


def _paytm_unpad(value: str) -> str:
    pad_length = ord(value[-1])
    if pad_length < 1 or pad_length > 16:
        raise ValueError("invalid padding")
    return value[:-pad_length]


def _paytm_decrypt_checksum(checksum: str, merchant_key: str) -> str:
    try:
        from Crypto.Cipher import AES
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="pycryptodome is required for Paytm checksum verification.",
        ) from exc

    cipher = AES.new(
        merchant_key.encode("utf-8"),
        AES.MODE_CBC,
        PAYTM_IV.encode("utf-8"),
    )
    decrypted = cipher.decrypt(base64.b64decode(checksum)).decode("utf-8")
    return _paytm_unpad(decrypted)


def _verify_paytm_checksum(payload: dict[str, str]) -> None:
    if not PAYTM_MERCHANT_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PAYTM_MERCHANT_KEY is not configured. Credits were not added.",
        )

    checksum = _get_paytm_checksum(payload)
    if not checksum:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Paytm CHECKSUMHASH.",
        )

    try:
        paytm_hash = _paytm_decrypt_checksum(checksum, PAYTM_MERCHANT_KEY)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Paytm checksum. Credits were not added.",
        ) from None

    salt = paytm_hash[-4:]
    expected_hash = hashlib.sha256(
        f"{_paytm_param_string(payload)}|{salt}".encode("utf-8")
    ).hexdigest() + salt

    if not hmac.compare_digest(paytm_hash, expected_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Paytm checksum. Credits were not added.",
        )


async def _read_gateway_payload(request: Request) -> dict[str, str]:
    body = await request.body()
    content_type = request.headers.get("content-type", "").lower()

    if body:
        body_text = body.decode("utf-8")
        if "application/json" in content_type:
            try:
                payload = json.loads(body_text)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid payment JSON payload.",
                ) from exc
            if not isinstance(payload, dict):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Payment JSON payload must be an object.",
                )
            return _normalize_flat_payload(payload)

        return dict(parse_qsl(body_text, keep_blank_values=True))

    return {key: value for key, value in request.query_params.items()}


def _extract_gateway_credit_context(
    payload: dict[str, str],
) -> tuple[str, int]:
    user_id = _get_case_insensitive(payload, "user_id", "userId", "USER_ID")
    credits_value = _get_case_insensitive(payload, "credits", "CREDITS")

    try:
        credits = int(credits_value or "")
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment payload must include positive integer credits.",
        ) from None

    if credits <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment payload credits must be positive.",
        )

    return normalize_user_id(user_id), credits


def _record_verified_payment(
    provider: str,
    event_id: str,
    user_id: str,
    credits: int,
) -> dict[str, object]:
    if not reserve_payment_event(provider, event_id):
        balance = get_credit_balance(user_id)
        return _payment_success(
            int(balance["paid_credits"]),
            message="Payment already processed",
        )

    credit_balance = add_paid_credits(user_id, credits)
    return _payment_success(int(credit_balance["paid_credits"]))


def _pending_verification_response(
    payment_status: str,
    payment_provider: str,
    normalized_user_id: str,
    credits: int,
) -> dict[str, object]:
    return {
        "status": "pending_verification",
        "payment": payment_status,
        "provider": payment_provider,
        "user_id": normalized_user_id,
        "credits_requested": credits,
        "credits_added": 0,
        "requires_verification": True,
        "credit_balance": get_credit_balance(normalized_user_id),
        "message": "Payment callback received. Credits are added only after verified gateway signature confirmation.",
    }


@router.get("/callback", response_model=None)
async def payment_callback(
    request: Request,
    payment: str = Query(
        "success",
        examples=["success"],
        description="Payment status returned by the payment provider.",
    ),
    provider: str = Query(
        "paytm",
        examples=["paytm"],
        description="Payment provider that handled checkout.",
    ),
    credits: int = Query(
        ...,
        ge=1,
        examples=[100],
        description="Number of credits in the selected payment plan.",
    ),
    user_id: str | None = Query(
        default=None,
        min_length=1,
        examples=["demo-user"],
        description="Optional user id passed by checkout redirect or session.",
    ),
) -> dict[str, object] | JSONResponse:
    try:
        payment_status, payment_provider, normalized_user_id = _validate_callback_params(
            payment,
            provider,
            credits,
            user_id,
        )
    except HTTPException as exc:
        return _payment_error(exc.status_code)

    if payment_status != "success":
        return _payment_error()

    query_payload = {key: value for key, value in request.query_params.items()}
    query_payload.setdefault("user_id", normalized_user_id)
    query_payload.setdefault("credits", str(credits))

    try:

        if payment_provider == "paytm" and _get_paytm_checksum(query_payload):
            _verify_paytm_checksum(query_payload)
            gateway_status = (_get_case_insensitive(query_payload, "STATUS", "status") or "").upper()
            if gateway_status and gateway_status not in {"TXN_SUCCESS", "SUCCESS"}:
                return _payment_error()

            event_id = _get_case_insensitive(
                query_payload,
                "TXNID",
                "txnId",
                "ORDERID",
                "orderId",
                "ORDER_ID",
                "order_id",
            )
            if not event_id:
                return _payment_error()

            return _record_verified_payment(
                "paytm_redirect",
                event_id,
                normalized_user_id,
                credits,
            )
    except HTTPException as exc:
        return _payment_error(exc.status_code)
    except ValueError:
        return _payment_error()

    return _pending_verification_response(
        payment_status,
        payment_provider,
        normalized_user_id,
        credits,
    )


@router.api_route("/paytm/callback", methods=["GET", "POST"], response_model=None)
async def paytm_callback(request: Request) -> dict[str, object] | JSONResponse:
    try:
        payload = await _read_gateway_payload(request)
        _verify_paytm_checksum(payload)
        normalized_user_id, credits = _extract_gateway_credit_context(payload)
    except HTTPException as exc:
        return _payment_error(exc.status_code)
    except ValueError:
        return _payment_error()

    payment_status = (_get_case_insensitive(payload, "STATUS", "status") or "").upper()
    if payment_status not in {"TXN_SUCCESS", "SUCCESS"}:
        return _payment_error()

    event_id = _get_case_insensitive(
        payload,
        "TXNID",
        "txnId",
        "ORDERID",
        "orderId",
        "ORDER_ID",
        "order_id",
    )
    if not event_id:
        return _payment_error()

    try:
        return _record_verified_payment("paytm", event_id, normalized_user_id, credits)
    except ValueError:
        return _payment_error()
