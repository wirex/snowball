"""Scheduled SOXX direction checks using the same Gemini-only path as /ai."""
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

VERSION = "12.24.13"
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
            error TEXT NOT NULL DEFAULT '',
            failure_notified INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(semiconductor_news_runs)")
    }
    if "failure_notified" not in columns:
        connection.execute(
            "ALTER TABLE semiconductor_news_runs "
            "ADD COLUMN failure_notified INTEGER NOT NULL DEFAULT 0"
        )
    connection.commit()
    return connection


def _semiconductor_news_claim_slot(scheduled_at):
    scheduled = _semiconductor_news_kst(scheduled_at).replace(minute=0, second=0, microsecond=0)
    # Keep prior news-search slot history separate from the unified /ai schedule.
    slot_key = scheduled.strftime("%Y-%m-%dT%H:00+09:00") + ":SOXX_AI"
    connection = _semiconductor_news_connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT status, completed_at FROM semiconductor_news_runs WHERE slot_key=?",
            (slot_key,),
        ).fetchone()
        now_ts = time.time()
        claimed = False
        if row is None:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO semiconductor_news_runs
                    (slot_key, scheduled_at_kst, completed_at, status)
                VALUES (?, ?, ?, 'RUNNING')
                """,
                (slot_key, scheduled.isoformat(timespec="seconds"), now_ts),
            )
            claimed = cursor.rowcount == 1
        else:
            previous_status = str(row[0] or "").upper()
            last_update = float(row[1] or 0.0)
            retryable = (
                previous_status in {"ERROR", "TELEGRAM_NOT_SENT"}
                or (
                    previous_status == "RUNNING"
                    and (last_update <= 0.0 or now_ts - last_update >= 180.0)
                )
            )
            if retryable:
                cursor = connection.execute(
                    """
                    UPDATE semiconductor_news_runs
                       SET completed_at=?, result='', status='RUNNING',
                           model='', error=''
                     WHERE slot_key=? AND status=?
                    """,
                    (now_ts, slot_key, previous_status),
                )
                claimed = cursor.rowcount == 1
        connection.commit()
        return claimed, slot_key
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


def _semiconductor_news_failure_notice_sent(slot_key):
    """Return whether a scheduled slot has already sent its failure marker."""
    connection = _semiconductor_news_connect()
    try:
        row = connection.execute(
            "SELECT failure_notified FROM semiconductor_news_runs WHERE slot_key=?",
            (str(slot_key),),
        ).fetchone()
        return bool(row and row[0])
    finally:
        connection.close()


def _semiconductor_news_mark_failure_notice_sent(slot_key):
    connection = _semiconductor_news_connect()
    try:
        connection.execute(
            "UPDATE semiconductor_news_runs SET failure_notified=1 WHERE slot_key=?",
            (str(slot_key),),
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


def _semiconductor_news_state_prompt(now_kst=None):
    """Create a short Gemini-only SOXX direction prompt without market-data inputs."""
    now = _semiconductor_news_kst(now_kst)
    return (
        f"Classify SOXX's market direction for today ({now:%Y-%m-%d} KST).\n"
        "If you lack reliable current-day information, return NEUTRAL.\n"
        "Reply with exactly one word: BULLISH, BEARISH, or NEUTRAL."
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
    """Classify SOXX with Gemini only; do not read KIS or search the web."""
    now = _semiconductor_news_kst(now_kst)
    model = _semiconductor_news_model()
    keys = _semiconductor_news_api_keys()
    if not keys:
        raise ValueError("Gemini API key is not configured")
    prompt = _semiconductor_news_state_prompt(now)
    offset = now.date().toordinal() % len(keys)
    ordered_keys = keys[offset:] + keys[:offset]
    last_error = None
    for key in ordered_keys:
        try:
            label = _semiconductor_news_call_gemini_soxx_state(key, model, prompt)
            metadata = {"symbol": "SOXX", "source": "GEMINI_ONLY", "data_status": "NOT_USED"}
            return label, model, metadata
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


def _semiconductor_news_log(message):
    logger = globals().get("log_to_file")
    if callable(logger):
        try:
            logger(str(message))
        except Exception:
            pass


def _semiconductor_news_send_fail_notice(slot_key=None, *, context=""):
    """Send SOXX .FAIL to Telegram; persist one notice per scheduled slot."""
    if slot_key and _semiconductor_news_failure_notice_sent(slot_key):
        _semiconductor_news_log(
            f"ℹ️ [SOXX AI FAIL NOTICE] 이미 전송된 예약 실패 알림 생략 | slot={slot_key}"
        )
        return True
    sender = globals().get("send_telegram_message")
    if not callable(sender):
        _semiconductor_news_log(
            f"⚠️ [SOXX AI FAIL NOTICE] Telegram 전송기 없음 | context={context or 'unknown'}"
        )
        return False
    sent = False
    try:
        sent = bool(sender("SOXX .FAIL", apply_direction_light=False))
    except TypeError:
        try:
            sent = bool(sender("SOXX .FAIL"))
        except Exception as exc:
            _semiconductor_news_log(
                f"⚠️ [SOXX AI FAIL NOTICE] Telegram 전송 오류 | {type(exc).__name__}"
            )
    except Exception as exc:
        _semiconductor_news_log(
            f"⚠️ [SOXX AI FAIL NOTICE] Telegram 전송 오류 | {type(exc).__name__}"
        )
    if sent and slot_key:
        try:
            _semiconductor_news_mark_failure_notice_sent(slot_key)
        except Exception as exc:
            _semiconductor_news_log(
                f"⚠️ [SOXX AI FAIL NOTICE] 중복방지 상태 저장 실패 | {type(exc).__name__}"
            )
    _semiconductor_news_log(
        f"{'✅' if sent else '⚠️'} [SOXX AI FAIL NOTICE] "
        f"message=SOXX .FAIL status={'SENT' if sent else 'TELEGRAM_NOT_SENT'} "
        f"context={context or 'unknown'}"
    )
    return sent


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
            # Deliberately call the exact analyzer used by Telegram /ai.
            label, model, _metadata = _semiconductor_news_analyze_soxx_state(scheduled)
        except Exception as exc:
            error = f"{type(exc).__name__}: {str(exc)[:220]}"
            _semiconductor_news_save_run(
                slot_key, result="", status="ERROR", model=model, error=error
            )
            _semiconductor_news_log(
                f"⚠️ [SOXX AI SCHEDULED] KST={scheduled:%Y-%m-%d %H:%M} "
                f"/ai 분석 실패 — {error} | search=NONE"
            )
            _semiconductor_news_send_fail_notice(
                slot_key, context=f"scheduled analysis {scheduled:%Y-%m-%d %H:%M}"
            )
            return False

        # Manual /ai and scheduled runs publish the same one-word payload.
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
                        f"⚠️ [SOXX AI SCHEDULED] Telegram 전송 오류 | {type(exc).__name__}"
                    )
            except Exception as exc:
                _semiconductor_news_log(
                    f"⚠️ [SOXX AI SCHEDULED] Telegram 전송 오류 | {type(exc).__name__}"
                )
        status = "SENT" if sent else "TELEGRAM_NOT_SENT"
        if not sent:
            _semiconductor_news_send_fail_notice(
                slot_key, context=f"scheduled delivery {scheduled:%Y-%m-%d %H:%M}"
            )
        _semiconductor_news_log(
            f"🧠 [SOXX AI SCHEDULED] KST={scheduled:%Y-%m-%d %H:%M} "
            f"RESULT={label} model={model} source=GEMINI_ONLY "
            f"status={status} search=NONE"
        )
        _semiconductor_news_save_run(
            slot_key, result=label, status=status, model=model
        )
        return sent
    finally:
        _SEMICONDUCTOR_NEWS_RUN_LOCK.release()


def _semiconductor_news_run_manual():
    """Run /ai immediately using the shared Gemini-only SOXX direction analyzer."""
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
            _semiconductor_news_send_fail_notice(
                context=f"manual analysis {now:%Y-%m-%d %H:%M:%S}"
            )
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
        if not sent:
            _semiconductor_news_send_fail_notice(
                context=f"manual delivery {now:%Y-%m-%d %H:%M:%S}"
            )
        _semiconductor_news_log(
            f"🧠 [SOXX AI MANUAL] KST={now:%Y-%m-%d %H:%M:%S} RESULT={label} "
            f"model={model} source=GEMINI_ONLY status={'SENT' if sent else 'TELEGRAM_NOT_SENT'} search=NONE"
        )
        return sent
    finally:
        _SEMICONDUCTOR_NEWS_MANUAL_LOCK.release()


def semiconductor_news_gemini_thread():
    """Run the same /ai SOXX direction check every three hours from 05:00 KST daily."""
    schedule = ", ".join(f"{hour:02d}:00" for hour in SEMICONDUCTOR_NEWS_KST_HOURS)
    _semiconductor_news_log(
        f"🧠 [SOXX AI SCHEDULED] 스케줄 시작 | 매일 KST {schedule} "
        "| /ai 동일 분석기·동일 프롬프트 | Google Search 없음 | Telegram 한 단어"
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
                f"⚠️ [SOXX AI SCHEDULED] 스케줄러 예외 | {type(exc).__name__}: {str(exc)[:160]}"
            )
            time.sleep(30.0)


def install_semiconductor_news_runtime(namespace):
    """Install the shared /ai analyzer and its scheduled runner into server globals."""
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
        "_semiconductor_news_model",
        "_semiconductor_news_extract_model_text", "_semiconductor_news_parse_label",
        "_semiconductor_news_state_prompt",
        "_semiconductor_news_retry_after_seconds", "_semiconductor_news_http_error_detail",
        "_semiconductor_news_retry_delay",
        "_semiconductor_news_call_gemini_soxx_state", "_semiconductor_news_analyze_soxx_state",
        "_semiconductor_news_failure_notice_sent", "_semiconductor_news_mark_failure_notice_sent",
        "_semiconductor_news_send_fail_notice", "_semiconductor_news_run_manual",
        "_semiconductor_news_log", "_semiconductor_news_run_slot",
        "semiconductor_news_gemini_thread",
    )
    return {
        **dependencies,
        **constants,
        **{name: bind_server_function(globals()[name], namespace) for name in names},
    }
