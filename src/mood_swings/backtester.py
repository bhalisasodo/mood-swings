from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class CostModel:
    """Trading cost model for backtesting."""

    point_value: float = 1.0
    slippage_points: float = 0.0
    commission_per_lot: float = 0.0  # per side; round-trip = 2 * commission_per_lot * size
    swap_per_lot_per_day: float = 0.0
    contract_size: float = 1.0
    default_spread_points: float = 0.0


@dataclass
class TradeDecision:
    """Signal returned by a strategy on a closed candle."""

    direction: str  # "BUY" or "SELL"
    stop_loss: float
    take_profit: float | None = None
    size: float = 0.1
    reason: str = ""


class StrategyProtocol(Protocol):
    """Protocol for strategies evaluated by the backtester."""

    def on_candle(self, history: list[dict]) -> TradeDecision | None: ...


@dataclass
class BacktestTrade:
    time_open: int
    time_close: int
    direction: str
    entry_price: float
    exit_price: float
    stop_loss: float
    size: float
    spread_cost: float
    slippage_cost: float
    commission: float
    swap: float
    gross_pnl: float
    net_pnl: float
    profit_r: float
    exit_reason: str


@dataclass
class BacktestResult:
    starting_equity: float
    ending_equity: float
    net_pnl: float
    trade_count: int
    win_rate: float
    avg_r: float
    profit_factor: float | None
    max_drawdown_pct: float
    trades: list[BacktestTrade] = field(default_factory=list)


@dataclass
class OutOfSampleResult:
    split_index: int
    in_sample: BacktestResult
    out_of_sample: BacktestResult


