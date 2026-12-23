"""Scheduled Google-Search-grounded Gemini sentiment label for SOXX."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from server_runtime_binding import bind_server_function

VERSION = "12.23.20"
SEMICONDUCTOR_NEWS_KST_HOURS = (5, 8, 11, 14, 17, 20, 23, 2)
SEMICONDUCTOR_NEWS_RETRY_WINDOW_MINUTES = 5
SEMICONDUCTOR_NEWS_TIMEOUT_SEC = 50.0
SEMICONDUCTOR_NEWS_SOXX_RETRY_ATTEMPTS = 3
SEMICONDUCTOR_NEWS_SOXX_RETRY_BASE_SEC = 2.0
SEMICONDUCTOR_NEWS_SOXX_RETRY_MAX_SEC = 30.0
_SEMICONDUCTOR_NEWS_RUN_LOCK = threading.Lock()
_SEMICONDUCTOR_NEWS_MANUAL_LOCK = threading.Lock()

def _semiconductor_news_kst(value=None):
    tz = ZoneInfo("Asia/Seoul")
    if value is None:
        clock = globals().get("_as_kst_datetime")
        value = clock() if callable(clock) else datetime.now(tz)
    if value.tzinfo is None:
        return value.replace(tzinfo=tz)
    return value.astimezone(tz)


def _semiconductor_news_database_path():
    root = str(globals().get("SYS_DIR") or "").strip() or os.getcwd()
    os.makedirs(root, exist_ok=True)
    return os.path.join(os.path.abspath(os.path.expanduser(root)), "semiconductor_news.sqlite3")


def _semiconductor_news_connect():
    connection = sqlite3.connect(_semiconductor_news_database_path(), timeout=8.0)
    connection.execute("PRAGMA busy_timeout=8000")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS semiconductor_news_runs (
            slot_key TEXT PRIMARY KEY,
            scheduled_at_kst TEXT NOT NULL,
            completed_at REAL,
            result TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'RUNNING',
            model TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT ''
        )
        """
    )
    connection.commit()
    return connection


