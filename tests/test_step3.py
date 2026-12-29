from mood_swings.backtester import Backtester, CostModel, TradeDecision


class DummyBuyOnceStrategy:
    """Buys on the first candle with SL and TP, then stays flat."""

    def on_candle(self, history: list[dict]) -> TradeDecision | None:
        if len(history) == 1:
            close = history[0]["close"]
            return TradeDecision(
                direction="BUY",
                stop_loss=close - 100.0,
                take_profit=close + 200.0,
                size=1.0,
                reason="test_entry",
            )
        return None


def test_backtester_applies_spread_slippage_commission_and_swap():
    costs = CostModel(
        point_value=1.0,
        slippage_points=2.0,
        commission_per_lot=5.0,
        swap_per_lot_per_day=3.0,
        contract_size=1.0,
    )
    bt = Backtester(cost_model=costs)

    # Candle 0: open BUY at mid 1000 + half_spread(5) + slip(2) = 1007
    # Candle 1 (1 day later): hits TP at 1200 -> exit = 1200 - slip(2) = 1198
    candles = [
        {"time": 1700000000, "open": 995, "high": 1005, "low": 990, "close": 1000, "spread": 10},
        {"time": 1700086400, "open": 1000, "high": 1210, "low": 995, "close": 1200, "spread": 10},
    ]

    result = bt.run(candles, DummyBuyOnceStrategy(), starting_equity=10000.0)
    assert result.trade_count == 1
    t = result.trades[0]
    assert t.exit_reason == "take_profit"
    assert t.entry_price == 1007.0
    assert t.exit_price == 1198.0
    assert t.commission == 10.0  # 2 * 5.0 * 1.0
    assert t.swap == 3.0  # 1 day * 3.0 * 1.0
    assert t.gross_pnl == 191.0  # 1198 - 1007
    assert t.net_pnl == 178.0  # 191 - 10 - 3
    assert result.ending_equity == 10178.0


def test_backtester_out_of_sample_split():
    bt = Backtester()
    candles = [
        {
            "time": 1700000000 + i * 3600,
            "open": 1000 + i * 10,
            "high": 1020 + i * 10,
            "low": 990 + i * 10,
            "close": 1010 + i * 10,
            "spread": 0,
        }
        for i in range(10)
    ]

    oos = bt.run_out_of_sample(candles, DummyBuyOnceStrategy(), split_ratio=0.7)
    assert oos.split_index == 7
    assert oos.in_sample.trade_count == 1
    assert oos.out_of_sample.trade_count == 1