class Backtester:
    """Event-driven closed-candle backtester with spread, swap, commission, and slippage."""

    def __init__(self, cost_model: CostModel | None = None) -> None:
        self.costs = cost_model or CostModel()

    def run(
        self,
        candles: list[dict],
        strategy: StrategyProtocol,
        starting_equity: float = 10000.0,
    ) -> BacktestResult:
        equity = starting_equity
        peak = starting_equity
        max_dd_pct = 0.0
        trades: list[BacktestTrade] = []
        open_pos: dict | None = None

        for i, candle in enumerate(candles):
            # 1. Check if open position hits SL or TP on this candle
            if open_pos is not None:
                exit_info = self._check_exit(open_pos, candle)
                if exit_info is not None:
                    exit_price, exit_reason = exit_info
                    trade = self._close_position(open_pos, candle["time"], exit_price, exit_reason)
                    trades.append(trade)
                    equity += trade.net_pnl
                    if equity > peak:
                        peak = equity
                    dd_pct = ((peak - equity) / peak) * 100.0 if peak > 0 else 0.0
                    if dd_pct > max_dd_pct:
                        max_dd_pct = dd_pct
                    open_pos = None

            # 2. Evaluate strategy on closed candles up to i
            if open_pos is None:
                decision = strategy.on_candle(candles[: i + 1])
                if decision is not None:
                    open_pos = self._open_position(decision, candle)

        # Force-close any remaining open position at the last candle's close
        if open_pos is not None and candles:
            last = candles[-1]
            trade = self._close_position(open_pos, last["time"], float(last["close"]), "end_of_data")
            trades.append(trade)
            equity += trade.net_pnl
            if equity > peak:
                peak = equity
            dd_pct = ((peak - equity) / peak) * 100.0 if peak > 0 else 0.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct

        return self._summarize(starting_equity, equity, max_dd_pct, trades)

    def run_out_of_sample(
        self,
        candles: list[dict],
        strategy: StrategyProtocol,
        split_ratio: float = 0.7,
        starting_equity: float = 10000.0,
    ) -> OutOfSampleResult:
        if not 0.1 <= split_ratio <= 0.9:
            raise ValueError("split_ratio must be between 0.1 and 0.9")
        split_idx = int(len(candles) * split_ratio)
        is_result = self.run(candles[:split_idx], strategy, starting_equity=starting_equity)
        oos_result = self.run(candles[split_idx:], strategy, starting_equity=starting_equity)
        return OutOfSampleResult(
            split_index=split_idx,
            in_sample=is_result,
            out_of_sample=oos_result,
        )

    def _open_position(self, decision: TradeDecision, candle: dict) -> dict:
        spread_pts = float(candle.get("spread", self.costs.default_spread_points))
        half_spread = (spread_pts * self.costs.point_value) / 2.0
        slip = self.costs.slippage_points * self.costs.point_value
        mid = float(candle["close"])

        if decision.direction == "BUY":
            entry_price = mid + half_spread + slip
        else:
            entry_price = mid - half_spread - slip

        return {
            "time_open": int(candle["time"]),
            "direction": decision.direction,
            "entry_price": entry_price,
            "stop_loss": float(decision.stop_loss),
            "take_profit": float(decision.take_profit) if decision.take_profit is not None else None,
            "size": float(decision.size),
            "spread_cost": spread_pts * self.costs.point_value * float(decision.size) * self.costs.contract_size,
            "slippage_pts": slip,
        }

    def _check_exit(self, pos: dict, candle: dict) -> tuple[float, str] | None:
        high = float(candle["high"])
        low = float(candle["low"])
        sl = pos["stop_loss"]
        tp = pos["take_profit"]

        if pos["direction"] == "BUY":
            if low <= sl:
                return sl, "stop_loss"
            if tp is not None and high >= tp:
                return tp, "take_profit"
        else:
            if high >= sl:
                return sl, "stop_loss"
            if tp is not None and low <= tp:
                return tp, "take_profit"
        return None

    def _close_position(
        self, pos: dict, time_close: int, raw_exit: float, exit_reason: str
    ) -> BacktestTrade:
        slip = pos["slippage_pts"]
        if pos["direction"] == "BUY":
            exit_price = raw_exit - slip
            price_diff = exit_price - pos["entry_price"]
        else:
            exit_price = raw_exit + slip
            price_diff = pos["entry_price"] - exit_price

        size = pos["size"]
        gross_pnl = price_diff * size * self.costs.contract_size
        commission = 2.0 * self.costs.commission_per_lot * size
        days_held = max(0.0, (int(time_close) - pos["time_open"]) / 86400.0)
        swap = self.costs.swap_per_lot_per_day * size * days_held
        slippage_cost = 2.0 * slip * size * self.costs.contract_size
        net_pnl = gross_pnl - commission - swap

        risk_per_unit = abs(pos["entry_price"] - pos["stop_loss"])
        risk_currency = risk_per_unit * size * self.costs.contract_size
        profit_r = round(net_pnl / risk_currency, 3) if risk_currency > 0 else 0.0

        return BacktestTrade(
            time_open=pos["time_open"],
            time_close=int(time_close),
            direction=pos["direction"],
            entry_price=round(pos["entry_price"], 5),
            exit_price=round(exit_price, 5),
            stop_loss=pos["stop_loss"],
            size=size,
            spread_cost=round(pos["spread_cost"], 4),
            slippage_cost=round(slippage_cost, 4),
            commission=round(commission, 4),
            swap=round(swap, 4),
            gross_pnl=round(gross_pnl, 4),
            net_pnl=round(net_pnl, 4),
            profit_r=profit_r,
            exit_reason=exit_reason,
        )

    def _summarize(
        self,
        starting_equity: float,
        ending_equity: float,
        max_dd_pct: float,
        trades: list[BacktestTrade],
    ) -> BacktestResult:
        count = len(trades)
        if count == 0:
            return BacktestResult(
                starting_equity=starting_equity,
                ending_equity=round(ending_equity, 2),
                net_pnl=0.0,
                trade_count=0,
                win_rate=0.0,
                avg_r=0.0,
                profit_factor=0.0,
                max_drawdown_pct=0.0,
                trades=[],
            )

        wins = [t for t in trades if t.net_pnl > 0]
        gross_profit = sum(t.net_pnl for t in trades if t.net_pnl > 0)
        gross_loss = abs(sum(t.net_pnl for t in trades if t.net_pnl < 0))
        pf: float | None
        if gross_loss > 0:
            pf = round(gross_profit / gross_loss, 2)
        elif gross_profit > 0:
            pf = None
        else:
            pf = 0.0

        return BacktestResult(
            starting_equity=starting_equity,
            ending_equity=round(ending_equity, 2),
            net_pnl=round(ending_equity - starting_equity, 2),
            trade_count=count,
            win_rate=round((len(wins) / count) * 100.0, 2),
            avg_r=round(sum(t.profit_r for t in trades) / count, 3),
            profit_factor=pf,
            max_drawdown_pct=round(max_dd_pct, 2),
            trades=trades,
        )