def _semiconductor_news_claim_slot(scheduled_at):
    scheduled = _semiconductor_news_kst(scheduled_at).replace(minute=0, second=0, microsecond=0)
    slot_key = scheduled.strftime("%Y-%m-%dT%H:00+09:00")
    connection = _semiconductor_news_connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO semiconductor_news_runs
                (slot_key, scheduled_at_kst, status)
            VALUES (?, ?, 'RUNNING')
            """,
            (slot_key, scheduled.isoformat(timespec="seconds")),
        )
        connection.commit()
        return cursor.rowcount == 1, slot_key
    finally:
        connection.close()


def _semiconductor_news_save_run(slot_key, *, result="", status="ERROR", model="", error=""):
    connection = _semiconductor_news_connect()
    try:
        connection.execute(
            """
            UPDATE semiconductor_news_runs
               SET completed_at=?, result=?, status=?, model=?, error=?
             WHERE slot_key=?
            """,
            (time.time(), str(result or ""), str(status), str(model or "")[:100],
             str(error or "")[:300], str(slot_key)),
        )
        connection.commit()
    finally:
        connection.close()


def _semiconductor_news_api_keys():
    getter = globals().get("_adaptive_weights_api_keys")
    if callable(getter):
        try:
            values = getter()
            if isinstance(values, (list, tuple)):
                return list(dict.fromkeys(
                    str(value).strip() for value in values if str(value or "").strip()
                ))
        except Exception:
            pass
    keys = []
    for source_name in ("CONFIG", "LIVE_CONFIG"):
        source = globals().get(source_name)
        if isinstance(source, dict):
            for name in ("GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY3", "GOOGLE_API_KEY"):
                value = str(source.get(name) or "").strip()
                if value and value not in keys:
                    keys.append(value)
    return keys


def _semiconductor_news_model():
    getter = globals().get("_adaptive_weights_model")
    if callable(getter):
        try:
            value = str(getter() or "").strip()
            if value:
                return value
        except Exception:
            pass
    return "gemini-3.7-flash"

def _semiconductor_news_prompt(now_kst=None):
    now = _semiconductor_news_kst(now_kst)
    return (
        "Use Google Search to independently search for the latest semiconductor-industry "
        "news available right now. Do not rely only on your internal knowledge. "
        "Assess the net near-term impact of those current news reports on the SOXX "
        "(iShares Semiconductor ETF) and its major semiconductor holdings. "
        f"Analysis time: {now:%Y-%m-%d %H:%M} Korea Standard Time. "
        "Consider demand, AI accelerators, GPU/CPU, memory/HBM/DRAM/NAND, foundry, "
        "semiconductor equipment, supply chains, export controls, regulations, and "
        "material company-specific developments. Weigh both positive and negative "
        "developments; ignore unrelated market news. "
        "Return exactly one uppercase word and nothing else: BULLISH, BEARISH, or NEUTRAL. "
        "BULLISH means the latest verified news is net positive for SOXX; BEARISH means "
        "net negative; NEUTRAL means mixed, immaterial, or insufficient evidence. "
        "Do not provide explanations, confidence scores, citations, markdown, or trading advice."
    )


def _semiconductor_news_extract_model_text(payload):
    if not isinstance(payload, dict):
        return ""
    output = payload.get("output_text")
    if isinstance(output, str) and output.strip():
        return output.strip()

    texts = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content") or []
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    value = block.get("text")
                    if value:
                        texts.append(str(value))
    return "\n".join(texts).strip()


def _semiconductor_news_parse_label(output):
    cleaned = str(output or "").strip()
    marker = chr(96) * 3
    if cleaned.startswith(marker):
        cleaned = cleaned[len(marker):]
        if cleaned.endswith(marker):
            cleaned = cleaned[:-len(marker)]
        cleaned = cleaned.strip()
    if cleaned.lower().startswith("text"):
        cleaned = cleaned[4:].strip()
    cleaned = cleaned.strip().strip('"').strip("'").strip()
    if re.fullmatch(r"(?i)(BULLISH|BEARISH|NEUTRAL)[.!]?", cleaned):
        return re.sub(r"[.!]$", "", cleaned).upper()
    raise ValueError("Gemini output must be exactly BULLISH, BEARISH, or NEUTRAL")


def _semiconductor_news_call_gemini(api_key, model, now_kst=None):
    body = {
        "model": str(model),
        "input": _semiconductor_news_prompt(now_kst),
        "tools": [{"type": "google_search"}],
    }
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": str(api_key),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=SEMICONDUCTOR_NEWS_TIMEOUT_SEC) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        exc.close()
        raise RuntimeError(f"Gemini HTTP {status}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Gemini connection {type(exc).__name__}") from None

    steps = payload.get("steps") if isinstance(payload, dict) else []
    used_google_search = any(
        isinstance(step, dict) and step.get("type") == "google_search_call"
        for step in (steps or [])
    )
    if not used_google_search:
        raise ValueError("Gemini response did not confirm a Google Search call")
    return _semiconductor_news_parse_label(
        _semiconductor_news_extract_model_text(payload)
    )


def _semiconductor_news_analyze(now_kst=None):
    keys = _semiconductor_news_api_keys()
    if not keys:
        raise ValueError("Gemini API key is not configured")
    model = _semiconductor_news_model()
    now = _semiconductor_news_kst(now_kst)
    slot_index = (
        SEMICONDUCTOR_NEWS_KST_HOURS.index(now.hour)
        if now.hour in SEMICONDUCTOR_NEWS_KST_HOURS else 0
    )
    offset = (now.date().toordinal() + slot_index) % len(keys)
    ordered_keys = keys[offset:] + keys[:offset]
    last_error = None
    for key in ordered_keys:
        try:
            return _semiconductor_news_call_gemini(key, model, now), model
        except RuntimeError as exc:
            message = str(exc)
            if any(f"Gemini HTTP {code}" in message for code in (401, 403, 429)):
                last_error = exc
                continue
            raise
    raise RuntimeError(
        f"All {len(ordered_keys)} Gemini keys returned authentication/quota errors"
        + (f": {last_error}" if last_error else "")
    ) from None


def _semiconductor_news_soxx_state_snapshot(now_kst=None):
    """Build a freshness-qualified SOXX snapshot from SnowBall's KIS SQLite market data."""
    now = _semiconductor_news_kst(now_kst)
    reader = globals().get("_symbol_market_db_get_snapshot")
    if not callable(reader):
        raise RuntimeError("SOXX KIS snapshot reader is unavailable")
    raw = reader("SOXX", now_ts=now.timestamp())
    raw = raw if isinstance(raw, dict) else {}
    symbol_db = raw.get("symbol_db") if isinstance(raw.get("symbol_db"), dict) else {}
    trend = raw.get("trend") if isinstance(raw.get("trend"), dict) else {}
    def number(value):
        try:
            result = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return result if result == result and abs(result) != float("inf") else None
    last = number(raw.get("last"))
    previous_close = number(raw.get("previous_regular_close") or raw.get("previous_close"))
    daily_change = number(raw.get("day_change_pct"))
    if daily_change is None and last is not None and previous_close is not None and previous_close > 0:
        daily_change = (last / previous_close - 1.0) * 100.0
    bar_timestamp = number(raw.get("timestamp") or symbol_db.get("bar_timestamp"))
    bar_kst = datetime.fromtimestamp(bar_timestamp, ZoneInfo("Asia/Seoul")) if bar_timestamp and bar_timestamp > 0 else None
    price_age = number(raw.get("age_sec"))
    if price_age is None:
        price_age = 1e12
    data_today = bool(bar_kst is not None and bar_kst.date() == now.date())
    db_ready = str(symbol_db.get("fetch_status") or "NO_DATA").upper() == "READY"
    data_status = "READY" if (db_ready and data_today and price_age <= 180.0 and last is not None and last > 0) else "STALE_OR_UNAVAILABLE"
    trend_age = number(raw.get("trend_age_sec"))
    trend_ready = trend_age is not None and trend_age <= 900.0 and bool(trend)
    return {
        "symbol": "SOXX", "as_of_kst": now.strftime("%Y-%m-%d %H:%M:%S"),
        "latest_bar_kst": bar_kst.strftime("%Y-%m-%d %H:%M:%S") if bar_kst else None,
        "data_status": data_status, "source": "SnowBall KIS per-symbol market snapshot",
        "session": str(raw.get("source_session") or raw.get("session") or ""),
        "exchange": str(raw.get("source_exchange") or ""), "last": last,
        "previous_regular_close": previous_close, "change_from_previous_regular_close_pct": daily_change,
        "change_1m_pct": number(raw.get("change_1m_pct")),
        "change_5m_pct": number(raw.get("change_5m_pct")),
        "change_15m_pct": number(raw.get("change_15m_pct")),
        "change_60m_pct": number(raw.get("change_60m_pct")),
        "change_120m_pct": number(raw.get("change_120m_pct")),
        "price_age_sec": round(price_age, 1),
        "trend_status": "READY" if trend_ready else "STALE_OR_UNAVAILABLE",
        "trend_age_sec": trend_age,
        "trend_direction": str(trend.get("trend_direction") or raw.get("trend_direction") or "WAIT").upper(),
        "trend_score": number(trend.get("trend_score", raw.get("trend_score"))),
        "structure_pattern": str(trend.get("structure_pattern") or ""),
        "structure_score": number(trend.get("structure_score")),
        "horizon_returns_pct": trend.get("horizon_returns_pct") if isinstance(trend.get("horizon_returns_pct"), dict) else {},
    }


