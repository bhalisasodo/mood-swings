from mood_swings.regime.hmm import GaussianHMMRegimeDetector
from mood_swings.risk import RiskManager, SymbolSpec
from mood_swings.router import RegimeRouter
from mood_swings.strategies.breakout import MAGIC_NUMBER as BREAKOUT_MAGIC, BreakoutStrategy
from mood_swings.strategies.range_trading import MAGIC_NUMBER as RANGE_MAGIC, RangeTradingStrategy


def test_range_trading_strategy_buy_signal():
    strat = RangeTradingStrategy(bb_period=20, rsi_period=14, rsi_low=35.0)
    assert strat.magic_number == RANGE_MAGIC

    # 20 flat candles around 100, then a sharp drop to 90 -> below lower BB and low RSI
    candles = [
        {"time": 1700000000 + i * 3600, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "tick_volume": 50}
        for i in range(20)
    ]
    candles.append(
        {"time": 1700000000 + 20 * 3600, "open": 100.0, "high": 100.5, "low": 89.5, "close": 90.0, "tick_volume": 80}
    )

    decision = strat.on_candle(candles)
    assert decision is not None
    assert decision.direction == "BUY"
    assert decision.stop_loss < 90.0


def test_breakout_strategy_with_volume_spike():
    strat = BreakoutStrategy(lookback=20, volume_mult=1.5)
    assert strat.magic_number == BREAKOUT_MAGIC

    candles = [
        {"time": 1700000000 + i * 3600, "open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0, "tick_volume": 100}
        for i in range(20)
    ]
    candles.append(
        {"time": 1700000000 + 20 * 3600, "open": 101.0, "high": 106.0, "low": 100.5, "close": 105.0, "tick_volume": 250}
    )

    decision = strat.on_candle(candles)
    assert decision is not None
    assert decision.direction == "BUY"
    assert decision.stop_loss < 105.0


def test_hmm_regime_detector_fits_and_predicts():
    detector = GaussianHMMRegimeDetector(n_states=3, confidence_threshold=0.4)
    candles = []
    # Mix of calm ranging, trending, and volatile candles
    for i in range(60):
        if i < 20:
            c = {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.1 if i % 2 == 0 else 99.9}
        elif i < 40:
            base = 100.0 + (i - 20) * 1.0
            c = {"open": base, "high": base + 1.5, "low": base - 0.5, "close": base + 1.0}
        else:
            base = 120.0 + (i - 40) * 2.0
            c = {"open": base, "high": base + 5.0, "low": base - 3.0, "close": base + 3.0}
        candles.append(c)

    detector.fit(candles, n_iter=10)
    regime, conf = detector.predict(candles)
    assert regime in {"Trending", "Ranging", "Volatility expanding", "Unclear"}
    assert 0.0 <= conf <= 1.0


def test_regime_router_stays_out_when_unclear():
    detector = GaussianHMMRegimeDetector()  # unfitted -> always returns Unclear
    router = RegimeRouter(detector=detector, risk_manager=RiskManager())

    candles = [{"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "tick_volume": 100}] * 25
    routed = router.evaluate(
        symbol="BTCUSD",
        history=candles,
        equity=10000.0,
        daily_pnl=0.0,
        peak_equity=10000.0,
        open_positions=[],
        spec=SymbolSpec(min_lot=0.01, lot_step=0.01, contract_size=1.0),
    )
    assert routed.regime == "Unclear"
    assert routed.status == "skipped"
    assert routed.decision is None
