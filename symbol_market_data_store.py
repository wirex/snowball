"""Persistent per-symbol market-data storage backed by SQLite.

Each ticker owns one SQLite file. KIS collectors append normalized completed
candles and fetch diagnostics; every market engine reads the same stored rows.
No trading decisions or broker order state belong in this store.
"""
from __future__ import annotations

import json
import math
import os
from contextlib import closing
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable


_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}$")


class SymbolMarketDataStore:
    """Thread-safe SQLite store with one database file per market symbol."""

    def __init__(
        self,
        root_dir: str | os.PathLike,
        *,
        retention_days: int = 90,
        busy_timeout_ms: int = 10000,
    ) -> None:
        self.root_dir = Path(root_dir).expanduser()
        self.retention_days = max(7, int(retention_days))
        self.busy_timeout_ms = max(1000, int(busy_timeout_ms))
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    @staticmethod
    def normalize_symbol(symbol: str) -> str:
        value = str(symbol or "").strip().upper()
        if not _SYMBOL_RE.fullmatch(value):
            raise ValueError(f"invalid market symbol: {symbol!r}")
        return value

    def db_path(self, symbol: str) -> Path:
        ticker = self.normalize_symbol(symbol)
        return self.root_dir / f"{ticker}.sqlite3"

    def symbol_lock(self, symbol: str) -> threading.RLock:
        ticker = self.normalize_symbol(symbol)
        with self._locks_guard:
            lock = self._locks.get(ticker)
            if lock is None:
                lock = threading.RLock()
                self._locks[ticker] = lock
            return lock

    def _connect(self, symbol: str) -> sqlite3.Connection:
        path = self.db_path(symbol)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            str(path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS candles (
                interval_minutes INTEGER NOT NULL,
                timestamp REAL NOT NULL,
                exchange TEXT NOT NULL DEFAULT '',
                session TEXT NOT NULL DEFAULT '',
                cycle_key TEXT NOT NULL DEFAULT '',
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL DEFAULT 0,
                fetched_at REAL NOT NULL,
                source_timezone TEXT NOT NULL DEFAULT '',
                raw_local_date TEXT NOT NULL DEFAULT '',
                raw_local_time TEXT NOT NULL DEFAULT '',
                raw_kst_date TEXT NOT NULL DEFAULT '',
                raw_kst_time TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (interval_minutes, timestamp, exchange, session)
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_candles_cycle_interval_time
            ON candles (cycle_key, interval_minutes, timestamp)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_candles_interval_time
            ON candles (interval_minutes, timestamp)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS fetch_state (
                interval_minutes INTEGER NOT NULL,
                exchange TEXT NOT NULL DEFAULT '',
                session TEXT NOT NULL DEFAULT '',
                cycle_key TEXT NOT NULL DEFAULT '',
                bucket_key TEXT NOT NULL DEFAULT '',
                attempted_at REAL NOT NULL,
                success INTEGER NOT NULL DEFAULT 0,
                raw_rows INTEGER NOT NULL DEFAULT 0,
                parsed_rows INTEGER NOT NULL DEFAULT 0,
                output1_fields TEXT NOT NULL DEFAULT '[]',
                output2_fields TEXT NOT NULL DEFAULT '[]',
                message_code TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (interval_minutes, exchange, session, cycle_key)
            )
            """
        )
        return connection

    @staticmethod
    def _finite(value: Any, default: float | None = None) -> float | None:
        try:
            result = float(value)
            return result if math.isfinite(result) else default
        except (TypeError, ValueError, OverflowError):
            return default

    def upsert_candles(
        self,
        symbol: str,
        bars: Iterable[dict[str, Any]],
        *,
        interval_minutes: int,
        exchange: str,
        session: str,
        cycle_key: str,
        fetched_at: float | None = None,
    ) -> int:
        ticker = self.normalize_symbol(symbol)
        interval = max(1, int(interval_minutes))
        exchange_text = str(exchange or "").upper().strip()
        session_text = str(session or "").upper().strip()
        cycle_text = str(cycle_key or "").strip()
        fetch_time = self._finite(fetched_at, time.time()) or time.time()
        prepared = []
        for bar in bars or ():
            if not isinstance(bar, dict):
                continue
            stamp = self._finite(bar.get("timestamp"))
            close = self._finite(bar.get("close"))
            if stamp is None or stamp <= 0 or close is None or close <= 0:
                continue
            open_price = self._finite(bar.get("open"), close)
            high = self._finite(bar.get("high"), max(close, open_price or close))
            low = self._finite(bar.get("low"), min(close, open_price or close))
            volume = self._finite(bar.get("volume"), 0.0) or 0.0
            prepared.append((
                interval, stamp, exchange_text, session_text,
                str(bar.get("cycle_key") or cycle_text),
                open_price if open_price is not None else close,
                max(close, high if high is not None else close),
                min(close, low if low is not None else close),
                close, max(0.0, volume), fetch_time,
                str(bar.get("_source_timezone") or ""),
                str(bar.get("_raw_local_date") or ""),
                str(bar.get("_raw_local_time") or ""),
                str(bar.get("_raw_kst_date") or ""),
                str(bar.get("_raw_kst_time") or ""),
            ))
        if not prepared:
            return 0

        statement = """
            INSERT INTO candles (
                interval_minutes, timestamp, exchange, session, cycle_key,
                open, high, low, close, volume, fetched_at, source_timezone,
                raw_local_date, raw_local_time, raw_kst_date, raw_kst_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(interval_minutes, timestamp, exchange, session)
            DO UPDATE SET
                cycle_key=excluded.cycle_key,
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                volume=excluded.volume,
                fetched_at=excluded.fetched_at,
                source_timezone=excluded.source_timezone,
                raw_local_date=excluded.raw_local_date,
                raw_local_time=excluded.raw_local_time,
                raw_kst_date=excluded.raw_kst_date,
                raw_kst_time=excluded.raw_kst_time
        """
        with self.symbol_lock(ticker):
            with closing(self._connect(ticker)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    connection.executemany(statement, prepared)
                    cutoff = fetch_time - self.retention_days * 86400.0
                    connection.execute(
                        "DELETE FROM candles WHERE timestamp < ?", (cutoff,)
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
        return len(prepared)

    def read_candles(
        self,
        symbol: str,
        *,
        interval_minutes: int,
        cycle_key: str | None = None,
        limit: int = 1200,
        exchange: str | None = None,
    ) -> list[dict[str, Any]]:
        ticker = self.normalize_symbol(symbol)
        interval = max(1, int(interval_minutes))
        count = max(1, min(10000, int(limit)))
        with closing(self._connect(ticker)) as connection:
            clauses = ["interval_minutes=?"]
            params: list[Any] = [interval]
            if cycle_key is not None:
                clauses.append("cycle_key=?")
                params.append(str(cycle_key))
            if exchange is not None:
                clauses.append("exchange=?")
                params.append(str(exchange).upper().strip())
            params.append(count * 6)
            rows = connection.execute(
                "SELECT * FROM candles WHERE "
                + " AND ".join(clauses)
                + " ORDER BY timestamp DESC, fetched_at DESC LIMIT ?",
                tuple(params),
            ).fetchall()

        # A timestamp can be returned by multiple KIS exchange routes. Keep
        # the most recently fetched route for that timestamp, then sort forward.
        selected: dict[float, sqlite3.Row] = {}
        for row in rows:
            stamp = float(row["timestamp"])
            current = selected.get(stamp)
            if current is None or float(row["fetched_at"]) > float(current["fetched_at"]):
                selected[stamp] = row
        ordered = [selected[key] for key in sorted(selected)][-count:]
        return [
            {
                "timestamp": float(row["timestamp"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
                "_source_exchange": str(row["exchange"] or ""),
                "_source_session": str(row["session"] or ""),
                "_source_timezone": str(row["source_timezone"] or ""),
                "_fetched_at": float(row["fetched_at"]),
                "_raw_local_date": str(row["raw_local_date"] or ""),
                "_raw_local_time": str(row["raw_local_time"] or ""),
                "_raw_kst_date": str(row["raw_kst_date"] or ""),
                "_raw_kst_time": str(row["raw_kst_time"] or ""),
            }
            for row in ordered
        ]

    def latest_cycle_key(
        self, symbol: str, *, interval_minutes: int = 5
    ) -> str:
        ticker = self.normalize_symbol(symbol)
        with closing(self._connect(ticker)) as connection:
            row = connection.execute(
                """
                SELECT cycle_key
                FROM candles
                WHERE interval_minutes=? AND cycle_key<>''
                GROUP BY cycle_key
                ORDER BY MAX(timestamp) DESC
                LIMIT 1
                """,
                (max(1, int(interval_minutes)),),
            ).fetchone()
        return str(row["cycle_key"] or "") if row else ""

    def get_fetch_state(
        self,
        symbol: str,
        *,
        interval_minutes: int,
        exchange: str,
        session: str,
        cycle_key: str,
    ) -> dict[str, Any] | None:
        ticker = self.normalize_symbol(symbol)
        with closing(self._connect(ticker)) as connection:
            row = connection.execute(
                """
                SELECT * FROM fetch_state
                WHERE interval_minutes=? AND exchange=? AND session=? AND cycle_key=?
                """,
                (
                    max(1, int(interval_minutes)),
                    str(exchange or "").upper().strip(),
                    str(session or "").upper().strip(),
                    str(cycle_key or ""),
                ),
            ).fetchone()
        return dict(row) if row else None

    def should_fetch(
        self,
        symbol: str,
        *,
        interval_minutes: int,
        exchange: str,
        session: str,
        cycle_key: str,
        bucket_key: str,
    ) -> bool:
        state = self.get_fetch_state(
            symbol,
            interval_minutes=interval_minutes,
            exchange=exchange,
            session=session,
            cycle_key=cycle_key,
        )
        return not state or str(state.get("bucket_key") or "") != str(bucket_key)

    def record_fetch(
        self,
        symbol: str,
        *,
        interval_minutes: int,
        exchange: str,
        session: str,
        cycle_key: str,
        bucket_key: str,
        attempted_at: float,
        success: bool,
        raw_rows: int = 0,
        parsed_rows: int = 0,
        output1_fields: Iterable[str] = (),
        output2_fields: Iterable[str] = (),
        message_code: str = "",
        message: str = "",
    ) -> None:
        ticker = self.normalize_symbol(symbol)
        values = (
            max(1, int(interval_minutes)),
            str(exchange or "").upper().strip(),
            str(session or "").upper().strip(),
            str(cycle_key or ""),
            str(bucket_key or ""),
            float(attempted_at),
            1 if success else 0,
            max(0, int(raw_rows)),
            max(0, int(parsed_rows)),
            json.dumps(sorted({str(x) for x in output1_fields}), ensure_ascii=False),
            json.dumps(sorted({str(x) for x in output2_fields}), ensure_ascii=False),
            str(message_code or "")[:80],
            str(message or "")[:240],
        )
        with self.symbol_lock(ticker):
            with closing(self._connect(ticker)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    connection.execute(
                    """
                    INSERT INTO fetch_state (
                        interval_minutes, exchange, session, cycle_key, bucket_key,
                        attempted_at, success, raw_rows, parsed_rows,
                        output1_fields, output2_fields, message_code, message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(interval_minutes, exchange, session, cycle_key)
                    DO UPDATE SET
                        bucket_key=excluded.bucket_key,
                        attempted_at=excluded.attempted_at,
                        success=excluded.success,
                        raw_rows=excluded.raw_rows,
                        parsed_rows=excluded.parsed_rows,
                        output1_fields=excluded.output1_fields,
                        output2_fields=excluded.output2_fields,
                        message_code=excluded.message_code,
                        message=excluded.message
                    """,
                    values,
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise

    def symbol_summary(self, symbol: str) -> dict[str, Any]:
        ticker = self.normalize_symbol(symbol)
        with closing(self._connect(ticker)) as connection:
            candles = connection.execute(
                """
                SELECT interval_minutes, COUNT(*) AS row_count,
                       MAX(timestamp) AS latest_timestamp
                FROM candles GROUP BY interval_minutes
                ORDER BY interval_minutes
                """
            ).fetchall()
            fetches = connection.execute(
                """
                SELECT interval_minutes, exchange, session, bucket_key,
                       attempted_at, success, raw_rows, parsed_rows,
                       output1_fields, output2_fields, message_code, message
                FROM fetch_state
                ORDER BY attempted_at DESC
                LIMIT 12
                """
            ).fetchall()
        return {
            "symbol": ticker,
            "db_path": str(self.db_path(ticker)),
            "candles": [dict(row) for row in candles],
            "recent_fetches": [dict(row) for row in fetches],
        }


def install_symbol_market_data_store(namespace: dict[str, Any]) -> dict[str, Any]:
    """Create the persistent per-symbol store in the shared server namespace."""
    existing = namespace.get("SYMBOL_MARKET_DATA_STORE")
    if isinstance(existing, SymbolMarketDataStore):
        store = existing
    else:
        system_dir = str(namespace.get("SYS_DIR") or ".")
        root = namespace.get("SYMBOL_MARKET_DATA_DB_DIR") or os.path.join(
            system_dir, "market_data_db"
        )
        store = SymbolMarketDataStore(root)
    namespace["SYMBOL_MARKET_DATA_STORE"] = store
    namespace.setdefault("SYMBOL_MARKET_DATA_DB_DIR", str(store.root_dir))
    return {"SYMBOL_MARKET_DATA_STORE": store}
