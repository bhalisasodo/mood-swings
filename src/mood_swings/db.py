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
