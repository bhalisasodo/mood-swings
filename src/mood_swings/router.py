from dataclasses import dataclass

from mood_swings.backtester import TradeDecision
from mood_swings.regime.hmm import GaussianHMMRegimeDetector, RegimeLabel
from mood_swings.risk import OpenPosition, RiskCheckResult, RiskManager, SymbolSpec
from mood_swings.strategies.breakout import BreakoutStrategy
from mood_swings.strategies.range_trading import RangeTradingStrategy
from mood_swings.strategies.trend_following import TrendFollowingStrategy


@dataclass
class RoutedSignal:
    regime: RegimeLabel
    confidence: float
    strategy_name: str | None
    magic_number: int | None
    decision: TradeDecision | None
    risk_result: RiskCheckResult | None
    status: str  # "executed", "rejected", "skipped"
    reason: str


class RegimeRouter:
    """Routes closed-candle history through the HMM regime detector, strategy, and RiskManager."""

    def __init__(
        self,
        detector: GaussianHMMRegimeDetector,
        risk_manager: RiskManager,
        trend_strategy: TrendFollowingStrategy | None = None,
        range_strategy: RangeTradingStrategy | None = None,
        breakout_strategy: BreakoutStrategy | None = None,
    ) -> None:
        self.detector = detector
        self.risk_manager = risk_manager
        self.strategies = {
            "Trending": trend_strategy or TrendFollowingStrategy(),
            "Ranging": range_strategy or RangeTradingStrategy(),
            "Volatility expanding": breakout_strategy or BreakoutStrategy(),
        }

    def evaluate(
        self,
        symbol: str,
        history: list[dict],
        equity: float,
        daily_pnl: float,
        peak_equity: float,
        open_positions: list[OpenPosition],
        spec: SymbolSpec,
    ) -> RoutedSignal:
        regime, confidence = self.detector.predict(history)
        if regime == "Unclear" or regime not in self.strategies:
            return RoutedSignal(
                regime=regime,
                confidence=confidence,
                strategy_name=None,
                magic_number=None,
                decision=None,
                risk_result=None,
                status="skipped",
                reason="Regime is Unclear; staying out",
            )

        strategy = self.strategies[regime]
        decision = strategy.on_candle(history)
        if decision is None:
            return RoutedSignal(
                regime=regime,
                confidence=confidence,
                strategy_name=strategy.name,
                magic_number=strategy.magic_number,
                decision=None,
                risk_result=None,
                status="skipped",
                reason=f"No entry signal from {strategy.name}",
            )

        entry_price = float(history[-1]["close"])
        risk_res = self.risk_manager.evaluate_entry(
            symbol=symbol,
            direction=decision.direction,
            entry_price=entry_price,
            stop_loss=decision.stop_loss,
            equity=equity,
            daily_pnl=daily_pnl,
            peak_equity=peak_equity,
            open_positions=open_positions,
            spec=spec,
        )

        if not risk_res.approved:
            return RoutedSignal(
                regime=regime,
                confidence=confidence,
                strategy_name=strategy.name,
                magic_number=strategy.magic_number,
                decision=decision,
                risk_result=risk_res,
                status="rejected",
                reason=risk_res.reason,
            )

        decision.size = risk_res.lot_size
        return RoutedSignal(
            regime=regime,
            confidence=confidence,
            strategy_name=strategy.name,
            magic_number=strategy.magic_number,
            decision=decision,
            risk_result=risk_res,
            status="executed",
            reason=decision.reason,
        )
