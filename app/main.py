import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from dotenv import load_dotenv

load_dotenv()

from app.database import SessionLocal, initialize_database
from app.routes import advanced_signals, alert_settings, alerts, auth, broker, credits, elliott, indicators, mail, market, marketwatch, mock_trading, payment, search, signal, volatility
from app.services.alert_service import run_alert_checker
from app.services.auth import get_user_from_token
from app.services.credit_service import (
    get_current_reset_date,
    reset_expired_user_credits,
    run_daily_credit_reset_scheduler,
)


PURCHASE_ROUTE_PATHS = frozenset(
    {
        "/purchase-credit",
        "/purchase-credits",
        "/purchase_credits",
    }
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    reset_expired_user_credits()
    reset_task = asyncio.create_task(run_daily_credit_reset_scheduler())
    alert_task = asyncio.create_task(run_alert_checker())

    try:
        yield
    finally:
        for task in (reset_task, alert_task):
            task.cancel()
        for task in (reset_task, alert_task):
            try:
                await task
            except asyncio.CancelledError:
                pass


def _include_router(app: FastAPI, router) -> None:
    app.router.routes.extend(router.routes)
    mark_routes_changed = getattr(app.router, "_mark_routes_changed", None)

    if callable(mark_routes_changed):
        mark_routes_changed()


def _normalize_path(path: str) -> str:
    return path.rstrip("/") or "/"


def _is_purchase_route(path: str, method: str) -> bool:
    return method.upper() != "OPTIONS" and _normalize_path(path) in PURCHASE_ROUTE_PATHS


def _extract_bearer_token(authorization_header: str | None) -> str | None:
    if not authorization_header:
        return None

    scheme, separator, token = authorization_header.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        return None

    return token.strip()


def _auth_error_response(message: str) -> JSONResponse:
    return JSONResponse(
        {"detail": message},
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="TradingBox API",
        version="0.1.0",
        description="FastAPI backend for market data and signal generation.",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def require_login_for_purchase_routes(request: Request, call_next):
        if not _is_purchase_route(request.url.path, request.method):
            return await call_next(request)

        token = _extract_bearer_token(request.headers.get("authorization"))
        if token is None:
            return _auth_error_response("Authentication required")

        db = SessionLocal()
        try:
            get_user_from_token(db, token)
        except RuntimeError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=500)
        except ValueError as exc:
            return _auth_error_response(str(exc))
        finally:
            db.close()

        return await call_next(request)

    @app.middleware("http")
    async def reset_credits_once_per_day(request, call_next):
        current_reset_date = get_current_reset_date()
        if getattr(request.app.state, "credits_reset_date", None) != current_reset_date:
            reset_expired_user_credits()
            request.app.state.credits_reset_date = current_reset_date

        return await call_next(request)

    _include_router(app, auth.router)
    _include_router(app, market.router)
    _include_router(app, market.market_news_router)
    _include_router(app, marketwatch.router)
    _include_router(app, mock_trading.router)
    _include_router(app, advanced_signals.router)
    _include_router(app, alerts.router)
    _include_router(app, alert_settings.router)
    _include_router(app, mail.router)
    _include_router(app, indicators.router)
    _include_router(app, search.router)
    _include_router(app, broker.router)
    _include_router(app, elliott.router)
    _include_router(app, volatility.router)
    _include_router(app, signal.router)
    _include_router(app, signal.fibonacci_router)
    _include_router(app, signal.fib_trade_router)
    _include_router(app, credits.router)
    _include_router(app, payment.router)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @app.get("/health", tags=["health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
