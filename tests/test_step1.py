from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from mood_swings.config import Settings
from mood_swings.db import get_connection, init_db, insert_candles
from mood_swings.mt5_client import MT5Client, MT5ConnectionError


def test_settings_defaults_demo_only():
    settings = Settings(_env_file=None)
    assert settings.allow_live_trading is False
    assert settings.symbols == ["BTCUSD", "ETHUSD"]


def test_init_db_and_insert_candles(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)

    candles = [
        {
            "time": 1700000000,
            "open": 35000.0,
            "high": 35100.0,
            "low": 34900.0,
            "close": 35050.0,
            "tick_volume": 120,
            "spread": 15,
        }
    ]
    inserted = insert_candles(db_path, "BTCUSD", "H1", candles)
    assert inserted == 1

    # Duplicate candle should be ignored
    inserted_dup = insert_candles(db_path, "BTCUSD", "H1", candles)
    assert inserted_dup == 0

    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM candles").fetchall()
        assert len(rows) == 1
        assert rows[0]["symbol"] == "BTCUSD"
        assert rows[0]["close"] == 35050.0


def test_mt5_client_refuses_live_account_by_default():
    mock_mt5 = MagicMock()
    mock_mt5.initialize.return_value = True
    mock_mt5.account_info.return_value = SimpleNamespace(trade_mode=2)  # REAL

    settings = Settings(_env_file=None, allow_live_trading=False)
    client = MT5Client(settings, mt5_module=mock_mt5)

    with pytest.raises(MT5ConnectionError, match="Refusing to run on a non-demo"):
        client.connect()
    mock_mt5.shutdown.assert_called_once()


def test_mt5_client_connects_demo_and_fetches_closed_candles():
    mock_mt5 = MagicMock()
    mock_mt5.initialize.return_value = True
    mock_mt5.account_info.return_value = SimpleNamespace(trade_mode=0)  # DEMO
    mock_mt5.copy_rates_from_pos.return_value = [
        {
            "time": 1700000000,
            "open": 2000.0,
            "high": 2020.0,
            "low": 1990.0,
            "close": 2010.0,
            "tick_volume": 85,
            "spread": 10,
        }
    ]

    settings = Settings(_env_file=None)
    client = MT5Client(settings, mt5_module=mock_mt5)
    client.connect()

    candles = client.get_closed_candles("ETHUSD", timeframe=16385, count=1)
    assert len(candles) == 1
    assert candles[0]["close"] == 2010.0
    mock_mt5.copy_rates_from_pos.assert_called_once_with("ETHUSD", 16385, 1, 1)

    client.disconnect()
    mock_mt5.shutdown.assert_called_once()
