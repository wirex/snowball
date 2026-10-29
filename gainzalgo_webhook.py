# -*- coding: utf-8 -*-
"""Authenticated TradingView GainzAlgo webhook receiver and main-signal queue.

Validated completed-bar signals are queued for Snowball data_thread. This
module never places orders; Snowball consumes signals through its normal
order/risk/position-management path.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

MAX_BODY_BYTES = 16 * 1024
DEFAULT_MAX_AGE_SECONDS = 300
SUPPORTED_SOURCE_SYMBOLS = {"SOXX", "069500"}
DEFAULT_ALLOWED_SYMBOLS = SUPPORTED_SOURCE_SYMBOLS
DEFAULT_ALLOWED_INTERVALS = {"1", "3", "5"}
_STATE_LOCK = threading.Lock()
_EVENT_LOCK = threading.Lock()
_STATE_LIMIT = 1000
_PENDING_LIMIT_PER_MARKET = 50
_SEEN_KEYS: set[str] = set()
_PENDING_EVENTS: dict[str, list[dict]] = {"KOR": [], "USA": []}


def _enabled() -> bool:
    return str(os.getenv("SNOWBALL_GAINZALGO_WEBHOOK_ENABLED", "0")).strip().lower() in {
        "1", "true", "yes", "on"
    }


def _load_seen_state() -> None:
    path_text = os.getenv(
        "SNOWBALL_GAINZALGO_DEDUPE_FILE",
        str(Path.home() / ".snowball" / "gainzalgo_webhook_seen.json"),
    )
    try:
        raw = json.loads(Path(path_text).read_text(encoding="utf-8"))
        keys = raw.get("keys", []) if isinstance(raw, dict) else []
        if isinstance(keys, list):
            _SEEN_KEYS.update(str(k) for k in keys[-_STATE_LIMIT:] if k)
    except FileNotFoundError:
        pass
    except Exception:
        # Corrupt dedup state should not crash the main Snowball process.
        pass


def _save_seen_state() -> None:
    path_text = os.getenv(
        "SNOWBALL_GAINZALGO_DEDUPE_FILE",
        str(Path.home() / ".snowball" / "gainzalgo_webhook_seen.json"),
    )
    path = Path(path_text)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(
            json.dumps({"keys": list(_SEEN_KEYS)[-_STATE_LIMIT:]}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temp, path)
    except Exception:
        # Signal receipt still works if persistent de-duplication is unavailable.
        pass


def _signal_key(symbol: str, signal: str, interval: str, bar_close_ms: int) -> str:
    raw = f"GAINZALGO|{symbol}|{signal}|{interval}|{bar_close_ms}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _json_response(handler: BaseHTTPRequestHandler, status: int, body: dict) -> None:
    encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(encoded)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(encoded)



def consume_gainzalgo_signal(market: str, max_age_seconds: Optional[int] = None) -> Optional[dict]:
    """Consume the newest fresh GainzAlgo event for KOR/USA.

    Older queued events are dropped in favour of the newest confirmed signal,
    preventing delayed reversals from being executed in sequence.
    """
    market = str(market or "").upper().strip()
    if market not in ("KOR", "USA"):
        return None
    try:
        max_age = int(
            max_age_seconds
            if max_age_seconds is not None
            else os.getenv("SNOWBALL_GAINZALGO_MAX_AGE_SECONDS", str(DEFAULT_MAX_AGE_SECONDS))
        )
    except (TypeError, ValueError):
        max_age = DEFAULT_MAX_AGE_SECONDS
    now = time.time()
    with _EVENT_LOCK:
        queue = _PENDING_EVENTS.setdefault(market, [])
        queue[:] = [
            item for item in queue
            if isinstance(item, dict)
            and 0 <= now - float(item.get("received_ts", 0) or 0) <= max_age
        ]
        if not queue:
            return None
        newest = queue[-1]
        dropped = len(queue) - 1
        queue.clear()
    if dropped:
        newest["dropped_older_pending_events"] = dropped
    return newest


def pending_gainzalgo_signal_count(market: Optional[str] = None) -> int:
    """Return queued event count without consuming."""
    with _EVENT_LOCK:
        key = str(market or "").upper().strip()
        if key in ("KOR", "USA"):
            return len(_PENDING_EVENTS.get(key, []))
        return sum(len(items) for items in _PENDING_EVENTS.values())


def run_gainzalgo_webhook(
    log_fn: Optional[Callable[[str], object]] = None,
    notify_fn: Optional[Callable[[str], object]] = None,
) -> None:
    """Start the optional webhook listener; intended to run in a daemon thread.

    Required environment:
      SNOWBALL_GAINZALGO_WEBHOOK_ENABLED=1
      SNOWBALL_GAINZALGO_WEBHOOK_SECRET=<long-random-secret>

    TradingView must reach this listener through a public HTTPS reverse proxy
    or equivalent. Never expose this plain-HTTP listener directly to the
    public internet.
    """
    def log(message: str) -> None:
        try:
            if log_fn:
                log_fn(message)
            else:
                print(message, flush=True)
        except Exception:
            pass

    if not _enabled():
        log("ℹ️ [GAINZALGO WEBHOOK] disabled (set SNOWBALL_GAINZALGO_WEBHOOK_ENABLED=1 to enable)")
        return

    secret = str(os.getenv("SNOWBALL_GAINZALGO_WEBHOOK_SECRET", "")).strip()
    if len(secret) < 24:
        log("❌ [GAINZALGO WEBHOOK] not started: secret must be at least 24 characters")
        return

    try:
        port = int(os.getenv("SNOWBALL_GAINZALGO_WEBHOOK_PORT", "8765"))
        max_age = int(os.getenv("SNOWBALL_GAINZALGO_MAX_AGE_SECONDS", str(DEFAULT_MAX_AGE_SECONDS)))
    except (TypeError, ValueError):
        log("❌ [GAINZALGO WEBHOOK] invalid port/max-age environment value")
        return
    if not 1 <= port <= 65535 or not 30 <= max_age <= 7200:
        log("❌ [GAINZALGO WEBHOOK] port must be 1..65535 and max age 30..7200 seconds")
        return

    host = str(os.getenv("SNOWBALL_GAINZALGO_WEBHOOK_HOST", "127.0.0.1")).strip() or "127.0.0.1"
    allowed_symbols = {
        x.strip().upper()
        for x in os.getenv("SNOWBALL_GAINZALGO_ALLOWED_SYMBOLS", "SOXX,069500").split(",")
        if x.strip()
    } & DEFAULT_ALLOWED_SYMBOLS
    allowed_intervals = {
        x.strip()
        for x in os.getenv("SNOWBALL_GAINZALGO_ALLOWED_INTERVALS", "1,3,5").split(",")
        if x.strip()
    } & {"1", "3", "5"}
    if not allowed_symbols or not allowed_intervals:
        log("❌ [GAINZALGO WEBHOOK] allowlist has no supported symbols or intervals")
        return

    _load_seen_state()

    class Handler(BaseHTTPRequestHandler):
        server_version = "SnowballGainzWebhook/1.0"
        sys_version = ""

        def log_message(self, fmt, *args):
            # Avoid writing request bodies, secrets, or noisy access logs.
            return

        def do_GET(self):
            if urlsplit(self.path).path == "/health":
                _json_response(self, 200, {
                    "status": "ok",
                    "service": "snowball-gainzalgo-webhook",
                    "mode": "main-signal",
                    "orders_enabled": "through Snowball risk/order gates only",
                })
            else:
                _json_response(self, 404, {"error": "not_found"})

        def do_POST(self):
            if urlsplit(self.path).path != "/webhook/gainzalgo":
                _json_response(self, 404, {"error": "not_found"})
                return
            try:
                raw_length = self.headers.get("Content-Length", "")
                if not raw_length.isdigit():
                    _json_response(self, 411, {"error": "content_length_required"})
                    return
                length = int(raw_length)
                if length <= 0 or length > MAX_BODY_BYTES:
                    _json_response(self, 413, {"error": "body_size_not_allowed"})
                    return
                body_bytes = self.rfile.read(length)
                data = json.loads(body_bytes.decode("utf-8"))
                if not isinstance(data, dict):
                    _json_response(self, 400, {"error": "json_object_required"})
                    return
            except (UnicodeDecodeError, json.JSONDecodeError):
                _json_response(self, 400, {"error": "invalid_json"})
                return
            except Exception:
                _json_response(self, 400, {"error": "invalid_request"})
                return

            supplied_token = str(data.get("token", ""))
            if not hmac.compare_digest(supplied_token, secret):
                log("⚠️ [GAINZALGO WEBHOOK] rejected: authentication failed")
                _json_response(self, 401, {"error": "unauthorized"})
                return

            source = str(data.get("source", "")).upper()
            signal = str(data.get("signal", "")).upper()
            tickerid = str(data.get("tickerid", data.get("ticker", ""))).upper().strip()
            symbol = tickerid.split(":")[-1].split("/")[-1].strip()
            interval = str(data.get("interval", "")).strip()
            confirmed = data.get("bar_confirmed") is True

            if source != "GAINZALGO" or signal not in {"BUY", "SELL"}:
                _json_response(self, 422, {"error": "unsupported_signal"})
                return
            if symbol not in allowed_symbols:
                _json_response(self, 422, {"error": "symbol_not_allowed"})
                return
            if interval not in allowed_intervals:
                _json_response(self, 422, {"error": "interval_not_allowed"})
                return
            if not confirmed:
                _json_response(self, 422, {"error": "unconfirmed_bar"})
                return

            try:
                price = float(data.get("price"))
                bar_close_ms = int(float(data.get("bar_close_time")))
                if not math.isfinite(price) or price <= 0 or bar_close_ms <= 0:
                    raise ValueError("invalid price/time")
            except (TypeError, ValueError, OverflowError):
                _json_response(self, 422, {"error": "invalid_price_or_time"})
                return

            now_ms = int(time.time() * 1000)
            age_seconds = (now_ms - bar_close_ms) / 1000.0
            if age_seconds > max_age or age_seconds < -120:
                log(
                    f"⚠️ [GAINZALGO WEBHOOK] rejected stale/future signal: "
                    f"{symbol} {signal} age={age_seconds:.1f}s"
                )
                _json_response(self, 422, {"error": "stale_or_future_signal"})
                return

            key = _signal_key(symbol, signal, interval, bar_close_ms)
            with _STATE_LOCK:
                if key in _SEEN_KEYS:
                    _json_response(self, 200, {"status": "duplicate_ignored"})
                    return
                _SEEN_KEYS.add(key)
                if len(_SEEN_KEYS) > _STATE_LIMIT:
                    # Set order is arbitrary but only used for bounded de-duplication.
                    _SEEN_KEYS.difference_update(list(_SEEN_KEYS)[:len(_SEEN_KEYS) - _STATE_LIMIT])
                _save_seen_state()

            market = "USA" if symbol == "SOXX" else "KOR"
            event = {
                "market": market,
                "symbol": symbol,
                "signal": signal,
                "direction": "BULLISH" if signal == "BUY" else "BEARISH",
                "interval": interval,
                "price": price,
                "bar_close_time_ms": bar_close_ms,
                "event_key": key,
                "received_ts": time.time(),
            }
            with _EVENT_LOCK:
                queue = _PENDING_EVENTS.setdefault(market, [])
                queue.append(event)
                if len(queue) > _PENDING_LIMIT_PER_MARKET:
                    del queue[:-_PENDING_LIMIT_PER_MARKET]

            when = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(bar_close_ms / 1000.0))
            alert_text = (
                f"🔔 [GAINZALGO 외부신호 · 관찰 전용]\n"
                f"• 종목: {symbol} / {interval}분봉\n"
                f"• 신호: {'🟢 BUY' if signal == 'BUY' else '🔴 SELL'}\n"
                f"• 신호봉 종가: {price:.4f}\n"
                f"• 봉 마감: {when}\n"
                f"• 처리: 수신·기록 완료 (주문 실행 안 함)"
            )
            log(f"📥 [GAINZALGO WEBHOOK] {symbol} {signal} {interval}m price={price} bar_close={bar_close_ms} age={age_seconds:.1f}s")
            # TradingView cancels webhooks if the receiver takes too long. Respond first;
            # Telegram delivery runs in a daemon thread and cannot block the HTTP ACK.
            _json_response(self, 200, {"status": "received", "signal_id": key[:16], "mode": "main-signal-queue"})
            if notify_fn:
                def _notify():
                    try:
                        notify_fn("[매매 타이밍] " + alert_text)
                    except Exception as exc:
                        log(f"⚠️ [GAINZALGO WEBHOOK] Telegram notification failed: {type(exc).__name__}: {exc}")
                threading.Thread(target=_notify, name="GainzAlgoTelegram", daemon=True).start()

    try:
        server = ThreadingHTTPServer((host, port), Handler)
        server.daemon_threads = True
        log(
            f"✅ [GAINZALGO WEBHOOK] listening on {host}:{port} "
            f"(main signal source; Snowball order/risk gates retained; HTTPS reverse proxy required)"
        )
        server.serve_forever(poll_interval=0.5)
    except OSError as exc:
        log(f"❌ [GAINZALGO WEBHOOK] listener failed: {type(exc).__name__}: {exc}")
    except Exception as exc:
        log(f"❌ [GAINZALGO WEBHOOK] stopped unexpectedly: {type(exc).__name__}: {exc}")
