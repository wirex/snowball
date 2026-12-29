"""KIS market-data adapters and USA completed-candle collection runtime."""
from __future__ import annotations

VERSION = "12.29.05"

from server_runtime_binding import bind_server_function
import threading
import time



def _symbol_market_db_number(value, default=None):
    try:
        if value in (None, ""):
            return default
        result = float(str(value).replace(",", "").strip())
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _symbol_market_db_connection(symbol):
    """Open that symbol's own persistent SQLite database file."""
    import os
    import sqlite3

    ticker = str(symbol or "").upper().strip()
    safe_ticker = "".join(
        char for char in ticker
        if char.isalnum() or char in ("_", "-", ".")
    )
    if not ticker or safe_ticker != ticker:
        raise ValueError(f"invalid market-data symbol: {symbol!r}")
    configured_dir = str(globals().get("SYMBOL_MARKET_DB_DIR") or "").strip()
    if not configured_dir:
        root = str(globals().get("SYS_DIR") or "").strip() or os.path.join(os.getcwd(), "data")
        configured_dir = os.path.join(root, "symbol_market_db")
    db_dir = os.path.abspath(os.path.expanduser(configured_dir))
    os.makedirs(db_dir, exist_ok=True)
    db_path = os.path.join(db_dir, f"{ticker}.sqlite3")
    connection = sqlite3.connect(db_path, timeout=8.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=8000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS symbol_snapshot (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            symbol TEXT NOT NULL,
            snapshot_json TEXT,
            fetch_status TEXT NOT NULL DEFAULT 'NO_DATA',
            last_error TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            source_exchange TEXT NOT NULL DEFAULT '',
            session TEXT NOT NULL DEFAULT '',
            bar_timestamp REAL,
            updated_at REAL NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS symbol_trend_context (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            symbol TEXT NOT NULL,
            trend_json TEXT NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS symbol_bars (
            interval_minutes INTEGER NOT NULL,
            bar_timestamp REAL NOT NULL,
            source_exchange TEXT NOT NULL DEFAULT '',
            source_timezone TEXT NOT NULL DEFAULT '',
            source_session TEXT NOT NULL DEFAULT '',
            cycle_key TEXT NOT NULL DEFAULT '',
            raw_local_date TEXT NOT NULL DEFAULT '',
            raw_local_time TEXT NOT NULL DEFAULT '',
            raw_kst_date TEXT NOT NULL DEFAULT '',
            raw_kst_time TEXT NOT NULL DEFAULT '',
            open REAL,
            high REAL,
            low REAL,
            close REAL NOT NULL,
            volume REAL NOT NULL DEFAULT 0,
            fetched_at REAL NOT NULL,
            PRIMARY KEY (
                interval_minutes, bar_timestamp, source_exchange
            )
        );
        CREATE INDEX IF NOT EXISTS idx_symbol_bars_lookup
            ON symbol_bars(interval_minutes, bar_timestamp DESC);
        CREATE TABLE IF NOT EXISTS symbol_fetch_state (
            interval_minutes INTEGER NOT NULL,
            source_exchange TEXT NOT NULL,
            source_session TEXT NOT NULL,
            cycle_key TEXT NOT NULL,
            bucket_key TEXT NOT NULL,
            attempted_at REAL NOT NULL,
            success INTEGER NOT NULL DEFAULT 0,
            raw_rows INTEGER NOT NULL DEFAULT 0,
            parsed_rows INTEGER NOT NULL DEFAULT 0,
            output1_fields TEXT NOT NULL DEFAULT '[]',
            output2_fields TEXT NOT NULL DEFAULT '[]',
            message_code TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (
                interval_minutes, source_exchange, source_session, cycle_key
            )
        );
        """
    )
    # Upgrade databases created by early 12.02.15 previews in place.
    existing_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(symbol_bars)")
    }
    migrations = (
        ("source_session", "TEXT NOT NULL DEFAULT ''"),
        ("cycle_key", "TEXT NOT NULL DEFAULT ''"),
        ("raw_local_date", "TEXT NOT NULL DEFAULT ''"),
        ("raw_local_time", "TEXT NOT NULL DEFAULT ''"),
        ("raw_kst_date", "TEXT NOT NULL DEFAULT ''"),
        ("raw_kst_time", "TEXT NOT NULL DEFAULT ''"),
    )
    for column, declaration in migrations:
        if column not in existing_columns:
            connection.execute(
                f"ALTER TABLE symbol_bars ADD COLUMN {column} {declaration}"
            )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_symbol_bars_cycle_lookup
        ON symbol_bars(interval_minutes, cycle_key, bar_timestamp DESC)
        """
    )
    connection.execute("PRAGMA user_version=2")
    return connection


def _symbol_market_db_upsert_snapshot(
    symbol, snapshot, fetch_status="READY", last_error="", now_ts=None,
):
    """Write one symbol's latest snapshot; an empty fetch never erases the last good row."""
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        raise ValueError("symbol is required")
    updated_at = float(now_ts if now_ts is not None else time.time())
    status = str(fetch_status or ("READY" if isinstance(snapshot, dict) else "NO_DATA")).upper()
    error = str(last_error or "")[:500]
    snapshot_json = None
    source = ""
    source_exchange = ""
    session = ""
    bar_timestamp = None
    if isinstance(snapshot, dict):
        # Separate response receive time from the market candle timestamp.
        snapshot = dict(snapshot)
        if status == "READY":
            snapshot["received_at"] = updated_at
        snapshot_json = json.dumps(
            snapshot, ensure_ascii=False, separators=(",", ":"), default=str
        )
        source = str(snapshot.get("source") or "KIS OpenAPI")
        source_exchange = str(snapshot.get("source_exchange") or "")
        session = str(snapshot.get("session") or "")
        bar_timestamp = _symbol_market_db_number(snapshot.get("timestamp"), None)

    connection = _symbol_market_db_connection(ticker)
    try:
        connection.execute(
            """
            INSERT INTO symbol_snapshot (
                id, symbol, snapshot_json, fetch_status, last_error, source,
                source_exchange, session, bar_timestamp, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                symbol = excluded.symbol,
                snapshot_json = COALESCE(excluded.snapshot_json, symbol_snapshot.snapshot_json),
                fetch_status = excluded.fetch_status,
                last_error = excluded.last_error,
                source = COALESCE(NULLIF(excluded.source, ''), symbol_snapshot.source),
                source_exchange = COALESCE(NULLIF(excluded.source_exchange, ''), symbol_snapshot.source_exchange),
                session = COALESCE(NULLIF(excluded.session, ''), symbol_snapshot.session),
                bar_timestamp = COALESCE(excluded.bar_timestamp, symbol_snapshot.bar_timestamp),
                updated_at = excluded.updated_at
            """,
            (
                ticker, snapshot_json, status, error, source, source_exchange,
                session, bar_timestamp, updated_at,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return True


def _symbol_market_db_upsert_bars(
    symbol, interval_minutes, bars, source_exchange="",
    source_timezone="", fetched_at=None, max_rows=None,
    source_session="", cycle_key="",
):
    """Persist only fully completed bars in that symbol's own database."""
    ticker = str(symbol or "").upper().strip()
    interval = max(1, int(interval_minutes))
    exchange = str(source_exchange or "").upper().strip()
    zone = str(source_timezone or "").strip()
    fetched = float(fetched_at if fetched_at is not None else time.time())
    keep_rows = int(max_rows or (1200 if interval == 1 else 500))
    values = []
    for bar in list(bars or []):
        if not isinstance(bar, dict):
            continue
        stamp = _symbol_market_db_number(bar.get("timestamp"), None)
        close = _symbol_market_db_number(bar.get("close"), None)
        if stamp is None or close is None or close <= 0:
            continue
        if stamp + interval * 60.0 > fetched:
            continue
        open_price = _symbol_market_db_number(bar.get("open"), close)
        high = _symbol_market_db_number(bar.get("high"), max(close, open_price or close))
        low = _symbol_market_db_number(bar.get("low"), min(close, open_price or close))
        volume = _symbol_market_db_number(bar.get("volume"), 0.0) or 0.0
        values.append((
            interval, stamp, exchange,
            str(bar.get("_source_timezone") or zone),
            str(bar.get("_source_session") or source_session or "").upper(),
            str(bar.get("_cycle_key") or cycle_key or ""),
            str(bar.get("_raw_local_date") or ""),
            str(bar.get("_raw_local_time") or ""),
            str(bar.get("_raw_kst_date") or ""),
            str(bar.get("_raw_kst_time") or ""),
            open_price, max(close, high or close), min(close, low or close),
            close, max(0.0, volume), fetched,
        ))
    if not ticker or not values:
        return 0
    connection = _symbol_market_db_connection(ticker)
    try:
        connection.executemany(
            """
            INSERT OR REPLACE INTO symbol_bars (
                interval_minutes, bar_timestamp, source_exchange,
                source_timezone, source_session, cycle_key,
                raw_local_date, raw_local_time, raw_kst_date, raw_kst_time,
                open, high, low, close, volume, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values,
        )
        connection.execute(
            """
            DELETE FROM symbol_bars
            WHERE interval_minutes = ?
              AND rowid NOT IN (
                  SELECT rowid FROM symbol_bars
                  WHERE interval_minutes = ?
                  ORDER BY bar_timestamp DESC LIMIT ?
              )
            """,
            (interval, interval, keep_rows),
        )
        connection.commit()
    finally:
        connection.close()
    return len(values)


def _symbol_market_db_get_bars(
    symbol, interval_minutes, max_bars=1200, now_ts=None,
    cycle_key=None, source_exchange=None, source_session=None,
):
    """Read one symbol's completed bars, oldest to newest."""
    ticker = str(symbol or "").upper().strip()
    interval = max(1, int(interval_minutes))
    limit = max(1, int(max_bars))
    connection = _symbol_market_db_connection(ticker)
    try:
        clauses = ["interval_minutes = ?"]
        params = [interval]
        if cycle_key is not None:
            clauses.append("cycle_key = ?")
            params.append(str(cycle_key))
        if source_exchange is not None:
            clauses.append("source_exchange = ?")
            params.append(str(source_exchange).upper().strip())
        if source_session is not None:
            clauses.append("source_session = ?")
            params.append(str(source_session).upper().strip())
        params.append(limit * 6)
        rows = connection.execute(
            "SELECT bar_timestamp, source_exchange, source_timezone, "
            "source_session, cycle_key, raw_local_date, raw_local_time, "
            "raw_kst_date, raw_kst_time, open, high, low, close, volume, fetched_at "
            "FROM symbol_bars WHERE "
            + " AND ".join(clauses)
            + " ORDER BY bar_timestamp DESC, fetched_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
    finally:
        connection.close()
    # Resolve duplicate timestamps returned by multiple exchanges using the
    # latest fetch. This preserves exchange handoffs without double-counting.
    selected = {}
    for row in rows:
        stamp = float(row["bar_timestamp"])
        prior = selected.get(stamp)
        if prior is None or float(row["fetched_at"]) > float(prior["fetched_at"]):
            selected[stamp] = row
    result = []
    for stamp in sorted(selected):
        row = selected[stamp]
        item = {
            "timestamp": stamp,
            "open": float(row["open"] or 0.0),
            "high": float(row["high"] or 0.0),
            "low": float(row["low"] or 0.0),
            "close": float(row["close"] or 0.0),
            "volume": float(row["volume"] or 0.0),
            "_source_timezone": str(row["source_timezone"] or ""),
            "_source_exchange": str(row["source_exchange"] or ""),
            "_source_session": str(row["source_session"] or ""),
            "_cycle_key": str(row["cycle_key"] or ""),
            "_raw_local_date": str(row["raw_local_date"] or ""),
            "_raw_local_time": str(row["raw_local_time"] or ""),
            "_raw_kst_date": str(row["raw_kst_date"] or ""),
            "_raw_kst_time": str(row["raw_kst_time"] or ""),
            "_fetched_at": float(row["fetched_at"]),
        }
        if now_ts is None or stamp + interval * 60.0 <= float(now_ts):
            result.append(item)
    return result[-limit:]


def _symbol_market_db_get_slow_5m_history(symbol, now_ts=None, max_bars=720):
    """Merge slow-context bars only from the ETF's configured KIS exchanges.

    Native KIS 5m candles take precedence over complete 1m aggregates. Each
    exchange is aggregated independently so a 5m bucket can never be assembled
    from minute candles belonging to different venues. Unconfigured/legacy
    venue rows are excluded rather than contaminating the slow trend.
    """
    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return []
    allowed_exchanges = {
        "IEF": ("NAS", "BAQ"),
        "UUP": ("AMS", "BAA"),
    }.get(ticker, ())
    if not allowed_exchanges:
        return []
    current_ts = float(now_ts if now_ts is not None else time.time())
    limit = max(1, int(max_bars))
    from forecast_engine import (
        _aggregate_completed_five_minute_bars,
        _normalize_native_five_minute_bars,
    )

    native_by_bucket = {}
    aggregate_by_bucket = {}
    for exchange in allowed_exchanges:
        native_rows = _symbol_market_db_get_bars(
            ticker, 5, max_bars=limit, now_ts=current_ts,
            cycle_key=None, source_exchange=exchange,
        )
        minute_rows = _symbol_market_db_get_bars(
            ticker, 1, max_bars=1200, now_ts=current_ts,
            cycle_key=None, source_exchange=exchange,
        )
        # Exchange order is a deterministic preference when the same bucket
        # was stored by both the regular and daytime feed.
        for bar in _normalize_native_five_minute_bars(native_rows):
            bucket = int(bar["bucket"])
            native_by_bucket.setdefault(bucket, dict(bar))
        for bar in _aggregate_completed_five_minute_bars(minute_rows):
            bucket = int(bar["bucket"])
            aggregate_by_bucket.setdefault(bucket, dict(bar))

    # A native 5m record wins over any 1m-derived record for the same bucket.
    combined = dict(aggregate_by_bucket)
    combined.update(native_by_bucket)
    return [
        combined[bucket] for bucket in sorted(combined)
    ][-limit:]


def _symbol_market_db_latest_cycle_key(
    symbol, interval_minutes=5, source_exchange=None, source_session=None,
):
    """Return the latest stored cycle, optionally restricted to one exchange."""
    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return ""
    clauses = ["interval_minutes=?", "cycle_key<>''"]
    params = [max(1, int(interval_minutes))]
    if source_exchange is not None:
        clauses.append("source_exchange=?")
        params.append(str(source_exchange or "").upper().strip())
    if source_session is not None:
        clauses.append("source_session=?")
        params.append(str(source_session or "").upper().strip())
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            "SELECT cycle_key FROM symbol_bars WHERE "
            + " AND ".join(clauses)
            + " GROUP BY cycle_key ORDER BY MAX(bar_timestamp) DESC LIMIT 1",
            tuple(params),
        ).fetchone()
    finally:
        connection.close()
    return str(row["cycle_key"] or "") if row else ""


def _symbol_market_db_get_fetch_state(
    symbol, interval_minutes, source_exchange, source_session, cycle_key,
):
    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            """
            SELECT * FROM symbol_fetch_state
            WHERE interval_minutes=? AND source_exchange=?
              AND source_session=? AND cycle_key=?
            """,
            (
                max(1, int(interval_minutes)),
                str(source_exchange or "").upper().strip(),
                str(source_session or "").upper().strip(),
                str(cycle_key or ""),
            ),
        ).fetchone()
    finally:
        connection.close()
    return dict(row) if row is not None else None


def _symbol_market_db_should_fetch(
    symbol, interval_minutes, source_exchange, source_session,
    cycle_key, bucket_key,
):
    state = _symbol_market_db_get_fetch_state(
        symbol, interval_minutes, source_exchange, source_session, cycle_key
    )
    return not state or str(state.get("bucket_key") or "") != str(bucket_key)


def _symbol_market_db_record_fetch(
    symbol, interval_minutes, source_exchange, source_session, cycle_key,
    bucket_key, attempted_at, success, raw_rows=0, parsed_rows=0,
    output1_fields=(), output2_fields=(), message_code="", message="",
):
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return False
    connection = _symbol_market_db_connection(ticker)
    try:
        connection.execute(
            """
            INSERT INTO symbol_fetch_state (
                interval_minutes, source_exchange, source_session, cycle_key,
                bucket_key, attempted_at, success, raw_rows, parsed_rows,
                output1_fields, output2_fields, message_code, message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(interval_minutes, source_exchange, source_session, cycle_key)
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
            (
                max(1, int(interval_minutes)),
                str(source_exchange or "").upper().strip(),
                str(source_session or "").upper().strip(),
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
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return True


def _symbol_market_db_get_snapshot(symbol, now_ts=None):
    """Look up one symbol's stored snapshot and recalculate age from its real bar timestamp."""
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None
    current_ts = float(now_ts if now_ts is not None else time.time())
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            "SELECT * FROM symbol_snapshot WHERE id = 1"
        ).fetchone()
    finally:
        connection.close()
    if row is None or not row["snapshot_json"]:
        return None
    try:
        snapshot = json.loads(row["snapshot_json"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(snapshot, dict):
        return None

    bar_timestamp = _symbol_market_db_number(row["bar_timestamp"], None)
    # Freshness for all symbols is based on successful response receive time.
    # Original candle timestamps remain untouched for trend/momentum analysis.
    received_at = _symbol_market_db_number(snapshot.get("received_at"), None)
    if (
        received_at is None
        and str(row["fetch_status"] or "").upper() == "READY"
    ):
        # Legacy snapshots written before received_at was added.
        received_at = _symbol_market_db_number(row["updated_at"], None)
    if received_at is not None:
        # On a failed fetch, keep aging from the last successful receipt;
        # never use the failed attempt's updated_at as a fresh quote time.
        snapshot["age_sec"] = max(0.0, current_ts - received_at)
        snapshot["price_age_basis"] = "successful_response_received_at"
    trend_received_at = _symbol_market_db_number(
        snapshot.get("trend_source_received_at"), None
    )
    if trend_received_at is not None:
        # Trend freshness is the time this completed-bar dataset was received
        # by the runtime, not the market candle's original timestamp.
        snapshot["trend_age_sec"] = max(
            0.0, current_ts - trend_received_at
        )
        snapshot["trend_age_basis"] = "successful_5m_data_received_at"
    else:
        # Compatibility for snapshots written before received_at was added.
        trend_timestamp = _symbol_market_db_number(
            snapshot.get("trend_source_timestamp"), None
        )
        if trend_timestamp is not None:
            snapshot["trend_age_sec"] = max(
                0.0, current_ts - (trend_timestamp + 300.0)
            )
            snapshot["trend_age_basis"] = "completed_5m_bar_timestamp_legacy"
    snapshot["symbol_db"] = {
        "symbol": ticker,
        "updated_at": float(row["updated_at"] or 0.0),
        "fetch_status": str(row["fetch_status"] or "NO_DATA"),
        "last_error": str(row["last_error"] or ""),
        "bar_timestamp": bar_timestamp,
    }
    return snapshot


def _symbol_market_db_upsert_trend_context(symbol, trend, now_ts=None):
    """Persist the last successfully computed USA slow-ETF trend in its symbol DB."""
    import json

    ticker = str(symbol or "").upper().strip()
    if ticker not in {"IEF", "UUP"} or not isinstance(trend, dict):
        return False
    score = _symbol_market_db_number(trend.get("trend_score"), None)
    bar_timestamp = _symbol_market_db_number(
        trend.get("last_bar_timestamp"), None
    )
    if score is None or bar_timestamp is None or not bool(trend.get("ready")):
        return False
    payload = dict(trend)
    payload["trend_score"] = max(-100.0, min(100.0, float(score)))
    payload["last_bar_timestamp"] = float(bar_timestamp)
    payload["ready"] = True
    updated_at = float(now_ts if now_ts is not None else time.time())
    connection = _symbol_market_db_connection(ticker)
    try:
        connection.execute(
            """
            INSERT INTO symbol_trend_context(id, symbol, trend_json, updated_at)
            VALUES(1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                symbol=excluded.symbol,
                trend_json=excluded.trend_json,
                updated_at=excluded.updated_at
            """,
            (ticker, json.dumps(payload, ensure_ascii=False), updated_at),
        )
        connection.commit()
    finally:
        connection.close()
    return True


def _symbol_market_db_get_trend_context(symbol):
    """Read the last persisted valid slow-context trend from a symbol's DB."""
    import json

    ticker = str(symbol or "").upper().strip()
    if ticker not in {"IEF", "UUP"}:
        return None
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            "SELECT trend_json, updated_at FROM symbol_trend_context WHERE id = 1"
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    try:
        trend = json.loads(row["trend_json"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(trend, dict) or not bool(trend.get("ready")):
        return None
    if _symbol_market_db_number(trend.get("trend_score"), None) is None:
        return None
    if _symbol_market_db_number(trend.get("last_bar_timestamp"), None) is None:
        return None
    trend["cache_updated_at"] = float(row["updated_at"] or 0.0)
    return trend


def _symbol_market_db_get_snapshots(symbols, now_ts=None):
    """Read each requested symbol from its own SQLite database file."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    result = {}
    errors = {}
    for symbol in symbols:
        ticker = str(symbol).upper()
        snapshot = _symbol_market_db_get_snapshot(
            ticker, now_ts=current_ts
        )
        result[ticker] = snapshot
        database_state = (
            snapshot.get("symbol_db")
            if isinstance(snapshot, dict) else None
        )
        error = str((database_state or {}).get("last_error") or "")
        if error:
            errors[ticker] = error
    result["source"] = "KIS OpenAPI per-symbol database"
    result["errors"] = errors
    return result



def _market_data_runtime_default():
    """Create shared domestic and USA snapshot cache slots.

    U.S. ETF records live independently in per-symbol SQLite files;
    both market engines share the one USA aggregate read cache.
    """
    return {
        "KOR": {"snapshot": None, "fetched_at": 0.0},
        "USA": {"snapshot": None, "fetched_at": 0.0},
    }


def _market_data_cached_snapshot(
    mode,
    snapshot_key,
    fetched_at_key,
    ttl_sec,
    fetcher,
    force=False,
    allow_fetch=True,
    now_ts=None,
):
    """Get a cached market snapshot using one lock per market.

    KOR domestic and KOR U.S.-context snapshots retain separate cache slots but
    share the KOR fetch lock. USA snapshots use an independent lock. Source
    selection and cache lifetimes remain specific to each collector.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        raise ValueError(f"unsupported market data mode: {mode}")

    runtime = MARKET_DATA_RUNTIME.setdefault(mode, {})
    current_ts = float(now_ts if now_ts is not None else time.time())
    cached = runtime.get(snapshot_key)
    try:
        cached_at = float(runtime.get(fetched_at_key) or 0.0)
    except (TypeError, ValueError, OverflowError):
        cached_at = 0.0

    if not allow_fetch:
        return cached if isinstance(cached, dict) else None
    if (
        not force
        and isinstance(cached, dict)
        and current_ts - cached_at < float(ttl_sec)
    ):
        return cached

    lock = MARKET_DATA_FETCH_LOCKS[mode]
    with lock:
        cached = runtime.get(snapshot_key)
        try:
            cached_at = float(runtime.get(fetched_at_key) or 0.0)
        except (TypeError, ValueError, OverflowError):
            cached_at = 0.0

        if not allow_fetch:
            return cached if isinstance(cached, dict) else None
        if (
            not force
            and isinstance(cached, dict)
            and current_ts - cached_at < float(ttl_sec)
        ):
            return cached

        snapshot = fetcher(now_ts=current_ts)
        runtime[snapshot_key] = snapshot
        runtime[fetched_at_key] = current_ts
        return snapshot


def _kis_market_regime_pick(row, keys, default=None):
    if not isinstance(row, dict):
        return default
    lowered = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        value = lowered.get(str(key).lower())
        if value not in (None, ""):
            return value
    return default


def _kis_market_regime_float(row, keys, default=None):
    value = _kis_market_regime_pick(row, keys, None)
    if value in (None, ""):
        return default
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError, OverflowError):
        return default


def _kis_market_regime_parse_bars(
    payload, is_index=False, source_timezone="America/New_York",
    now_ts=None, session=None,
):
    """Normalize KIS OHLC rows using exchange-local time, or KST time if needed."""
    if not isinstance(payload, dict):
        return []
    raw_rows = payload.get("output2") or payload.get("output") or []
    if isinstance(raw_rows, dict):
        raw_rows = [raw_rows]
    if not isinstance(raw_rows, list):
        return []

    requested_zone = str(source_timezone or "America/New_York").strip()

    def _row_clock(raw):
        local_date = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xymd", "stck_bsop_date", "data_date", "date", "trade_date"), ""
            )) if ch.isdigit()
        )[:8]
        local_time = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xhms", "stck_cntg_hour", "data_time", "time", "trade_time"), ""
            )) if ch.isdigit()
        )
        kst_date = "".join(
            ch for ch in str(_kis_market_regime_pick(raw, ("kymd",), "")) if ch.isdigit()
        )[:8]
        kst_time = "".join(
            ch for ch in str(_kis_market_regime_pick(raw, ("khms",), "")) if ch.isdigit()
        )
        normalized_session = str(session or "").upper().strip()
        if (
            normalized_session == "DAY"
            and len(kst_date) == 8 and len(kst_time) >= 4
        ):
            return kst_date, kst_time, "Asia/Seoul", local_date, local_time, kst_date, kst_time
        if len(local_date) == 8 and len(local_time) >= 4:
            return local_date, local_time, requested_zone, local_date, local_time, kst_date, kst_time
        if len(kst_date) == 8 and len(kst_time) >= 4:
            return kst_date, kst_time, "Asia/Seoul", local_date, local_time, kst_date, kst_time
        return "", "", requested_zone, local_date, local_time, kst_date, kst_time

    if requested_zone.upper() == "AUTO":
        now_value = float(now_ts if now_ts is not None else time.time())
        latest_naive = None
        latest_zone = "America/New_York"
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            date_key, time_key, row_zone, *_ = _row_clock(raw)
            if len(date_key) != 8 or len(time_key) < 4:
                continue
            time_key = time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00"
            try:
                candidate = datetime.strptime(
                    date_key + time_key, "%Y%m%d%H%M%S"
                )
            except ValueError:
                continue
            if latest_naive is None or candidate > latest_naive:
                latest_naive = candidate
                latest_zone = row_zone
        if latest_naive is None:
            return []
        if latest_zone == "Asia/Seoul":
            source_zone_name = "Asia/Seoul"
        else:
            zone_candidates = ("Asia/Seoul", "America/Chicago", "America/New_York")
            scored_zones = []
            for zone_name in zone_candidates:
                stamp = latest_naive.replace(tzinfo=ZoneInfo(zone_name)).timestamp()
                age = now_value - stamp
                if 0.0 <= age <= 36.0 * 3600.0:
                    rank = (0, age)
                elif -300.0 <= age < 0.0:
                    rank = (1, abs(age))
                else:
                    rank = (2, abs(age))
                scored_zones.append((rank, zone_name))
            source_zone_name = min(scored_zones, key=lambda item: item[0])[1]
    else:
        source_zone_name = requested_zone

    timezone_ny = ZoneInfo("America/New_York")
    rows = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        (
            date_key, time_key, row_zone_name,
            raw_local_date, raw_local_time, raw_kst_date, raw_kst_time,
        ) = _row_clock(raw)
        if len(date_key) != 8 or len(time_key) < 4:
            continue
        time_key = time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00"
        if requested_zone.upper() == "AUTO" and row_zone_name != "Asia/Seoul":
            row_zone_name = source_zone_name
        try:
            local_bar_time = datetime.strptime(
                date_key + time_key, "%Y%m%d%H%M%S"
            ).replace(tzinfo=ZoneInfo(row_zone_name)).astimezone(timezone_ny)
            timestamp = local_bar_time.timestamp()
        except (TypeError, ValueError, OverflowError):
            continue

        if is_index:
            close_keys = ("ovrs_nmix_prpr", "last", "close", "stck_prpr")
            open_keys = ("ovrs_prod_oprc", "optn_oprc", "open", "stck_oprc")
            high_keys = ("ovrs_prod_hgpr", "optn_hgpr", "high", "stck_hgpr")
            low_keys = ("ovrs_prod_lwpr", "optn_lwpr", "low", "stck_lwpr")
            volume_keys = ("cntg_vol", "acml_vol", "volume")
        else:
            close_keys = ("last", "last_price", "close", "stck_prpr", "clos")
            open_keys = ("open", "open_price", "stck_oprc", "oprc")
            high_keys = ("high", "high_price", "stck_hgpr", "hgpr")
            low_keys = ("low", "low_price", "stck_lwpr", "lwpr")
            volume_keys = ("evol", "last_qntt", "vol", "cntg_vol", "volume", "tvol", "acml_vol")

        close = _kis_market_regime_float(raw, close_keys)
        if close is None or close <= 0:
            continue
        open_price = _kis_market_regime_float(raw, open_keys, close)
        high = _kis_market_regime_float(raw, high_keys, max(close, open_price or close))
        low = _kis_market_regime_float(raw, low_keys, min(close, open_price or close))
        volume = _kis_market_regime_float(raw, volume_keys, 0.0) or 0.0
        rows.append({
            "timestamp": timestamp,
            "open": open_price if open_price is not None else close,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "volume": max(0.0, volume),
            "_source_timezone": row_zone_name,
            "_raw_local_date": raw_local_date,
            "_raw_local_time": raw_local_time,
            "_raw_kst_date": raw_kst_date,
            "_raw_kst_time": raw_kst_time,
        })
    rows.sort(key=lambda row: row["timestamp"])
    deduplicated = {row["timestamp"]: row for row in rows}
    return [deduplicated[key] for key in sorted(deduplicated)]

def _kis_market_regime_api_get(path, tr_id, params, timeout=7, tr_cont=""):
    """Call KIS and retry once only when the response explicitly says token expired."""
    base_url = str(CONFIG.get("URL_BASE") or "").strip()
    path_text = str(path or "").strip()
    is_mock = "openapivts" in base_url.lower()

    if is_mock and path_text.endswith("/inquire-time-itemchartprice"):
        raise RuntimeError(
            "KIS VTS는 해외주식 ETF 분봉조회 미지원으로 확인되어 QQQ/SOXX/VIXY/USO/IEF 5분봉을 받을 수 없습니다. "
            "실전 URL/계좌에서는 재시도하고, VTS에서는 2차 시세 공급자를 사용합니다."
        )

    headers = build_headers(tr_id)
    if not headers:
        config = CONFIG if isinstance(CONFIG, dict) else {}
        missing = [
            key for key in ("URL_BASE", "APP_KEY", "APP_SECRET")
            if not str(config.get(key) or "").strip()
        ]
        last_error = str(globals().get("KIS_TOKEN_LAST_ERROR") or "").strip()
        try:
            retry_after = float(globals().get("KIS_TOKEN_RETRY_AFTER") or 0.0)
        except (TypeError, ValueError, OverflowError):
            retry_after = 0.0
        retry_seconds = max(0.0, retry_after - time.time())
        if missing:
            detail = f"인증 설정 누락: {','.join(missing)}"
        elif retry_seconds > 0:
            detail = f"AccessToken 재발급 대기 {retry_seconds:.0f}s"
        else:
            detail = "AccessToken 미확보"
        if last_error:
            detail += f" | 직전 발급 결과: {last_error[:180]}"
        raise RuntimeError(f"KIS 인증 헤더 생성 실패: {detail}")

    headers = dict(headers)
    headers["tr_cont"] = str(tr_cont or "").strip().upper()
    url = f"{base_url}{path_text}"

    def _decode_payload(response):
        if response is None:
            raise RuntimeError(f"KIS {tr_id} 응답 객체가 비어 있습니다.")
        raw_text = str(getattr(response, "text", "") or "")
        try:
            payload = response.json()
        except Exception as parse_exc:
            # Some gateways return a Python-dict representation rather than JSON.
            # literal_eval is restricted to Python literals and is not eval().
            try:
                payload = ast.literal_eval(raw_text)
            except Exception:
                try:
                    repaired_text = re.sub(r'""([^"]*?)""', r'"\1"', raw_text.strip())
                    repaired_text = re.sub(
                        r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:',
                        r'\1"\2":',
                        repaired_text,
                    )
                    payload = json.loads(repaired_text)
                except Exception:
                    response_headers = getattr(response, "headers", {}) or {}
                    content_type = (
                        response_headers.get("Content-Type")
                        or response_headers.get("content-type")
                        or "-"
                    )
                    body_preview = re.sub(r"\s+", " ", raw_text).strip()[:240]
                    status_code = getattr(response, "status_code", "?")
                    raise RuntimeError(
                        f"KIS HTTP {status_code} {tr_id} 응답 JSON 파싱 실패 "
                        f"| Content-Type={content_type} | body={body_preview or '<empty>'}"
                    ) from parse_exc

        if not isinstance(payload, dict):
            raise RuntimeError(
                f"KIS {tr_id} 응답 형식 오류: root={type(payload).__name__}"
            )
        return payload

    response = kis_request(
        "GET", url, headers=headers, params=params, timeout=timeout
    )
    payload = _decode_payload(response)

    if (
        str(payload.get("rt_cd") or "").strip() != "0"
        and str(payload.get("msg_cd") or "").strip().upper() == "EGW00123"
    ):
        authorization = str(headers.get("authorization") or headers.get("Authorization") or "")
        rejected_token = (
            authorization.split(None, 1)[1].strip()
            if authorization.lower().startswith("bearer ")
            else ""
        )
        token_getter = globals().get("get_access_token")
        replacement_token = None
        if callable(token_getter):
            try:
                replacement_token = token_getter(
                    force=True,
                    rejected_token=rejected_token,
                )
            except Exception as refresh_exc:
                logger = globals().get("log_to_file")
                if callable(logger):
                    logger(
                        "⚠️ [KIS AUTH] EGW00123 토큰 재발급 실패"
                        f" | {type(refresh_exc).__name__}: {str(refresh_exc)[:160]}"
                    )

        replacement_token = str(replacement_token or "").strip()
        if replacement_token and replacement_token != rejected_token:
            headers["authorization"] = f"Bearer {replacement_token}"
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"♻️ [KIS AUTH] {tr_id} EGW00123 확인 — AccessToken 갱신 후 읽기 요청 1회 재시도"
                )
            response = kis_request(
                "GET", url, headers=headers, params=params, timeout=timeout
            )
            payload = _decode_payload(response)
        else:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"⚠️ [KIS AUTH] {tr_id} EGW00123 — 새 AccessToken을 확보하지 못해 재시도 생략"
                )

    if str(payload.get("rt_cd") or "").strip() != "0":
        status_code = getattr(response, "status_code", "?")
        raise RuntimeError(
            f"KIS HTTP {status_code} {tr_id} "
            f"{payload.get('msg_cd') or '-'}: "
            f"{str(payload.get('msg1') or '응답 오류')[:180]}"
        )
    # KIS continuation state is carried in the HTTP response header, not
    # output1/output2. Preserve it so historical pages follow the official
    # NEXT/PINC/KEYB contract rather than silently stopping after 120 rows.
    response_headers = getattr(response, "headers", {}) or {}
    try:
        continuation = str(
            response_headers.get("tr_cont")
            or response_headers.get("TR_CONT")
            or ""
        ).strip().upper()
    except Exception:
        continuation = ""
    payload["_kis_tr_cont"] = continuation
    return payload