def _semiconductor_news_state_prompt(snapshot, now_kst=None):
    """Ask Gemini to classify today's SOXX price action only; no news or web search."""
    now = _semiconductor_news_kst(now_kst)
    data = snapshot if isinstance(snapshot, dict) else {"data_status": "STALE_OR_UNAVAILABLE"}
    return (
        "Classify the SOXX ETF market condition for today using only the supplied "
        "SnowBall KIS market snapshot. This is a price-action and trend assessment, "
        "not a news or company-fundamentals sentiment assessment. "
        "Do NOT use Google Search, web search, browsing, news, or outside information. "
        "Use intraday returns, previous regular-close change, and fresh completed-bar "
        "trend/structure together; ignore trend fields marked stale. If data_status is not READY, "
        "you MUST return NEUTRAL. "
        f"Assessment time: {now:%Y-%m-%d %H:%M:%S} KST. "
        "Return exactly one uppercase word and nothing else: BULLISH, BEARISH, or NEUTRAL. "
        "BULLISH means today's SOXX price action and fresh trend are net upward; "
        "BEARISH means they are net downward; NEUTRAL means mixed, flat, unclear, "
        "stale, or insufficient data. No explanations, scores, markdown, citations, or advice.\n"
        "SOXX_MARKET_SNAPSHOT_JSON=" + json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    )


