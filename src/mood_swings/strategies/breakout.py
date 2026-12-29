from mood_swings.backtester import TradeDecision
from mood_swings.strategies.trend_following import _atr

MAGIC_NUMBER = 1003


class BreakoutStrategy:
    """Close beyond recent range with a tick volume spike on closed candles."""

    magic_number: int = MAGIC_NUMBER
    name: str = "Breakout"

    def __init__(
        self,
        lookback: int = 20,
        volume_mult: float = 1.5,
        atr_mult: float = 1.5,
    ) -> None:
        self.lookback = lookback
        self.volume_mult = volume_mult
        self.atr_mult = atr_mult

    def on_candle(self, history: list[dict]) -> TradeDecision | None:
        if len(history) < self.lookback + 1:
            return None

        recent = history[-(self.lookback + 1) : -1]
        current = history[-1]

        recent_high = max(float(c["high"]) for c in recent)
        recent_low = min(float(c["low"]) for c in recent)
        avg_vol = sum(int(c["tick_volume"]) for c in recent) / len(recent)
        cur_vol = int(current["tick_volume"])

        if avg_vol <= 0 or cur_vol < avg_vol * self.volume_mult:
            return None

        atr = _atr(history, 14)
        if atr <= 0:
            return None

        close = float(current["close"])
        if close > recent_high:
            return TradeDecision(
                direction="BUY",
                stop_loss=round(close - self.atr_mult * atr, 5),
                reason=f"Breakout above {recent_high:.2f} with volume {cur_vol}",
            )
        if close < recent_low:
            return TradeDecision(
                direction="SELL",
                stop_loss=round(close + self.atr_mult * atr, 5),
                reason=f"Breakdown below {recent_low:.2f} with volume {cur_vol}",
            )
        return None
