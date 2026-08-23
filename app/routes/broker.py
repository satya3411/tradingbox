import asyncio
import os
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.models.schema import BrokerLoginRequest, BrokerLoginResponse, BrokerSettingsStatusResponse
from app.database import get_db
from app.routes.auth import get_current_user
from app.services.broker_websocket_service import (
    BrokerWebSocketConfigurationError,
    BrokerWebSocketProtocolError,
    MStockWebSocketClient,
    build_mstock_subscription,
    get_mstock_configuration_status,
    normalize_mode,
    normalize_symbol_list,
    normalize_token_list,
    resolve_mstock_symbols,
)
from app.services.mstock_auth_service import MStockAuthenticationError, get_runtime_broker_access_token, login_mstock, set_runtime_broker_access_token
from app.services.live_tick_cache import (
    get_latest_tick,
    get_latest_ticks,
    get_tick_cache_stats,
    get_tick_history,
    process_broker_event_for_cache,
)

router = APIRouter(prefix="/broker", tags=["broker"])

def _is_configured_secret(value: str) -> bool:
    return bool(value and not value.lower().startswith("your_"))


def _access_token_source(current_user: Any) -> str:
    if getattr(current_user, "broker_access_token", None):
        return "user_login"
    if os.getenv("MSTOCK_ACCESS_TOKEN", "").strip():
        return "environment"
    return "missing"


def _stored_or_runtime_access_token(current_user: Any) -> str:
    user_token = getattr(current_user, "broker_access_token", None)
    if user_token:
        set_runtime_broker_access_token(str(user_token))
        return str(user_token)

    return get_runtime_broker_access_token()


@router.get("/settings/status", response_model=BrokerSettingsStatusResponse)
def get_broker_settings_status(
    current_user: Annotated[Any, Depends(get_current_user)],
) -> BrokerSettingsStatusResponse:
    access_token = _stored_or_runtime_access_token(current_user)
    configuration = get_mstock_configuration_status(access_token=access_token)
    source = _access_token_source(current_user)

    return BrokerSettingsStatusResponse(
        provider="mStock Mirae",
        authenticated_username=current_user.username,
        api_key_configured=bool(configuration.get("api_key_configured")),
        broker_user_id=getattr(current_user, "broker_user_id", None),
        access_token_configured=bool(access_token),
        access_token_source=source,
        endpoint=configuration.get("endpoint"),
        rest_base_url=configuration.get("rest_base_url"),
    )