def _semiconductor_news_retry_after_seconds(value):
    """Parse Retry-After as seconds or an HTTP date; return None if absent/invalid."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        when = parsedate_to_datetime(text)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except Exception:
        return None


def _semiconductor_news_http_error_detail(exc):
    """Return a bounded, credential-free summary of a Gemini HTTP error."""
    headers = getattr(exc, "headers", None)
    retry_after = headers.get("Retry-After") if headers else None
    request_id = ""
    server_timing = ""
    if headers:
        request_id = str(
            headers.get("x-guploader-uploadid")
            or headers.get("x-goog-request-id")
            or headers.get("x-request-id")
            or ""
        ).strip()
        server_timing = str(headers.get("Server-Timing") or "").strip()
    body_text = ""
    try:
        body_text = exc.read(2048).decode("utf-8", "replace")
    except Exception:
        pass
    finally:
        try:
            exc.close()
        except Exception:
            pass
    provider_message = ""
    provider_status = ""
    try:
        payload = json.loads(body_text) if body_text else {}
        error = payload.get("error") if isinstance(payload, dict) else {}
        if isinstance(error, dict):
            provider_message = str(error.get("message") or "").strip()
            provider_status = str(error.get("status") or "").strip()
    except Exception:
        provider_message = re.sub(r"\s+", " ", body_text).strip()
    parts = [f"Gemini HTTP {int(exc.code)}"]
    if provider_status:
        parts.append(f"status={provider_status}")
    if provider_message:
        parts.append(f"message={provider_message[:220]}")
    if retry_after:
        parts.append(f"retry_after={str(retry_after)[:40]}")
    if request_id:
        parts.append(f"request_id={request_id[:100]}")
    if server_timing:
        parts.append(f"server_timing={server_timing[:120]}")
    return " | ".join(parts)


def _semiconductor_news_retry_delay(attempt, retry_after=None):
    """Bound exponential backoff while honoring a valid provider Retry-After."""
    backoff = SEMICONDUCTOR_NEWS_SOXX_RETRY_BASE_SEC * (2 ** max(0, int(attempt) - 1))
    requested = _semiconductor_news_retry_after_seconds(retry_after)
    delay = max(backoff, requested or 0.0)
    return min(float(SEMICONDUCTOR_NEWS_SOXX_RETRY_MAX_SEC), delay)


def _semiconductor_news_call_gemini_soxx_state(api_key, model, prompt):
    """Call Gemini without search tools; retry transient 5xx/network failures safely."""
    last_error = "Gemini request failed"
    retryable_http_statuses = {500, 502, 503, 504}
    attempts = max(1, int(SEMICONDUCTOR_NEWS_SOXX_RETRY_ATTEMPTS))
    for attempt in range(1, attempts + 1):
        body = {"model": str(model), "input": str(prompt)}
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": str(api_key)},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=SEMICONDUCTOR_NEWS_TIMEOUT_SEC) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return _semiconductor_news_parse_label(
                _semiconductor_news_extract_model_text(payload)
            )
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            headers = getattr(exc, "headers", None)
            retry_after = headers.get("Retry-After") if headers else None
            last_error = _semiconductor_news_http_error_detail(exc)
            if status not in retryable_http_statuses or attempt >= attempts:
                raise RuntimeError(last_error) from None
            delay = _semiconductor_news_retry_delay(attempt, retry_after)
            _semiconductor_news_log(
                f"⏳ [SOXX AI MANUAL] Gemini 일시 오류 | 시도={attempt}/{attempts} "
                f"| {last_error} | {delay:.1f}초 후 재시도"
            )
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", None)
            reason_name = type(reason).__name__ if reason is not None else type(exc).__name__
            reason_text = str(reason if reason is not None else exc).replace("\n", " ")[:180]
            last_error = f"Gemini connection {type(exc).__name__} reason={reason_name}: {reason_text}"
            if "CertificateError" in reason_name or "SSLCertVerificationError" in reason_name:
                raise RuntimeError(last_error) from None
            if attempt >= attempts:
                raise RuntimeError(last_error) from None
            delay = _semiconductor_news_retry_delay(attempt)
            _semiconductor_news_log(
                f"⏳ [SOXX AI MANUAL] Gemini 연결 일시 오류 | 시도={attempt}/{attempts} "
                f"| {last_error} | {delay:.1f}초 후 재시도"
            )
            time.sleep(delay)
    raise RuntimeError(last_error) from None


def _semiconductor_news_analyze_soxx_state(now_kst=None):
    """Classify today's SOXX KIS price/trend snapshot without news search."""
    now = _semiconductor_news_kst(now_kst)
    snapshot = _semiconductor_news_soxx_state_snapshot(now)
    model = _semiconductor_news_model()
    if str(snapshot.get("data_status") or "").upper() != "READY":
        return "NEUTRAL", model, snapshot
    keys = _semiconductor_news_api_keys()
    if not keys:
        raise ValueError("Gemini API key is not configured")
    prompt = _semiconductor_news_state_prompt(snapshot, now)
    offset = now.date().toordinal() % len(keys)
    ordered_keys = keys[offset:] + keys[:offset]
    last_error = None
    for key in ordered_keys:
        try:
            label = _semiconductor_news_call_gemini_soxx_state(key, model, prompt)
            return label, model, snapshot
        except RuntimeError as exc:
            message = str(exc)
            if any(f"Gemini HTTP {code}" in message for code in (401, 403, 429)):
                last_error = exc
                continue
            raise
    raise RuntimeError(f"All {len(ordered_keys)} Gemini keys returned authentication/quota errors" + (f": {last_error}" if last_error else "")) from None


