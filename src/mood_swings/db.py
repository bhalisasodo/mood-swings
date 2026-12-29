import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS candles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    time INTEGER NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    tick_volume INTEGER NOT NULL,
    spread INTEGER NOT NULL,
    UNIQUE(symbol, timeframe, time)
);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket INTEGER UNIQUE,
    magic_number INTEGER,
    time_open TEXT NOT NULL,
    time_close TEXT,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    strategy TEXT,
    regime TEXT,
    entry_price REAL NOT NULL,
    stop_loss REAL NOT NULL,
    exit_price REAL,
    size REAL NOT NULL,
    spread REAL DEFAULT 0.0,
    swap REAL DEFAULT 0.0,
    commission REAL DEFAULT 0.0,
    slippage REAL DEFAULT 0.0,
    profit_r REAL,
    profit_currency REAL,
    entry_reason TEXT,
    exit_reason TEXT,
    notes TEXT,
    tags TEXT
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    strategy TEXT NOT NULL,
    regime TEXT NOT NULL,
    direction TEXT NOT NULL,
    status TEXT NOT NULL, -- 'executed', 'rejected', 'skipped'
    reason TEXT
);

CREATE TABLE IF NOT EXISTS account_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    balance REAL NOT NULL,
    equity REAL NOT NULL,
    margin REAL NOT NULL,
    free_margin REAL NOT NULL,
    daily_pnl REAL DEFAULT 0.0,
    drawdown_pct REAL DEFAULT 0.0
);
"""


def init_db(db_path: Path) -> None:
    """Initialize the SQLite database and create tables if they don't exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def insert_candles(
    db_path: Path,
    symbol: str,
    timeframe: str,
    candles: list[dict],
) -> int:
    """Insert closed candles into the database, ignoring duplicates. Returns inserted count."""
    if not candles:
        return 0
    sql = """
    INSERT OR IGNORE INTO candles (
        symbol, timeframe, time, open, high, low, close, tick_volume, spread
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    rows = [
        (
            symbol,
            timeframe,
            int(c["time"]),
            float(c["open"]),
            float(c["high"]),
            float(c["low"]),
            float(c["close"]),
            int(c["tick_volume"]),
            int(c.get("spread", 0)),
        )
        for c in candles
    ]
    with get_connection(db_path) as conn:
        cur = conn.executemany(sql, rows)
        return cur.rowcount


def insert_trade(db_path: Path, trade: dict) -> int:
    """Insert a manual or automated trade into the journal. Returns the new trade ID."""
    sql = """
    INSERT INTO trades (
        ticket, magic_number, time_open, time_close, symbol, direction,
        strategy, regime, entry_price, stop_loss, exit_price, size,
        spread, swap, commission, slippage, profit_r, profit_currency,
        entry_reason, exit_reason, notes, tags
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    with get_connection(db_path) as conn:
        cur = conn.execute(
            sql,
            (
                trade.get("ticket"),
                trade.get("magic_number"),
                trade["time_open"],
                trade.get("time_close"),
                trade["symbol"],
                trade["direction"],
                trade.get("strategy"),
                trade.get("regime"),
                float(trade["entry_price"]),
                float(trade["stop_loss"]),
                float(trade["exit_price"]) if trade.get("exit_price") is not None else None,
                float(trade["size"]),
                float(trade.get("spread", 0.0)),
                float(trade.get("swap", 0.0)),
                float(trade.get("commission", 0.0)),
                float(trade.get("slippage", 0.0)),
                float(trade["profit_r"]) if trade.get("profit_r") is not None else None,
                float(trade["profit_currency"]) if trade.get("profit_currency") is not None else None,
                trade.get("entry_reason"),
                trade.get("exit_reason"),
                trade.get("notes"),
                trade.get("tags"),
            ),
        )
        return int(cur.lastrowid)


def update_trade(db_path: Path, trade_id: int, updates: dict) -> bool:
    """Update mutable fields on a trade (notes, tags, exit_price, etc.)."""
    allowed = {
        "time_close",
        "exit_price",
        "spread",
        "swap",
        "commission",
        "slippage",
        "profit_r",
        "profit_currency",
        "exit_reason",
        "notes",
        "tags",
    }
    fields = {k: v for k, v in updates.items() if k in allowed}
    if not fields:
        return False

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [trade_id]
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE trades SET {set_clause} WHERE id = ?", values)
        return cur.rowcount > 0


def get_trades(
    db_path: Path,
    symbol: str | None = None,
    strategy: str | None = None,
    regime: str | None = None,
    is_open: bool | None = None,
) -> list[dict]:
    """Fetch trades with optional filters."""
    clauses = []
    params: list = []
    if symbol:
        clauses.append("symbol = ?")
        params.append(symbol)
    if strategy:
        clauses.append("strategy = ?")
        params.append(strategy)
    if regime:
        clauses.append("regime = ?")
        params.append(regime)
    if is_open is True:
        clauses.append("time_close IS NULL")
    elif is_open is False:
        clauses.append("time_close IS NOT NULL")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM trades {where} ORDER BY time_open DESC, id DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def insert_signal(db_path: Path, signal: dict) -> int:
    """Log an executed, rejected, or skipped signal."""
    sql = """
    INSERT INTO signals (
        timestamp, symbol, timeframe, strategy, regime, direction, status, reason
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    with get_connection(db_path) as conn:
        cur = conn.execute(
            sql,
            (
                signal["timestamp"],
                signal["symbol"],
                signal["timeframe"],
                signal["strategy"],
                signal["regime"],
                signal["direction"],
                signal["status"],
                signal.get("reason"),
            ),
        )
        return int(cur.lastrowid)


def get_signals(db_path: Path, status: str | None = None, limit: int = 100) -> list[dict]:
    """Fetch logged signals, optionally filtered by status."""
    where = "WHERE status = ?" if status else ""
    params: list = [status] if status else []
    params.append(limit)
    sql = f"SELECT * FROM signals {where} ORDER BY timestamp DESC, id DESC LIMIT ?"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def _compute_group_stats(trades: list[dict]) -> dict:
    """Compute win rate, average R, profit factor, and trade count for a list of closed trades."""
    count = len(trades)
    if count == 0:
        return {"trade_count": 0, "win_rate": 0.0, "avg_r": 0.0, "profit_factor": 0.0}

    wins = [t for t in trades if (t.get("profit_currency") or 0.0) > 0]
    r_values = [t["profit_r"] for t in trades if t.get("profit_r") is not None]
    gross_profit = sum(t["profit_currency"] for t in trades if (t.get("profit_currency") or 0.0) > 0)
    gross_loss = abs(sum(t["profit_currency"] for t in trades if (t.get("profit_currency") or 0.0) < 0))

    win_rate = round((len(wins) / count) * 100.0, 2)
    avg_r = round(sum(r_values) / len(r_values), 3) if r_values else 0.0
    if gross_loss > 0:
        profit_factor = round(gross_profit / gross_loss, 2)
    elif gross_profit > 0:
        profit_factor = None
    else:
        profit_factor = 0.0

    return {
        "trade_count": count,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "profit_factor": profit_factor,
    }


def get_dashboard_summary(db_path: Path, starting_equity: float = 10000.0) -> dict:
    """Compute open positions, equity curve, drawdown, and breakdowns by strategy and regime."""
    all_trades = get_trades(db_path)
    open_positions = [t for t in all_trades if t["time_close"] is None]
    closed_trades = sorted(
        [t for t in all_trades if t["time_close"] is not None],
        key=lambda t: (t["time_close"], t["id"]),
    )

    equity = starting_equity
    peak = starting_equity
    max_drawdown_pct = 0.0
    equity_curve = []

    for t in closed_trades:
        pnl = float(t.get("profit_currency") or 0.0)
        equity += pnl
        if equity > peak:
            peak = equity
        dd_pct = ((peak - equity) / peak) * 100.0 if peak > 0 else 0.0
        if dd_pct > max_drawdown_pct:
            max_drawdown_pct = dd_pct
        equity_curve.append(
            {
                "time": t["time_close"],
                "equity": round(equity, 2),
                "drawdown_pct": round(dd_pct, 2),
            }
        )

    by_strategy: dict[str, list[dict]] = {}
    by_regime: dict[str, list[dict]] = {}
    for t in closed_trades:
        strat = t.get("strategy") or "Unassigned"
        reg = t.get("regime") or "Unassigned"
        by_strategy.setdefault(strat, []).append(t)
        by_regime.setdefault(reg, []).append(t)

    overall = _compute_group_stats(closed_trades)
    overall["max_drawdown_pct"] = round(max_drawdown_pct, 2)
    overall["current_equity"] = round(equity, 2)

    return {
        "overall": overall,
        "open_positions": open_positions,
        "equity_curve": equity_curve,
        "by_strategy": {k: _compute_group_stats(v) for k, v in by_strategy.items()},
        "by_regime": {k: _compute_group_stats(v) for k, v in by_regime.items()},
    }