def _kis_market_data_request_with_timeout_retry(
    method, url, attempts=2, retry_delay=0.35, **kwargs
):
    """Retry a read-only market-data request once after a network timeout.

    This helper is deliberately not used for orders or other write requests.
    Non-timeout errors are surfaced immediately, and the final timeout is
    propagated so callers retain the normal DATA_WAIT/fail-closed behavior.
    """
    total_attempts = max(1, int(attempts))
    for attempt in range(total_attempts):
        try:
            return kis_request(method, url, **kwargs)
        except Exception as exc:
            exception_name = type(exc).__name__.lower()
            error_text = str(exc).lower()
            is_timeout = (
                "timeout" in exception_name
                or "timeout" in error_text
                or "timed out" in error_text
            )
            if not is_timeout or attempt + 1 >= total_attempts:
                raise
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"[KIS DATA] {method} timeout; retry {attempt + 2}/{total_attempts}: "
                    f"{str(exc)[:140]}"
                )
            time.sleep(max(0.0, float(retry_delay)))
    raise RuntimeError("KIS market-data retry loop ended unexpectedly")

def _usa_market_regime_history_default():
    return {
        "version": 1,
        "trade_date": "",
        "bars": {},
        "last_save_ts": 0.0,
    }


def _usa_market_regime_history_load():
    global USA_MARKET_REGIME_HISTORY
    with USA_MARKET_REGIME_HISTORY_LOCK:
        if isinstance(USA_MARKET_REGIME_HISTORY, dict):
            return USA_MARKET_REGIME_HISTORY
        state = _usa_market_regime_history_default()
        try:
            if os.path.exists(USA_MARKET_REGIME_HISTORY_PATH):
                loaded = read_json_state_file(USA_MARKET_REGIME_HISTORY_PATH)
                if not isinstance(loaded, dict):
                    raise ValueError("USA market history root is not an object")
                state.update(loaded)
                if not isinstance(state.get("bars"), dict):
                    raise ValueError("USA market history bars is not an object")
                state["bars"] = {
                    str(symbol).upper(): rows[-240:]
                    for symbol, rows in state["bars"].items()
                    if isinstance(rows, list)
                }
        except FileNotFoundError:
            pass
        except Exception as exc:
            state = _usa_market_regime_history_default()
            log_event_keepalive(
                "USA_MARKET_HISTORY_LOAD_ERROR",
                f"⚠️ [USA TREND HISTORY] 저장 이력 복원 실패 — 오늘 데이터부터 재수집 "
                f"| {type(exc).__name__}: {str(exc)[:180]}",
                interval_sec=300,
            )
        USA_MARKET_REGIME_HISTORY = state
        return USA_MARKET_REGIME_HISTORY

def _usa_market_regime_history_save(force=False):
    state = _usa_market_regime_history_load()
    now_ts = time.time()
    with USA_MARKET_REGIME_HISTORY_LOCK:
        last_save = _safe_float(state.get("last_save_ts"), 0.0)
        if not force and now_ts - last_save < 15.0:
            return True
        try:
            state["last_save_ts"] = now_ts
            write_json_state_file_atomic(
                USA_MARKET_REGIME_HISTORY_PATH,
                state,
                ensure_ascii=False,
                indent=None,
                separators=(",", ":"),
                fsync=True,
            )
            return True
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_HISTORY_SAVE_ERROR",
                f"⚠️ [USA TREND HISTORY] 완료봉 저장 실패 "
                f"| {type(exc).__name__}: {str(exc)[:180]}",
                interval_sec=120,
            )
            return False

def _usa_market_regime_history_merge(symbol, incoming_bars, now_ts):
    # These helpers live in market_regime_strategy. Market-data functions are
    # rebound into server.py's globals, so module globals from this file are
    # not preserved; import the strategy helpers inside the rebound function.
    from market_regime_strategy import (
        merge_usa_market_session_bars,
        usa_market_cycle_key,
    )

    trade_date = usa_market_cycle_key(now_ts)
    if not trade_date:
        return []
    state = _usa_market_regime_history_load()
    symbol = str(symbol or "").upper().strip()
    if not symbol:
        return []
    with USA_MARKET_REGIME_HISTORY_LOCK:
        if str(state.get("trade_date") or "") != trade_date:
            state["trade_date"] = trade_date
            state["bars"] = {}
        # The symbol's SQLite file is the primary source. The legacy JSON file
        # remains a migration/fallback source for existing installations.
        database_bars = _symbol_market_db_get_bars(
            symbol, 5, max_bars=240, now_ts=now_ts
        )
        legacy_bars = state.get("bars", {}).get(symbol, [])
        existing = list(legacy_bars or []) + list(database_bars or [])
        merged = merge_usa_market_session_bars(
            existing, incoming_bars, now_ts=now_ts, max_bars=240
        )
        state.setdefault("bars", {})[symbol] = merged
        state["updated_at"] = float(now_ts)
        _symbol_market_db_upsert_bars(
            symbol, 5, merged, source_exchange="MERGED",
            source_timezone="NORMALIZED", fetched_at=now_ts, max_rows=240,
        )
        return [dict(row) for row in merged]


def _usa_kis_pinc_for_session(session):
    """Use today's bars during live feeds; include prior day only off-session.

    KIS PINC=0 requests the current trading date. PINC=1 includes the prior
    trading date and is reserved for GAP/CLOSED, when no live bars are expected.
    All collector calls here are first-page requests (NEXT="").
    """
    normalized = str(session or "").upper().strip()
    return "0" if normalized in {"DAY", "PREMARKET", "REGULAR", "AFTER"} else "1"


# KIS chart EXCD values distinguish daytime routes (BAQ/BAY/BAA) from
# standard exchange routes (NAS/NYS/AMS). Before the new 21:00-03:55 ET
# overnight segment, DAY keeps using only its existing daytime route. During
# that segment, query the standard exchange route as well; each venue remains
# separately stored and duplicate completed-minute timestamps are de-duplicated.
_USA_KIS_EXCHANGE_ROUTES = {
    "QQQ":  {"DAY": ("BAQ",), "STANDARD": ("NAS",)},
    "SOXX": {"DAY": ("BAQ",), "STANDARD": ("NAS",)},
    "IEF":  {"DAY": ("BAQ",), "STANDARD": ("NAS",)},
    "VIXY": {"DAY": ("BAA",), "STANDARD": ("AMS", "NAS")},
    "USO":  {"DAY": ("BAA",), "STANDARD": ("AMS",)},
    "UUP":  {"DAY": ("BAA",), "STANDARD": ("AMS",)},
    "SOXL": {"DAY": ("BAA",), "STANDARD": ("AMS",)},
    "SOXS": {"DAY": ("BAA",), "STANDARD": ("AMS",)},
}


def _usa_kis_exchange_routes_for_symbol(symbol, session, now_ts=None):
    """Return KIS routes for the exchange session and its current DAY phase."""
    ticker = str(symbol or "").upper().strip()
    normalized = str(session or "").upper().strip()
    overnight_exchange_active = False
    if normalized == "DAY" and now_ts is not None:
        try:
            from datetime import datetime as _datetime, timezone as _timezone
            from zoneinfo import ZoneInfo as _ZoneInfo
            from usa_market_time import usa_overnight_exchange_session_active_kst

            current_kst = _datetime.fromtimestamp(
                float(now_ts), _timezone.utc
            ).astimezone(_ZoneInfo("Asia/Seoul"))
            overnight_exchange_active = usa_overnight_exchange_session_active_kst(
                current_kst
            )
        except (TypeError, ValueError, OverflowError, OSError):
            overnight_exchange_active = False

    profile = _USA_KIS_EXCHANGE_ROUTES.get(ticker)
    if isinstance(profile, dict):
        day_routes = tuple(profile.get("DAY") or ())
        if normalized == "DAY":
            if overnight_exchange_active:
                standard_routes = tuple(profile.get("STANDARD") or ())
                return tuple(dict.fromkeys(standard_routes + day_routes))
            return day_routes
        if normalized == "AFTER":
            # Standard-session routes may stop advancing before the end of
            # the extended session. Query each ETF's KIS daytime route too;
            # SQLite merges completed candles and de-duplicates timestamps.
            standard_routes = tuple(profile.get("STANDARD") or ())
            return tuple(dict.fromkeys(standard_routes + day_routes))
        return tuple(profile.get("STANDARD") or ())

    # Account-ledger listing metadata covers non-ETF symbols. Unknown listings
    # fail closed during DAY; the old NASD fallback remains standard-session only.
    live_config = globals().get("LIVE_CONFIG")
    exchange_map = (
        live_config.get("_USA_TICKER_EXCHANGE_MAP") or {}
        if isinstance(live_config, dict) else {}
    )
    listing = str(exchange_map.get(ticker) or "").upper().strip()
    if listing not in {"NASD", "NYSE", "AMEX"}:
        if ticker in {"SOXL", "SOXS"}:
            listing = "AMEX"
        elif normalized != "DAY":
            listing = "NASD"
        else:
            return ()
    day_routes = {"NASD": "BAQ", "NYSE": "BAY", "AMEX": "BAA"}
    regular_routes = {"NASD": "NAS", "NYSE": "NYS", "AMEX": "AMS"}
    if normalized == "DAY":
        if overnight_exchange_active:
            return tuple(dict.fromkeys((
                regular_routes[listing], day_routes[listing]
            )))
        return (day_routes[listing],)
    value = regular_routes.get(listing)
    return (value,) if value else ()


