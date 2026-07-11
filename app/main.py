from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.routes import indicators, market, search, signal


def create_app() -> FastAPI:
    app = FastAPI(
        title="TradingBox API",
        version="0.1.0",
        description="FastAPI backend for market data and signal generation.",
    )

    app.include_router(market.router)
    app.include_router(market.market_news_router)
    app.include_router(indicators.router)
    app.include_router(search.router)
    app.include_router(signal.router)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @app.get("/health", tags=["health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
