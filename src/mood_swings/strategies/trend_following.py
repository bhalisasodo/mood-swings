from mood_swings.backtester import TradeDecision

MAGIC_NUMBER = 1001


def _ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    result = [values[0]]
    for v in values[1:]:
        result.append(v * k + result[-1] * (1.0 - k))
    return result


def _sma(values: list[float], period: int) -> float:
    return sum(values[-period:]) / period


def _atr(candles: list[dict], period: int = 14) -> float:
    if len(candles) < period + 1:
        return 0.0
    trs = []
    for i in range(-period, 0):
        high = float(candles[i]["high"])
        low = float(candles[i]["low"])
        prev_close = float(candles[i - 1]["close"])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return sum(trs) / period


class TrendFollowingStrategy:
    """50/200 moving average direction + MACD confirmation on closed candles."""

    magic_number: int = MAGIC_NUMBER
    name: str = "Trend following"

    def __init__(self, atr_mult: float = 2.0) -> None:
        self.atr_mult = atr_mult

    def on_candle(self, history: list[dict]) -> TradeDecision | None:
        if len(history) < 200:
            return None

        closes = [float(c["close"]) for c in history]
        ma50 = _sma(closes, 50)
        ma200 = _sma(closes, 200)

        ema12 = _ema(closes, 12)
        ema26 = _ema(closes, 26)
        macd_line = [a - b for a, b in zip(ema12, ema26)]
        signal_line = _ema(macd_line, 9)

        macd_now = macd_line[-1]
        sig_now = signal_line[-1]
        atr = _atr(history, 14)
        if atr <= 0:
            return None

        price = closes[-1]
        if ma50 > ma200 and macd_now > sig_now:
            return TradeDecision(
                direction="BUY",
                stop_loss=round(price - self.atr_mult * atr, 5),
                reason="MA50 > MA200 and MACD > Signal",
            )
        if ma50 < ma200 and macd_now < sig_now:
            return TradeDecision(
                direction="SELL",
                stop_loss=round(price + self.atr_mult * atr, 5),
                reason="MA50 < MA200 and MACD < Signal",
            )
        return None
