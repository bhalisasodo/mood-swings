import math

from mood_swings.backtester import TradeDecision
from mood_swings.strategies.trend_following import _atr

MAGIC_NUMBER = 1002


def _rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    gains = []
    losses = []
    for i in range(-period, 0):
        diff = closes[i] - closes[i - 1]
        gains.append(max(0.0, diff))
        losses.append(max(0.0, -diff))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _bollinger(closes: list[float], period: int = 20, num_std: float = 2.0) -> tuple[float, float, float]:
    window = closes[-period:]
    mean = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    std = math.sqrt(variance)
    return mean - num_std * std, mean, mean + num_std * std


class RangeTradingStrategy:
    """Bollinger Band touch with RSI extreme on closed candles."""

    magic_number: int = MAGIC_NUMBER
    name: str = "Range trading"

    def __init__(
        self,
        bb_period: int = 20,
        bb_std: float = 2.0,
        rsi_period: int = 14,
        rsi_low: float = 30.0,
        rsi_high: float = 70.0,
        atr_mult: float = 1.5,
    ) -> None:
        self.bb_period = bb_period
        self.bb_std = bb_std
        self.rsi_period = rsi_period
        self.rsi_low = rsi_low
        self.rsi_high = rsi_high
        self.atr_mult = atr_mult

    def on_candle(self, history: list[dict]) -> TradeDecision | None:
        if len(history) < max(self.bb_period, self.rsi_period + 1):
            return None

        closes = [float(c["close"]) for c in history]
        lower, _, upper = _bollinger(closes, self.bb_period, self.bb_std)
        rsi = _rsi(closes, self.rsi_period)
        atr = _atr(history, 14)
        if atr <= 0:
            return None

        price = closes[-1]
        if price <= lower and rsi <= self.rsi_low:
            return TradeDecision(
                direction="BUY",
                stop_loss=round(price - self.atr_mult * atr, 5),
                reason=f"BB lower touch ({price:.2f} <= {lower:.2f}) & RSI {rsi:.1f}",
            )
        if price >= upper and rsi >= self.rsi_high:
            return TradeDecision(
                direction="SELL",
                stop_loss=round(price + self.atr_mult * atr, 5),
                reason=f"BB upper touch ({price:.2f} >= {upper:.2f}) & RSI {rsi:.1f}",
            )
        return None