def _semiconductor_news_log(message):
    logger = globals().get("log_to_file")
    if callable(logger):
        try:
            logger(str(message))
        except Exception:
            pass


def _semiconductor_news_run_slot(scheduled_at):
    if not _SEMICONDUCTOR_NEWS_RUN_LOCK.acquire(blocking=False):
        return False
    try:
        scheduled = _semiconductor_news_kst(scheduled_at).replace(
            minute=0, second=0, microsecond=0
        )
        claimed, slot_key = _semiconductor_news_claim_slot(scheduled)
        if not claimed:
            return False

        model = _semiconductor_news_model()
        try:
            label, model = _semiconductor_news_analyze(scheduled)
        except Exception as exc:
            error = f"{type(exc).__name__}: {str(exc)[:220]}"
            _semiconductor_news_save_run(
                slot_key, result="", status="ERROR", model=model, error=error
            )
            _semiconductor_news_log(
                f"⚠️ [SOXX NEWS GEMINI] KST={scheduled:%Y-%m-%d %H:%M} "
                f"검색/판정 실패 | {error}"
            )
            return False

        # The Telegram payload intentionally contains only one word.
        sender = globals().get("send_telegram_message")
        sent = False
        if callable(sender):
            try:
                sent = bool(sender(label, apply_direction_light=False))
            except TypeError:
                try:
                    sent = bool(sender(label))
                except Exception as exc:
                    _semiconductor_news_log(
                        f"⚠️ [SOXX NEWS GEMINI] Telegram 전송 오류 | {type(exc).__name__}"
                    )
            except Exception as exc:
                _semiconductor_news_log(
                    f"⚠️ [SOXX NEWS GEMINI] Telegram 전송 오류 | {type(exc).__name__}"
                )
        status = "SENT" if sent else "TELEGRAM_NOT_SENT"
        self_log = (
            f"🧠 [SOXX NEWS GEMINI] KST={scheduled:%Y-%m-%d %H:%M} "
            f"RESULT={label} model={model} status={status} search=GOOGLE_SEARCH"
        )
        _semiconductor_news_log(self_log)
        _semiconductor_news_save_run(
            slot_key, result=label, status=status, model=model
        )
        return sent
    finally:
        _SEMICONDUCTOR_NEWS_RUN_LOCK.release()


def _semiconductor_news_run_manual():
    """Run /ai immediately: classify today's SOXX KIS snapshot and send one word."""
    if not _SEMICONDUCTOR_NEWS_MANUAL_LOCK.acquire(blocking=False):
        _semiconductor_news_log("⏳ [SOXX AI MANUAL] 이미 분석 중인 /ai 요청이 있어 중복 실행을 생략했습니다.")
        return False
    try:
        now = _semiconductor_news_kst()
        try:
            label, model, snapshot = _semiconductor_news_analyze_soxx_state(now)
        except Exception as exc:
            error = f"{type(exc).__name__}: {str(exc)[:220]}"
            _semiconductor_news_log(f"⚠️ [SOXX AI MANUAL] KST={now:%Y-%m-%d %H:%M:%S} 분석 실패 | {error} search=NONE")
            return False
        sender = globals().get("send_telegram_message")
        sent = False
        if callable(sender):
            try:
                sent = bool(sender(label, apply_direction_light=False))
            except TypeError:
                try:
                    sent = bool(sender(label))
                except Exception as exc:
                    _semiconductor_news_log(f"⚠️ [SOXX AI MANUAL] Telegram 전송 오류 | {type(exc).__name__}")
            except Exception as exc:
                _semiconductor_news_log(f"⚠️ [SOXX AI MANUAL] Telegram 전송 오류 | {type(exc).__name__}")
        _semiconductor_news_log(
            f"🧠 [SOXX AI MANUAL] KST={now:%Y-%m-%d %H:%M:%S} RESULT={label} "
            f"model={model} data={snapshot.get('data_status')} "
            f"source=KIS_SOXX_SNAPSHOT status={'SENT' if sent else 'TELEGRAM_NOT_SENT'} search=NONE"
        )
        return sent
    finally:
        _SEMICONDUCTOR_NEWS_MANUAL_LOCK.release()


