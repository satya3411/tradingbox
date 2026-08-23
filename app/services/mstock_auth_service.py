import os
from dataclasses import dataclass
from typing import Any, Literal

import requests

DEFAULT_MSTOCK_AUTH_BASE_URL = "https://api.mstock.trade/openapi/typeb"
VerificationMethod = Literal["otp", "totp"]
_RUNTIME_ACCESS_TOKEN = ""


class MStockAuthenticationError(RuntimeError):
    """Raised when mStock login or OTP/TOTP verification fails."""


@dataclass(frozen=True)
class MStockLoginSession:
    broker_user_id: str
    access_token: str
    refresh_token: str | None = None
    feed_token: str | None = None
    user_name: str | None = None
    email: str | None = None
    raw_data: dict[str, Any] | None = None


def get_mstock_api_key() -> str:
    api_key = os.getenv("MSTOCK_API_KEY", "").strip()
    if not api_key or api_key.lower().startswith("your_"):
        raise MStockAuthenticationError("MSTOCK_API_KEY environment variable is required.")

    return api_key


def get_mstock_auth_base_url() -> str:
    return (
        os.getenv("MSTOCK_AUTH_BASE_URL", "").strip()
        or DEFAULT_MSTOCK_AUTH_BASE_URL
    ).rstrip("/")


def set_runtime_broker_access_token(access_token: str) -> None:
    global _RUNTIME_ACCESS_TOKEN
    _RUNTIME_ACCESS_TOKEN = access_token.strip()
    if _RUNTIME_ACCESS_TOKEN:
        os.environ["MSTOCK_ACCESS_TOKEN"] = _RUNTIME_ACCESS_TOKEN


def get_runtime_broker_access_token() -> str:
    return _RUNTIME_ACCESS_TOKEN or os.getenv("MSTOCK_ACCESS_TOKEN", "").strip()


def build_mstock_trading_headers(
    access_token: str | None = None,
    api_key: str | None = None,
) -> dict[str, str]:
    resolved_api_key = (api_key or get_mstock_api_key()).strip()
    resolved_access_token = (access_token or get_runtime_broker_access_token()).strip()
    if not resolved_access_token:
        raise MStockAuthenticationError(
            "mStock access token is required. Login from Profile > Broker Settings first."
        )

    return {
        "X-Mirae-Version": "1",
        "Authorization": f"Bearer {resolved_access_token}",
        "X-PrivateKey": resolved_api_key,
        "Content-Type": "application/json",
    }

def _base_json_headers() -> dict[str, str]:
    return {
        "X-Mirae-Version": "1",
        "Content-Type": "application/json",
    }


def _authenticated_json_headers(api_key: str) -> dict[str, str]:
    return {
        **_base_json_headers(),
        "X-PrivateKey": api_key,
    }


def _form_headers() -> dict[str, str]:
    return {
        "X-Mirae-Version": "1",
        "Content-Type": "application/x-www-form-urlencoded",
    }


def _response_message(payload: Any) -> str | None:
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    return None


