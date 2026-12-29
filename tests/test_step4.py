from mood_swings.risk import OpenPosition, RiskManager, SymbolSpec
from mood_swings.strategies.trend_following import MAGIC_NUMBER, TrendFollowingStrategy


def _spec() -> SymbolSpec:
    return SymbolSpec(min_lot=0.01, lot_step=0.01, contract_size=1.0)


def test_risk_position_sizing_and_min_lot_skip():
    rm = RiskManager()
    # Equity 10,000 -> 0.5% = 50.0. Stop distance = 500 -> raw_lots = 0.10
    res = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=89500.0,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=_spec(),
    )
    assert res.approved is True
    assert res.lot_size == 0.10

    # Min lot (0.01) * stop_distance (10000) = 100 > 50 -> skipped
    res_skip = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=80000.0,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=_spec(),
    )
    assert res_skip.approved is False
    assert "Minimum lot" in res_skip.reason


def test_risk_position_limits_per_symbol_and_total():
    rm = RiskManager()
    # Already 1 position on BTCUSD -> reject second BTCUSD
    res_sym = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=89500.0,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[OpenPosition(symbol="BTCUSD", magic_number=1001)],
        spec=_spec(),
    )
    assert res_sym.approved is False

    # Already 2 total positions -> reject
    res_tot = rm.evaluate_entry(
        symbol="SOLUSD",
        direction="BUY",
        entry_price=150.0,
        stop_loss=145.0,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[OpenPosition("BTCUSD"), OpenPosition("ETHUSD")],
        spec=_spec(),
    )
    assert res_tot.approved is False


def test_risk_daily_loss_drawdown_halt_and_kill_switch():
    rm = RiskManager()

    # 2% daily loss reached
    res_daily = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=89500.0,
        equity=10000.0,
        daily_pnl=-200.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=_spec(),
    )
    assert res_daily.approved is False

    # 10% drawdown -> halts until manual reset
    res_dd = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=89500.0,
        equity=9000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=_spec(),
    )
    assert res_dd.approved is False
    assert rm.drawdown_halted is True

    rm.reset_drawdown_halt()
    assert rm.drawdown_halted is False

    # Kill switch
    rm.activate_kill_switch()
    res_ks = rm.evaluate_entry(
        symbol="BTCUSD",
        direction="BUY",
        entry_price=90000.0,
        stop_loss=89500.0,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=_spec(),
    )
    assert res_ks.approved is False


def test_trend_following_strategy_generates_buy_signal():
    strat = TrendFollowingStrategy()
    assert strat.magic_number == MAGIC_NUMBER

    # 220 steadily rising candles -> MA50 > MA200 and MACD > Signal
    candles = [
        {
            "time": 1700000000 + i * 3600,
            "open": 100.0 + i * 0.5,
            "high": 102.0 + i * 0.5,
            "low": 99.0 + i * 0.5,
            "close": 101.0 + i * 0.5,
            "tick_volume": 100,
            "spread": 1,
        }
        for i in range(220)
    ]

    decision = strat.on_candle(candles)
    assert decision is not None
    assert decision.direction == "BUY"
    assert decision.stop_loss < candles[-1]["close"]