def semiconductor_news_gemini_thread():
    """Ask Gemini to search semiconductor news every three hours from 05:00 KST daily."""
    schedule = ", ".join(f"{hour:02d}:00" for hour in SEMICONDUCTOR_NEWS_KST_HOURS)
    _semiconductor_news_log(
        f"🧠 [SOXX NEWS GEMINI] 스케줄 시작 | 매일 KST {schedule} "
        "| Gemini Google Search 직접 검색 | Telegram 결과는 라벨 1단어만"
    )
    while True:
        try:
            now = _semiconductor_news_kst()
            if (
                now.hour in SEMICONDUCTOR_NEWS_KST_HOURS
                and 0 <= now.minute < SEMICONDUCTOR_NEWS_RETRY_WINDOW_MINUTES
            ):
                scheduled = now.replace(minute=0, second=0, microsecond=0)
                _semiconductor_news_run_slot(scheduled)
            time.sleep(15.0)
        except Exception as exc:
            _semiconductor_news_log(
                f"⚠️ [SOXX NEWS GEMINI] 스케줄러 예외 | {type(exc).__name__}: {str(exc)[:160]}"
            )
            time.sleep(30.0)


def install_semiconductor_news_runtime(namespace):
    """Install news-only Gemini functions into the shared server namespace."""
    dependencies = {
        "json": json, "os": os, "re": re, "sqlite3": sqlite3,
        "threading": threading, "time": time, "urllib": urllib,
        "datetime": datetime, "timezone": timezone,
        "parsedate_to_datetime": parsedate_to_datetime, "ZoneInfo": ZoneInfo,
    }
    constants = {
        "SEMICONDUCTOR_NEWS_KST_HOURS": SEMICONDUCTOR_NEWS_KST_HOURS,
        "SEMICONDUCTOR_NEWS_RETRY_WINDOW_MINUTES": SEMICONDUCTOR_NEWS_RETRY_WINDOW_MINUTES,
        "SEMICONDUCTOR_NEWS_TIMEOUT_SEC": SEMICONDUCTOR_NEWS_TIMEOUT_SEC,
        "SEMICONDUCTOR_NEWS_SOXX_RETRY_ATTEMPTS": SEMICONDUCTOR_NEWS_SOXX_RETRY_ATTEMPTS,
        "SEMICONDUCTOR_NEWS_SOXX_RETRY_BASE_SEC": SEMICONDUCTOR_NEWS_SOXX_RETRY_BASE_SEC,
        "SEMICONDUCTOR_NEWS_SOXX_RETRY_MAX_SEC": SEMICONDUCTOR_NEWS_SOXX_RETRY_MAX_SEC,
        "_SEMICONDUCTOR_NEWS_RUN_LOCK": _SEMICONDUCTOR_NEWS_RUN_LOCK,
        "_SEMICONDUCTOR_NEWS_MANUAL_LOCK": _SEMICONDUCTOR_NEWS_MANUAL_LOCK,
    }
    names = (
        "_semiconductor_news_kst", "_semiconductor_news_database_path",
        "_semiconductor_news_connect", "_semiconductor_news_claim_slot",
        "_semiconductor_news_save_run", "_semiconductor_news_api_keys",
        "_semiconductor_news_model", "_semiconductor_news_prompt",
        "_semiconductor_news_extract_model_text", "_semiconductor_news_parse_label",
        "_semiconductor_news_call_gemini", "_semiconductor_news_analyze",
        "_semiconductor_news_soxx_state_snapshot", "_semiconductor_news_state_prompt",
        "_semiconductor_news_retry_after_seconds", "_semiconductor_news_http_error_detail",
        "_semiconductor_news_retry_delay",
        "_semiconductor_news_call_gemini_soxx_state", "_semiconductor_news_analyze_soxx_state",
        "_semiconductor_news_run_manual",
        "_semiconductor_news_log", "_semiconductor_news_run_slot",
        "semiconductor_news_gemini_thread",
    )
    return {
        **dependencies,
        **constants,
        **{name: bind_server_function(globals()[name], namespace) for name in names},
    }