def _fetch_kis_usa_instrument_snapshot(symbol, exchanges, now_ts, stock_path):
    """Collect KIS candles into one symbol DB, then calculate from DB reads."""
    import os
    from market_regime_strategy import (
        build_usa_intraday_snapshot_from_bars,
        usa_market_cycle_key,
    )

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None, ["symbol is empty"]
    session = usa_session_from_kst(
        datetime.fromtimestamp(float(now_ts), timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    live_cycle_key = usa_market_cycle_key(now_ts) or ""
    pinc = _usa_kis_pinc_for_session(session)
    route_list = tuple(
        str(exchange).upper().strip()
        for exchange in (exchanges or ())
        if str(exchange or "").strip()
    )
    if not route_list:
        return None, []

    live_config = LIVE_CONFIG
    locks = live_config.setdefault("_SYMBOL_MARKET_DB_LOCKS", {})
    if not isinstance(locks, dict):
        locks = {}
        live_config["_SYMBOL_MARKET_DB_LOCKS"] = locks
    symbol_lock = locks.setdefault(ticker, threading.RLock())
    exchange_errors = []
    route_diagnostics = []

    def _rows(value):
        if isinstance(value, dict):
            return [value]
        return value if isinstance(value, list) else []

    def _field_names(value):
        if isinstance(value, dict):
            return sorted(str(key) for key in value)
        rows = _rows(value)
        if rows and isinstance(rows[0], dict):
            return sorted(str(key) for key in rows[0])
        return []

    with symbol_lock:
        # The old JSON file is imported only when this symbol has no stored
        # 5m rows for the applicable cycle. All new trend reads come from SQLite.
        effective_cycle_key = (
            live_cycle_key
            or _symbol_market_db_latest_cycle_key(ticker, 5)
            or _symbol_market_db_latest_cycle_key(ticker, 1)
        )
        try:
            existing_5m = _symbol_market_db_get_bars(
                ticker, 5, 240, now_ts=now_ts,
                cycle_key=effective_cycle_key or None,
            )
            if not existing_5m:
                legacy_state = _usa_market_regime_history_load()
                legacy_cycle = str(legacy_state.get("trade_date") or "")
                legacy_map = legacy_state.get("bars")
                legacy_rows = (
                    legacy_map.get(ticker, [])
                    if isinstance(legacy_map, dict) else []
                )
                if (
                    legacy_cycle
                    and isinstance(legacy_rows, list)
                    and legacy_rows
                    and (not live_cycle_key or legacy_cycle == live_cycle_key)
                ):
                    legacy_bars = [
                        dict(row, _cycle_key=legacy_cycle)
                        for row in legacy_rows if isinstance(row, dict)
                    ]
                    _symbol_market_db_upsert_bars(
                        ticker, 5, legacy_bars,
                        source_exchange="LEGACY",
                        source_session="LEGACY",
                        cycle_key=legacy_cycle,
                        fetched_at=now_ts,
                    )
                    effective_cycle_key = legacy_cycle
        except Exception as migration_exc:
            exchange_errors.append(
                "legacy JSON → symbol DB migration: "
                f"{type(migration_exc).__name__}: {str(migration_exc)[:120]}"
            )

        for exchange in route_list:
            route_state = {}
            for interval_minutes in (5, 1):
                bucket_seconds = 300 if interval_minutes == 5 else 60
                bucket_key = (
                    f"{session}:{int(float(now_ts) // bucket_seconds)}"
                )
                state_cycle_key = (
                    live_cycle_key or effective_cycle_key or "NO_CYCLE"
                )
                fetch_state = _symbol_market_db_get_fetch_state(
                    ticker,
                    interval_minutes,
                    exchange,
                    session,
                    state_cycle_key,
                )
                needs_fetch = _symbol_market_db_should_fetch(
                    ticker,
                    interval_minutes,
                    exchange,
                    session,
                    state_cycle_key,
                    bucket_key,
                )
                if needs_fetch:
                    payload = None
                    raw_rows = []
                    parsed_bars = []
                    output1 = {}
                    error_text = ""
                    try:
                        payload = _kis_market_regime_api_get(
                            stock_path,
                            "HHDFS76950200",
                            {
                                "AUTH": "", "EXCD": exchange, "SYMB": ticker,
                                "NMIN": str(interval_minutes), "PINC": pinc,
                                "NEXT": "", "NREC": "120", "FILL": "", "KEYB": "",
                            },
                        )
                        raw_rows = _rows(
                            payload.get("output2") or payload.get("output") or []
                        )
                        output1 = payload.get("output1") or {}
                        parsed_bars = _kis_market_regime_parse_bars(
                            payload,
                            now_ts=now_ts,
                            session=session,
                            source_timezone=(
                                "AUTO"
                                if session in {"DAY", "AFTER"} and exchange in {"BAQ", "BAY", "BAA"}
                                else "America/New_York"
                            ),
                        )
                        row_cycle = (
                            live_cycle_key or effective_cycle_key
                            or (
                                usa_market_cycle_key(parsed_bars[-1]["timestamp"])
                                if parsed_bars else ""
                            )
                        )
                        for bar in parsed_bars:
                            bar["_cycle_key"] = (
                                live_cycle_key
                                or usa_market_cycle_key(bar.get("timestamp"))
                                or row_cycle
                            )
                            bar["_source_session"] = session
                        stored_count = _symbol_market_db_upsert_bars(
                            ticker,
                            interval_minutes,
                            parsed_bars,
                            source_exchange=exchange,
                            source_session=session,
                            cycle_key=row_cycle or state_cycle_key,
                            fetched_at=now_ts,
                            max_rows=(
                                25000
                                if ticker in {"SOXX", "SOXL"} and interval_minutes == 1
                                else None
                            ),
                        )
                        actual_state_cycle = (
                            live_cycle_key
                            or _symbol_market_db_latest_cycle_key(ticker, 5)
                            or row_cycle
                            or state_cycle_key
                        )
                        message_code = str(payload.get("msg_cd") or "")
                        message = str(payload.get("msg1") or "")
                        # Fetch success describes a valid KIS response, not
                        # whether this response inserted a new completed bar.
                        response_success = bool(parsed_bars)
                        _symbol_market_db_record_fetch(
                            ticker,
                            interval_minutes,
                            exchange,
                            session,
                            actual_state_cycle,
                            bucket_key,
                            now_ts,
                            response_success,
                            raw_rows=len(raw_rows),
                            parsed_rows=len(parsed_bars),
                            output1_fields=_field_names(output1),
                            output2_fields=_field_names(raw_rows),
                            message_code=message_code,
                            # Preserve SQLite upsert count beside KIS response
                            # diagnostics, including rows rejected as incomplete.
                            message=(
                                f"{message} | stored_rows={stored_count}"
                                if message else f"stored_rows={stored_count}"
                            ),
                        )
                        state_cycle_key = actual_state_cycle
                        fetch_state = _symbol_market_db_get_fetch_state(
                            ticker,
                            interval_minutes,
                            exchange,
                            session,
                            state_cycle_key,
                        )
                        if not response_success:
                            error_text = (
                                f"{exchange}/{interval_minutes}m: KIS returned "
                                f"no valid parsed candles | rt_cd={payload.get('rt_cd') or '-'} "
                                f"msg_cd={message_code or '-'} msg1={message or '-'} "
                                f"| output2_rows={len(raw_rows)} "
                                f"parsed={len(parsed_bars)} stored={stored_count} "
                                f"| output1_fields={','.join(_field_names(output1)) or '-'} "
                                f"| output2_fields={','.join(_field_names(raw_rows)) or '-'}"
                            )
                    except Exception as exc:
                        error_text = (
                            f"{exchange}/{interval_minutes}m: "
                            f"{type(exc).__name__}: {str(exc)[:180]}"
                        )
                        try:
                            _symbol_market_db_record_fetch(
                                ticker,
                                interval_minutes,
                                exchange,
                                session,
                                state_cycle_key,
                                bucket_key,
                                now_ts,
                                False,
                                raw_rows=len(raw_rows),
                                parsed_rows=len(parsed_bars),
                                output1_fields=_field_names(output1),
                                output2_fields=_field_names(raw_rows),
                                message_code=str((payload or {}).get("msg_cd") or ""),
                                message=str((payload or {}).get("msg1") or error_text),
                            )
                            fetch_state = _symbol_market_db_get_fetch_state(
                                ticker,
                                interval_minutes,
                                exchange,
                                session,
                                state_cycle_key,
                            )
                        except Exception as record_exc:
                            error_text += (
                                f" | fetch-state DB write failed: "
                                f"{type(record_exc).__name__}: {str(record_exc)[:80]}"
                            )
                    if error_text:
                        exchange_errors.append(error_text)
                elif fetch_state and not bool(fetch_state.get("success")):
                    message = str(fetch_state.get("message") or "")
                    output_fields = str(fetch_state.get("output2_fields") or "[]")
                    exchange_errors.append(
                        f"{exchange}/{interval_minutes}m: previous bucket fetch "
                        f"empty/invalid | raw={fetch_state.get('raw_rows', 0)} "
                        f"parsed={fetch_state.get('parsed_rows', 0)} "
                        f"msg_cd={fetch_state.get('message_code') or '-'} "
                        f"msg1={message or '-'} fields={output_fields}"
                    )
                route_state[interval_minutes] = fetch_state

            route_diagnostics.append({
                "exchange": exchange,
                "minute_pinc": pinc,
                "trend_pinc": pinc,
                "requested_intervals": ["5m", "1m"],
                "five_minute_fetch": route_state.get(5) or {},
                "one_minute_fetch": route_state.get(1) or {},
            })

        effective_cycle_key = (
            live_cycle_key
            or _symbol_market_db_latest_cycle_key(ticker, 5)
            or _symbol_market_db_latest_cycle_key(ticker, 1)
            or effective_cycle_key
        )
        # When this symbol has one configured venue, exclude legacy rows
        # written under a previous exchange mapping from both price and trend.
        # Multi-route symbols continue to merge only their currently configured
        # route set through the route-specific diagnostics below.
        source_exchange_filter = (
            route_list[0] if len(route_list) == 1 else None
        )
        # The database is the only source used for both trend and momentum.
        history_5m = _symbol_market_db_get_bars(
            ticker, 5, 240, now_ts=now_ts,
            cycle_key=effective_cycle_key or None,
            source_exchange=source_exchange_filter,
        )
        minute_bars = _symbol_market_db_get_bars(
            ticker, 1, 1200, now_ts=now_ts,
            cycle_key=effective_cycle_key or None,
            source_exchange=source_exchange_filter,
        )

        trend_snapshot = None
        if history_5m:
            try:
                trend_snapshot = build_usa_intraday_snapshot_from_bars(
                    history_5m,
                    now_ts=now_ts,
                    bar_interval_minutes=5,
                    source="KIS OpenAPI per-symbol SQLite",
                    trend_history_bars=history_5m,
                )
            except Exception as exc:
                exchange_errors.append(
                    f"SQLite 5m trend: {type(exc).__name__}: {str(exc)[:140]}"
                )

        selected_snapshot = None
        if minute_bars:
            try:
                selected_snapshot = build_usa_intraday_snapshot_from_bars(
                    minute_bars,
                    now_ts=now_ts,
                    bar_interval_minutes=1,
                    source="KIS OpenAPI per-symbol SQLite",
                )
                # Prefer the DB's native 5m structure; if it is unavailable or
                # incomplete, use only complete 5m buckets formed from stored
                # real 1m candles. No synthetic or receive-time candles.
                aggregate_trend = (
                    selected_snapshot.get("trend")
                    if isinstance(selected_snapshot.get("trend"), dict) else None
                )
                native_trend = (
                    trend_snapshot.get("trend")
                    if isinstance(trend_snapshot, dict)
                    and isinstance(trend_snapshot.get("trend"), dict)
                    else None
                )
                candidates = [
                    ("symbol_db_native_5m", native_trend),
                    ("symbol_db_completed_1m_aggregated_5m", aggregate_trend),
                ]
                trend_basis, selected_trend = max(
                    candidates,
                    key=lambda item: (
                        int(bool(item[1] and item[1].get("ready"))),
                        int(_safe_float((item[1] or {}).get("five_minute_bars"), 0) or 0),
                    ),
                )
                if selected_trend is not None:
                    selected_snapshot["trend"] = dict(selected_trend)
                    selected_snapshot["trend_score"] = selected_trend.get("trend_score")
                    selected_snapshot["trend_direction"] = selected_trend.get("trend_direction")
                    selected_snapshot["trend_history_bars"] = selected_trend.get(
                        "five_minute_bars"
                    )
                    selected_snapshot["trend_source_basis"] = trend_basis
                latest_1m = minute_bars[-1]
                latest_5m = history_5m[-1] if history_5m else {}
                selected_snapshot.update({
                    "symbol": ticker,
                    "source_symbol": ticker,
                    "source_exchange": latest_1m.get("_source_exchange") or "",
                    "source_session": latest_1m.get("_source_session") or session,
                    "session": session,
                    "request_pinc": pinc,
                    "source_frequency": "1m",
                    "trend_source_frequency": "5m",
                    "trend_history_source": "SYMBOL SQLITE: DAY→PREMARKET→REGULAR→AFTER",
                    "trend_source_timestamp": latest_5m.get("timestamp"),
                    "trend_source_received_at": latest_5m.get("_fetched_at"),
                    "trend_age_sec": (
                        max(0.0, float(now_ts) - float(latest_5m["_fetched_at"]))
                        if latest_5m and latest_5m.get("_fetched_at") is not None
                        else None
                    ),
                })
            except Exception as exc:
                exchange_errors.append(
                    f"SQLite 1m snapshot: {type(exc).__name__}: {str(exc)[:140]}"
                )

        if selected_snapshot is None and isinstance(trend_snapshot, dict):
            selected_snapshot = dict(trend_snapshot)
            latest_5m = history_5m[-1]
            selected_snapshot.update({
                "symbol": ticker,
                "source_symbol": ticker,
                "source_exchange": latest_5m.get("_source_exchange") or "",
                "source_session": latest_5m.get("_source_session") or session,
                "session": session,
                "source_frequency": "5m",
                "trend_source_frequency": "5m",
                "trend_history_source": "SYMBOL SQLITE: 5m-only fallback",
                "trend_source_timestamp": latest_5m.get("timestamp"),
                "trend_source_received_at": latest_5m.get("_fetched_at"),
                "trend_age_sec": (
                    max(0.0, float(now_ts) - float(latest_5m["_fetched_at"]))
                    if latest_5m.get("_fetched_at") is not None else None
                ),
                "request_pinc": pinc,
            })

        # Supporting ETFs are sometimes thinly traded on the DAY routes. If
        # the common 10-bar sparse structure is not ready, try a conservative
        # regression on at least four real 5m candles spanning 15+ minutes.
        # QQQ/SOXX keep the strict common trend model and are never relaxed.
        if ticker in {"VIXY", "USO", "IEF", "UUP"} and isinstance(selected_snapshot, dict):
            current_trend = (
                selected_snapshot.get("trend")
                if isinstance(selected_snapshot.get("trend"), dict) else {}
            )
            if not bool(current_trend.get("ready")):
                from forecast_engine import analyze_support_sparse_intraday_trend

                fallback_candidates = []
                if history_5m:
                    fallback_candidates.append((
                        "NATIVE_5M",
                        analyze_support_sparse_intraday_trend(
                            history_5m, interval_minutes=5
                        ),
                    ))
                if minute_bars:
                    fallback_candidates.append((
                        "AGGREGATED_1M",
                        analyze_support_sparse_intraday_trend(
                            minute_bars, interval_minutes=1
                        ),
                    ))
                ready_fallbacks = [
                    (source_name, trend)
                    for source_name, trend in fallback_candidates
                    if isinstance(trend, dict) and bool(trend.get("ready"))
                ]
                if ready_fallbacks:
                    source_name, fallback_trend = max(
                        ready_fallbacks,
                        key=lambda item: (
                            int(item[1].get("five_minute_bars") or 0),
                            float(item[1].get("time_span_minutes") or 0.0),
                        ),
                    )
                    # This is a USA-only fallback. Do not overwrite the shared
                    # trend fields consumed by KOR's U.S.-market context.
                    selected_snapshot["usa_support_trend"] = dict(fallback_trend)
                    fallback_trend_timestamp = _safe_float(
                        fallback_trend.get("last_bar_timestamp"), None
                    )
                    fallback_received_at = (
                        history_5m[-1].get("_fetched_at")
                        if source_name == "NATIVE_5M" and history_5m
                        else minute_bars[-1].get("_fetched_at")
                        if minute_bars else None
                    )
                    if fallback_received_at is not None:
                        selected_snapshot["usa_support_trend_received_at"] = float(
                            fallback_received_at
                        )
                        selected_snapshot["usa_support_trend_age_sec"] = max(
                            0.0, float(now_ts) - float(fallback_received_at)
                        )
                    elif fallback_trend_timestamp is not None:
                        selected_snapshot["usa_support_trend_age_sec"] = max(
                            0.0, float(now_ts) - (fallback_trend_timestamp + 300.0)
                        )
                    selected_snapshot["usa_support_trend_source_basis"] = (
                        "symbol_db_support_sparse_regression_" + source_name.lower()
                    )

        # IEF/UUP are slow macro context. Their current cycle can contain
        # only a handful of 5m candles (especially premarket/ATS). Build the
        # trend from real completed 5m candles across the symbol DB's recent
        # sessions, while keeping all 1m momentum strictly current-cycle only.
        if ticker in {"IEF", "UUP"} and isinstance(selected_snapshot, dict):
            existing_slow_trend = selected_snapshot.get("usa_support_trend")
            if not (
                isinstance(existing_slow_trend, dict)
                and bool(existing_slow_trend.get("ready"))
                and _symbol_market_db_number(
                    existing_slow_trend.get("trend_score"), None
                ) is not None
            ):
                try:
                    slow_history_5m = _symbol_market_db_get_slow_5m_history(
                        ticker, now_ts=now_ts, max_bars=720
                    )
                    if slow_history_5m:
                        from forecast_engine import analyze_support_sparse_intraday_trend

                        slow_trend = analyze_support_sparse_intraday_trend(
                            slow_history_5m,
                            interval_minutes=5,
                            window_minutes=72.0 * 60.0,
                            max_gap_minutes=72.0 * 60.0,
                        )
                        if (
                            isinstance(slow_trend, dict)
                            and bool(slow_trend.get("ready"))
                            and _symbol_market_db_number(
                                slow_trend.get("trend_score"), None
                            ) is not None
                        ):
                            selected_snapshot["usa_support_trend"] = dict(slow_trend)
                            slow_timestamp = _symbol_market_db_number(
                                slow_trend.get("last_bar_timestamp"), None
                            )
                            slow_received_at = (
                                slow_history_5m[-1].get("_fetched_at")
                                if slow_history_5m else None
                            )
                            if slow_received_at is not None:
                                slow_trend["received_at"] = float(slow_received_at)
                                selected_snapshot["usa_support_trend_received_at"] = float(
                                    slow_received_at
                                )
                                selected_snapshot["usa_support_trend_age_sec"] = max(
                                    0.0, float(now_ts) - float(slow_received_at)
                                )
                            elif slow_timestamp is not None:
                                selected_snapshot["usa_support_trend_age_sec"] = max(
                                    0.0, float(now_ts) - (slow_timestamp + 300.0)
                                )
                            selected_snapshot["usa_support_trend_source_basis"] = (
                                "symbol_db_slow_context_72h_5m_regression"
                            )
                except Exception as slow_context_exc:
                    exchange_errors.append(
                        "IEF/UUP 72h slow trend: "
                        f"{type(slow_context_exc).__name__}: "
                        f"{str(slow_context_exc)[:120]}"
                    )

        # DAY starts a new KST cycle before enough current-session 5m bars
        # exist. For QQQ/SOXX only, retain the previous NY REGULAR trend as a
        # temporary 70% baseline; the current DAY 1m snapshot remains the
        # independent 30% momentum source. The two candle sets are never merged.
        if (
            session == "DAY"
            and ticker in {"QQQ", "SOXX"}
            and isinstance(selected_snapshot, dict)
        ):
            current_trend = (
                selected_snapshot.get("trend")
                if isinstance(selected_snapshot.get("trend"), dict) else {}
            )
            current_trend_score = _symbol_market_db_number(
                selected_snapshot.get("trend_score"), None
            )
            if current_trend_score is None:
                current_trend_score = _symbol_market_db_number(
                    current_trend.get("trend_score"), None
                )
            current_trend_ready = (
                bool(current_trend.get("ready"))
                and current_trend_score is not None
            )
            current_trend_bars = int(
                _symbol_market_db_number(current_trend.get("five_minute_bars"), 0)
                or 0
            )
            if (
                not current_trend_ready
                and current_trend_bars < 10
            ):
                route_profile = (
                    globals().get("_USA_KIS_EXCHANGE_ROUTES", {}).get(ticker, {})
                )
                standard_routes = tuple(route_profile.get("STANDARD") or ())
                anchor_candidates = []
                for standard_exchange in standard_routes:
                    previous_cycle_key = _symbol_market_db_latest_cycle_key(
                        ticker, 5, source_exchange=standard_exchange,
                        source_session="REGULAR",
                    )
                    if not previous_cycle_key or previous_cycle_key == live_cycle_key:
                        continue
                    previous_regular_bars = _symbol_market_db_get_bars(
                        ticker, 5, max_bars=240, now_ts=now_ts,
                        cycle_key=previous_cycle_key,
                        source_exchange=standard_exchange,
                        source_session="REGULAR",
                    )
                    if not previous_regular_bars:
                        continue
                    try:
                        previous_snapshot = build_usa_intraday_snapshot_from_bars(
                            previous_regular_bars,
                            now_ts=now_ts,
                            bar_interval_minutes=5,
                            source="KIS OpenAPI previous REGULAR cycle",
                            trend_history_bars=previous_regular_bars,
                        )
                    except Exception:
                        continue
                    previous_trend = previous_snapshot.get("trend")
                    if (
                        isinstance(previous_trend, dict)
                        and bool(previous_trend.get("ready"))
                        and _symbol_market_db_number(
                            previous_trend.get("trend_score"), None
                        ) is not None
                    ):
                        anchor_candidates.append((
                            _symbol_market_db_number(
                                previous_trend.get("last_bar_timestamp"), 0.0
                            ) or 0.0,
                            standard_exchange,
                            previous_cycle_key,
                            dict(previous_trend),
                        ))
                if anchor_candidates:
                    _anchor_ts, anchor_exchange, anchor_cycle, anchor_trend = max(
                        anchor_candidates, key=lambda item: item[0]
                    )
                    selected_snapshot["usa_day_anchor_trend"] = anchor_trend
                    selected_snapshot["usa_day_anchor_cycle_key"] = anchor_cycle
                    selected_snapshot["usa_day_anchor_exchange"] = anchor_exchange

        # Freshness is based on the last successful 5m API response,
        # not the stored candle's original fetched_at. The API may return
        # the same completed candle repeatedly (especially premarket); that
        # response still refreshes data-receipt freshness.
        successful_5m_receipts = []
        for route in route_diagnostics:
            fetch_state = route.get("five_minute_fetch") or {}
            if bool(fetch_state.get("success")):
                receipt_ts = _symbol_market_db_number(
                    fetch_state.get("attempted_at"), None
                )
                if receipt_ts is not None:
                    successful_5m_receipts.append(float(receipt_ts))
        latest_5m_receipt = (
            max(successful_5m_receipts) if successful_5m_receipts else None
        )
        if isinstance(selected_snapshot, dict) and latest_5m_receipt is not None:
            selected_snapshot["trend_source_received_at"] = latest_5m_receipt
            selected_snapshot["trend_age_sec"] = max(
                0.0, float(now_ts) - latest_5m_receipt
            )
            selected_snapshot["trend_age_basis"] = (
                "successful_5m_route_response_received_at"
            )
            if ticker in {"VIXY", "USO", "IEF", "UUP"} and isinstance(
                selected_snapshot.get("usa_support_trend"), dict
            ):
                selected_snapshot["usa_support_trend_received_at"] = (
                    latest_5m_receipt
                )
                selected_snapshot["usa_support_trend_age_sec"] = max(
                    0.0, float(now_ts) - latest_5m_receipt
                )
                selected_snapshot["usa_support_trend_age_basis"] = (
                    "successful_5m_route_response_received_at"
                )

        for route in route_diagnostics:
            exchange = route["exchange"]
            route_1m = _symbol_market_db_get_bars(
                ticker, 1, 1200, now_ts=now_ts,
                cycle_key=effective_cycle_key or None,
                source_exchange=exchange,
            )
            route_5m = _symbol_market_db_get_bars(
                ticker, 5, 240, now_ts=now_ts,
                cycle_key=effective_cycle_key or None,
                source_exchange=exchange,
            )
            route_trend = {}
            if route_5m:
                try:
                    route_trend = build_usa_intraday_snapshot_from_bars(
                        route_5m,
                        now_ts=now_ts,
                        bar_interval_minutes=5,
                        source="KIS OpenAPI per-symbol SQLite",
                        trend_history_bars=route_5m,
                    ).get("trend") or {}
                except Exception:
                    route_trend = {}
            route.update({
                "timestamp": route_1m[-1]["timestamp"] if route_1m else None,
                "completed_bars": len(route_1m),
                "latest_source_timezone": (
                    route_1m[-1].get("_source_timezone") if route_1m else None
                ),
                "latest_raw_local_clock": (
                    f"{route_1m[-1].get('_raw_local_date') or ''} "
                    f"{route_1m[-1].get('_raw_local_time') or ''}".strip()
                    if route_1m else None
                ),
                "latest_raw_kst_clock": (
                    f"{route_1m[-1].get('_raw_kst_date') or ''} "
                    f"{route_1m[-1].get('_raw_kst_time') or ''}".strip()
                    if route_1m else None
                ),
                "trend_ready": bool(route_trend.get("ready")),
                "trend_bars": route_trend.get("five_minute_bars", 0),
                "status": (
                    "NO_DATA" if not route_1m and not route_5m
                    else "READY" if route_trend.get("ready")
                    else "PARTIAL"
                ),
            })

    # If this session does not yet contain a usable trend, fall back to the
    # newest persisted completed-candle group for this symbol. The lookup is
    # per-symbol and may cross the DAY/REGULAR session boundary, but it never
    # merges candles from different exchange/session/cycle groups.
    latest_history_fallback = None

    def _trend_ready(value):
        return bool(
            isinstance(value, dict)
            and value.get("ready")
            and _symbol_market_db_number(value.get("trend_score"), None) is not None
        )

    def _has_usable_trend(value):
        if not isinstance(value, dict):
            return False
        if ticker in {"VIXY", "USO", "IEF", "UUP"} and _trend_ready(
            value.get("usa_support_trend")
        ):
            return True
        if _trend_ready(value.get("trend")):
            return True
        if session == "DAY" and ticker in {"QQQ", "SOXX"} and _trend_ready(
            value.get("usa_day_anchor_trend")
        ):
            return True
        return False

    def _needs_latest_history(value):
        if not _has_usable_trend(value):
            return True
        if not isinstance(value, dict):
            return True
        if any(
            _symbol_market_db_number(value.get(field), None) is None
            for field in ("last", "timestamp")
        ):
            return True
        # Backfill each unavailable momentum horizon from this ETF's newest
        # persisted 1m history instead of silently dropping its 30% component.
        return any(
            _symbol_market_db_number(value.get(field), None) is None
            for field in ("change_1m_pct", "change_5m_pct", "change_15m_pct")
        )

    if _needs_latest_history(selected_snapshot):
        fallback_exchanges = set(route_list)
        route_resolver = globals().get("_usa_kis_exchange_routes_for_symbol")
        if callable(route_resolver):
            for fallback_session in ("DAY", "REGULAR"):
                try:
                    fallback_exchanges.update(
                        str(value).upper().strip()
                        for value in route_resolver(ticker, fallback_session)
                        if str(value or "").strip()
                    )
                except Exception:
                    continue

        if fallback_exchanges:
            all_history_5m = _symbol_market_db_get_bars(
                ticker, 5, max_bars=720, now_ts=now_ts, cycle_key=None,
            )
            all_history_1m = _symbol_market_db_get_bars(
                ticker, 1, max_bars=1200, now_ts=now_ts, cycle_key=None,
            )

            def _group_symbol_rows(rows):
                grouped = {}
                for item in rows or []:
                    exchange_name = str(item.get("_source_exchange") or "").upper().strip()
                    session_name = str(item.get("_source_session") or "").upper().strip()
                    cycle_name = str(item.get("_cycle_key") or "").strip()
                    if (
                        exchange_name not in fallback_exchanges
                        or not session_name
                        or not cycle_name
                    ):
                        continue
                    group_key = (exchange_name, session_name, cycle_name)
                    grouped.setdefault(group_key, []).append(item)
                for group_rows in grouped.values():
                    group_rows.sort(key=lambda row: float(row.get("timestamp") or 0.0))
                return grouped

            history_5m_groups = _group_symbol_rows(all_history_5m)
            history_1m_groups = _group_symbol_rows(all_history_1m)
            valid_history_candidates = []
            for group_key, group_bars in history_5m_groups.items():
                if not group_bars:
                    continue
                try:
                    history_snapshot = build_usa_intraday_snapshot_from_bars(
                        group_bars,
                        now_ts=now_ts,
                        bar_interval_minutes=5,
                        source="KIS OpenAPI per-symbol SQLite",
                        trend_history_bars=group_bars,
                    )
                    history_trend = history_snapshot.get("trend") or {}
                    if ticker in {"VIXY", "USO", "IEF", "UUP"} and not _trend_ready(history_trend):
                        from forecast_engine import analyze_support_sparse_intraday_trend
                        support_trend = analyze_support_sparse_intraday_trend(
                            group_bars, interval_minutes=5,
                        )
                        if _trend_ready(support_trend):
                            history_trend = support_trend
                    if not _trend_ready(history_trend):
                        continue
                except Exception:
                    continue
                valid_history_candidates.append((
                    float(group_bars[-1].get("timestamp") or 0.0),
                    len(group_bars),
                    group_key,
                    [dict(row) for row in group_bars],
                    dict(history_trend),
                ))

            # Some KIS routes persist only 1m bars. When that happens, allow
            # the latest complete 1m group to form a real 5m trend, still
            # isolated to its own exchange/session/cycle.
            valid_5m_group_keys = {
                item[2] for item in valid_history_candidates
            }
            for group_key, minute_group in history_1m_groups.items():
                if not minute_group or group_key in valid_5m_group_keys:
                    continue
                try:
                    minute_history_snapshot = build_usa_intraday_snapshot_from_bars(
                        minute_group,
                        now_ts=now_ts,
                        bar_interval_minutes=1,
                        source="KIS OpenAPI per-symbol SQLite",
                    )
                    minute_history_trend = minute_history_snapshot.get("trend") or {}
                    if (
                        ticker in {"VIXY", "USO", "IEF", "UUP"}
                        and not _trend_ready(minute_history_trend)
                    ):
                        from forecast_engine import analyze_support_sparse_intraday_trend
                        support_trend = analyze_support_sparse_intraday_trend(
                            minute_group, interval_minutes=1,
                        )
                        if _trend_ready(support_trend):
                            minute_history_trend = support_trend
                    if not _trend_ready(minute_history_trend):
                        continue
                except Exception:
                    continue
                valid_history_candidates.append((
                    float(minute_group[-1].get("timestamp") or 0.0),
                    len(minute_group),
                    group_key,
                    [],
                    dict(minute_history_trend),
                ))

            if valid_history_candidates:
                (
                    _fallback_last_timestamp,
                    _fallback_bar_count,
                    fallback_group_key,
                    fallback_5m_bars,
                    fallback_trend,
                ) = max(
                    valid_history_candidates,
                    key=lambda item: (item[0], item[1]),
                )
                fallback_1m_bars = history_1m_groups.get(fallback_group_key, [])
                fallback_base_bars = fallback_1m_bars or fallback_5m_bars
                fallback_interval = 1 if fallback_1m_bars else 5
                try:
                    fallback_snapshot = build_usa_intraday_snapshot_from_bars(
                        fallback_base_bars,
                        now_ts=now_ts,
                        bar_interval_minutes=fallback_interval,
                        source="KIS OpenAPI per-symbol SQLite",
                        **(
                            {"trend_history_bars": fallback_5m_bars}
                            if fallback_interval == 5 else {}
                        ),
                    )
                except Exception:
                    fallback_snapshot = None

                if isinstance(fallback_snapshot, dict):
                    fallback_exchange, fallback_session, fallback_cycle = fallback_group_key
                    fallback_metadata = {
                        "basis": "LATEST_PERSISTED_COMPLETED_CYCLE",
                        "source_exchange": fallback_exchange,
                        "source_session": fallback_session,
                        "cycle_key": fallback_cycle,
                        "five_minute_bars": (
                            len(fallback_5m_bars)
                            or int(_symbol_market_db_number(
                                fallback_trend.get("five_minute_bars"), 0
                            ) or 0)
                        ),
                        "one_minute_bars": len(fallback_1m_bars),
                        "last_completed_bar_timestamp": _fallback_last_timestamp,
                        "age_sec": max(0.0, float(now_ts) - _fallback_last_timestamp),
                    }
                    fallback_snapshot.update({
                        "symbol": ticker,
                        "source_symbol": ticker,
                        "source": "KIS OpenAPI per-symbol SQLite",
                        "source_exchange": fallback_exchange,
                        "source_session": fallback_session,
                        "session": session,
                        "request_pinc": pinc,
                        "source_frequency": "1m" if fallback_1m_bars else "5m",
                        "trend_source_frequency": "5m",
                        "trend_source_basis": "latest_persisted_completed_cycle_fallback",
                        "usa_latest_history_fallback": fallback_metadata,
                    })
                    latest_history_fallback = {
                        "trend": fallback_trend,
                        "snapshot": fallback_snapshot,
                        "metadata": fallback_metadata,
                        "exchange": fallback_exchange,
                        "session": fallback_session,
                        "cycle": fallback_cycle,
                    }
                    if selected_snapshot is None:
                        selected_snapshot = dict(fallback_snapshot)
                    else:
                        # Keep a newer current-session quote, but backfill any
                        # absent price/time and missing momentum horizons using
                        # the newest complete historical snapshot for this ETF.
                        for field in ("last", "timestamp"):
                            if _symbol_market_db_number(selected_snapshot.get(field), None) is None:
                                selected_snapshot[field] = fallback_snapshot.get(field)
                        momentum_backfilled = False
                        for field in ("change_1m_pct", "change_5m_pct", "change_15m_pct"):
                            if (
                                _symbol_market_db_number(selected_snapshot.get(field), None) is None
                                and _symbol_market_db_number(fallback_snapshot.get(field), None) is not None
                            ):
                                selected_snapshot[field] = fallback_snapshot.get(field)
                                momentum_backfilled = True
                        if momentum_backfilled:
                            selected_snapshot["source_frequency"] = "1m"
                            selected_snapshot["momentum_source_basis"] = (
                                "latest_persisted_completed_cycle_fallback"
                            )
                        selected_snapshot["usa_latest_history_fallback"] = fallback_metadata

    if not isinstance(selected_snapshot, dict):
        # Keep route/fetch-state diagnostics even when every KIS request fails
        # or returns rows that cannot be parsed into completed candles.
        selected_snapshot = {
            "symbol": ticker,
            "source_symbol": ticker,
            "source": "KIS OpenAPI per-symbol SQLite",
            "_diagnostic_only": True,
            "session": session,
            "request_pinc": pinc,
            "exchange_diagnostics": route_diagnostics,
            "exchange_errors": list(exchange_errors),
            "symbol_db": {
                "path": os.path.join(str(SYMBOL_MARKET_DB_DIR), f"{ticker}.sqlite3"),
                "cycle_key": effective_cycle_key,
                "one_minute_rows": len(minute_bars),
                "five_minute_rows": len(history_5m),
                "latest_completed_1m_timestamp": (
                    float(minute_bars[-1].get("timestamp") or 0.0) if minute_bars else None
                ),
                "latest_completed_1m_age_sec": (
                    max(0.0, float(now_ts) - (
                        float(minute_bars[-1].get("timestamp") or 0.0) + 60.0
                    )) if minute_bars else None
                ),
            },
        }

    if isinstance(selected_snapshot, dict):
        trend = (
            selected_snapshot.get("trend")
            if isinstance(selected_snapshot.get("trend"), dict) else {}
        )
        if ticker in {"IEF", "UUP"}:
            # Save only a newly computed valid trend. Price/momentum fields are
            # deliberately not cached as slow macro context.
            current_support_trend = selected_snapshot.get("usa_support_trend")
            current_valid_trend = (
                current_support_trend
                if isinstance(current_support_trend, dict)
                and bool(current_support_trend.get("ready"))
                and _symbol_market_db_number(current_support_trend.get("trend_score"), None) is not None
                else trend
            )
            if (
                isinstance(current_valid_trend, dict)
                and bool(current_valid_trend.get("ready"))
                and _symbol_market_db_number(current_valid_trend.get("trend_score"), None) is not None
            ):
                current_valid_trend = dict(current_valid_trend)
                if _symbol_market_db_number(current_valid_trend.get("last_bar_timestamp"), None) is None:
                    current_valid_trend["last_bar_timestamp"] = _symbol_market_db_number(
                        selected_snapshot.get("trend_source_timestamp"),
                        _symbol_market_db_number(selected_snapshot.get("timestamp"), None),
                    )
                _symbol_market_db_upsert_trend_context(
                    ticker, current_valid_trend, now_ts=now_ts
                )

            cached_trend = _symbol_market_db_get_trend_context(ticker)
            if isinstance(cached_trend, dict):
                trend_bar_ts = _symbol_market_db_number(
                    cached_trend.get("last_bar_timestamp"), None
                )
                trend_received_at = _symbol_market_db_number(
                    cached_trend.get("received_at"), None
                )
                trend_age_sec = (
                    max(0.0, float(now_ts) - trend_received_at)
                    if trend_received_at is not None
                    else max(0.0, float(now_ts) - (trend_bar_ts + 300.0))
                    if trend_bar_ts is not None else None
                )
                if bool(cached_trend.get("ready")):
                    # Retain the last persisted completed trend regardless of
                    # elapsed time. USA scoring no longer expires this context.
                    selected_snapshot["usa_support_trend"] = dict(cached_trend)
                    selected_snapshot["usa_support_trend_age_sec"] = trend_age_sec
                    selected_snapshot["usa_support_trend_cached"] = (
                        not isinstance(current_valid_trend, dict)
                        or _symbol_market_db_number(
                            current_valid_trend.get("last_bar_timestamp"), None
                        ) != trend_bar_ts
                    )
                    selected_snapshot["usa_support_trend_source_basis"] = (
                        "symbol_db_persisted_slow_context"
                    )
        # Apply the selected historical trend only when the current/cached
        # snapshot still has no usable completed trend. VIXY is not special:
        # every USA ETF uses the same newest-valid-cycle fallback rule.
        if latest_history_fallback and not _has_usable_trend(selected_snapshot):
            fallback_trend = dict(latest_history_fallback["trend"])
            fallback_trend["fallback_basis"] = "LATEST_PERSISTED_COMPLETED_CYCLE"
            if ticker in {"VIXY", "USO", "IEF", "UUP"}:
                selected_snapshot["usa_support_trend"] = fallback_trend
                selected_snapshot["usa_support_trend_source_basis"] = (
                    "symbol_db_latest_completed_cycle_fallback"
                )
                selected_snapshot["usa_support_trend_cached"] = True
            elif session == "DAY" and ticker in {"QQQ", "SOXX"}:
                selected_snapshot["usa_day_anchor_trend"] = fallback_trend
                selected_snapshot["usa_day_anchor_cycle_key"] = latest_history_fallback["cycle"]
                selected_snapshot["usa_day_anchor_exchange"] = latest_history_fallback["exchange"]
                selected_snapshot["usa_day_anchor_source_basis"] = (
                    "symbol_db_latest_completed_cycle_fallback"
                )
            else:
                selected_snapshot["trend"] = fallback_trend
                selected_snapshot["trend_score"] = fallback_trend.get("trend_score")
                selected_snapshot["trend_direction"] = fallback_trend.get("trend_direction")
                selected_snapshot["trend_source_basis"] = (
                    "symbol_db_latest_completed_cycle_fallback"
                )
            selected_snapshot["usa_latest_history_fallback"] = (
                latest_history_fallback["metadata"]
            )

        selected_snapshot["exchange_diagnostics"] = route_diagnostics
        selected_snapshot["exchange_errors"] = list(exchange_errors)
        trend = (
            selected_snapshot.get("trend")
            if isinstance(selected_snapshot.get("trend"), dict) else {}
        )
        effective_trend = (
            selected_snapshot.get("usa_support_trend")
            if isinstance(selected_snapshot.get("usa_support_trend"), dict)
            and bool(selected_snapshot.get("usa_support_trend", {}).get("ready"))
            else trend
        )
        if (
            not _trend_ready(effective_trend)
            and session == "DAY"
            and ticker in {"QQQ", "SOXX"}
            and _trend_ready(selected_snapshot.get("usa_day_anchor_trend"))
        ):
            effective_trend = selected_snapshot["usa_day_anchor_trend"]
        selected_snapshot["trend_ready"] = bool(effective_trend.get("ready"))
        selected_snapshot["trend_bars"] = effective_trend.get("five_minute_bars", 0)
        selected_snapshot["trend_reason"] = effective_trend.get("reason", "")
        selected_snapshot["symbol_db"] = {
            "path": os.path.join(
                str(SYMBOL_MARKET_DB_DIR), f"{ticker}.sqlite3"
            ),
            "cycle_key": effective_cycle_key,
            "one_minute_rows": len(minute_bars),
            "five_minute_rows": len(history_5m),
            "latest_completed_1m_timestamp": (
                float(minute_bars[-1].get("timestamp") or 0.0)
                if minute_bars else None
            ),
            "latest_completed_1m_age_sec": (
                max(0.0, float(now_ts) - (
                    float(minute_bars[-1].get("timestamp") or 0.0) + 60.0
                ))
                if minute_bars else None
            ),
        }
    if isinstance(selected_snapshot, dict):
        # Reference the last completed bar from the prior NY REGULAR session.
        # Use the standard-session venue even when the live quote uses DAY ATS.
        try:
            from datetime import datetime as _datetime, timezone as _timezone
            from zoneinfo import ZoneInfo as _ZoneInfo
            from usa_market_time import usa_session_from_kst as _session_for_bar

            previous_close_routes = (
                _usa_kis_exchange_routes_for_symbol(ticker, "REGULAR")
                or route_list
            )
            previous_close_candidates = []
            for interval_minutes, max_bars in ((1, 1200), (5, 500)):
                for exchange in previous_close_routes:
                    prior_rows = _symbol_market_db_get_bars(
                        ticker,
                        interval_minutes,
                        max_bars=max_bars,
                        now_ts=now_ts,
                        cycle_key=None,
                        source_exchange=exchange,
                    )
                    for prior_row in prior_rows:
                        stamp = _symbol_market_db_number(
                            prior_row.get("timestamp"), None
                        )
                        close = _symbol_market_db_number(
                            prior_row.get("close"), None
                        )
                        if stamp is None or close is None or close <= 0:
                            continue
                        bar_cycle_key = str(
                            usa_market_cycle_key(stamp)
                            or prior_row.get("_cycle_key")
                            or ""
                        ).strip()
                        if not bar_cycle_key or (
                            effective_cycle_key
                            and bar_cycle_key >= effective_cycle_key
                        ):
                            continue
                        bar_kst = _datetime.fromtimestamp(
                            stamp, _timezone.utc
                        ).astimezone(_ZoneInfo("Asia/Seoul"))
                        if _session_for_bar(bar_kst) != "REGULAR":
                            continue
                        previous_close_candidates.append((
                            float(stamp),
                            1 if interval_minutes == 1 else 0,
                            float(close),
                            bar_cycle_key,
                            exchange,
                            interval_minutes,
                        ))

            if previous_close_candidates:
                (
                    previous_stamp,
                    _,
                    previous_close,
                    previous_cycle,
                    previous_exchange,
                    previous_interval,
                ) = max(
                    previous_close_candidates,
                    key=lambda item: (item[0], item[1]),
                )
                selected_snapshot.update({
                    "previous_regular_close": previous_close,
                    "previous_regular_close_timestamp": previous_stamp,
                    "previous_regular_close_cycle_key": previous_cycle,
                    "previous_regular_close_exchange": previous_exchange,
                    "previous_regular_close_interval_minutes": previous_interval,
                })
            else:
                selected_snapshot["previous_regular_close"] = None
        except Exception as previous_close_exc:
            exchange_errors.append(
                "previous REGULAR close lookup: "
                f"{type(previous_close_exc).__name__}: "
                f"{str(previous_close_exc)[:120]}"
            )
        selected_snapshot["exchange_errors"] = list(exchange_errors)
        selected_snapshot.setdefault("session", session)
    return selected_snapshot, exchange_errors

def _fetch_kis_usa_macro_etf_snapshots(now_ts=None):
    """Fetch IEF, VIXY, USO and UUP ETF proxies directly from KIS."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    result = {"macro": {}, "errors": {}, "source": "KIS OpenAPI"}
    # IEF/UUP are slow macro context. Explicitly collect prior REGULAR-session
    # 5m history into their symbol DBs; current PREMARKET/DAY cycles alone may
    # have only 1-8 candles and cannot support a 72h regression.
    try:
        history_errors = _fetch_kis_usa_kor_context_history(
            now_ts=now_ts, symbols=("IEF", "UUP")
        )
        if isinstance(history_errors, dict):
            for symbol, error in history_errors.items():
                if error:
                    result["errors"][f"ETF:{symbol}:HISTORY"] = str(error)[:300]
    except Exception as history_exc:
        result["errors"]["ETF:IEF/UUP:HISTORY"] = (
            f"{type(history_exc).__name__}: {str(history_exc)[:180]}"
        )
    # KIS DAY remains the broker session label. During the new 21:00-03:55 ET
    # segment, collect the standard-exchange route alongside the DAY route.
    for ticker in ("IEF", "VIXY", "USO", "UUP"):
        exchanges = _usa_kis_exchange_routes_for_symbol(ticker, session, now_ts=now_ts)
        if not exchanges:
            result["errors"][f"ETF:{ticker}"] = (
                f"KIS {ticker} {session} 거래소 경로 미설정"
            )
            continue
        best_snapshot, exchange_errors = _fetch_kis_usa_instrument_snapshot(
            ticker, exchanges, now_ts, stock_path
        )
        # Final macro-ETF scoring boundary: always rebuild IEF/UUP slow trend
        # directly from all completed 5m rows in the symbol DB. The per-cycle
        # snapshot can be PARTIAL even when multi-session bars are available.
        if ticker in {"IEF", "UUP"} and isinstance(best_snapshot, dict):
            try:
                slow_history_5m = _symbol_market_db_get_slow_5m_history(
                    ticker, now_ts=now_ts, max_bars=720
                )
                from forecast_engine import analyze_support_sparse_intraday_trend
                slow_trend = analyze_support_sparse_intraday_trend(
                    slow_history_5m,
                    interval_minutes=5,
                    window_minutes=72.0 * 60.0,
                    max_gap_minutes=72.0 * 60.0,
                )
                if (
                    isinstance(slow_trend, dict)
                    and bool(slow_trend.get("ready"))
                    and _symbol_market_db_number(slow_trend.get("trend_score"), None) is not None
                ):
                    best_snapshot["usa_support_trend"] = dict(slow_trend)
                    slow_ts = _symbol_market_db_number(
                        slow_trend.get("last_bar_timestamp"), None
                    )
                    if slow_ts is not None:
                        best_snapshot["usa_support_trend_age_sec"] = max(
                            0.0, float(now_ts) - (slow_ts + 300.0)
                        )
                    best_snapshot["usa_support_trend_source_basis"] = (
                        "symbol_db_slow_context_72h_5m_regression"
                    )
            except Exception as slow_context_exc:
                exchange_errors.append(
                    "macro scoring-boundary 72h trend: "
                    f"{type(slow_context_exc).__name__}: "
                    f"{str(slow_context_exc)[:120]}"
                )
        if best_snapshot is not None:
            best_snapshot.update({
                "symbol": ticker, "source_symbol": ticker,
                "proxy_symbol": ticker, "proxy_for": ticker,
            })
            result["macro"][ticker] = best_snapshot
            trend = best_snapshot.get("trend") if isinstance(best_snapshot.get("trend"), dict) else {}
            cached_support_trend = (
                best_snapshot.get("usa_support_trend")
                if isinstance(best_snapshot.get("usa_support_trend"), dict)
                else {}
            )
            trend_usable = bool(trend.get("ready")) or bool(
                cached_support_trend.get("ready")
                and _symbol_market_db_number(
                    cached_support_trend.get("trend_score"), None
                ) is not None
            )
            if not trend_usable:
                result["errors"][f"ETF:{ticker}"] = (
                    f"KIS {ticker} 5분 추세봉 부족"
                    f"({trend.get('five_minute_bars', 0)}/{trend.get('required_bars', 10)})"
                    + (f" | {'; '.join(exchange_errors)}" if exchange_errors else "")
                )
            elif exchange_errors:
                # A usable fallback route may provide scoring, but failed
                # exchange/interval attempts must remain visible in diagnostics.
                result["errors"][f"ETF:{ticker}"] = (
                    f"KIS {ticker} 대체 경로 사용/일부 조회 실패"
                    f" | {'; '.join(exchange_errors)}"
                )
        else:
            result["errors"][f"ETF:{ticker}"] = (
                "KIS ETF 분봉 조회 실패"
                + (f" | {'; '.join(exchange_errors)}" if exchange_errors else "")
            )
    return result



def _fetch_kis_usa_simple_snapshot(now_ts=None):
    """Fetch the USA Decision Engine inputs as listed ETFs only."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    etf_tickers = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
    result = {
        **{ticker: None for ticker in etf_tickers},
        "errors": {}, "source": "KIS OpenAPI",
    }

    # Nasdaq and semiconductor exposure are represented by listed ETFs.
    for ticker in ("QQQ", "SOXX"):
        try:
            exchanges = _usa_kis_exchange_routes_for_symbol(ticker, session, now_ts=now_ts)
            if not exchanges:
                result["errors"][ticker] = (
                    f"KIS {ticker} {session} 거래소 경로 미설정"
                )
                continue
            snapshot, errors = _fetch_kis_usa_instrument_snapshot(
                ticker, exchanges, now_ts, stock_path
            )
            if snapshot is not None:
                snapshot.update({
                    "symbol": ticker, "source_symbol": ticker,
                    "proxy_symbol": ticker, "proxy_for": ticker,
                })
                if errors:
                    snapshot["exchange_errors"] = list(errors)
                result[ticker] = snapshot
            elif errors:
                result["errors"][ticker] = "; ".join(errors)
        except Exception as exc:
            result["errors"][ticker] = f"{type(exc).__name__}: {str(exc)[:160]}"

    # Macro context is also collected through exchange-traded ETFs only.
    try:
        macro = _fetch_kis_usa_macro_etf_snapshots(now_ts=now_ts)
        rows = macro.get("macro") if isinstance(macro, dict) else {}
        errors = macro.get("errors") if isinstance(macro, dict) else {}
        for ticker in ("VIXY", "USO", "IEF", "UUP"):
            item = rows.get(ticker) if isinstance(rows, dict) else None
            if isinstance(item, dict):
                copied = dict(item)
                copied.update({
                    "symbol": ticker,
                    "source_symbol": ticker,
                    "proxy_symbol": ticker,
                    "proxy_for": ticker,
                })
                route_errors = errors.get(f"ETF:{ticker}") if isinstance(errors, dict) else None
                if route_errors:
                    copied.setdefault("exchange_errors", [str(route_errors)])
                result[ticker] = copied
            elif isinstance(errors, dict) and errors.get(f"ETF:{ticker}"):
                result["errors"][ticker] = errors[f"ETF:{ticker}"]
    except Exception as exc:
        result["errors"]["KIS_MACRO_ETFS"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result

def _fetch_kis_kor_previous_close(symbol, instrument="STOCK"):
    """Fetch the prior KRX close/settlement used only for KOR report annotations."""
    ticker = str(symbol or "").strip()
    kind = str(instrument or "STOCK").upper().strip()
    if not ticker or kind not in {"STOCK", "FUTURES"}:
        return None

    base = str(CONFIG.get("URL_BASE") or "").rstrip("/")
    if not base:
        return None
    if kind == "FUTURES":
        url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-price"
        tr_id = "FHMIF10000000"
        params = {
            "FID_COND_MRKT_DIV_CODE": "F",
            "FID_INPUT_ISCD": ticker,
        }
        output_keys = ("futs_prdy_clpr", "prdy_clpr")
    else:
        url = f"{base}/uapi/domestic-stock/v1/quotations/inquire-price"
        tr_id = "FHKST01010100"
        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
        }
        output_keys = ("stck_prdy_clpr", "prdy_clpr")

    try:
        headers = build_headers(tr_id)
        if not headers:
            return None
        payload = kis_request(
            "GET", url, headers=headers, params=params, timeout=5
        ).json()
        if str(payload.get("rt_cd") or "") != "0":
            return None
        output = (
            payload.get("output1")
            if kind == "FUTURES" else payload.get("output")
        )
        if not isinstance(output, dict):
            output = payload.get("output1")
        if not isinstance(output, dict):
            return None
        for field in output_keys:
            value = _symbol_market_db_number(output.get(field), None)
            if value is not None and value > 0:
                return float(value)
    except Exception:
        # A reporting-only reference price must never block trend scoring.
        return None
    return None


def _fetch_kis_kor_decision_snapshot(now_ts=None):
    """Fetch completed KOSPI200 futures, Samsung, and SK hynix KIS trend snapshots."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    now_kst = datetime.fromtimestamp(
        now_ts, timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul"))
    from forecast_engine import (
        analyze_completed_trend,
        momentum_features_from_bars,
    )

    result = {
        "futures": None,
        "stocks": {"SAMSUNG": None, "SK_HYNIX": None},
        "index_etf": None,
        "errors": {},
        "fetched_at": now_ts,
    }

    def _previous_kor_session_key(timestamp, futures_night=False):
        try:
            local_timestamp = datetime.fromtimestamp(
                float(timestamp), timezone.utc
            ).astimezone(ZoneInfo("Asia/Seoul"))
            current_date = local_timestamp.date()
            # A night futures session beginning at/after 18:00 belongs to
            # the next business session; its prior cash settlement is today.
            previous_date = (
                current_date
                if futures_night and local_timestamp.hour >= 18
                else current_date - timedelta(days=1)
            )
            holidays = set(KOR_HOLIDAYS or ())
            while (
                previous_date.weekday() >= 5
                or previous_date.strftime("%Y-%m-%d") in holidays
            ):
                previous_date -= timedelta(days=1)
            return previous_date.isoformat()
        except Exception:
            return ""

    with KOR_DECISION_FETCH_LOCK:
        _kor_index_session_active = bool(
            now_kst.weekday() < 5
            and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
            and dtime(9, 0) <= now_kst.time().replace(tzinfo=None) < dtime(15, 30)
        )
        if _kor_index_session_active:
            # KODEX 200 itself is the fast downside-risk reference for KOR holdings.
            # Keep completed 1m OHLCV bars for the independent flash-crash guard.
            try:
                index_ticker = str(KOR_LEV or "069500").strip()
                frame = fetch_market_dataframe(index_ticker, mode="KOR")
                if frame is None or getattr(frame, "empty", True):
                    raise RuntimeError("KIS KODEX 200 분봉 응답 없음")
                completed = drop_forming_bar(frame.copy(), mode="KOR")
                if completed is None or getattr(completed, "empty", True):
                    raise RuntimeError("KODEX 200 완료 1분봉 없음")
                close_col = next(
                    (name for name in ("stck_prpr", "close") if name in completed.columns),
                    None,
                )
                if close_col is None:
                    raise RuntimeError("KODEX 200 종가 컬럼 없음")
                high_col = next(
                    (name for name in ("stck_hgpr", "high") if name in completed.columns),
                    None,
                )
                low_col = next(
                    (name for name in ("stck_lwpr", "low") if name in completed.columns),
                    None,
                )
                open_col = next(
                    (name for name in ("stck_oprc", "open") if name in completed.columns),
                    None,
                )
                volume_col = next(
                    (name for name in ("cntg_vol", "volume") if name in completed.columns),
                    None,
                )
                minute_rows = []
                for _, source_row in completed.iterrows():
                    close_value = _safe_float(source_row.get(close_col))
                    if close_value <= 0:
                        continue
                    date_text = str(source_row.get("stck_bsop_date") or "")
                    time_text = str(source_row.get("stck_cntg_hour") or "")
                    date_digits = "".join(ch for ch in date_text if ch.isdigit())[:8]
                    time_digits = "".join(ch for ch in time_text if ch.isdigit())[:6]
                    if len(date_digits) != 8 or not time_digits:
                        continue
                    time_digits = time_digits[:6].ljust(6, "0")
                    try:
                        bar_dt = datetime.strptime(
                            date_digits + time_digits, "%Y%m%d%H%M%S"
                        ).replace(tzinfo=ZoneInfo("Asia/Seoul"))
                    except Exception:
                        continue
                    high_value = (
                        _safe_float(source_row.get(high_col), close_value)
                        if high_col else close_value
                    )
                    low_value = (
                        _safe_float(source_row.get(low_col), close_value)
                        if low_col else close_value
                    )
                    open_value = (
                        _safe_float(source_row.get(open_col), close_value)
                        if open_col else close_value
                    )
                    volume_value = (
                        _safe_float(source_row.get(volume_col), 0.0)
                        if volume_col else 0.0
                    )
                    minute_rows.append({
                        "timestamp": bar_dt.timestamp(),
                        "open": open_value if open_value > 0 else close_value,
                        "high": max(close_value, high_value if high_value > 0 else close_value),
                        "low": min(close_value, low_value if low_value > 0 else close_value),
                        "close": close_value,
                        "volume": max(0.0, volume_value),
                    })
                minute_rows.sort(key=lambda item: item["timestamp"])
                # Persist KODEX 200 completed minutes so KOR PROB can train
                # across sessions; retain a rolling history independent of the
                # short 240-bar live snapshot used by the direction engine.
                persist_kor_bars = globals().get("_symbol_market_db_upsert_bars")
                if callable(persist_kor_bars) and minute_rows:
                    try:
                        persist_kor_bars(
                            index_ticker,
                            1,
                            minute_rows,
                            source_exchange="KIS",
                            source_timezone="Asia/Seoul",
                            fetched_at=now_ts,
                            max_rows=25000,
                            source_session="REGULAR",
                            cycle_key=now_kst.strftime("%Y%m%d"),
                        )
                    except Exception as persist_exc:
                        result["errors"]["KODEX200_DB"] = (
                            f"{type(persist_exc).__name__}: {str(persist_exc)[:120]}"
                        )
                if len(minute_rows) < 20:
                    raise RuntimeError(
                        f"KODEX 200 완료 1분봉 부족({len(minute_rows)}/20)"
                    )
                latest_row = minute_rows[-1]
                result["index_etf"] = {
                    "symbol": index_ticker,
                    "last": float(latest_row["close"]),
                    "timestamp": latest_row["timestamp"],
                    "age_sec": max(0.0, now_ts - latest_row["timestamp"]),
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "bars": len(minute_rows),
                    "minute_bars": minute_rows[-240:],
                }
            except Exception as exc:
                result["errors"]["KODEX200"] = (
                    f"{type(exc).__name__}: {str(exc)[:160]}"
                )

        # KOSPI200 front-quarter futures: KIS completed 1-minute chart candles.
        try:
            codes = kospi200_front_fut_codes(now_kst)
            market_div = "F"
            query_date = now_kst.date()
            query_hour = now_kst.strftime("%H%M%S")
            clock = now_kst.time().replace(tzinfo=None)
            if dtime(18, 0) <= clock or clock < dtime(6, 0):
                market_div = "CM"
                if clock < dtime(6, 0):
                    query_date = _previous_k200_night_session_date(now_kst.date() + timedelta(days=1))
                    query_hour = f"{now_kst.hour + 24:02d}{now_kst.minute:02d}00"
            elif clock < dtime(8, 45):
                market_div = "CM"
                query_date = _previous_k200_night_session_date(now_kst.date())
                query_hour = "300000"
            if query_date is None:
                raise RuntimeError("KOSPI200 선물 차트 기준일을 찾지 못함")

            base = CONFIG.get("URL_BASE")
            url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-time-fuopchartprice"
            headers = build_headers("FHKIF03020200")
            if not headers:
                raise RuntimeError("KIS 국내선물 인증 헤더 없음")
            chart_rows = []
            selected_code = ""
            for code in codes:
                params = {
                    "FID_COND_MRKT_DIV_CODE": market_div,
                    "FID_INPUT_ISCD": str(code),
                    "FID_HOUR_CLS_CODE": "60",
                    "FID_PW_DATA_INCU_YN": "Y",
                    "FID_FAKE_TICK_INCU_YN": "N",
                    "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
                    "FID_INPUT_HOUR_1": query_hour,
                }
                payload = kis_request(
                    "GET", url, headers=headers, params=params, timeout=7
                ).json()
                if str(payload.get("rt_cd") or "") != "0":
                    continue
                rows = payload.get("output2") or payload.get("output1") or []
                valid = []
                for row in rows if isinstance(rows, list) else []:
                    if not isinstance(row, dict):
                        continue
                    price = _safe_float(row.get("futs_prpr") or row.get("prpr"))
                    date_text = str(
                        row.get("stck_bsop_date") or row.get("bsop_date")
                        or query_date.strftime("%Y%m%d")
                    )
                    time_text = str(
                        row.get("stck_cntg_hour") or row.get("cntg_hour")
                        or row.get("futs_cntg_hour") or ""
                    )
                    date_digits = "".join(ch for ch in date_text if ch.isdigit())[:8]
                    time_digits = "".join(ch for ch in time_text if ch.isdigit())[:6]
                    if price <= 0 or len(date_digits) != 8 or not time_digits:
                        continue
                    time_digits = time_digits[:6].ljust(6, "0")
                    try:
                        bar_dt = datetime.strptime(
                            date_digits + time_digits, "%Y%m%d%H%M%S"
                        ).replace(tzinfo=ZoneInfo("Asia/Seoul"))
                    except Exception:
                        continue
                    bar_ts = bar_dt.timestamp()
                    # Never score the still-forming minute.
                    if bar_ts >= now_ts - 60.0:
                        continue
                    open_price = _safe_float(
                        row.get("futs_oprc") or row.get("oprc"), price
                    )
                    high_price = _safe_float(
                        row.get("futs_hgpr") or row.get("hgpr"), price
                    )
                    low_price = _safe_float(
                        row.get("futs_lwpr") or row.get("lwpr"), price
                    )
                    valid.append({
                        "timestamp": bar_ts,
                        "open": open_price if open_price > 0 else price,
                        "high": max(price, high_price if high_price > 0 else price),
                        "low": min(price, low_price if low_price > 0 else price),
                        "close": price,
                        "volume": 0.0,
                        "previous_close": _safe_float(
                            row.get("futs_prdy_clpr") or row.get("prdy_clpr"), None
                        ),
                    })
                valid.sort(key=lambda item: item["timestamp"])
                if len(valid) >= 55:
                    chart_rows = valid
                    selected_code = str(code)
                    break
                if len(valid) > len(chart_rows):
                    chart_rows = valid
                    selected_code = str(code)

            if len(chart_rows) >= 10:
                trend_rows = chart_rows[-1200:]
                closes = [item["close"] for item in trend_rows[-240:]]
                trend = analyze_completed_trend(
                    trend_rows, input_interval_minutes=1, opening_session=True
                )
                latest_ts = trend_rows[-1]["timestamp"]
                latest_price = trend_rows[-1]["close"]
                result["futures"] = {
                    "last": latest_price,
                    "timestamp": latest_ts,
                    "age_sec": max(0.0, now_ts - latest_ts),
                    "trend": trend,
                    "trend_score": trend.get("trend_score"),
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "symbol": selected_code,
                    "session": market_div,
                    "bars": len(closes),
                    **momentum_features_from_bars(trend_rows),
                }
                previous_close = _safe_float(
                    latest_row.get("previous_close"), None
                )
                if previous_close is None or previous_close <= 0:
                    previous_close = _fetch_kis_kor_previous_close(
                        selected_code, instrument="FUTURES"
                    )
                result["futures"].update({
                    "previous_regular_close": previous_close,
                    "previous_regular_close_cycle_key": (
                        _previous_kor_session_key(
                            latest_ts, futures_night=True
                        )
                        if previous_close is not None and previous_close > 0 else ""
                    ),
                })
            else:
                result["errors"]["K200F"] = (
                    f"KIS 완료 1분봉 부족({len(chart_rows)}/10)"
                )
        except Exception as exc:
            result["errors"]["K200F"] = f"{type(exc).__name__}: {str(exc)[:180]}"

        # Samsung and SK hynix use the same KIS domestic minute feed as the KOR ETF path.
        for key, ticker in (("SAMSUNG", "005930"), ("SK_HYNIX", "000660")):
            try:
                frame = fetch_market_dataframe(ticker, mode="KOR")
                if frame is None or getattr(frame, "empty", True):
                    raise RuntimeError("KIS 국내 분봉 응답 없음")
                completed = drop_forming_bar(frame.copy(), mode="KOR")
                if completed is None or getattr(completed, "empty", True):
                    raise RuntimeError("완료봉 없음")
                close_col = next(
                    (name for name in ("stck_prpr", "close") if name in completed.columns),
                    None,
                )
                if close_col is None:
                    raise RuntimeError("종가 컬럼 없음")
                minute_rows = []
                for _, source_row in completed.iterrows():
                    close_value = _safe_float(source_row.get(close_col))
                    if close_value <= 0:
                        continue
                    date_text = str(source_row.get("stck_bsop_date") or "")
                    time_text = str(source_row.get("stck_cntg_hour") or "")
                    date_digits = "".join(ch for ch in date_text if ch.isdigit())[:8]
                    time_digits = "".join(ch for ch in time_text if ch.isdigit())[:6]
                    if len(date_digits) != 8 or not time_digits:
                        continue
                    time_digits = time_digits[:6].ljust(6, "0")
                    try:
                        bar_dt = datetime.strptime(
                            date_digits + time_digits, "%Y%m%d%H%M%S"
                        ).replace(tzinfo=ZoneInfo("Asia/Seoul"))
                    except Exception:
                        continue
                    high_col = next(
                        (name for name in ("stck_hgpr", "high") if name in completed.columns),
                        None,
                    )
                    low_col = next(
                        (name for name in ("stck_lwpr", "low") if name in completed.columns),
                        None,
                    )
                    open_col = next(
                        (name for name in ("stck_oprc", "open") if name in completed.columns),
                        None,
                    )
                    high_value = _safe_float(source_row.get(high_col), close_value) if high_col else close_value
                    low_value = _safe_float(source_row.get(low_col), close_value) if low_col else close_value
                    open_value = _safe_float(source_row.get(open_col), close_value) if open_col else close_value
                    minute_rows.append({
                        "timestamp": bar_dt.timestamp(),
                        "open": open_value if open_value > 0 else close_value,
                        "high": max(close_value, high_value if high_value > 0 else close_value),
                        "low": min(close_value, low_value if low_value > 0 else close_value),
                        "close": close_value,
                        "volume": 0.0,
                    })
                minute_rows.sort(key=lambda item: item["timestamp"])
                if len(minute_rows) < 10:
                    raise RuntimeError(
                        f"KIS 완료 1분봉 시각 포함 데이터 부족({len(minute_rows)}/10)"
                    )
                close_values = [item["close"] for item in minute_rows]
                latest_row = minute_rows[-1]
                latest_ts = latest_row["timestamp"]
                trend = analyze_completed_trend(
                    minute_rows[-1200:], input_interval_minutes=1, opening_session=True
                )
                result["stocks"][key] = {
                    "last": float(latest_row["close"]),
                    "timestamp": latest_ts,
                    "age_sec": max(0.0, now_ts - latest_ts),
                    "trend": trend,
                    "trend_score": trend.get("trend_score"),
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "symbol": ticker,
                    "bars": int(len(close_values)),
                    **momentum_features_from_bars(minute_rows[-240:]),
                }
                previous_close = _fetch_kis_kor_previous_close(
                    ticker, instrument="STOCK"
                )
                result["stocks"][key].update({
                    "previous_regular_close": previous_close,
                    "previous_regular_close_cycle_key": (
                        _previous_kor_session_key(latest_ts)
                        if previous_close is not None and previous_close > 0 else ""
                    ),
                })
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result



def _market_regime_fetch_kor_bluechips(force=False, range_period="1d"):
    """Fetch cached KIS KOSPI200 futures, Samsung and SK hynix snapshots."""
    return _market_data_cached_snapshot(
        "KOR",
        "snapshot",
        "fetched_at",
        45.0,
        lambda now_ts: _fetch_kis_kor_decision_snapshot(now_ts=now_ts),
        force=force,
    )


def _refresh_usa_symbol_market_db(now_ts=None):
    """Collect each ETF once, persist it to its symbol DB, then read it back."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    collected = _fetch_kis_usa_simple_snapshot(now_ts=current_ts)
    if not isinstance(collected, dict):
        raise ValueError("KIS USA collector returned a non-dictionary payload")
    errors = collected.get("errors") if isinstance(collected.get("errors"), dict) else {}
    symbols = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
    for ticker in symbols:
        row = collected.get(ticker)
        error = str(errors.get(ticker) or errors.get(f"ETF:{ticker}") or "")
        _symbol_market_db_upsert_snapshot(
            ticker,
            row if isinstance(row, dict) else None,
            fetch_status="READY" if isinstance(row, dict) else "NO_DATA",
            last_error=error,
            now_ts=current_ts,
        )
    # USA STR V1.1 consumes SOXL completed 1m candles, but SOXL is
    # deliberately excluded from the six-factor reference/scoring universe.
    # Collect it through the same per-symbol KIS/SQLite pipeline as the
    # official strategy feed; the separate composite remains diagnostic only.
    soxl_error = ""
    soxl_snapshot = None
    try:
        soxl_session = usa_session_from_kst(
            datetime.fromtimestamp(current_ts, timezone.utc).astimezone(
                ZoneInfo("Asia/Seoul")
            )
        )
        soxl_exchanges = _usa_kis_exchange_routes_for_symbol(
            "SOXL", soxl_session, now_ts=current_ts
        )
        if not soxl_exchanges:
            soxl_error = f"KIS SOXL {soxl_session} 거래소 경로 미설정"
        else:
            soxl_snapshot, soxl_exchange_errors = _fetch_kis_usa_instrument_snapshot(
                "SOXL",
                soxl_exchanges,
                current_ts,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )
            if soxl_exchange_errors:
                soxl_error = "; ".join(str(item) for item in soxl_exchange_errors)
    except Exception as soxl_exc:
        soxl_error = f"{type(soxl_exc).__name__}: {str(soxl_exc)[:180]}"
    _symbol_market_db_upsert_snapshot(
        "SOXL",
        soxl_snapshot if isinstance(soxl_snapshot, dict) else None,
        fetch_status=(
            "READY" if isinstance(soxl_snapshot, dict)
            and not bool(soxl_snapshot.get("_diagnostic_only")) else "NO_DATA"
        ),
        last_error=soxl_error,
        now_ts=current_ts,
    )
    if soxl_error:
        errors["SOXL"] = soxl_error

    # SOXL is outside the six-factor universe; log its observer feed separately.
    soxl_db = (
        soxl_snapshot.get("symbol_db")
        if isinstance(soxl_snapshot, dict)
        and isinstance(soxl_snapshot.get("symbol_db"), dict) else {}
    )
    soxl_routes = (
        soxl_snapshot.get("exchange_diagnostics")
        if isinstance(soxl_snapshot, dict)
        and isinstance(soxl_snapshot.get("exchange_diagnostics"), list) else []
    )
    route_parts = []
    for route in soxl_routes:
        if not isinstance(route, dict):
            continue
        exchange = str(route.get("exchange") or "?")
        for interval, key in ((1, "one_minute_fetch"), (5, "five_minute_fetch")):
            fetch = route.get(key) if isinstance(route.get(key), dict) else {}
            if fetch:
                message = str(fetch.get("message") or "")
                stored_match = __import__("re").search(r"stored_rows=(\d+)", message)
                stored_rows = stored_match.group(1) if stored_match else "unknown"
                route_parts.append(
                    f"{exchange}/{interval}m raw={fetch.get('raw_rows', 0)} "
                    f"parsed={fetch.get('parsed_rows', 0)} stored={stored_rows} "
                    f"code={fetch.get('message_code') or '-'} "
                    f"msg={message[:100] or '-'}"
                )
    soxl_diag = (
        f"📡 [SOXL KIS FEED] session={soxl_snapshot.get('session') if isinstance(soxl_snapshot, dict) else 'N/A'} "
        f"cycle={soxl_db.get('cycle_key') or '-'} "
        f"DB_1m={soxl_db.get('one_minute_rows', 0)} "
        f"DB_5m={soxl_db.get('five_minute_rows', 0)} "
        f"latest_1m={soxl_db.get('latest_completed_1m_timestamp') or '-'} "
        f"age={soxl_db.get('latest_completed_1m_age_sec') if soxl_db.get('latest_completed_1m_age_sec') is not None else '-'}s "
        f"| {'; '.join(route_parts) if route_parts else 'route diagnostics unavailable'}"
        f"{' | ERROR=' + soxl_error if soxl_error else ''}"
    )
    keepalive = globals().get("log_event_keepalive")
    if callable(keepalive):
        keepalive("SOXL_KIS_FEED_DIAGNOSTICS", soxl_diag, interval_sec=60)
    else:
        file_logger = globals().get("log_to_file")
        if callable(file_logger):
            file_logger(soxl_diag)

    database_rows = _symbol_market_db_get_snapshots(symbols, now_ts=current_ts)

    # Keep route-level evidence beside the ETF-universe freshness decision.
    # This makes an old snapshot distinguishable from a successful KIS poll
    # that returned no parsable completed candles.
    keepalive = globals().get("log_event_keepalive")
    if callable(keepalive):
        for ticker in symbols:
            snapshot = database_rows.get(ticker)
            snapshot = snapshot if isinstance(snapshot, dict) else {}
            symbol_db = snapshot.get("symbol_db")
            symbol_db = symbol_db if isinstance(symbol_db, dict) else {}
            route_diagnostics = snapshot.get("exchange_diagnostics")
            route_diagnostics = route_diagnostics if isinstance(route_diagnostics, list) else []
            route_parts = []
            for route in route_diagnostics:
                if not isinstance(route, dict):
                    continue
                exchange = str(route.get("exchange") or "?")
                for interval, field in ((1, "one_minute_fetch"), (5, "five_minute_fetch")):
                    fetch = route.get(field)
                    if not isinstance(fetch, dict) or not fetch:
                        continue
                    success = bool(fetch.get("success"))
                    route_parts.append(
                        f"{exchange}/{interval}m={'OK' if success else 'FAIL'}"
                        f"(raw={int(fetch.get('raw_rows') or 0)},"
                        f"parsed={int(fetch.get('parsed_rows') or 0)},"
                        f"code={str(fetch.get('message_code') or '-')})"
                    )
            latest_bar = _symbol_market_db_number(snapshot.get("timestamp"), None)
            bar_age = (
                max(0.0, current_ts - (latest_bar + 60.0))
                if latest_bar is not None else None
            )
            response_age = _symbol_market_db_number(snapshot.get("age_sec"), None)
            error_text = str(
                symbol_db.get("last_error")
                or "; ".join(str(item) for item in (snapshot.get("exchange_errors") or []) if item)
                or ""
            ).replace("\n", " ")[:180]
            route_text = ",".join(route_parts) if route_parts else "NO_ROUTE_DIAGNOSTICS"
            detail = (
                f"📡 [USA ETF KIS ROUTE] {ticker} | session={snapshot.get('session') or '-'}"
                f" | routes={route_text}"
                f" | latest_1m_age={bar_age:.0f}s"
                if bar_age is not None else
                f"📡 [USA ETF KIS ROUTE] {ticker} | session={snapshot.get('session') or '-'}"
                f" | routes={route_text} | latest_1m_age=N/A"
            )
            detail += (
                f" | response_age={response_age:.0f}s"
                if response_age is not None else " | response_age=N/A"
            )
            if error_text:
                detail += f" | error={error_text}"
            keepalive(
                f"USA_ETF_KIS_ROUTE_{ticker}",
                detail,
                interval_sec=60,
            )

    database_rows["source"] = "KIS OpenAPI per-symbol database"
    database_rows["errors"] = {
        str(key).upper(): str(value)[:500]
        for key, value in errors.items()
        if value not in (None, "")
    }
    return database_rows


def _market_regime_read_usa_symbol_db_snapshot(now_ts=None):
    """Read the six per-symbol databases and recalculate freshness at read time."""
    from market_regime_strategy import fetch_simple_us_market_snapshot

    current_ts = float(now_ts if now_ts is not None else time.time())
    return fetch_simple_us_market_snapshot(
        now_ts=current_ts,
        kis_snapshot_fetcher=lambda now_ts: _symbol_market_db_get_snapshots(
            ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
            now_ts=now_ts,
        ),
    )


def _market_regime_fetch_shared_usa_snapshot(
    force=False, allow_fetch=True, now_ts=None,
):
    """Throttle KIS collection and pause broker requests outside live USA sessions."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    current_kst = datetime.fromtimestamp(
        current_ts, timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul"))
    try:
        usa_session = str(usa_session_from_kst(current_kst) or "").upper().strip()
    except Exception:
        # Fail closed: an unknown session classification must not trigger a
        # broker request. The previously persisted symbol DB remains readable.
        usa_session = "UNKNOWN"

    live_kis_sessions = {"DAY", "PREMARKET", "REGULAR", "AFTER"}
    session_allows_fetch = usa_session in live_kis_sessions
    effective_allow_fetch = bool(allow_fetch) and session_allows_fetch

    if not session_allows_fetch:
        pause_logger = globals().get("log_event_keepalive")
        if callable(pause_logger):
            pause_logger(
                f"USA_KIS_FETCH_PAUSED_{usa_session or 'UNKNOWN'}",
                f"⏸️ [USA KIS DATA] session={usa_session or 'UNKNOWN'} — "
                "KIS 신규 시세 조회 중단, 기존 SQLite 데이터로 관찰 유지",
                interval_sec=300,
            )

    def _fetch(now_ts):
        from market_regime_strategy import fetch_simple_us_market_snapshot
        return fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            kis_snapshot_fetcher=_refresh_usa_symbol_market_db,
        )

    _market_data_cached_snapshot(
        "USA",
        "snapshot",
        "fetched_at",
        55.0,
        _fetch,
        force=force,
        # force=True must never override the closed-session KIS request gate.
        allow_fetch=effective_allow_fetch,
        now_ts=current_ts,
    )
    # Do not return the cached aggregate: re-read each symbol database so its
    # freshness age advances from the actual completed-bar timestamp every time.
    # This read-only path remains active in CLOSED/GAP sessions for STR/PROB
    # observation and KOR's compact U.S.-market context.
    return _market_regime_read_usa_symbol_db_snapshot(now_ts=current_ts)


def _fetch_kis_usa_kor_context_history(now_ts=None, symbols=None):
    """Collect previous U.S. REGULAR-session bars for the KOR context profile.

    KOR runs while the U.S. daytime venue is active in Korea. That feed is a
    separate, thinly traded session and must not be mistaken for the previous
    U.S. cash-session context. This collector requests standard exchange routes
    with PINC=1 and follows KIS NEXT/PINC/KEYB pagination. Bars are stored in
    the same per-symbol databases with the session/cycle derived from each
    candle's actual timestamp.
    """
    import threading
    from market_regime_strategy import usa_market_cycle_key

    current_ts = float(now_ts if now_ts is not None else time.time())
    now_kst = datetime.fromtimestamp(
        current_ts, timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul"))
    request_cycle = f"KOR_CONTEXT:{now_kst.date().isoformat()}"
    request_bucket = request_cycle
    # Bump the fetch-state profile so databases created by 12.02.17 retry
    # rows that were incorrectly cached as successful after a partial fetch.
    fetch_profile = "KOR_CONTEXT_V2"
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    tickers = tuple(
        str(item or "").upper().strip()
        for item in (symbols or ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"))
        if str(item or "").strip()
    )
    errors = {}

    live_config = LIVE_CONFIG
    locks = live_config.setdefault("_SYMBOL_MARKET_DB_LOCKS", {})
    if not isinstance(locks, dict):
        locks = {}
        live_config["_SYMBOL_MARKET_DB_LOCKS"] = locks

    for ticker in tickers:
        route_list = _usa_kis_exchange_routes_for_symbol(ticker, "REGULAR")
        if not route_list:
            errors[ticker] = "KIS 표준 정규장 거래소 경로 미설정"
            continue

        ticker_errors = []
        symbol_lock = locks.setdefault(ticker, threading.RLock())
        with symbol_lock:
            for exchange in route_list:
                for interval_minutes in (5, 1):
                    fetch_state = _symbol_market_db_get_fetch_state(
                        ticker, interval_minutes, exchange,
                        fetch_profile, request_cycle,
                    )
                    if (
                        fetch_state
                        and str(fetch_state.get("bucket_key") or "") == request_bucket
                    ):
                        if bool(fetch_state.get("success")):
                            continue
                        attempted_at = _symbol_market_db_number(
                            fetch_state.get("attempted_at"), 0.0
                        ) or 0.0
                        if attempted_at > 0 and current_ts - attempted_at < 300.0:
                            continue

                    raw_total = 0
                    parsed_total = 0
                    parsed_by_timestamp = {}
                    output1_fields = set()
                    output2_fields = set()
                    message_code = ""
                    message = ""
                    page_errors = []
                    next_flag = ""
                    request_tr_cont = ""
                    pinc = "1"
                    keyb = ""
                    previous_oldest = None

                    for page_number in range(8):
                        params = {
                            "AUTH": "",
                            "EXCD": exchange,
                            "SYMB": ticker,
                            "NMIN": str(interval_minutes),
                            "PINC": pinc,
                            "NEXT": next_flag,
                            "NREC": "120",
                            "FILL": "",
                            "KEYB": keyb,
                        }
                        try:
                            payload = _kis_market_regime_api_get(
                                stock_path,
                                "HHDFS76950200",
                                params,
                                tr_cont=request_tr_cont,
                            )
                            raw_rows = payload.get("output2") or payload.get("output") or []
                            if isinstance(raw_rows, dict):
                                raw_rows = [raw_rows]
                            if not isinstance(raw_rows, list):
                                raw_rows = []
                            raw_total += len(raw_rows)

                            output1 = payload.get("output1") or {}
                            if isinstance(output1, dict):
                                output1_fields.update(str(key) for key in output1)
                            if raw_rows and isinstance(raw_rows[0], dict):
                                output2_fields.update(str(key) for key in raw_rows[0])
                            message_code = str(payload.get("msg_cd") or message_code)
                            message = str(payload.get("msg1") or message)

                            page_bars = _kis_market_regime_parse_bars(
                                payload, now_ts=current_ts, session="REGULAR"
                            )
                            parsed_total += len(page_bars)
                            for bar in page_bars:
                                stamp = _symbol_market_db_number(
                                    bar.get("timestamp"), None
                                )
                                if stamp is not None:
                                    parsed_by_timestamp[stamp] = dict(bar)

                            continuation = str(
                                payload.get("_kis_tr_cont") or ""
                            ).strip().upper()
                            if not page_bars:
                                break

                            # First use the current page to see whether the
                            # required regular-session run is already present.
                            regular_stamps = []
                            for saved_bar in parsed_by_timestamp.values():
                                saved_stamp = _symbol_market_db_number(
                                    saved_bar.get("timestamp"), None
                                )
                                if saved_stamp is None:
                                    continue
                                saved_kst = datetime.fromtimestamp(
                                    saved_stamp, timezone.utc
                                ).astimezone(ZoneInfo("Asia/Seoul"))
                                if usa_session_from_kst(saved_kst) == "REGULAR":
                                    regular_stamps.append(float(saved_stamp))
                            regular_stamps.sort()
                            target_run = 10 if interval_minutes == 5 else 21
                            longest_run = 0
                            current_run = 0
                            prior_stamp = None
                            for saved_stamp in regular_stamps:
                                if (
                                    prior_stamp is not None
                                    and abs(
                                        saved_stamp - prior_stamp
                                        - interval_minutes * 60.0
                                    ) <= 1.0
                                ):
                                    current_run += 1
                                else:
                                    current_run = 1
                                longest_run = max(longest_run, current_run)
                                prior_stamp = saved_stamp
                            if longest_run >= target_run:
                                break

                            # KIS limits NREC to 120 rows. Some responses omit
                            # the tr_cont response header even when a full page
                            # is returned; NEXT/PINC/KEYB must still be used to
                            # walk back to the prior U.S. regular-session bars.
                            page_has_more = (
                                continuation in {"M", "F"} or len(raw_rows) >= 120
                            )
                            if not page_has_more:
                                break
                            request_tr_cont = "N"

                            oldest_ts = min(
                                float(bar["timestamp"]) for bar in page_bars
                                if _symbol_market_db_number(bar.get("timestamp"), None) is not None
                            )
                            if previous_oldest is not None and oldest_ts >= previous_oldest:
                                page_errors.append(
                                    "KIS continuation stopped: KEYB page did not move backward"
                                )
                                break
                            previous_oldest = oldest_ts

                            # Official KIS guide: KEYB is the previous page's
                            # oldest candle time minus NMIN minutes.
                            keyb_dt = datetime.fromtimestamp(
                                oldest_ts - interval_minutes * 60.0,
                                timezone.utc,
                            ).astimezone(ZoneInfo("America/New_York"))
                            keyb = keyb_dt.strftime("%Y%m%d%H%M%S")
                            next_flag = "1"
                            pinc = "1"
                        except Exception as exc:
                            page_errors.append(
                                f"page {page_number + 1}: "
                                f"{type(exc).__name__}: {str(exc)[:160]}"
                            )
                            break

                    parsed_bars = [
                        parsed_by_timestamp[key]
                        for key in sorted(parsed_by_timestamp)
                    ]
                    stored_bars = []
                    for bar in parsed_bars:
                        stamp = _symbol_market_db_number(bar.get("timestamp"), None)
                        if stamp is None:
                            continue
                        bar_dt_kst = datetime.fromtimestamp(
                            stamp, timezone.utc
                        ).astimezone(ZoneInfo("Asia/Seoul"))
                        bar_session = usa_session_from_kst(bar_dt_kst)
                        bar_cycle = usa_market_cycle_key(stamp)
                        if not bar_cycle or bar_session in {"GAP", "CLOSED"}:
                            continue
                        item = dict(bar)
                        item["_cycle_key"] = bar_cycle
                        item["_source_session"] = bar_session
                        stored_bars.append(item)

                    stored_count = _symbol_market_db_upsert_bars(
                        ticker,
                        interval_minutes,
                        stored_bars,
                        source_exchange=exchange,
                        source_timezone="America/New_York",
                        fetched_at=current_ts,
                        source_session="KOR_CONTEXT",
                        cycle_key=request_cycle,
                        max_rows=1200 if interval_minutes == 1 else 500,
                    )
                    # A fetch is successful only when the latest regular
                    # session has enough consecutive completed bars for this
                    # interval AND the same cycle used by the KOR reader.
                    all_5m_bars = _symbol_market_db_get_bars(
                        ticker, 5, 500, now_ts=current_ts
                    )
                    cycle_candidates = {}
                    for row in all_5m_bars:
                        if str(row.get("_source_session") or "").upper() != "REGULAR":
                            continue
                        cycle = str(row.get("_cycle_key") or "")
                        stamp = _symbol_market_db_number(row.get("timestamp"), None)
                        if cycle and stamp is not None:
                            cycle_candidates[cycle] = max(
                                stamp, cycle_candidates.get(cycle, 0.0)
                            )
                    selected_cycle = (
                        max(cycle_candidates, key=lambda key: cycle_candidates[key])
                        if cycle_candidates else ""
                    )
                    interval_db_bars = _symbol_market_db_get_bars(
                        ticker,
                        interval_minutes,
                        1200 if interval_minutes == 1 else 500,
                        now_ts=current_ts,
                    )
                    selected_regular_stamps = sorted(
                        float(row["timestamp"])
                        for row in interval_db_bars
                        if str(row.get("_source_session") or "").upper() == "REGULAR"
                        and str(row.get("_cycle_key") or "") == selected_cycle
                        and _symbol_market_db_number(row.get("timestamp"), None) is not None
                    )
                    target_run = 10 if interval_minutes == 5 else 21
                    longest_run = 0
                    current_run = 0
                    prior_stamp = None
                    for saved_stamp in selected_regular_stamps:
                        if (
                            prior_stamp is not None
                            and abs(
                                saved_stamp - prior_stamp
                                - interval_minutes * 60.0
                            ) <= 1.0
                        ):
                            current_run += 1
                        else:
                            current_run = 1
                        longest_run = max(longest_run, current_run)
                        prior_stamp = saved_stamp
                    ready = bool(selected_cycle and longest_run >= target_run)

                    _symbol_market_db_record_fetch(
                        ticker,
                        interval_minutes,
                        exchange,
                        fetch_profile,
                        request_cycle,
                        request_bucket,
                        current_ts,
                        ready,
                        raw_rows=raw_total,
                        parsed_rows=parsed_total,
                        output1_fields=output1_fields,
                        output2_fields=output2_fields,
                        message_code=message_code,
                        message=message,
                    )
                    if not ready:
                        reason = (
                            f"{exchange}/{interval_minutes}m: 정규장 연속 완료봉 부족 "
                            f"({longest_run}/{target_run}, cycle={selected_cycle or '-'}; "
                            f"DB={len(selected_regular_stamps)}, API raw={raw_total}, "
                            f"parsed={parsed_total}, stored={stored_count}; "
                            f"msg_cd={message_code or '-'} msg1={message or '-'})"
                        )
                        if page_errors:
                            reason += " | " + "; ".join(page_errors)
                        ticker_errors.append(reason)
                    elif page_errors:
                        ticker_errors.extend(page_errors)

        if ticker_errors:
            errors[ticker] = "; ".join(ticker_errors)[:500]

    return errors


def _market_regime_read_kor_us_context_snapshot(now_ts=None):
    """Read the newest quality-complete DAY or REGULAR ETF cycle for KOR context.

    DAY is preferred when it has enough completed history; the previous
    standard U.S. REGULAR session remains the fallback when DAY prints are thin.
    Both views come from the same per-symbol SQLite databases used by USA.
    """
    from market_regime_strategy import build_usa_intraday_snapshot_from_bars

    current_ts = float(now_ts if now_ts is not None else time.time())
    tickers = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
    result = {
        **{ticker: None for ticker in tickers},
        "source": "KIS OpenAPI per-symbol SQLite (latest quality-complete DAY/REGULAR cycle)",
        "errors": {},
        "fetched_at": current_ts,
    }

    for ticker in tickers:
        try:
            all_1m = sorted(
                _symbol_market_db_get_bars(
                    ticker, 1, 1200, now_ts=current_ts
                ),
                key=lambda row: float(row.get("timestamp") or 0.0),
            )
            all_5m = sorted(
                _symbol_market_db_get_bars(
                    ticker, 5, 500, now_ts=current_ts
                ),
                key=lambda row: float(row.get("timestamp") or 0.0),
            )

            cycle_candidates = {}
            for row in all_5m:
                session_name = str(row.get("_source_session") or "").upper()
                cycle = str(row.get("_cycle_key") or "")
                stamp = _symbol_market_db_number(row.get("timestamp"), None)
                if session_name not in {"DAY", "REGULAR"} or not cycle or stamp is None:
                    continue
                candidate_key = (session_name, cycle)
                cycle_candidates[candidate_key] = max(
                    float(stamp), cycle_candidates.get(candidate_key, 0.0)
                )

            if not cycle_candidates:
                result["errors"][ticker] = (
                    f"{ticker} DAY/REGULAR 5분봉 DB 데이터 없음"
                )
                continue

            selected = None
            ordered_candidates = sorted(
                cycle_candidates.items(),
                key=lambda item: item[1],
                reverse=True,
            )
            for (selected_session, selected_cycle), _latest_cycle_stamp in ordered_candidates:
                minute_bars = [
                    row for row in all_1m
                    if str(row.get("_source_session") or "").upper() == selected_session
                    and str(row.get("_cycle_key") or "") == selected_cycle
                ]
                five_minute_bars = [
                    row for row in all_5m
                    if str(row.get("_source_session") or "").upper() == selected_session
                    and str(row.get("_cycle_key") or "") == selected_cycle
                ]
                if not five_minute_bars:
                    continue

                trend_snapshot = build_usa_intraday_snapshot_from_bars(
                    five_minute_bars,
                    now_ts=current_ts,
                    bar_interval_minutes=5,
                    source="KIS OpenAPI per-symbol SQLite",
                    trend_history_bars=five_minute_bars,
                )
                trend = trend_snapshot.get("trend") or {}
                if not bool(trend.get("ready")):
                    continue

                # Prefer real 1m bars for momentum. If this session has only
                # native 5m bars, retain the valid trend and let the shared
                # scorer explicitly use its trend-only fallback.
                base_bars = minute_bars if minute_bars else five_minute_bars
                base_interval = 1 if minute_bars else 5
                minute_snapshot = build_usa_intraday_snapshot_from_bars(
                    base_bars,
                    now_ts=current_ts,
                    bar_interval_minutes=base_interval,
                    source="KIS OpenAPI per-symbol SQLite",
                )
                selected = (
                    selected_session,
                    selected_cycle,
                    minute_bars,
                    five_minute_bars,
                    minute_snapshot,
                    trend,
                )
                break

            if selected is None:
                ready_counts = {
                    session_name: sum(
                        1 for (candidate_session, _cycle), _stamp in cycle_candidates.items()
                        if candidate_session == session_name
                    )
                    for session_name in ("DAY", "REGULAR")
                }
                result["errors"][ticker] = (
                    f"{ticker} DAY/REGULAR 추세 이력 부족 "
                    f"(DAY cycles={ready_counts['DAY']}, REGULAR cycles={ready_counts['REGULAR']}; "
                    "완료 5분봉 10개 이상 필요)"
                )
                continue

            (
                selected_session,
                selected_cycle,
                minute_bars,
                five_minute_bars,
                minute_snapshot,
                trend,
            ) = selected
            latest_bar = minute_bars[-1] if minute_bars else five_minute_bars[-1]
            latest_5m = five_minute_bars[-1]
            minute_snapshot.update({
                "symbol": ticker,
                "source_symbol": ticker,
                "proxy_symbol": ticker,
                "proxy_for": ticker,
                "source": "KIS OpenAPI per-symbol SQLite",
                "source_exchange": latest_bar.get("_source_exchange") or "",
                "source_session": selected_session,
                "session": selected_session,
                "trend_source_frequency": "5m",
                "trend_history_source": (
                    f"SYMBOL SQLITE: {selected_session} {selected_cycle}"
                ),
                "trend_source_timestamp": latest_5m.get("timestamp"),
                "trend_source_received_at": latest_5m.get("_fetched_at"),
                "trend_age_sec": max(
                    0.0,
                    current_ts - float(latest_5m.get("_fetched_at") or current_ts),
                ),
                "trend": trend,
                "trend_score": trend.get("trend_score"),
                "trend_direction": trend.get("trend_direction"),
                "trend_ready": bool(trend.get("ready")),
                "trend_bars": trend.get("five_minute_bars", 0),
                "symbol_db": {
                    "symbol": ticker,
                    "cycle_key": selected_cycle,
                    "source_session": selected_session,
                    "one_minute_rows": len(minute_bars),
                    "five_minute_rows": len(five_minute_bars),
                },
            })
            result[ticker] = minute_snapshot
        except Exception as exc:
            result["errors"][ticker] = (
                f"{type(exc).__name__}: {str(exc)[:180]}"
            )

    return result


def _market_regime_fetch_kor_us_context(force=False, now_ts=None):
    """Return the exact six-ETF snapshot already used by the USA Decision Engine."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force,
        allow_fetch=True,
        range_period="5d",
        now_ts=current_ts,
    )
    return snapshot if isinstance(snapshot, dict) else {
        "source": "KIS OpenAPI shared USA per-symbol database",
        "errors": {"KIS": "공용 USA ETF 스냅샷 조회 결과 없음"},
        **{ticker: None for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")},
    }


def _market_regime_fetch_usa_snapshot(
    force=False, allow_fetch=True, range_period="5d", now_ts=None,
):
    """Read the current live-session per-symbol database view for USA scoring."""
    return _market_regime_fetch_shared_usa_snapshot(
        force=force, allow_fetch=allow_fetch, now_ts=now_ts
    )




def fetch_usa_kis_minute_dataframe(ticker, force_refresh=False):
    """Fetch KIS overseas 1-minute candles; never synthesize EMA/BOS bars from quotes."""
    ticker = str(ticker or "").upper().strip()
    if not ticker or ticker.isdigit():
        return pd.DataFrame()

    now_ts = time.time()
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    exchanges = _usa_kis_exchange_routes_for_symbol(ticker, session, now_ts=now_ts)
    if not exchanges:
        log_event_keepalive(
            f"USA_KIS_MINUTE_ROUTE_{ticker}",
            f"⚠️ [USA KIS MINUTE] {ticker} {session} 거래소 경로 없음 — 이전 세션 가격 재사용 안 함",
            interval_sec=300,
        )
        return pd.DataFrame()
    # This legacy dataframe consumer uses the primary configured route. The
    # Decision Engine collector compares every configured route when fallback
    # venues are declared for an ETF.
    exchange = exchanges[0]
    # KIS overseas-stock xhms/minute_key is New York exchange time for every session.
    bar_timezone = usa_kis_bar_timezone(session)
    cache = LIVE_CONFIG.setdefault("_USA_KIS_MINUTE_DATA_CACHE", {})
    pinc = _usa_kis_pinc_for_session(session)
    cache_key = f"{ticker}:{exchange}:{bar_timezone}:{session}"
    cached = cache.get(cache_key) if isinstance(cache, dict) else None
    cache_ttl = max(5.0, float(LIVE_CONFIG.get("USA_KIS_MINUTE_CACHE_TTL_SEC", 15.0) or 15.0))

    if (
        not force_refresh
        and isinstance(cached, dict)
        and isinstance(cached.get("frame"), pd.DataFrame)
        and not cached["frame"].empty
        and 0 <= now_ts - float(cached.get("fetched_at") or 0.0) < cache_ttl
    ):
        out = cached["frame"].copy()
        out.attrs["bar_timezone"] = bar_timezone
        out.attrs["kis_source"] = True
        out.attrs["ticker"] = ticker
        return out

    headers = build_headers("HHDFS76950200")
    if not headers:
        return pd.DataFrame()
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    params = {
        "AUTH": "",
        "EXCD": exchange,
        "SYMB": ticker,
        "NMIN": "1",
        "PINC": pinc,
        "NEXT": "",
        "NREC": "120",
        "FILL": "",
        "KEYB": "",
    }

    try:
        response = kis_request("GET", url, headers=headers, params=params, timeout=5)
        payload = response.json() if response is not None else {}
        if str(payload.get("rt_cd") or "") != "0":
            log_event_keepalive(
                f"USA_KIS_MINUTE_FETCH_{ticker}",
                f"⚠️ [USA KIS MINUTE] {ticker} 조회 실패 "
                f"| {payload.get('msg_cd') or '-'} {payload.get('msg1') or ''}",
                interval_sec=60,
            )
            # The cache TTL was already checked above. Once expired, never
            # return an old dataframe as though this failed request were fresh.
            return pd.DataFrame()

        raw_rows = payload.get("output2") or payload.get("output") or []
        if isinstance(raw_rows, dict):
            raw_rows = [raw_rows]
        if not isinstance(raw_rows, list) or not raw_rows:
            return pd.DataFrame()

        rows = []
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            row = {str(k).lower(): v for k, v in raw.items()}

            def _pick(keys, default=""):
                for key in keys:
                    value = row.get(key.lower())
                    if value not in (None, ""):
                        return value
                return default

            def _num(keys, default=0.0):
                value = _pick(keys, None)
                try:
                    return float(str(value).replace(",", "").strip()) if value not in (None, "") else float(default)
                except (TypeError, ValueError, OverflowError):
                    return float(default)

            date_key = "".join(ch for ch in str(_pick(
                ("xymd", "stck_bsop_date", "date", "trade_date")
            )) if ch.isdigit())[:8]
            time_key = "".join(ch for ch in str(_pick(
                ("xhms", "stck_cntg_hour", "time", "trade_time")
            )) if ch.isdigit())[:6]
            if len(date_key) != 8 or len(time_key) < 4:
                continue
            minute_key = date_key + time_key[:4]
            close = _num(("last", "stck_prpr", "close", "clos"), 0.0)
            if close <= 0:
                continue
            open_price = _num(("open", "stck_oprc", "oprc"), close)
            high_price = _num(("high", "stck_hgpr", "hgpr"), max(open_price, close))
            low_price = _num(("low", "stck_lwpr", "lwpr"), min(open_price, close))
            volume = _num(("evol", "cntg_vol", "volume", "tvol"), 0.0)
            rows.append({
                "minute_key": minute_key,
                "stck_bsop_date": date_key,
                "stck_cntg_hour": time_key[:4] + "00",
                "stck_oprc": open_price,
                "stck_hgpr": max(high_price, open_price, close),
                "stck_lwpr": min(low_price, open_price, close),
                "stck_prpr": close,
                "open": open_price,
                "high": max(high_price, open_price, close),
                "low": min(low_price, open_price, close),
                "close": close,
                "volume": max(0.0, volume),
                "session": session,
            })

        if not rows:
            return pd.DataFrame()

        fresh = pd.DataFrame(rows).drop_duplicates(subset=["minute_key"], keep="last")
        fresh = fresh.sort_values("minute_key").reset_index(drop=True)

        # Validate the response's newest completed minute BEFORE merging it
        # with historical EMA context. A cached older row must never disguise
        # a stale KIS response as a current-session feed.
        latest_minute_key = str(fresh.iloc[-1].get("minute_key") or "").strip()
        latest_bar_kst = minute_key_to_kst(latest_minute_key, bar_timezone)
        if latest_bar_kst is None:
            log_event_keepalive(
                f"USA_KIS_MINUTE_TIMESTAMP_{ticker}",
                f"⚠️ [USA KIS MINUTE] {ticker} 마지막 분봉 시각 해석 실패 "
                f"| exchange={exchange} session={session} key={latest_minute_key}",
                interval_sec=300,
            )
            return pd.DataFrame()
        latest_age_sec = max(
            0.0,
            now_ts - (_as_kst_datetime(latest_bar_kst).timestamp() + 60.0),
        )
        freshness_limit = (
            180.0 if session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}
            else 86400.0
        )
        if latest_age_sec > freshness_limit:
            log_event_keepalive(
                f"USA_KIS_MINUTE_STALE_{ticker}",
                f"⚠️ [USA KIS MINUTE] {ticker} 오래된 분봉 거부 "
                f"| age={latest_age_sec:.0f}s limit={freshness_limit:.0f}s "
                f"| exchange={exchange} PINC={pinc} session={session} "
                f"| last={latest_minute_key}",
                interval_sec=60,
            )
            return pd.DataFrame()

        # Keep the previous completed bars only as historical EMA context.
        # It cannot make an old current response pass the freshness gate above.
        # Preserve prior DAY/PREMARKET/REGULAR/AFTER bars for EMA warm-up even
        # though each session now has its own quote cache and exchange route.
        # These rows are historical context only; freshness was already checked
        # against the newly fetched response above.
        previous_frames = []
        for previous_key, previous_entry in list(cache.items()):
            if not str(previous_key).startswith(f"{ticker}:"):
                continue
            previous_frame = (
                previous_entry.get("frame")
                if isinstance(previous_entry, dict) else None
            )
            if not isinstance(previous_frame, pd.DataFrame) or previous_frame.empty:
                continue
            previous_zone = previous_frame.attrs.get("bar_timezone")
            if previous_zone and previous_zone != bar_timezone:
                continue
            previous_frames.append(previous_frame)
        if previous_frames:
            merged = pd.concat(previous_frames + [fresh], ignore_index=True)
            merged = merged.drop_duplicates(subset=["minute_key"], keep="last")
            fresh = merged.sort_values("minute_key").tail(1000).reset_index(drop=True)

        for column in ("stck_oprc", "stck_hgpr", "stck_lwpr", "stck_prpr", "open", "high", "low", "close", "volume"):
            fresh[column] = pd.to_numeric(fresh[column], errors="coerce")

        # Attach the USA market-cycle date to each exchange-timestamped KIS minute.
        # Completed rows are archived once so the next DAY session can seed EMA20.
        archive_session = {
            "PREMARKET": "PRE",
            "REGULAR": "REG",
        }.get(session, session)
        fresh["session_date"] = ""
        now_kst_floor = _as_kst_datetime().replace(second=0, microsecond=0)
        for row_index, row in fresh.iterrows():
            try:
                minute_key = str(row.get("minute_key") or "").strip()
                if not re.fullmatch(r"\d{12}", minute_key):
                    continue
                bar_kst = minute_key_to_kst(minute_key, bar_timezone)
                if bar_kst is None:
                    continue
                bar_kst = _as_kst_datetime(bar_kst)
                bar_session_date = str(
                    _usa_trade_date_for_session(bar_kst, archive_session) or ""
                ).replace("-", "")
                fresh.at[row_index, "session_date"] = bar_session_date

                # Exclude the current forming minute; only finalized KIS bars
                # are eligible for persistent EMA context.
                if (
                    archive_session not in ("DAY", "PRE", "REG", "AFTER")
                    or bar_kst >= now_kst_floor
                ):
                    continue

                bar_ny = datetime.strptime(
                    minute_key, "%Y%m%d%H%M"
                ).replace(tzinfo=ZoneInfo(bar_timezone))
                _archive_usa_session_bar(
                    ticker,
                    {
                        "minute_key": minute_key,
                        "session": archive_session,
                        "session_date": bar_session_date,
                        "ts_kst": bar_kst.isoformat(timespec="seconds"),
                        "ts_ny": bar_ny.isoformat(timespec="seconds"),
                        "stck_oprc": row.get("stck_oprc"),
                        "stck_hgpr": row.get("stck_hgpr"),
                        "stck_lwpr": row.get("stck_lwpr"),
                        "stck_prpr": row.get("stck_prpr"),
                        "volume": row.get("volume"),
                    },
                )
            except Exception as archive_exc:
                log_event_keepalive(
                    f"USA_KIS_MINUTE_ARCHIVE_{ticker}",
                    f"⚠️ [USA KIS ARCHIVE] {ticker} 분봉 저장 실패: "
                    f"{type(archive_exc).__name__}: {archive_exc}",
                    interval_sec=300,
                )

        fresh.attrs["bar_timezone"] = bar_timezone
        fresh.attrs["kis_source"] = True
        fresh.attrs["ticker"] = ticker
        cache[cache_key] = {"fetched_at": now_ts, "frame": fresh.copy()}
        log_event_keepalive(
            f"USA_KIS_MINUTE_SOURCE_{ticker}",
            f"📊 [USA KIS MINUTE SOURCE] {ticker} {exchange} 완료 1분봉 "
            f"| rows={len(fresh)} | source_timezone={bar_timezone} | session={session}",
            interval_sec=300,
        )
        return fresh.copy()
    except Exception as exc:
        log_event_keepalive(
            f"USA_KIS_MINUTE_EXCEPTION_{ticker}",
            f"⚠️ [USA KIS MINUTE] {ticker} 오류: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        # The old response is returned only by the short TTL cache path above.
        # API/parse failures after that TTL must fail closed instead of reviving
        # a prior session's last candle.
        return pd.DataFrame()


def fetch_market_dataframe(ticker, mode="KOR"):
    """분봉 데이터프레임 반환
    KOR : KIS API 기반
    USA : 현재가 기반 1분봉 버퍼

    USA 버퍼는 GainzAlgo의 EMA 문맥을 위해 완료봉 이력을 보존한다.
    세션별 VWAP/거래량/돌파 조건은 각 봉의 session/session_date로 분리한다.
    """
    global USA_PRICE_BUFFER

    mode = str(mode or "KOR").upper().strip()
    if mode == "USA":
        return fetch_usa_kis_minute_dataframe(ticker)

    # =========================================================
    # KOR
    # =========================================================
    if mode == "KOR":
        headers = build_headers("FHKST03010230")

        if not headers:
            return pd.DataFrame()

        # 한국 시간 명시
        now = datetime.now(ZoneInfo("Asia/Seoul"))

        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
            "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
        }

        try:
            url = (
                f"{CONFIG['URL_BASE']}"
                "/uapi/domestic-stock/v1/quotations/"
                "inquire-time-dailychartprice"
            )

            response = _kis_market_data_request_with_timeout_retry(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=8,
                attempts=2,
            )
            res = response.json() if response is not None else {}

            if res.get("rt_cd") == "0" and res.get("output2"):
                df = pd.DataFrame(res["output2"])

                for col in [
                    "stck_prpr",
                    "stck_oprc",
                    "stck_hgpr",
                    "stck_lwpr",
                    "cntg_vol",
                ]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(
                            df[col],
                            errors="coerce",
                        )

                return df.iloc[::-1].reset_index(drop=True)

        except Exception as e:
            log_to_file(
                f"⚠️ [KOR] 분봉 데이터 수집 에러 "
                f"({ticker}): {e}"
            )

        return pd.DataFrame()

    # =========================================================
    # USA
    # =========================================================
    elif mode == "USA":
        ticker = str(ticker).strip().upper()

        if not ticker or ticker.isdigit():
            return pd.DataFrame()

        # GAP is monitoring-only when the KIS daytime session is not active.
        # On KST weekdays during standard time, 10:00~11:00 is now classified DAY
        # and must use the KIS daytime quote/candle route, even though NY is in
        # its 20:00~21:00 exchange maintenance interval.
        # Never manufacture flat one-minute candles during a true GAP.
        if str(get_usa_session() or "").upper().strip() == "GAP":
            _gap_rows = USA_PRICE_BUFFER.get(ticker, []) if isinstance(USA_PRICE_BUFFER, dict) else []
            if isinstance(_gap_rows, list) and _gap_rows:
                _gap_frame = pd.DataFrame(_gap_rows)
                _gap_frame.attrs["usa_gap_monitor_only"] = True
                log_event_keepalive(
                    f"USA_GAP_CACHED_MONITOR_{ticker}",
                    f"👀 [USA GAP MONITOR] {ticker} 마지막 정상 시장봉으로 상태 감시 "
                    f"| cached_rows={len(_gap_frame)} | KIS DAY 미지원 시간/주말·휴장: 신규 주문 중단",
                    interval_sec=300,
                )
                return _gap_frame
            log_event_keepalive(
                f"USA_GAP_NO_CACHED_BARS_{ticker}",
                f"⏳ [USA GAP MONITOR] {ticker} 재사용할 시장봉 없음 "
                "| 시장 데이터가 다시 들어올 때까지 방향 판정 보류",
                interval_sec=300,
            )
            return pd.DataFrame()

        price = fetch_current_price(
            ticker,
            mode="USA",
        )

        if price <= 0:
            return pd.DataFrame()

        if ticker not in USA_PRICE_BUFFER:
            USA_PRICE_BUFFER[ticker] = []
        # -----------------------------------------------------
        # Use KST as the live clock; convert only to encode the KIS source bar key.
        # KIS overseas minute_key is New York exchange wall time, not a KST value.
        now_kst = _as_kst_datetime()
        now = now_kst.astimezone(ZoneInfo("America/New_York"))
        current_min_key = now.strftime("%Y%m%d%H%M")

        # -----------------------------------------------------
        # 세션 구분
        #
        # PRE   : 04:00 ~ 09:30 NY
        # REG   : 09:30 ~ 16:00 NY
        # AFTER : NY 16:00~20:00, KST 05:00~09:00(DST) / 06:00~10:00(ST)
        # GAP   : NY 20:00~21:00, KST 09:00~10:00(DST) / 10:00~11:00(ST)
        # DAY   : KIS 주간주문 KST 10:00~17:00(DST) / 10:00~18:00(ST);
        #          NY 21:00 overnight exchange route joins at 10:00(DST) / 11:00(ST)
        #
        # ★ 11.05.09:
        # KST DAY 구간은 직전 미국 거래일의 마지막 구간으로 취급한다.
        # DAY 종료 직후 NY 04:00 PREMARKET이 시작되면 새 거래일 키로 전환한다.
        # 따라서 DAY 중 NY 자정이 지나도 버퍼/추세가 초기화되지 않는다.
        # -----------------------------------------------------
        # 10.10.06: 모든 USA 데이터 경로에서 get_usa_session()을 단일 기준으로 쓴다.
        # 기존 else -> DAY 분류는 NY 20:00~04:00 및 주말에도 DAY를 만들어,
        # 휴장 시간에 잘못된 DAY/PREMARKET baseline 대기 상태를 만들 수 있었다.
        public_session = get_usa_session(now_kst)
        current_session = {
            "DAY": "DAY",
            "PREMARKET": "PRE",
            "REGULAR": "REG",
            "AFTER": "AFTER",
            "CLOSED": "CLOSED",
        }.get(public_session, "CLOSED")

        if current_session == "CLOSED":
            return pd.DataFrame()

        # PREMARKET 시작 전 DAY는 직전 미국 거래일 데이터에 이어 붙인다.
        # 새 PREMARKET부터 현재 NY 거래일 키를 사용해 새 버퍼를 시작한다.
        # 11.06.05: Bar dates follow the same USA trade cycle used by
        # session notices, engine state, direction history and backtest records.
        current_date = _usa_trade_date_for_session(
            now, public_session
        ).replace("-", "")

        # 10.09.19: DAY/PREMARKET 세션이 바뀌어도 가격버퍼·구조상태·추세방향을 리셋하지 않는다.
        # 기존 흐름을 그대로 이어가며, 직전 확정 방향을 세션 시작에 1회 재알림 기준으로 사용한다.
        current_analysis_key = f"{current_date}:{current_session}"
        previous_analysis_key = str(
            LIVE_CONFIG.get("_USA_ANALYSIS_SESSION_KEY") or ""
        ).strip()
        if previous_analysis_key != current_analysis_key:
            is_session_notice_boundary = current_session in ("DAY", "PRE")
            if is_session_notice_boundary:
                previous_session_direction = str(
                    LIVE_CONFIG.get("_USA_LAST_DIRECTIONAL_SIGNAL") or ""
                ).upper().strip()
                if previous_session_direction not in ("BULLISH", "BEARISH"):
                    previous_session_direction = "NEUTRAL"
                    for _direction_key in (
                        "FINAL_SIGNAL_DIRECTION",
                        "LAST_CONFIRMED_SIGNAL",
                        "TREND_DIRECTION",
                    ):
                        _previous_candidate = str(
                            LIVE_CONFIG.get(_direction_key) or ""
                        ).upper().strip()
                        if _previous_candidate in ("BULLISH", "BEARISH"):
                            previous_session_direction = _previous_candidate
                            break

                new_session_label = (
                    "KIS DAY 주간거래 시작 (KST 10:00)"
                    if current_session == "DAY"
                    else (
                        f"PREMARKET (미장 프리마켓 시작 | "
                        f"{_usa_session_time_range_label('PREMARKET')})"
                    )
                )

                if previous_session_direction in ("BULLISH", "BEARISH"):
                    # 기존 방향을 건드리지 않고 세션 시작에 한 번 재알림한다.
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = previous_session_direction
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = current_analysis_key
                    # 직전 방향이 있으므로 첫 확정방향용 알림은 비활성화한다.
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                else:
                    # 기존 확정 방향이 없는 경우에만, 이후 처음 확정된 방향을 1회 알린다.
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = current_analysis_key

                log_to_file(
                    f"🔁 [USA SESSION CONTINUITY] {previous_analysis_key or '시작 상태 미기록'} → "
                    f"{new_session_label} | no buffer/state reset | "
                    f"baseline={previous_session_direction}"
                )

            LIVE_CONFIG["_USA_ANALYSIS_SESSION_KEY"] = current_analysis_key

        buf = USA_PRICE_BUFFER[ticker]

        # Preserve completed prior-session bars to warm the Decision Engine's EMA20/EMA50 trend model.
        # Session/date keys remain explicit; previous sessions are context only, never current-session price votes.
        if mode == "USA":
            _current_session_alias = {
                "PREMARKET": "PRE",
                "REGULAR": "REG",
            }.get(current_session, current_session)
            _prior_gainz_context_rows = sum(
                1 for _row in buf
                if isinstance(_row, dict)
                and str(_row.get("session_date") or "").strip() != current_date
                and {
                    "PREMARKET": "PRE",
                    "REGULAR": "REG",
                }.get(
                    str(_row.get("session") or "").upper().strip(),
                    str(_row.get("session") or "").upper().strip(),
                ) == _current_session_alias
            )
            # Need enough prior bars from this same session type for the longest
            # configured warm-up: 23 complete 5-minute bars = 115 one-minute bars.
            # Bars from PRE/REG/DAY/AFTER are never interchangeable.
            _has_prior_gainz_context = _prior_gainz_context_rows >= 125
            _recovery_state = LIVE_CONFIG.setdefault("_USA_GAINZ_CONTEXT_RECOVERY_TS", {})
            _recovery_key = f"{ticker}:{current_date}"
            _last_recovery_ts = float(_recovery_state.get(_recovery_key, 0.0) or 0.0)
            if not _has_prior_gainz_context and time.time() - _last_recovery_ts >= 60.0:
                _recovery_state[_recovery_key] = time.time()
                _archived_context = _load_usa_recent_context_bars_from_archive(
                    ticker,
                    before_minute_key=current_min_key,
                    max_rows=1000,
                )
                if _archived_context:
                    _merged_by_minute = {
                        str(_row.get("minute_key") or ""): _row
                        for _row in _archived_context
                        if isinstance(_row, dict) and _row.get("minute_key")
                    }
                    _merged_by_minute.update({
                        str(_row.get("minute_key") or ""): _row
                        for _row in buf
                        if isinstance(_row, dict) and _row.get("minute_key")
                    })
                    buf = [
                        _merged_by_minute[_key]
                        for _key in sorted(_merged_by_minute)
                    ][-1000:]
                    USA_PRICE_BUFFER[ticker] = buf
                    log_event_keepalive(
                        "USA_GAINZ_CONTEXT_RECOVERED",
                        f"🧩 [USA TREND CONTEXT] {ticker} 이전 세션 완료봉 복구 "
                        f"| restored={len(_archived_context)} | buffer={len(buf)} "
                        f"| EMA 과거 문맥만 사용 / 현재 세션 VWAP·돌파는 새 데이터",
                        interval_sec=300,
                    )
                    save_usa_buffer()

        # -----------------------------------------------------
        # 9.24.07: KIS 누적거래량(tvol) → 현재 1분 거래량 복원
        # -----------------------------------------------------
        live_quote = USA_LIVE_QUOTE.get(ticker, {})
        cumulative_volume = live_quote.get("tvol")
        volume_state = USA_VOLUME_STATE.get(ticker, {})
        if (
            volume_state.get("session_date") != current_date
            or volume_state.get("session") != current_session
        ):
            volume_state = {
                "session_date": current_date,
                "session": current_session,
                "last_cum_volume": None,
                "minute_start_cum_volume": None,
                "last_minute_key": None,
            }
        minute_volume = 0.0
        if cumulative_volume is not None:
            try:
                cumulative_volume = float(cumulative_volume)
                prev_cum = volume_state.get("last_cum_volume")
                prev_minute = volume_state.get("last_minute_key")

                if prev_minute != current_min_key or volume_state.get("minute_start_cum_volume") is None:
                    # 새 1분 시작: 이 시점의 누적거래량을 기준점으로 잡는다.
                    volume_state["minute_start_cum_volume"] = cumulative_volume
                    minute_volume = 0.0
                else:
                    start_cum = float(volume_state.get("minute_start_cum_volume") or cumulative_volume)
                    minute_volume = max(0.0, cumulative_volume - start_cum)

                volume_state["last_cum_volume"] = cumulative_volume
                volume_state["last_minute_key"] = current_min_key
            except Exception:
                minute_volume = 0.0
        USA_VOLUME_STATE[ticker] = volume_state

        # -----------------------------------------------------
        # ★ 핵심 수정
        #
        # 이전 버퍼의 session_date / session과
        # 현재 세션이 다르면 기존 버퍼 제거.
        #
        # 이렇게 하면:
        #
        # 전일 AFTER
        #       ↓
        # 다음날 PRE
        #
        # 데이터가 하나의 연속 분봉으로 계산되지 않는다.
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_date = str(
                last.get("session_date", "")
            ).strip()

            last_session = str(
                last.get("session", "")
            ).strip().upper()

            # One-time compatibility migration:
            # older builds stamped KST DAY rows with the current KST date.
            # Re-key those rows to the immediately preceding USA trading date
            # instead of throwing away the existing live-day buffer on upgrade.
            if (
                current_session == "DAY"
                and last_session == "DAY"
                and last_date == now_kst.strftime("%Y%m%d")
                and last_date != current_date
            ):
                _migrated_day_rows = 0
                for _day_row in buf:
                    if not isinstance(_day_row, dict):
                        continue
                    if (
                        str(_day_row.get("session") or "").upper().strip() == "DAY"
                        and str(_day_row.get("session_date") or "").strip() == last_date
                    ):
                        _day_row["session_date"] = current_date
                        if str(_day_row.get("stck_bsop_date") or "").strip() == last_date:
                            _day_row["stck_bsop_date"] = current_date
                        _migrated_day_rows += 1
                if _migrated_day_rows:
                    last_date = current_date
                    log_to_file(
                        f"🔄 [USA BUFFER MIGRATION] {ticker} 구버전 DAY 봉 {_migrated_day_rows}개 "
                        f"| {now_kst.strftime('%Y%m%d')} → 직전 거래일 {current_date} "
                        f"| 기존 버퍼 유지"
                    )
                    save_usa_buffer()

            # 새 미국 거래일 경계에서는 신호 기준일을 바꾸되, USA DAY SOXX 15분 EMA와
            # BOS 구조 계산에 필요한 완료봉 문맥을 보존한다. 세션별 지표는 별도 session key를 사용한다.
            if last_date != current_date:
                _archive_usa_session_bar(ticker, last)
                _preserve_gainz_context = bool(
                    mode == "USA"
                    and last_session in ("DAY", "PRE", "REG", "AFTER")
                    and current_session in ("DAY", "PRE", "REG", "AFTER")
                )
                if _preserve_gainz_context:
                    log_to_file(
                        f"🧩 [USA TREND CONTEXT] 거래일 전환 "
                        f"| {ticker} 이전={last_date}/{last_session} "
                        f"현재={current_date}/{current_session} "
                        "| 완료 과거봉 유지 / 세션 지표는 새 세션 기준"
                    )
                else:
                    log_to_file(
                        f"🔄 [USA BUFFER] 새 거래일 시작 → "
                        f"{ticker} 기존 버퍼 초기화 | "
                        f"이전={last_date}/{last_session} "
                        f"현재={current_date}/{current_session}"
                    )
                    buf = []
                    USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # 현재 분봉 업데이트 / 신규 분봉 생성
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_min_key = str(
                last.get("minute_key", "")
            )

            # 같은 1분봉이면 OHLC 갱신
            if last_min_key == current_min_key:

                last.setdefault("ts_ny", now.isoformat(timespec="seconds"))
                last.setdefault("ts_kst", now_kst.isoformat(timespec="seconds"))
                last["stck_prpr"] = price

                try:
                    prev_h = float(
                        last.get(
                            "stck_hgpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_h = price

                try:
                    prev_l = float(
                        last.get(
                            "stck_lwpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_l = price

                last["stck_hgpr"] = max(
                    prev_h,
                    price,
                )

                last["stck_lwpr"] = min(
                    prev_l,
                    price,
                )

                # 같은 1분봉에서는 누적 거래량 차이로 현재 분의 누적량을 갱신한다.
                if "volume" not in last:
                    last["volume"] = minute_volume
                else:
                    last["volume"] = max(
                        float(last.get("volume", 0) or 0),
                        minute_volume,
                    )

                if not last.get("stck_oprc"):
                    last["stck_oprc"] = price

            # 새로운 1분봉
            else:
                # Archive the just-completed minute before opening the next one.
                _archive_usa_session_bar(ticker, last)
                buf.append(
                    {
                        "minute_key": current_min_key,
                        "ts_ny": now.isoformat(timespec="seconds"),
                        "ts_kst": now_kst.isoformat(timespec="seconds"),
                        "session_date": current_date,
                        "session": current_session,
                        "stck_bsop_date": current_date,
                        "stck_cntg_hour": now.strftime(
                            "%H%M00"
                        ),
                        "stck_oprc": price,
                        "stck_hgpr": price,
                        "stck_lwpr": price,
                        "stck_prpr": price,
                        "volume": minute_volume,
                    }
                )

                save_usa_buffer()

        # -----------------------------------------------------
        # 최초 데이터
        # -----------------------------------------------------
        else:
            buf.append(
                {
                    "minute_key": current_min_key,
                    "ts_ny": now.isoformat(timespec="seconds"),
                    "ts_kst": now_kst.isoformat(timespec="seconds"),
                    "session_date": current_date,
                    "session": current_session,
                    "stck_bsop_date": current_date,
                    "stck_cntg_hour": now.strftime(
                        "%H%M00"
                    ),
                    "stck_oprc": price,
                    "stck_hgpr": price,
                    "stck_lwpr": price,
                    "stck_prpr": price,
                    "volume": minute_volume,
                }
            )

            save_usa_buffer()

        # -----------------------------------------------------
        # 최대 버퍼 길이
        # -----------------------------------------------------
        configured_max_len = int(
            LIVE_CONFIG.get(
                "MAX_BUFFER_LEN",
                180,
            )
            or 180
        )
        # USA trend scoring uses up to 240 completed one-minute observations for EMA context.
        if mode == "USA":
            max_len = max(300, configured_max_len)
        elif mode == "USA":
            max_len = max(180, configured_max_len)
        else:
            max_len = configured_max_len

        if len(buf) > max_len:
            buf = buf[-max_len:]
            USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # DataFrame 생성
        # -----------------------------------------------------
        df = pd.DataFrame(buf)

        # -----------------------------------------------------
        # 숫자형 변환
        # -----------------------------------------------------
        for col in [
            "stck_prpr",
            "stck_oprc",
            "stck_hgpr",
            "stck_lwpr",
            "volume",
        ]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col],
                    errors="coerce",
                )

            elif (
                col != "stck_prpr"
                and "stck_prpr" in df.columns
            ):
                df[col] = df["stck_prpr"]

        # -----------------------------------------------------
        # 결측 OHLC 보정
        # -----------------------------------------------------
        if "stck_prpr" in df.columns:

            if "stck_oprc" in df.columns:
                df["stck_oprc"] = (
                    df["stck_oprc"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_hgpr" in df.columns:
                df["stck_hgpr"] = (
                    df["stck_hgpr"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_lwpr" in df.columns:
                df["stck_lwpr"] = (
                    df["stck_lwpr"]
                    .fillna(df["stck_prpr"])
                )

        # -----------------------------------------------------
        # 데이터가 1개뿐이면 더미 1개 추가
        # -----------------------------------------------------
        if len(df) == 1:
            dummy_row = df.iloc[0].copy()

            dummy_row["minute_key"] = (
                "000000000000"
            )

            dummy_row["session_date"] = (
                "00000000"
            )

            dummy_row["session"] = "DUMMY"

            dummy_row["stck_bsop_date"] = (
                "00000000"
            )

            dummy_row["stck_cntg_hour"] = (
                "000000"
            )

            df = pd.concat(
                [
                    pd.DataFrame([dummy_row]),
                    df,
                ],
                ignore_index=True,
            )

        return df

    # =========================================================
    # 지원하지 않는 mode
    # =========================================================
    log_to_file(
        f"⚠️ [DATAFRAME] 지원하지 않는 mode: {mode}"
    )

    return pd.DataFrame()

# ==============================================================================


def install_market_data_runtime(namespace):
    """Install market-data collectors and shared state into server.py."""
    namespace.setdefault("__builtins__", __builtins__)
    runtime = namespace.setdefault("MARKET_DATA_RUNTIME", _market_data_runtime_default())
    if not isinstance(runtime, dict):
        raise TypeError("MARKET_DATA_RUNTIME must be a dictionary")
    for mode, mode_state in _market_data_runtime_default().items():
        current = runtime.setdefault(mode, {})
        if not isinstance(current, dict):
            raise TypeError(f"MARKET_DATA_RUNTIME[{mode!r}] must be a dictionary")
        for key, value in mode_state.items():
            current.setdefault(key, value)

    locks = namespace.setdefault(
        "MARKET_DATA_FETCH_LOCKS",
        {"KOR": threading.Lock(), "USA": threading.Lock()},
    )
    if not isinstance(locks, dict):
        raise TypeError("MARKET_DATA_FETCH_LOCKS must be a dictionary")
    locks.setdefault("KOR", threading.Lock())
    locks.setdefault("USA", threading.Lock())
    namespace.setdefault("KOR_DECISION_FETCH_LOCK", threading.Lock())

    names = (
        "_market_data_cached_snapshot",
        "_symbol_market_db_number",
        "_symbol_market_db_connection",
        "_symbol_market_db_upsert_snapshot",
        "_symbol_market_db_upsert_bars",
        "_symbol_market_db_get_bars",
        "_symbol_market_db_get_slow_5m_history",
        "_symbol_market_db_upsert_trend_context",
        "_symbol_market_db_get_trend_context",
        "_symbol_market_db_latest_cycle_key",
        "_symbol_market_db_get_fetch_state",
        "_symbol_market_db_should_fetch",
        "_symbol_market_db_record_fetch",
        "_symbol_market_db_get_snapshot",
        "_symbol_market_db_get_snapshots",
        "_refresh_usa_symbol_market_db",
        "_fetch_kis_usa_kor_context_history",
        "_market_regime_read_kor_us_context_snapshot",
        "_market_regime_fetch_shared_usa_snapshot",
        "_market_regime_read_usa_symbol_db_snapshot",
        "_kis_market_regime_pick",
        "_kis_market_regime_float",
        "_kis_market_regime_parse_bars",
        "_kis_market_regime_api_get",
        "_kis_market_data_request_with_timeout_retry",
        "_usa_market_regime_history_default",
        "_usa_market_regime_history_load",
        "_usa_market_regime_history_save",
        "_usa_market_regime_history_merge",
        "_usa_kis_pinc_for_session",
        "_usa_kis_exchange_routes_for_symbol",
        "_fetch_kis_kor_previous_close",
        "_fetch_kis_kor_decision_snapshot",
        "_fetch_kis_usa_instrument_snapshot",
        "_fetch_kis_usa_macro_etf_snapshots",
        "_fetch_kis_usa_simple_snapshot",
        "_market_regime_fetch_kor_bluechips",
        "_market_regime_fetch_kor_us_context",
        "_market_regime_fetch_usa_snapshot",
        "fetch_usa_kis_minute_dataframe",
        "fetch_market_dataframe",
    )
    # The rebound route helper executes in server.py's shared namespace,
    # so publish its immutable route table alongside the installed functions.
    namespace["_USA_KIS_EXCHANGE_ROUTES"] = _USA_KIS_EXCHANGE_ROUTES
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
