from pathlib import Path

from fastapi.testclient import TestClient

from mood_swings.api import create_app


def test_dashboard_and_trade_journal_flow(tmp_path: Path):
    app = create_app(db_path=tmp_path / "journal.db")
    client = TestClient(app)

    # Health check & dashboard HTML
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200

    # Log a closed winning trade (auto-computes profit_r = 2.0)
    res1 = client.post(
        "/api/trades",
        json={
            "time_open": "2026-12-28T10:00:00Z",
            "time_close": "2026-12-28T14:00:00Z",
            "symbol": "BTCUSD",
            "direction": "BUY",
            "strategy": "Trend following",
            "regime": "Trending",
            "entry_price": 90000.0,
            "stop_loss": 89500.0,
            "exit_price": 91000.0,
            "size": 0.1,
            "profit_currency": 100.0,
            "entry_reason": "50/200 MA cross + MACD",
            "notes": "Clean trend",
            "tags": "btc,trend",
        },
    )
    assert res1.status_code == 201

    # Log an open trade
    res2 = client.post(
        "/api/trades",
        json={
            "time_open": "2026-12-29T08:00:00Z",
            "symbol": "ETHUSD",
            "direction": "SELL",
            "strategy": "Range trading",
            "regime": "Ranging",
            "entry_price": 3200.0,
            "stop_loss": 3250.0,
            "size": 0.5,
        },
    )
    assert res2.status_code == 201
    open_id = res2.json()["id"]

    # Update notes on the open trade
    patch_res = client.patch(f"/api/trades/{open_id}", json={"notes": "RSI overbought"})
    assert patch_res.status_code == 200

    # Filter trades
    btc_trades = client.get("/api/trades", params={"symbol": "BTCUSD"}).json()
    assert len(btc_trades) == 1
    assert btc_trades[0]["profit_r"] == 2.0

    # Dashboard summary
    dash = client.get("/api/dashboard").json()
    assert dash["overall"]["trade_count"] == 1
    assert dash["overall"]["win_rate"] == 100.0
    assert dash["overall"]["avg_r"] == 2.0
    assert len(dash["open_positions"]) == 1
    assert "Trend following" in dash["by_strategy"]
    assert "Trending" in dash["by_regime"]


def test_signal_logging_and_filtering(tmp_path: Path):
    app = create_app(db_path=tmp_path / "signals.db")
    client = TestClient(app)

    res = client.post(
        "/api/signals",
        json={
            "timestamp": "2026-12-29T09:00:00Z",
            "symbol": "BTCUSD",
            "timeframe": "H1",
            "strategy": "Breakout",
            "regime": "Unclear",
            "direction": "NONE",
            "status": "skipped",
            "reason": "Regime unclear",
        },
    )
    assert res.status_code == 201

    skipped = client.get("/api/signals", params={"status": "skipped"}).json()
    assert len(skipped) == 1
    assert skipped[0]["reason"] == "Regime unclear"