@router.post("/settings/login", response_model=BrokerLoginResponse)
def login_broker_account(
    request: BrokerLoginRequest,
    current_user: Annotated[Any, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BrokerLoginResponse:
    try:
        session = login_mstock(
            user_id=request.user_id,
            password=request.password,
            verification_code=request.verification_code(),
            verification_method=request.verification_method,
        )
    except MStockAuthenticationError as exc:
        message = str(exc)
        status_code = (
            status.HTTP_500_INTERNAL_SERVER_ERROR
            if "MSTOCK_API_KEY" in message
            else status.HTTP_401_UNAUTHORIZED
        )
        raise HTTPException(status_code=status_code, detail=message) from exc

    current_user.broker_user_id = session.broker_user_id
    current_user.broker_access_token = session.access_token
    current_user.broker_refresh_token = session.refresh_token
    current_user.broker_feed_token = session.feed_token
    current_user.broker_token_updated_at = datetime.now(timezone.utc)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    return BrokerLoginResponse(
        message="Broker login successful. Access token stored server-side.",
        provider="mStock Mirae",
        broker_user_id=session.broker_user_id,
        access_token_configured=True,
        authenticated_username=current_user.username,
    )
@router.get("/ws/status")
def get_broker_websocket_status() -> dict[str, Any]:
    return get_mstock_configuration_status()


@router.get("/symbols/resolve")
def resolve_broker_symbols(
    symbols: str = Query(..., description="Comma separated symbols, e.g. NIFTY,RELIANCE.NS"),
) -> dict[str, Any]:
    try:
        return resolve_mstock_symbols(symbols)
    except (BrokerWebSocketConfigurationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"mStock Script Master lookup failed: {exc}",
        ) from exc


@router.get("/ticks/cache")
def get_broker_tick_cache_status() -> dict[str, Any]:
    return get_tick_cache_stats()


@router.get("/ticks/latest")
def get_cached_broker_ticks(
    symbols: str | None = Query(None, description="Optional comma separated symbols"),
    tokens: str | None = Query(None, description="Optional comma separated broker tokens"),
) -> dict[str, Any]:
    try:
        symbol_list = normalize_symbol_list(symbols) if symbols else None
        token_list = normalize_token_list(tokens) if tokens else None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    ticks = get_latest_ticks(symbols=symbol_list, tokens=token_list)
    return {
        "count": len(ticks),
        "ticks": ticks,
    }


@router.get("/ticks/latest/{identifier}")
def get_cached_broker_tick(identifier: str) -> dict[str, Any]:
    tick = get_latest_tick(identifier)
    if tick is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No cached tick found for '{identifier}'.",
        )

    return tick


@router.get("/ticks/history/{identifier}")
def get_cached_broker_tick_history(
    identifier: str,
    limit: int = Query(50, ge=1, le=300),
) -> dict[str, Any]:
    history = get_tick_history(identifier, limit)
    return {
        "identifier": identifier,
        "count": len(history),
        "ticks": history,
    }


@router.post("/ws/validate")
def validate_broker_websocket_request(
    tokens: str | None = Query(None, description="Comma separated broker instrument tokens"),
    symbols: str | None = Query(None, description="Comma separated symbols, e.g. NIFTY,RELIANCE.NS"),
    mode: str = Query("ltp", description="ltp, quote, or full"),
) -> dict[str, Any]:
    try:
        subscription = build_mstock_subscription(tokens=tokens, symbols=symbols, mode=mode)
    except (BrokerWebSocketConfigurationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        **subscription,
        "stream_url": _build_stream_url(subscription, symbols=symbols),
    }


def _build_stream_url(subscription: dict[str, Any], symbols: str | None = None) -> str:
    query_parts = [
        f"tokens={','.join(str(token) for token in subscription['tokens'])}",
        f"mode={subscription['mode']}",
    ]
    if symbols:
        query_parts.append(f"symbols={symbols}")

    return f"/broker/ws/stream?{'&'.join(query_parts)}"


def _subscription_token_symbol_map(subscription: dict[str, Any]) -> dict[int, str]:
    symbols = subscription.get("symbols")
    resolved_symbols = symbols.get("resolved") if isinstance(symbols, dict) else []
    if not isinstance(resolved_symbols, list):
        return {}

    token_symbol_map: dict[int, str] = {}
    for item in resolved_symbols:
        if not isinstance(item, dict):
            continue
        token = item.get("token")
        symbol = item.get("symbol") or item.get("tradingsymbol")
        if token is None or symbol is None:
            continue
        try:
            token_symbol_map[int(token)] = str(symbol).upper()
        except (TypeError, ValueError):
            continue

    return token_symbol_map


def _command_subscription_inputs(payload: dict[str, Any]) -> tuple[Any | None, Any | None]:
    if "tokens" in payload or "symbols" in payload:
        return payload.get("tokens"), payload.get("symbols")

    values = payload.get("v", payload.get("values", []))
    if isinstance(values, str):
        parts = [part.strip() for part in values.split(",") if part.strip()]
        if parts and all(part.isdigit() for part in parts):
            return values, None
        return None, values

    if isinstance(values, list):
        if values and all(isinstance(value, int) or str(value).isdigit() for value in values):
            return values, None
        return None, [str(value) for value in values]

    return None, None


async def _handle_frontend_command(
    broker_client: MStockWebSocketClient,
    payload: dict[str, Any],
    token_symbol_map: dict[int, str],
) -> dict[str, Any] | None:
    action = str(payload.get("a") or payload.get("action") or "").strip().lower()
    values = payload.get("v", payload.get("values", []))

    if action == "subscribe":
        tokens, symbols = _command_subscription_inputs(payload)
        subscription = await asyncio.to_thread(
            build_mstock_subscription,
            tokens=tokens,
            symbols=symbols,
            mode=str(payload.get("mode") or "ltp"),
        )
        token_symbol_map.update(_subscription_token_symbol_map(subscription))
        await broker_client.subscribe(subscription["tokens"])
        return {
            "event": "subscription_requested",
            "tokens": subscription["tokens"],
            "symbols": subscription.get("symbols"),
            "broker_message": subscription["subscribe_message"],
            "awaiting_broker_response": True,
        }

    if action == "unsubscribe":
        tokens, symbols = _command_subscription_inputs(payload)
        if symbols:
            subscription = await asyncio.to_thread(
                build_mstock_subscription,
                tokens=tokens,
                symbols=symbols,
                mode="ltp",
            )
            token_list = subscription["tokens"]
        else:
            token_list = normalize_token_list(tokens if tokens is not None else values)
        await broker_client.unsubscribe(token_list)
        return {"event": "unsubscribe_requested", "tokens": token_list}

    if action == "mode":
        mode_values = values if isinstance(values, list) else [values]
        next_mode = normalize_mode(str(mode_values[0] if mode_values else "ltp"))
        await broker_client.set_mode(next_mode)
        return {"event": "mode_changed", "mode": next_mode}

    if action == "ping":
        return {"event": "pong"}

    if action in {"close", "disconnect"}:
        return {"event": "client_requested_close"}

    return {
        "event": "command_error",
        "detail": "Unsupported command. Use subscribe, unsubscribe, mode, ping, or close.",
    }


@router.websocket("/ws/stream")
async def stream_broker_market_data(
    websocket: WebSocket,
    tokens: str | None = Query(None, description="Comma separated broker instrument tokens"),
    symbols: str | None = Query(None, description="Comma separated symbols, e.g. NIFTY,RELIANCE.NS"),
    mode: str = Query("ltp", description="ltp, quote, or full"),
) -> None:
    await websocket.accept()
    broker_client: MStockWebSocketClient | None = None
    broker_task: asyncio.Task[None] | None = None
    frontend_task: asyncio.Task[None] | None = None
    heartbeat_task: asyncio.Task[None] | None = None
    token_symbol_map: dict[int, str] = {}

    try:
        subscription = await asyncio.to_thread(
            build_mstock_subscription,
            tokens=tokens,
            symbols=symbols,
            mode=mode,
        )
        token_symbol_map.update(_subscription_token_symbol_map(subscription))
        broker_client = MStockWebSocketClient()

        await websocket.send_json(
            {
                "event": "connecting",
                "provider": "mStock Mirae",
                "tokens": subscription["tokens"],
                "symbols": subscription.get("symbols"),
                "mode": subscription["mode"],
            }
        )
        await broker_client.connect()
        await websocket.send_json({"event": "broker_connected"})

        await broker_client.set_mode(subscription["mode"])
        await broker_client.subscribe(subscription["tokens"])
        await websocket.send_json(
            {
                "event": "subscription_requested",
                "tokens": subscription["tokens"],
                "symbols": subscription.get("symbols"),
                "broker_message": subscription["subscribe_message"],
                "mode_message": subscription["mode_message"],
                "awaiting_broker_response": True,
            }
        )

        async def forward_broker_messages() -> None:
            assert broker_client is not None
            while True:
                broker_event = await broker_client.receive()
                cached_event = process_broker_event_for_cache(
                    broker_event,
                    token_symbol_map,
                )
                await websocket.send_json(cached_event)

        async def forward_frontend_commands() -> None:
            assert broker_client is not None
            while True:
                payload = await websocket.receive_json()
                response = await _handle_frontend_command(
                    broker_client,
                    payload,
                    token_symbol_map,
                )
                if response is not None:
                    await websocket.send_json(response)
                    if response.get("event") == "client_requested_close":
                        break

        async def maintain_heartbeat() -> None:
            assert broker_client is not None
            interval = max(float(broker_client.settings.heartbeat_interval_seconds), 5.0)
            while True:
                await asyncio.sleep(interval)
                await broker_client.ping()
                await websocket.send_json(
                    {
                        "event": "heartbeat",
                        "provider": "mStock Mirae",
                        "status": "ok",
                    }
                )

        broker_task = asyncio.create_task(forward_broker_messages())
        frontend_task = asyncio.create_task(forward_frontend_commands())
        heartbeat_task = asyncio.create_task(maintain_heartbeat())
        done, pending = await asyncio.wait(
            {broker_task, frontend_task, heartbeat_task},
            return_when=asyncio.FIRST_COMPLETED,
        )

        for task in done:
            task.result()
        for task in pending:
            task.cancel()

    except WebSocketDisconnect:
        pass
    except (BrokerWebSocketConfigurationError, BrokerWebSocketProtocolError, ValueError) as exc:
        await websocket.send_json({"event": "error", "detail": str(exc)})
        await websocket.close(code=1011)
    except Exception as exc:
        await websocket.send_json(
            {
                "event": "error",
                "detail": f"Broker WebSocket stream failed: {exc}",
            }
        )
        await websocket.close(code=1011)
    finally:
        for task in (broker_task, frontend_task, heartbeat_task):
            if task is not None and not task.done():
                task.cancel()
        if broker_client is not None:
            await broker_client.close()
