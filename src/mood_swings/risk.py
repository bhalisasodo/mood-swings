import math
from dataclasses import dataclass


@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 0.005  # 0.5% of equity
    max_positions_per_symbol: int = 1
    max_total_positions: int = 2
    max_daily_loss_pct: float = 0.02  # 2% daily loss limit
    max_drawdown_pct: float = 0.10  # 10% drawdown halt


@dataclass
class SymbolSpec:
    min_lot: float
    lot_step: float
    contract_size: float = 1.0


@dataclass
class OpenPosition:
    symbol: str
    magic_number: int | None = None


@dataclass
class RiskCheckResult:
    approved: bool
    lot_size: float = 0.0
    reason: str = ""


class RiskManager:
    """Enforces all portfolio and per-trade risk rules."""

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()
        self.kill_switch_active: bool = False
        self.drawdown_halted: bool = False

    def activate_kill_switch(self) -> None:
        self.kill_switch_active = True

    def deactivate_kill_switch(self) -> None:
        self.kill_switch_active = False

    def reset_drawdown_halt(self) -> None:
        """Manual reset required after a 10% drawdown halt."""
        self.drawdown_halted = False

    def evaluate_entry(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        equity: float,
        daily_pnl: float,
        peak_equity: float,
        open_positions: list[OpenPosition],
        spec: SymbolSpec,
    ) -> RiskCheckResult:
        if self.kill_switch_active:
            return RiskCheckResult(False, reason="Kill switch is active")

        if self.drawdown_halted:
            return RiskCheckResult(False, reason="Halted due to 10% drawdown (manual reset required)")

        if peak_equity > 0:
            dd_pct = (peak_equity - equity) / peak_equity
            if dd_pct >= self.config.max_drawdown_pct:
                self.drawdown_halted = True
                return RiskCheckResult(False, reason=f"Max drawdown reached ({dd_pct:.2%})")

        if equity > 0 and daily_pnl <= -(equity * self.config.max_daily_loss_pct):
            return RiskCheckResult(False, reason="Daily loss limit (2%) reached")

        if stop_loss <= 0:
            return RiskCheckResult(False, reason="Server-side stop loss is required")
        if direction == "BUY" and stop_loss >= entry_price:
            return RiskCheckResult(False, reason="BUY stop loss must be below entry price")
        if direction == "SELL" and stop_loss <= entry_price:
            return RiskCheckResult(False, reason="SELL stop loss must be above entry price")

        if len(open_positions) >= self.config.max_total_positions:
            return RiskCheckResult(False, reason="Max total open positions (2) reached")

        symbol_count = sum(1 for p in open_positions if p.symbol == symbol)
        if symbol_count >= self.config.max_positions_per_symbol:
            return RiskCheckResult(False, reason=f"Max positions for {symbol} (1) reached")

        stop_distance = abs(entry_price - stop_loss)
        if stop_distance <= 0:
            return RiskCheckResult(False, reason="Stop distance must be positive")

        risk_amount = equity * self.config.risk_per_trade_pct
        min_lot_risk = spec.min_lot * stop_distance * spec.contract_size
        if min_lot_risk > risk_amount:
            return RiskCheckResult(
                False,
                reason=f"Minimum lot ({spec.min_lot}) risks {min_lot_risk:.2f} > 0.5% ({risk_amount:.2f})",
            )

        raw_lots = risk_amount / (stop_distance * spec.contract_size)
        steps = math.floor(raw_lots / spec.lot_step)
        lot_size = round(max(spec.min_lot, steps * spec.lot_step), 8)

        return RiskCheckResult(True, lot_size=lot_size, reason="Approved")