def _is_failure_status(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False

    status = payload.get("status")
    if isinstance(status, bool):
        return not status

    return str(status).lower() in {"false", "error", "failed", "failure"}


def _mstock_post_json(
    client: requests.Session,
    path: str,
    payload: dict[str, str],
    headers: dict[str, str],
) -> dict[str, Any]:
    return _mstock_post(
        client=client,
        path=path,
        payload=payload,
        headers=headers,
        as_form=False,
    )


def _mstock_post_form(
    client: requests.Session,
    path: str,
    payload: dict[str, str],
) -> dict[str, Any]:
    return _mstock_post(
        client=client,
        path=path,
        payload=payload,
        headers=_form_headers(),
        as_form=True,
    )


def _mstock_post(
    client: requests.Session,
    path: str,
    payload: dict[str, str],
    headers: dict[str, str],
    as_form: bool,
) -> dict[str, Any]:
    url = f"{get_mstock_auth_base_url()}{path}"
    request_kwargs: dict[str, Any] = {
        "headers": headers,
        "timeout": 30,
    }
    if as_form:
        request_kwargs["data"] = payload
    else:
        request_kwargs["json"] = payload

    response = client.post(url, **request_kwargs)

    try:
        decoded_payload = response.json()
    except ValueError as exc:
        response.raise_for_status()
        raise MStockAuthenticationError("mStock returned a non-JSON response.") from exc

    if response.status_code >= 400 or _is_failure_status(decoded_payload):
        message = _response_message(decoded_payload)
        raise MStockAuthenticationError(
            message or f"mStock request failed with {response.status_code}."
        )

    if not isinstance(decoded_payload, dict):
        raise MStockAuthenticationError("mStock returned an unexpected response shape.")

    return decoded_payload


def _mstock_login_request(
    client: requests.Session,
    payload: dict[str, str],
) -> dict[str, Any]:
    try:
        return _mstock_post_json(
            client,
            "/connect/login",
            payload,
            _base_json_headers(),
        )
    except MStockAuthenticationError as json_error:
        try:
            return _mstock_post_form(client, "/connect/login", payload)
        except MStockAuthenticationError as form_error:
            raise MStockAuthenticationError(str(form_error) or str(json_error)) from form_error

def _extract_data(payload: dict[str, Any], error_message: str) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise MStockAuthenticationError(_response_message(payload) or error_message)

    return data


def _extract_refresh_token(payload: dict[str, Any]) -> str:
    data = _extract_data(payload, "mStock login response did not include session data.")
    token = data.get("refreshToken") or data.get("refresh_token") or data.get("jwtToken")
    if not token:
        raise MStockAuthenticationError(
            "mStock login response did not include refreshToken/request token."
        )

    return str(token)


def _extract_session(payload: dict[str, Any], fallback_user_id: str) -> MStockLoginSession:
    data = _extract_data(payload, "mStock session response did not include token data.")
    access_token = data.get("access_token") or data.get("jwtToken") or data.get("jwt_token")
    if not access_token:
        raise MStockAuthenticationError("mStock session response did not include JWT access token.")

    broker_user_id = str(
        data.get("user_id")
        or data.get("ClientId")
        or data.get("client_id")
        or data.get("cid")
        or fallback_user_id
    )

    return MStockLoginSession(
        broker_user_id=broker_user_id,
        access_token=str(access_token),
        refresh_token=data.get("refresh_token") or data.get("refreshToken"),
        feed_token=data.get("feedToken") or data.get("feed_token"),
        user_name=data.get("user_name") or data.get("ClientName") or data.get("nm"),
        email=data.get("email"),
        raw_data=data,
    )


def _session_request(verification_method: VerificationMethod, refresh_token: str, code: str) -> tuple[str, dict[str, str]]:
    if verification_method == "totp":
        return "/session/verifytotp", {
            "refreshToken": refresh_token,
            "totp": code,
        }

    return "/session/token", {
        "refreshToken": refresh_token,
        "otp": code,
    }


def login_mstock(
    user_id: str,
    password: str,
    verification_code: str,
    verification_method: VerificationMethod = "totp",
) -> MStockLoginSession:
    cleaned_user_id = user_id.strip()
    cleaned_code = verification_code.strip().replace(" ", "")
    if not cleaned_user_id:
        raise MStockAuthenticationError("Broker user id is required.")
    if not password:
        raise MStockAuthenticationError("Broker password is required.")
    if verification_method not in {"otp", "totp"}:
        raise MStockAuthenticationError("Verification method must be otp or totp.")
    if not cleaned_code.isdigit() or len(cleaned_code) != 6:
        raise MStockAuthenticationError("OTP/TOTP must be a 6 digit code.")

    api_key = get_mstock_api_key()

    with requests.Session() as client:
        login_payload = _mstock_login_request(
            client,
            {
                "clientcode": cleaned_user_id,
                "password": password,
                "totp": "",
                "state": "",
            },
        )
        refresh_token = _extract_refresh_token(login_payload)
        session_path, session_body = _session_request(
            verification_method,
            refresh_token,
            cleaned_code,
        )

        session_payload = _mstock_post_json(
            client,
            session_path,
            session_body,
            _authenticated_json_headers(api_key),
        )

    session = _extract_session(session_payload, cleaned_user_id)
    set_runtime_broker_access_token(session.access_token)

    return session


def login_mstock_with_otp(user_id: str, password: str, otp: str) -> MStockLoginSession:
    return login_mstock(
        user_id=user_id,
        password=password,
        verification_code=otp,
        verification_method="otp",
    )


def login_mstock_with_totp(user_id: str, password: str, totp: str) -> MStockLoginSession:
    return login_mstock(
        user_id=user_id,
        password=password,
        verification_code=totp,
        verification_method="totp",
    )