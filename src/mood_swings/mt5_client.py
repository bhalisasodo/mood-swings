from typing import Any

from mood_swings.config import Settings

try:
    import MetaTrader5 as mt5  # type: ignore
except ImportError:
    mt5 = None


class MT5ConnectionError(RuntimeError):
    """Raised when MT5 initialization, login, or safety checks fail."""


class MT5Client:
    """Wrapper around the official MetaTrader5 package with demo-only safety."""

    # MT5 account_info().trade_mode values:
    # 0 = ACCOUNT_TRADE_MODE_DEMO, 1 = CONTEST, 2 = REAL
    TRADE_MODE_DEMO = 0

    def __init__(self, settings: Settings, mt5_module: Any = None) -> None:
        self.settings = settings
        self._mt5 = mt5_module if mt5_module is not None else mt5
        self._connected = False

    def connect(self) -> None:
        """Initialize MT5 terminal, log in, and verify demo-only safety guard."""
        if self._mt5 is None:
            raise MT5ConnectionError(
                "MetaTrader5 package is not available (Windows-only)."
            )

        init_kwargs: dict[str, Any] = {}
        if self.settings.mt5_path:
            init_kwargs["path"] = self.settings.mt5_path

        if not self._mt5.initialize(**init_kwargs):
            raise MT5ConnectionError(
                f"MT5 initialize() failed: {self._mt5.last_error()}"
            )

        if self.settings.mt5_login:
            authorized = self._mt5.login(
                login=self.settings.mt5_login,
                password=self.settings.mt5_password,
                server=self.settings.mt5_server,
            )
            if not authorized:
                self._mt5.shutdown()
                raise MT5ConnectionError(
                    f"MT5 login() failed: {self._mt5.last_error()}"
                )

        account = self._mt5.account_info()
        if account is None:
            self._mt5.shutdown()
            raise MT5ConnectionError("Failed to retrieve MT5 account_info().")

        if account.trade_mode != self.TRADE_MODE_DEMO and not self.settings.allow_live_trading:
            self._mt5.shutdown()
            raise MT5ConnectionError(
                "Refusing to run on a non-demo (live/contest) account. "
                "Set ALLOW_LIVE_TRADING=true in .env by hand to override."
            )

        self._connected = True

    def disconnect(self) -> None:
        """Shut down MT5 connection."""
        if self._mt5 is not None and self._connected:
            self._mt5.shutdown()
            self._connected = False

    def get_open_positions(self, symbol: str | None = None) -> list[Any]:
        """Read open positions from MT5 (used on startup/reconnect to avoid duplicates)."""
        self._ensure_connected()
        positions = (
            self._mt5.positions_get(symbol=symbol)
            if symbol
            else self._mt5.positions_get()
        )
        return list(positions) if positions else []

    def get_closed_candles(
        self, symbol: str, timeframe: int, count: int = 500
    ) -> list[dict[str, Any]]:
        """Fetch closed candles only (start_pos=1 skips the currently forming candle)."""
        self._ensure_connected()
        rates = self._mt5.copy_rates_from_pos(symbol, timeframe, 1, count)
        if rates is None:
            return []
        return [
            {
                "time": int(r["time"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "tick_volume": int(r["tick_volume"]),
                "spread": int(r["spread"]),
            }
            for r in rates
        ]

    def _ensure_connected(self) -> None:
        if not self._connected or self._mt5 is None:
            raise MT5ConnectionError("MT5Client is not connected.")
