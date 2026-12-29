from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from mood_swings.config import Settings
from mood_swings.db import (
    get_dashboard_summary,
    get_signals,
    get_trades,
    init_db,
    insert_signal,
    insert_trade,
    update_trade,
)

STATIC_DIR = Path(__file__).parent / "static"


class TradeCreate(BaseModel):
    ticket: int | None = None
    magic_number: int | None = None
    time_open: str
    time_close: str | None = None
    symbol: str
    direction: Literal["BUY", "SELL"]
    strategy: str | None = None
    regime: str | None = None
    entry_price: float
    stop_loss: float
    exit_price: float | None = None
    size: float
    spread: float = 0.0
    swap: float = 0.0
    commission: float = 0.0
    slippage: float = 0.0
    profit_r: float | None = None
    profit_currency: float | None = None
    entry_reason: str | None = None
    exit_reason: str | None = None
    notes: str | None = None
    tags: str | None = None


class TradeUpdate(BaseModel):
    time_close: str | None = None
    exit_price: float | None = None
    spread: float | None = None
    swap: float | None = None
    commission: float | None = None
    slippage: float | None = None
    profit_r: float | None = None
    profit_currency: float | None = None
    exit_reason: str | None = None
    notes: str | None = None
    tags: str | None = None


class SignalCreate(BaseModel):
    timestamp: str
    symbol: str
    timeframe: str
    strategy: str
    regime: str
    direction: Literal["BUY", "SELL", "NONE"]
    status: Literal["executed", "rejected", "skipped"]
    reason: str | None = None


def create_app(db_path: Path | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = Settings()
    resolved_db = db_path or settings.db_path
    init_db(resolved_db)

    app = FastAPI(title="Mood Swings Journal & Dashboard", version="0.1.0")

    @app.get("/")
    def serve_dashboard():
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Dashboard UI not found")
        return FileResponse(index_file)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/dashboard")
    def dashboard_summary(starting_equity: float = Query(10000.0, gt=0)):
        return get_dashboard_summary(resolved_db, starting_equity=starting_equity)

    @app.get("/api/trades")
    def list_trades(
        symbol: str | None = None,
        strategy: str | None = None,
        regime: str | None = None,
        is_open: bool | None = None,
    ):
        return get_trades(
            resolved_db,
            symbol=symbol,
            strategy=strategy,
            regime=regime,
            is_open=is_open,
        )

    @app.post("/api/trades", status_code=201)
    def create_trade(payload: TradeCreate):
        data = payload.model_dump()
        if data["profit_r"] is None and data["exit_price"] is not None:
            risk = abs(data["entry_price"] - data["stop_loss"])
            if risk > 0:
                move = (
                    data["exit_price"] - data["entry_price"]
                    if data["direction"] == "BUY"
                    else data["entry_price"] - data["exit_price"]
                )
                data["profit_r"] = round(move / risk, 3)
        trade_id = insert_trade(resolved_db, data)
        return {"id": trade_id}

    @app.patch("/api/trades/{trade_id}")
    def patch_trade(trade_id: int, payload: TradeUpdate):
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")
        updated = update_trade(resolved_db, trade_id, updates)
        if not updated:
            raise HTTPException(status_code=404, detail="Trade not found")
        return {"updated": True}

    @app.get("/api/signals")
    def list_signals(status: str | None = None, limit: int = Query(100, ge=1, le=500)):
        return get_signals(resolved_db, status=status, limit=limit)

    @app.post("/api/signals", status_code=201)
    def create_signal(payload: SignalCreate):
        signal_id = insert_signal(resolved_db, payload.model_dump())
        return {"id": signal_id}

    return app


app = create_app()
