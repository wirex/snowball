"""SnowBall runtime extracted from server.py; shared globals preserve existing behavior."""
from __future__ import annotations

VERSION = "12.23.15"

from server_runtime_binding import bind_server_function

def kis_request(method, url, **kwargs):
    """한국투자증권 REST API 공통 호출 (유량 제어 + 연결 장애 회로차단기)"""
    global KIS_LAST_REQUEST_TIME, KIS_REQUEST_COUNT, KIS_LAST_REQUEST_TS
    global KIS_CONNECT_TIMEOUT_COUNT, KIS_CIRCUIT_OPEN_UNTIL
    global KIS_CIRCUIT_HALF_OPEN, KIS_CIRCUIT_LAST_LOG_TS

    method = method.upper()
    if "timeout" not in kwargs:
        kwargs["timeout"] = 5

    request_target = str(url).split("?", 1)[0]

    def _safe_error_detail(error):
        # requests 예외의 URL query에서 계좌번호/인증 파라미터를 숨긴다.
        detail = str(error)
        detail = re.sub(
            r"(\burl:\s*[^?\s]+)\?[^\s)]*",
            r"\1?<query-redacted>",
            detail,
            flags=re.IGNORECASE,
        )
        detail = re.sub(
            r"\b(CANO|APP_KEY|APP_SECRET|ACCESS_TOKEN|AUTH|KEYB)=([^&\s)]+)",
            r"\1=<redacted>",
            detail,
            flags=re.IGNORECASE,
        )
        return detail[:240]

    def _sanitize_exception_for_caller(error):
        # Keep the original Requests exception class (ConnectTimeout/ReadTimeout
        # detection remains intact), but replace its string args before re-raising.
        safe_detail = _safe_error_detail(error)
        try:
            error.args = (safe_detail,)
        except Exception:
            pass
        return safe_detail

    with KIS_API_LOCK:
        # AUTO OFF blocks background account/trading requests. Exceptions are a
        # scoped manual order command, or GET on the account balance endpoint only.
        readonly_balance_allowed = (
            method == "GET"
            and any(
                endpoint in request_target.lower()
                for endpoint in (
                    "/trading/inquire-balance",
                    "/trading/inquire-present-balance",
                )
            )
            and _readonly_kis_balance_access_active()
        )
        if (
            "/trading/" in request_target.lower()
            and is_observation_mode()
            and not _manual_kis_access_active()
            and not readonly_balance_allowed
        ):
            log_event_keepalive(
                "AUTO_OFF_KIS_TRADING_API_BLOCK",
                f"⛔ [AUTO OFF] KIS 거래 API 차단 — 요청 미전송 | {method} {request_target}",
                interval_sec=60,
            )
            raise RuntimeError("AUTO_OFF: KIS trading/account endpoint is disabled")

        now = time.monotonic()

        # OPEN 상태에서는 네트워크 호출을 보내지 않고 즉시 실패시킨다.
        # 락이 전체 요청을 직렬화하므로 cooldown 만료 후 첫 호출 하나만
        # HALF-OPEN 복구 확인 요청(probe)을 수행한다.
        if KIS_CIRCUIT_OPEN_UNTIL > 0:
            remaining = KIS_CIRCUIT_OPEN_UNTIL - now
            if remaining > 0:
                if now - KIS_CIRCUIT_LAST_LOG_TS >= KIS_CIRCUIT_LOG_INTERVAL_SEC:
                    log_to_file(
                        f"🛡️ [KIS CIRCUIT] OPEN | 남은 차단시간={remaining:.1f}s"
                        f" | 요청 생략: {method} {request_target}"
                    )
                    KIS_CIRCUIT_LAST_LOG_TS = now
                raise KISCircuitOpenError(
                    f"KIS API connection circuit is open; retry in {remaining:.1f}s"
                )

            if not KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_HALF_OPEN = True
                KIS_CIRCUIT_LAST_LOG_TS = now
                log_to_file(
                    f"🔄 [KIS CIRCUIT] HALF-OPEN | 연결 복구 확인 요청: "
                    f"{method} {request_target}"
                )

        elapsed = now - KIS_LAST_REQUEST_TIME
        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            time.sleep(KIS_MIN_REQUEST_INTERVAL - elapsed)

        request_started = time.monotonic()
        try:
            response = requests.request(method, url, **kwargs)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            had_connection_failures = KIS_CONNECT_TIMEOUT_COUNT > 0
            was_half_open = KIS_CIRCUIT_HALF_OPEN
            was_circuit_open = KIS_CIRCUIT_OPEN_UNTIL > 0
            KIS_CONNECT_TIMEOUT_COUNT = 0
            KIS_CIRCUIT_OPEN_UNTIL = 0.0
            KIS_CIRCUIT_HALF_OPEN = False
            KIS_CIRCUIT_LAST_LOG_TS = 0.0
            if had_connection_failures or was_half_open or was_circuit_open:
                log_to_file(
                    f"✅ [KIS CIRCUIT] 연결 복구 확인 | HTTP {response.status_code}"
                    f" | elapsed={request_finished - request_started:.2f}s"
                )

            if response.status_code == 403:
                content_type = str(
                    (getattr(response, "headers", {}) or {}).get("Content-Type") or ""
                ).split(";", 1)[0]
                request_id = str(
                    (getattr(response, "headers", {}) or {}).get("X-Request-Id")
                    or (getattr(response, "headers", {}) or {}).get("X-Correlation-Id")
                    or ""
                )
                log_to_file(
                    "🚨 [KIS API] HTTP 403"
                    f" | method={method} path={request_target}"
                    f" | content_type={content_type or '-'}"
                    f" | request_id={request_id[:100] or '-'}"
                )

            return response

        except requests.exceptions.ConnectTimeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started

            if KIS_CIRCUIT_HALF_OPEN:
                # 복구 probe에서도 연결이 되지 않으면 즉시 cooldown을 다시 시작한다.
                KIS_CIRCUIT_OPEN_UNTIL = request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CONNECT_TIMEOUT_COUNT = 0
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] 복구 확인 실패 | "
                    f"{KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                )
                failure_count = "HALF-OPEN"
            else:
                KIS_CONNECT_TIMEOUT_COUNT += 1
                failure_count = (
                    f"{KIS_CONNECT_TIMEOUT_COUNT}/{KIS_CONNECT_TIMEOUT_THRESHOLD}"
                )
                if KIS_CONNECT_TIMEOUT_COUNT >= KIS_CONNECT_TIMEOUT_THRESHOLD:
                    KIS_CIRCUIT_OPEN_UNTIL = (
                        request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                    )
                    KIS_CONNECT_TIMEOUT_COUNT = 0
                    KIS_CIRCUIT_HALF_OPEN = False
                    KIS_CIRCUIT_LAST_LOG_TS = request_finished
                    log_to_file(
                        f"🛑 [KIS CIRCUIT] ConnectTimeout "
                        f"{KIS_CONNECT_TIMEOUT_THRESHOLD}회 연속 발생"
                        f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 요청 차단"
                    )

            log_to_file(
                f"⏰ [KIS API] {method} {request_target} ConnectTimeout"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | consecutive={failure_count}"
                f" | detail={safe_detail}"
            )
            raise

        except requests.exceptions.ReadTimeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started

            # ReadTimeout은 TCP 연결이 성립된 뒤 응답을 기다리다 난 오류이므로
            # 연결 실패 누적 횟수에는 포함하지 않고 HALF-OPEN도 해제한다.
            was_half_open = KIS_CIRCUIT_HALF_OPEN
            KIS_CONNECT_TIMEOUT_COUNT = 0
            KIS_CIRCUIT_OPEN_UNTIL = 0.0
            KIS_CIRCUIT_HALF_OPEN = False
            KIS_CIRCUIT_LAST_LOG_TS = 0.0
            log_to_file(
                f"⏰ [KIS API] {method} {request_target} ReadTimeout"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | TCP 연결 후 응답 대기 시간 초과"
                f" | detail={safe_detail}"
            )
            if was_half_open:
                log_to_file("✅ [KIS CIRCUIT] TCP 연결 복구 확인(ReadTimeout); 회로차단 해제")
            raise

        except requests.exceptions.Timeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started
            KIS_CONNECT_TIMEOUT_COUNT = 0

            if KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_OPEN_UNTIL = (
                    request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                )
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] HALF-OPEN 확인 요청 시간 초과"
                    f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                )

            log_to_file(
                f"⏰ [KIS API] {method} {request_target} {type(exc).__name__}"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | detail={safe_detail}"
            )
            raise

        except Exception as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            KIS_CONNECT_TIMEOUT_COUNT = 0

            if KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_OPEN_UNTIL = (
                    request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                )
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] HALF-OPEN 확인 요청 실패"
                    f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                    f" | {type(exc).__name__}: {safe_detail[:160]}"
                )

            log_to_file(
                f"❌ [KIS API] {method} 요청 실패: {request_target}"
                f" | {type(exc).__name__}: {safe_detail}"
            )
            raise

def _restore_kis_access_token_from_disk(now_ts=None):
    """Restore a still-valid token for this KIS URL/app-key pair after restart."""
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME, KIS_TOKEN_RETRY_AFTER

    current_ts = float(now_ts if now_ts is not None else time.time())
    base_url = str(CONFIG.get("URL_BASE") or "").strip().rstrip("/")
    app_key = str(CONFIG.get("APP_KEY") or "").strip()
    app_secret = str(CONFIG.get("APP_SECRET") or "").strip()
    if not base_url or not app_key or not app_secret:
        return False
    try:
        cache_path = kis_access_token_cache_path(SYS_DIR, base_url, app_key, app_secret)
        cached = load_kis_cached_access_token(
            cache_path,
            base_url,
            app_key,
            app_secret,
            now_ts=current_ts,
            min_remaining_sec=600.0,
        )
    except Exception:
        return False
    if not isinstance(cached, dict):
        return False
    ACCESS_TOKEN = str(cached.get("access_token") or "").strip()
    TOKEN_EXPIRE_TIME = float(cached.get("expires_at") or 0.0)
    if not ACCESS_TOKEN or TOKEN_EXPIRE_TIME <= current_ts + 600.0:
        ACCESS_TOKEN = ""
        TOKEN_EXPIRE_TIME = 0.0
        return False
    KIS_TOKEN_RETRY_AFTER = 0.0
    remaining_minutes = int(max(0.0, TOKEN_EXPIRE_TIME - current_ts) // 60.0)
    log_to_file(
        "🔐 [AUTH] 저장된 KIS AccessToken 복원 완료"
        f" | 남은 유효시간={remaining_minutes}분"
        " | 신규 발급 요청 생략"
    )
    return True

def get_access_token(force=False, rejected_token=None):
    """Return a cached KIS token, or force-refresh one explicitly rejected as expired."""
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    global KIS_TOKEN_RETRY_AFTER, KIS_TOKEN_LAST_FAIL_LOG_TS, KIS_TOKEN_LAST_ERROR

    force_refresh = bool(force)
    rejected_token = str(rejected_token or "").strip()
    now = time.time()
    if force_refresh:
        # Another worker may already have refreshed the exact token that this
        # request used. Reuse that replacement instead of issuing another token.
        if (
            rejected_token
            and ACCESS_TOKEN
            and ACCESS_TOKEN != rejected_token
            and now < TOKEN_EXPIRE_TIME - 600
        ):
            return ACCESS_TOKEN
    else:
        if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
            return ACCESS_TOKEN
        if _restore_kis_access_token_from_disk(now_ts=now):
            return ACCESS_TOKEN

    # Fail early and explain missing local config without sending an invalid token request.
    missing = [
        key for key in ("URL_BASE", "APP_KEY", "APP_SECRET")
        if not str(CONFIG.get(key) or "").strip()
    ]
    if missing:
        KIS_TOKEN_LAST_ERROR = "CONFIG_MISSING:" + ",".join(missing)
        if now - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
            log_to_file(
                "❌ [AUTH] KIS 인증 설정 누락: "
                + ", ".join(missing)
            )
            KIS_TOKEN_LAST_FAIL_LOG_TS = now
        return None

    if now < KIS_TOKEN_RETRY_AFTER:
        return None

    with KIS_TOKEN_LOCK:
        now = time.time()
        if force_refresh:
            if (
                rejected_token
                and ACCESS_TOKEN
                and ACCESS_TOKEN != rejected_token
                and now < TOKEN_EXPIRE_TIME - 600
            ):
                return ACCESS_TOKEN
        else:
            if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
                return ACCESS_TOKEN
            if _restore_kis_access_token_from_disk(now_ts=now):
                return ACCESS_TOKEN
        if now < KIS_TOKEN_RETRY_AFTER:
            return None

        base_url = str(CONFIG.get("URL_BASE") or "").strip().rstrip("/")
        app_key = str(CONFIG.get("APP_KEY") or "").strip()
        app_secret = str(CONFIG.get("APP_SECRET") or "").strip()

        if force_refresh:
            # Check whether another SnowBall process has already written a
            # replacement token. The cache identity is scoped to URL/app keys.
            cache_path = kis_access_token_cache_path(
                SYS_DIR, base_url, app_key, app_secret
            )
            cached = load_kis_cached_access_token(
                cache_path,
                base_url,
                app_key,
                app_secret,
                now_ts=now,
                min_remaining_sec=0.0,
            )
            if (
                rejected_token
                and isinstance(cached, dict)
                and str(cached.get("access_token") or "").strip() != rejected_token
                and float(cached.get("expires_at") or 0.0) > now + 60.0
            ):
                ACCESS_TOKEN = str(cached.get("access_token") or "").strip()
                TOKEN_EXPIRE_TIME = float(cached.get("expires_at") or 0.0)
                log_to_file(
                    "🔐 [AUTH] 다른 작업에서 갱신된 KIS AccessToken 재사용"
                    " | 중복 재발급 생략"
                )
                return ACCESS_TOKEN

            # Do not let the ordinary disk-restore path put the rejected token
            # straight back into memory after a failed refresh.
            try:
                if os.path.exists(cache_path):
                    os.remove(cache_path)
            except OSError as cache_exc:
                log_to_file(
                    "⚠️ [AUTH] 만료 AccessToken 캐시 삭제 실패"
                    f" | {type(cache_exc).__name__}"
                )
            ACCESS_TOKEN = ""
            TOKEN_EXPIRE_TIME = 0.0
            log_to_file(
                "♻️ [AUTH] KIS EGW00123 확인 — 기존 AccessToken 폐기 후 강제 재발급"
            )

        url = f"{base_url}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": app_key,
            "appsecret": app_secret,
        }

        try:
            res = kis_request("POST", url, json=body, timeout=5)
            if res.status_code == 200 and res.text.strip():
                res_json = res.json()
                token_value = str(res_json.get("access_token") or "").strip()
                try:
                    expires_in = float(res_json.get("expires_in", 86400) or 86400)
                except (TypeError, ValueError, OverflowError):
                    expires_in = 86400.0
                if not token_value:
                    raise ValueError("KIS token response did not include access_token")
                if not math.isfinite(expires_in) or expires_in <= 0:
                    expires_in = 86400.0
                expires_at = time.time() + expires_in
                ACCESS_TOKEN = token_value
                TOKEN_EXPIRE_TIME = expires_at
                KIS_TOKEN_RETRY_AFTER = 0.0
                KIS_TOKEN_LAST_ERROR = ""
                try:
                    cache_path = kis_access_token_cache_path(
                        SYS_DIR, base_url, app_key, app_secret
                    )
                    save_kis_cached_access_token(
                        cache_path,
                        base_url,
                        app_key,
                        app_secret,
                        ACCESS_TOKEN,
                        TOKEN_EXPIRE_TIME,
                    )
                    log_to_file(
                        "💾 [AUTH] KIS AccessToken 안전 저장 완료"
                        " | 저장 위치=.kis_auth/ (파일 권한 0600)"
                    )
                except Exception as cache_exc:
                    # Token use remains available in this process; a failed disk
                    # write is visible because restart persistence would be lost.
                    log_to_file(
                        "⚠️ [AUTH] KIS AccessToken 파일 저장 실패"
                        f" | {type(cache_exc).__name__}"
                    )
                log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
                return ACCESS_TOKEN

            diagnostic, retry_after_seconds = describe_kis_http_error(
                res,
                secrets=(app_key, app_secret, ACCESS_TOKEN),
            )
            KIS_TOKEN_LAST_ERROR = diagnostic or f"HTTP {res.status_code}"
            cooldown_seconds = max(
                float(KIS_TOKEN_COOLDOWN_SEC),
                float(retry_after_seconds or 0.0),
            )
            KIS_TOKEN_RETRY_AFTER = time.time() + cooldown_seconds
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"⚠️ [AUTH] AccessToken 발급 실패: {KIS_TOKEN_LAST_ERROR} "
                    f"→ {int(cooldown_seconds)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        except Exception as e:
            error_text = f"{type(e).__name__}: {str(e)[:180]}"
            for secret in (app_key, app_secret, ACCESS_TOKEN):
                if secret:
                    error_text = error_text.replace(secret, "[REDACTED]")
            KIS_TOKEN_LAST_ERROR = error_text
            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"❌ [AUTH] AccessToken 발급 예외: {KIS_TOKEN_LAST_ERROR} "
                    f"→ {int(KIS_TOKEN_COOLDOWN_SEC)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        return None

def build_headers(tr_id):
    tok = get_access_token()
    if not tok:
        return None
    return {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": tr_id,
        "custtype": "P",
    }

def _safe_float(v, default=0.0):
    if v is None:
        return default
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s else default
    except (ValueError, TypeError):
        return default

def _safe_int(v, default=0):
    try:
        return int(_safe_float(v, default))
    except (ValueError, TypeError):
        return default

def fetch_kor_bid_ask(ticker):
    """국내주식 매수1·매도1 호가. (bid, ask). 실패 시 (0, 0)."""
    ticker = str(ticker or "").strip()
    if not ticker:
        return 0.0, 0.0
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
    headers = build_headers("FHKST01010200")
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
    }
    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ [BIDASK][KOR] 호가 조회 실패 {ticker}: {res.get('msg1')}")
            return 0.0, 0.0
        o = res.get("output1") or res.get("output") or {}
        bid = float(o.get("bidp1", 0) or 0)
        ask = float(o.get("askp1", 0) or 0)
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK][KOR] {ticker} 호가 조회 예외: {e}")
        return 0.0, 0.0

def parse_usa_daytime_ws_quote(message):
    """Parse one KIS HDFSASP0 U.S. daytime order-book message."""
    try:
        text = message.decode("utf-8", errors="replace") if isinstance(message, bytes) else str(message or "")
        parts = text.split("|", 3)
        if len(parts) < 4 or parts[1].strip() != "HDFSASP0":
            return None
        values = parts[3].split("^")
        # KIS HDFSASP0 fields: RSYM, SYMB, ZDIV, XYMD, XHMS, KYMD,
        # KHMS, BVOL, AVOL, BDVL, ADVL, PBID1, PASK1, ...
        if len(values) < 13:
            return None
        ticker = str(values[1] or "").upper().strip()
        bid = float(str(values[11] or "0").replace(",", "").strip() or 0)
        ask = float(str(values[12] or "0").replace(",", "").strip() or 0)
        exchange_key = str(values[0] or "").strip().upper()
        if ticker not in {"SOXL", "SOXS"} or not (bid > 0 and ask > bid):
            return None
        if not exchange_key.startswith("RBAA"):
            return None
        return {"ticker": ticker, "bid": bid, "ask": ask, "exchange": "BAA"}
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def get_usa_daytime_bid_ask(ticker, max_age_sec=12.0):
    """Return only a fresh HDFSASP0 daytime BBO; never substitute a stale quote."""
    ticker = str(ticker or "").upper().strip()
    quote = (USA_LIVE_QUOTE or {}).get(f"_DAY_BIDASK_{ticker}") or {}
    try:
        bid = float(quote.get("bid") or 0)
        ask = float(quote.get("ask") or 0)
        received_at = float(quote.get("received_at") or 0)
        age = max(0.0, time.time() - received_at) if received_at > 0 else float("inf")
    except (TypeError, ValueError, OverflowError):
        bid, ask, age = 0.0, 0.0, float("inf")
    if age > max(0.0, float(max_age_sec)) or not (bid > 0 and ask > bid):
        log_event_keepalive(
            f"USA_DAYTIME_WS_QUOTE_STALE_{ticker}",
            f"⛔ [USA DAYTIME WS] {ticker} 실시간 1호가 미확인/만료 "
            f"| age={age:.1f}s | bid1={bid:.4f} ask1={ask:.4f} "
            "| REST 정규장 호가/마지막 체결가 대체 금지",
            interval_sec=15,
        )
        return 0.0, 0.0
    return bid, ask


def _usa_daytime_quote_stream_active(now_kst=None):
    from usa_market_time import is_usa_daytime_handoff_kst
    try:
        now_kst = _as_kst_datetime(now_kst)
        if not is_usa_daytime_handoff_kst(now_kst):
            return False
        if not is_market_selected("USA"):
            return False
        market_day = is_trading_day(mode="USA", now_kst=now_kst)
        return bool(market_day[0] if isinstance(market_day, tuple) else market_day)
    except Exception:
        return False


def _usa_daytime_quote_stream_loop():
    """Maintain the KIS HDFSASP0 stream for SOXL/SOXS during the 10:00~11:00 ST handoff."""
    state = LIVE_CONFIG.setdefault("_USA_DAYTIME_WS_STATE", {})
    state.update({"running": True, "connected": False, "last_error": ""})
    while True:
        if not _usa_daytime_quote_stream_active():
            time.sleep(5)
            continue
        try:
            import websocket
        except Exception as exc:
            state.update({"connected": False, "last_error": "WEBSOCKET_CLIENT_MISSING"})
            log_event_keepalive(
                "USA_DAYTIME_WS_DEPENDENCY_MISSING",
                f"🛑 [USA DAYTIME WS] websocket-client 설치 필요 — 자동주문은 호가 미확인으로 차단 | {type(exc).__name__}",
                interval_sec=300,
            )
            time.sleep(30)
            continue

        try:
            base_url = str(CONFIG.get("URL_BASE") or "").strip().lower()
            app_key = str(CONFIG.get("APP_KEY") or "").strip()
            app_secret = str(CONFIG.get("APP_SECRET") or "").strip()
            if not (base_url and app_key and app_secret):
                raise RuntimeError("KIS websocket authentication settings are incomplete")
            approval_response = requests.post(
                f"{CONFIG['URL_BASE'].rstrip('/')}/oauth2/Approval",
                headers={"content-type": "application/json"},
                json={
                    "grant_type": "client_credentials",
                    "appkey": app_key,
                    "secretkey": app_secret,
                },
                timeout=6,
            )
            approval_response.raise_for_status()
            approval_key = str(approval_response.json().get("approval_key") or "").strip()
            if not approval_key:
                raise RuntimeError("KIS websocket approval response did not include approval_key")

            ws_port = "31000" if "openapivts" in base_url else "21000"
            ws_url = f"ws://ops.koreainvestment.com:{ws_port}/tryitout"

            def _on_open(ws):
                state.update({"connected": True, "connected_at": time.time(), "last_error": ""})
                for symbol in ("SOXL", "SOXS"):
                    subscription = {
                        "header": {
                            "approval_key": approval_key,
                            "custtype": "P",
                            "tr_type": "1",
                            "content-type": "utf-8",
                        },
                        "body": {"input": {"tr_id": "HDFSASP0", "tr_key": f"RBAA{symbol}"}},
                    }
                    ws.send(json.dumps(subscription))
                log_to_file(
                    "📡 [USA DAYTIME WS] KIS 미국주간 실시간 호가 구독 요청 "
                    "| tr_id=HDFSASP0 | exchange=BAA | symbols=SOXL,SOXS"
                )

                def _close_after_handoff():
                    while _usa_daytime_quote_stream_active():
                        time.sleep(2)
                    try:
                        ws.close()
                    except Exception:
                        pass
                threading.Thread(
                    target=_close_after_handoff,
                    name="USADaytimeQuoteCloseGuard",
                    daemon=True,
                ).start()

            def _on_message(ws, message):
                parsed = parse_usa_daytime_ws_quote(message)
                if parsed:
                    received_at = time.time()
                    quote = dict(parsed, received_at=received_at, source="KIS_WS_HDFSASP0")
                    USA_LIVE_QUOTE[f"_DAY_BIDASK_{parsed['ticker']}"] = quote
                    state["last_message_at"] = received_at
                    state["last_symbol"] = parsed["ticker"]
                    log_event_keepalive(
                        f"USA_DAYTIME_WS_QUOTE_{parsed['ticker']}",
                        f"✅ [USA DAYTIME WS] {parsed['ticker']} BAA 실시간 호가 "
                        f"| bid1=${parsed['bid']:.4f} ask1=${parsed['ask']:.4f} "
                        f"| source=HDFSASP0 | age=0s",
                        interval_sec=20,
                    )
                    return
                try:
                    system_message = json.loads(
                        message.decode("utf-8", errors="replace")
                        if isinstance(message, bytes) else str(message)
                    )
                    header = system_message.get("header") or {}
                    if str(header.get("tr_id") or "").upper() == "PINGPONG":
                        ws.send(message, opcode=websocket.ABNF.OPCODE_PING)
                        return
                    body = system_message.get("body") or {}
                    if str(body.get("rt_cd") or "") not in {"", "0"}:
                        state["last_error"] = str(body.get("msg1") or "KIS_WS_SUBSCRIPTION_ERROR")[:160]
                        log_event_keepalive(
                            "USA_DAYTIME_WS_SUBSCRIPTION_ERROR",
                            f"⚠️ [USA DAYTIME WS] KIS 호가 구독 응답 오류 | {state['last_error']}",
                            interval_sec=60,
                        )
                except Exception:
                    pass

            def _on_error(_ws, error):
                state.update({"connected": False, "last_error": f"{type(error).__name__}: {error}"[:160]})
                log_event_keepalive(
                    "USA_DAYTIME_WS_CONNECTION_ERROR",
                    f"⚠️ [USA DAYTIME WS] 연결 오류 | {type(error).__name__}: {error}",
                    interval_sec=30,
                )

            def _on_close(_ws, status_code, close_message):
                state["connected"] = False
                log_to_file(
                    f"ℹ️ [USA DAYTIME WS] 연결 종료 | code={status_code} | {str(close_message or '')[:100]}"
                )

            state.update({"approval_ready": True, "last_error": "", "ws_url": ws_url})
            ws_app = websocket.WebSocketApp(
                ws_url,
                on_open=_on_open,
                on_message=_on_message,
                on_error=_on_error,
                on_close=_on_close,
            )
            ws_app.run_forever(ping_interval=20, ping_timeout=10)
        except Exception as exc:
            state.update({"connected": False, "last_error": f"{type(exc).__name__}: {exc}"[:160]})
            log_event_keepalive(
                "USA_DAYTIME_WS_START_ERROR",
                f"⚠️ [USA DAYTIME WS] 연결/인증 실패 | {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
        state["connected"] = False
        time.sleep(5 if _usa_daytime_quote_stream_active() else 15)


def start_usa_daytime_quote_stream():
    """Start the guarded KIS daytime quote stream worker once per server process."""
    global USA_DAYTIME_WS_THREAD
    state = LIVE_CONFIG.setdefault("_USA_DAYTIME_WS_STATE", {})
    current = USA_DAYTIME_WS_THREAD
    if current is not None and current.is_alive():
        return current
    worker = threading.Thread(
        target=_usa_daytime_quote_stream_loop,
        name="USADaytimeQuoteStream",
        daemon=True,
    )
    USA_DAYTIME_WS_THREAD = worker
    state.update({"running": True, "thread_name": "USADaytimeQuoteStream"})
    worker.start()
    log_to_file(
        "🧵 [USA DAYTIME WS] 실시간 호가 감시 스레드 시작 "
        "| KST 평일 10:00~11:00 표준시만 구독 | AUTO 주문과 독립"
    )
    return worker


def fetch_usa_bid_ask(ticker):
    """Return U.S. best bid/ask; use HDFSASP0 BAA stream during the KIS-only handoff."""
    ticker = str(ticker).upper().strip()
    if not ticker:
        return 0.0, 0.0
    from usa_market_time import is_usa_daytime_handoff_kst
    if is_usa_daytime_handoff_kst(_as_kst_datetime()):
        return get_usa_daytime_bid_ask(ticker)

    # inquire-asking-price는 정규 거래소 코드(NYS/NAS/AMS)를 사용한다.
    # 주간거래 전용 코드(BAY/BAQ/BAA)는 price/candle API용이므로 여기서 사용하지 않는다.
    _ticker_exchange = _usa_exchange_for_ticker(ticker)
    excd = {"NYSE": "NYS", "NASD": "NAS", "AMEX": "AMS"}.get(_ticker_exchange)
    if not excd:
        log_to_file(
            f"❌ [BIDASK] 거래소 코드 확인 실패 {ticker} | listing={_ticker_exchange}"
        )
        return 0.0, 0.0

    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/inquire-asking-price"
    # KIS 공식 TR_ID: 해외주식 현재가 1호가.
    headers = build_headers("HHDFS76200100")
    params = {"AUTH": "", "EXCD": excd, "SYMB": ticker}

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(
                f"❌ [BIDASK] 호가 조회 실패 {ticker}: "
                f"rt_cd={res.get('rt_cd')} msg={res.get('msg1')} EXCD={excd}"
            )
            return 0.0, 0.0

        # KIS inquire-asking-price의 1~10호가는 output2에 pbid1/pask1로 제공된다.
        levels = res.get("output2") or {}
        if isinstance(levels, list):
            levels = levels[0] if levels and isinstance(levels[0], dict) else {}
        if not isinstance(levels, dict):
            levels = {}
        try:
            bid = float(str(levels.get("pbid1") or "0").replace(",", "").strip() or 0)
            ask = float(str(levels.get("pask1") or "0").replace(",", "").strip() or 0)
        except (TypeError, ValueError):
            bid, ask = 0.0, 0.0

        if not (bid > 0 and ask > bid):
            log_to_file(
                f"⚠️ [BIDASK] 유효한 1호가 없음 {ticker} | EXCD={excd} "
                f"| output2_fields={','.join(levels.keys()) or '-'} "
                f"| bid1={bid:.4f} ask1={ask:.4f}"
            )
            return 0.0, 0.0
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK] {ticker} 호가 조회 예외: {e} | EXCD={excd}")
        return 0.0, 0.0

def _format_usa_gap_data_context():
    """Show the last KIS sample as stale context, never as a live GAP quote."""
    now_kst = _as_kst_datetime()
    state_map = LIVE_CONFIG.get("_EMA520_CROSS_STATE") or {}
    usa_state = state_map.get("USA") if isinstance(state_map, dict) else {}
    usa_state = usa_state if isinstance(usa_state, dict) else {}
    bar_key = str(usa_state.get("last_bar_key") or "").strip()
    if bar_key:
        try:
            digits = re.sub(r"\D", "", bar_key)[:12]
            bar_ny = datetime.strptime(digits, "%Y%m%d%H%M").replace(tzinfo=ZoneInfo("America/New_York"))
            bar_kst = bar_ny.astimezone(ZoneInfo("Asia/Seoul"))
            bar_text = "마지막 완료 KIS 1분봉=NY " + bar_ny.strftime("%Y-%m-%d %H:%M") + " / KST " + bar_kst.strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError, OverflowError):
            bar_text = "마지막 완료 KIS 1분봉=" + bar_key + " (NY 기준 키)"
    else:
        bar_text = "마지막 완료 KIS 1분봉=확인 가능한 기록 없음"
    quote = USA_LIVE_QUOTE.get(USA_LEV) or {}
    try:
        quote_price = float(quote.get("price") or 0.0)
        quote_ts = float(quote.get("ts") or 0.0)
    except (TypeError, ValueError):
        quote_price, quote_ts = 0.0, 0.0
    if quote_price > 0 and quote_ts > 0:
        quote_kst = datetime.fromtimestamp(quote_ts, tz=ZoneInfo("Asia/Seoul"))
        age_minutes = max(0.0, (now_kst.timestamp() - quote_ts) / 60.0)
        quote_text = (
            "마지막 KIS 조회가=$" + format(quote_price, ",.4f")
            + " | 조회=" + quote_kst.strftime("%H:%M:%S") + " KST"
            + " | 경과=" + format(age_minutes, ".1f") + "분 (실시간 아님)"
        )
    else:
        quote_text = "마지막 KIS 조회가=미확인"
    return bar_text + " | " + quote_text

def _usa_exchange_for_ticker(ticker):
    """Return the KIS overseas exchange code saved from the account ledger."""
    ticker = str(ticker or "").upper().strip()
    exchange_map = LIVE_CONFIG.get("_USA_TICKER_EXCHANGE_MAP") or {}
    exchange = str(exchange_map.get(ticker) or "").upper().strip()
    if exchange in ("NASD", "NYSE", "AMEX"):
        return exchange
    return "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

def _usa_kis_quote_exchange_code(ticker, session):
    """Resolve the quote API EXCD from the same ETF/session route map as candles."""
    routes = _usa_kis_exchange_routes_for_symbol(
        ticker, session, now_ts=time.time()
    )
    if routes:
        return routes[0]
    listing = _usa_exchange_for_ticker(ticker)
    if str(session or "").upper().strip() == "DAY":
        return {"NASD": "BAQ", "NYSE": "BAY", "AMEX": "BAA"}.get(listing, "")
    return {"NASD": "NAS", "NYSE": "NYS", "AMEX": "AMS"}.get(listing, "")

def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()
    if mode == "USA" and ticker_clean.isdigit():
        return 0.0

    usa_session = get_usa_session() if mode == "USA" else ""
    if mode == "USA" and usa_session == "GAP":
        log_event_keepalive(
            "USA_GAP_QUOTE_UNAVAILABLE_" + ticker_clean,
            "🕒 [USA GAP QUOTE] " + ticker_clean
            + " | GAP 구간에는 새 KIS 실시간가를 조회하지 않음"
            + " | " + _format_usa_gap_data_context(),
            interval_sec=300,
        )
        return 0.0

    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker_clean}
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"

        # Current-price quotes use the same per-ETF exchange/session routing
        # as the completed-candle collectors: BAQ/BAY/BAA during DAY and
        # NAS/NYS/AMS during PREMARKET/REGULAR/AFTER.
        excd = _usa_kis_quote_exchange_code(ticker_clean, usa_session)
        if not excd:
            log_event_keepalive(
                "USA_QUOTE_ROUTE_UNCONFIGURED_" + ticker_clean,
                "⚠️ [USA QUOTE] " + ticker_clean
                + " | " + usa_session + " 거래소 시세 경로 미설정 — 이전 경로 미사용",
                interval_sec=300,
            )
            return 0.0
        params = {"AUTH": "", "EXCD": excd, "SYMB": ticker_clean}

        # Data-thread polls every 2s, but multiple consumers may ask the same
        # ticker within one cycle. Reuse a very fresh quote to avoid duplicate REST calls.
        cache_key = (ticker_clean, excd)
        cached_quote = USA_LIVE_QUOTE.get(f"_QUOTE_CACHE_{cache_key}")
        cache_ttl = 0.8 if ticker_clean in (USA_LEV, USA_INV) else 1.0
        if isinstance(cached_quote, dict):
            cache_age = time.time() - float(cached_quote.get("ts", 0.0) or 0.0)
            if 0.0 <= cache_age <= cache_ttl and float(cached_quote.get("price", 0.0) or 0.0) > 0:
                # Keep the latest quote timestamp fresh for the observation-only early-warning loop.
                USA_LIVE_QUOTE[ticker_clean] = {
                    "price": float(cached_quote["price"]),
                    "tvol": cached_quote.get("tvol"),
                    "prior_close": cached_quote.get("prior_close"),
                    "day_change_pct": cached_quote.get("day_change_pct"),
                    "day_change_source": cached_quote.get("day_change_source"),
                    "ts": time.time(),
                }
                return float(cached_quote["price"])

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") == "0":
            out = res.get("output", {})
            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")
            if raw_val is not None:
                clean_val = str(raw_val).replace(",", "").strip()
                if clean_val:
                    price_value = float(clean_val)

                    # KIS 해외주식 현재가(HHDFS00000300)는 tvol=당일 누적거래량을 제공한다.
                    # 매 분 조회한 누적값의 차이로 1분 거래량을 복원한다.
                    if mode == "USA":
                        raw_tvol = out.get("tvol")
                        try:
                            tvol = float(str(raw_tvol).replace(",", "").strip()) if raw_tvol is not None else None
                        except Exception:
                            tvol = None
                        # KIS overseas quote: base=prior close, rate=daily change percentage.
                        # Prefer the API's daily rate; calculate from last/base only as fallback.
                        prior_close = 0.0
                        try:
                            prior_close = float(
                                str(out.get("base") or "").replace(",", "").strip() or 0.0
                            )
                        except (TypeError, ValueError):
                            prior_close = 0.0
                        day_change_pct = None
                        day_change_source = ""
                        raw_day_rate = out.get("rate")
                        if raw_day_rate not in (None, ""):
                            try:
                                day_change_pct = float(
                                    str(raw_day_rate).replace(",", "").replace("%", "").strip()
                                )
                                day_change_source = "KIS rate"
                            except (TypeError, ValueError):
                                day_change_pct = None
                        if day_change_pct is None and prior_close > 0:
                            day_change_pct = ((price_value / prior_close) - 1.0) * 100.0
                            day_change_source = "last/base 계산"
                        quote_ts = time.time()
                        USA_LIVE_QUOTE[ticker_clean] = {
                            "price": price_value,
                            "tvol": tvol,
                            "prior_close": prior_close if prior_close > 0 else None,
                            "day_change_pct": day_change_pct,
                            "day_change_source": day_change_source,
                            "ts": quote_ts,
                        }
                        USA_LIVE_QUOTE[f"_QUOTE_CACHE_{(ticker_clean, excd)}"] = {
                            "price": price_value,
                            "tvol": tvol,
                            "prior_close": prior_close if prior_close > 0 else None,
                            "day_change_pct": day_change_pct,
                            "day_change_source": day_change_source,
                            "ts": quote_ts,
                            "excd": excd,
                        }

                    return price_value
    except Exception as e:
        log_to_file(f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")
    return 0.0

def _second_thursday(year, month):
    first_day = datetime(int(year), int(month), 1)
    offset = (3 - first_day.weekday()) % 7
    return first_day + timedelta(days=offset + 7)

def kospi200_front_fut_codes(now_kst=None):
    """Return dynamically calculated KOSPI200 front-quarter contract codes."""
    now = _as_kst_datetime(now_kst)
    codes = []
    for add_months in range(0, 25):
        total_month = now.month + add_months
        year = now.year + (total_month - 1) // 12
        month = (total_month - 1) % 12 + 1
        if month not in (3, 6, 9, 12):
            continue
        expiry = _second_thursday(year, month)
        if expiry.date() < now.date():
            continue
        if year <= 2025:
            legacy_letters = {2024: "V", 2025: "W"}
            letter = legacy_letters.get(year)
            if not letter:
                continue
            code = f"101{letter}{month:02d}"
        else:
            # KIS current contract format: A01 + last year digit + quarter month.
            code = f"A01{year % 10}{month:02d}"
        if code not in codes:
            codes.append(code)
        if len(codes) >= 3:
            break
    if codes:
        log_event_keepalive(
            "K200F_FRONT_CODES",
            f"✅ [K200F CODE] 자동 만기 탐색: {codes}",
            interval_sec=3600,
        )
    else:
        log_event_keepalive(
            "K200F_FRONT_CODES_UNAVAILABLE",
            "⚠️ [K200F CODE] 유효한 분기월물 계산 실패 — 고정 종목코드 사용 안 함",
            interval_sec=1800,
        )
    return codes

def _is_kor_business_date(date_value):
    if date_value.weekday() >= 5:
        return False
    return date_value.strftime("%Y-%m-%d") not in KOR_HOLIDAYS

def _previous_k200_night_session_date(ref_date):
    """Find the last KOSPI200 night session that had a valid cash-market date on both sides."""
    # KRX applies night-session holidays based on the session START date.
    # Therefore Friday 18:00 -> Saturday 06:00 is valid; Saturday itself
    # being a non-business day must not make us skip Friday night's data.
    candidate = ref_date - timedelta(days=1)
    for _ in range(15):
        if _is_kor_business_date(candidate):
            return candidate
        candidate -= timedelta(days=1)
    return None

def _fetch_k200_night_summary(code, ref_dt):
    """Get the last completed CM night-futures minute and its prior regular settlement."""
    try:
        base = CONFIG.get("URL_BASE")
        headers = build_headers("FHKIF03020200")
        if not base or not headers:
            return None

        query_date = _previous_k200_night_session_date(ref_dt.date())
        if query_date is None:
            return None
        time_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-time-fuopchartprice"
        time_params = {
            "FID_COND_MRKT_DIV_CODE": "CM",
            "FID_INPUT_ISCD": str(code),
            "FID_HOUR_CLS_CODE": "60",
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
            "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": "300000",
        }
        response = kis_request(
            "GET", time_url, headers=headers, params=time_params, timeout=6
        )
        data = response.json()
        rows = data.get("output2") or [] if str(data.get("rt_cd") or "") == "0" else []
        valid = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            price = _safe_float(row.get("futs_prpr"))
            if price <= 0:
                continue
            row_date = str(row.get("stck_bsop_date") or query_date.strftime("%Y%m%d"))
            row_time = str(row.get("stck_cntg_hour") or "")
            time_key = int(row_time) if len(row_time) == 6 and row_time.isdigit() else -1
            prev_close = _safe_float(row.get("futs_prdy_clpr"))
            valid.append((row_date, time_key, row_time, price, prev_close))
        if not valid:
            return None
        valid.sort(key=lambda item: (item[0], item[1]))
        _, _, last_time, night_close, row_prev_close = valid[-1]
        prev_close = row_prev_close if row_prev_close > 0 else 0.0

        # The F-session daily chart gives the prior regular settlement where available.
        daily_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-daily-fuopchartprice"
        daily_params = {
            "FID_COND_MRKT_DIV_CODE": "F",
            "FID_INPUT_ISCD": str(code),
            "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
            "FID_INPUT_DATE_2": query_date.strftime("%Y%m%d"),
            "FID_PERIOD_DIV_CODE": "D",
        }
        try:
            daily_response = kis_request(
                "GET", daily_url,
                headers=build_headers("FHKIF03020100"),
                params=daily_params, timeout=6,
            )
            daily_data = daily_response.json()
            daily_rows = (
                daily_data.get("output2") or []
                if str(daily_data.get("rt_cd") or "") == "0" else []
            )
            daily_valid = []
            for row in daily_rows if isinstance(daily_rows, list) else []:
                if not isinstance(row, dict):
                    continue
                daily_price = _safe_float(row.get("futs_prpr"))
                if daily_price > 0:
                    daily_valid.append((
                        str(row.get("stck_bsop_date") or ""), daily_price
                    ))
            if daily_valid:
                daily_valid.sort(key=lambda item: item[0])
                daily_date, prev_close = daily_valid[-1]
                log_event_keepalive(
                    "K200F_PREV_DAILY",
                    f"🔎 [K200F PREV] {code} 기준일={daily_date} 정규장 종가={prev_close:.2f}",
                    interval_sec=3600,
                )
        except Exception as daily_error:
            log_event_keepalive(
                "K200F_PREV_DAILY_ERROR",
                f"⚠️ [K200F PREV] 일봉 기준가 보정 실패: {type(daily_error).__name__}: {daily_error}",
                interval_sec=1800,
            )

        if prev_close <= 0:
            quote_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-price"
            quote_response = kis_request(
                "GET", quote_url,
                headers=build_headers("FHMIF10000000"),
                params={
                    "FID_COND_MRKT_DIV_CODE": "F",
                    "FID_INPUT_ISCD": str(code),
                },
                timeout=6,
            )
            quote_data = quote_response.json()
            quote_out = quote_data.get("output1")
            quote_out = quote_out if isinstance(quote_out, dict) else {}
            prev_close = _safe_float(quote_out.get("futs_prdy_clpr"))

        pt = night_close - prev_close if prev_close > 0 else 0.0
        pct = (pt / prev_close * 100.0) if prev_close > 0 else None
        result = {
            "price": night_close,
            "prev": prev_close,
            "pt": pt,
            "pct": pct,
            "time": last_time,
            "date": query_date.strftime("%Y%m%d"),
            "code": str(code),
        }
        log_event_keepalive(
            "K200F_NIGHT_CLOSE",
            f"🌙 [K200F NIGHT] {code} 야간마감={night_close:.2f} "
            f"기준가={prev_close:.2f} 변화={pt:+.2f}pt "
            f"({pct:+.2f}%)" if pct is not None else
            f"🌙 [K200F NIGHT] {code} 야간마감={night_close:.2f} 기준가 확인 대기",
            interval_sec=300,
        )
        return result
    except Exception as exc:
        log_event_keepalive(
            "K200F_NIGHT_QUERY_ERROR",
            f"⚠️ [K200F NIGHT] 조회 실패: {type(exc).__name__}: {exc}",
            interval_sec=900,
        )
        return None

def fetch_k200_futures_quote(now_kst=None):
    """Fetch context-only KOSPI200 futures: last night close, then 08:45 pre-open F quote."""
    now = _as_kst_datetime(now_kst)
    hhmm = now.hour * 100 + now.minute
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return None
    if not (800 <= hhmm < 900):
        return None

    with K200F_PREOPEN_LOCK:
        codes = kospi200_front_fut_codes(now)
        if not codes:
            return None

        cache = LIVE_CONFIG.get("_KOR_K200F_NIGHT_SUMMARY_CACHE")
        if not isinstance(cache, dict) or cache.get("session_date") != now.strftime("%Y-%m-%d"):
            cache = {"session_date": now.strftime("%Y-%m-%d"), "by_code": {}}
        by_code = cache.get("by_code") or {}
        attempted_at = cache.get("attempted_at") or {}
        night_summary = None
        selected_code = ""
        for code in codes:
            candidate = by_code.get(code)
            if not isinstance(candidate, dict):
                last_attempt = _safe_float(attempted_at.get(code))
                if time.time() - last_attempt >= 60.0:
                    attempted_at[code] = time.time()
                    candidate = _fetch_k200_night_summary(code, now)
                    if candidate:
                        by_code[code] = dict(candidate)
            if isinstance(candidate, dict) and _safe_float(candidate.get("price")) > 0:
                night_summary = dict(candidate)
                selected_code = code
                break
        cache["by_code"] = by_code
        cache["attempted_at"] = attempted_at
        LIVE_CONFIG["_KOR_K200F_NIGHT_SUMMARY_CACHE"] = cache

        # Before 08:45 the cash-index futures day session has not opened.
        if hhmm < 845:
            if not night_summary:
                return None
            return {
                "price": _safe_float(night_summary.get("price")),
                "prev": _safe_float(night_summary.get("prev")),
                "pt": _safe_float(night_summary.get("pt")),
                "pct": night_summary.get("pct"),
                "night_close": _safe_float(night_summary.get("price")),
                "night_pct": night_summary.get("pct"),
                "code": selected_code,
                "session": "NIGHT_CLOSE",
                "market_div": "CM",
                "quote_time": night_summary.get("time"),
                "quote_date": night_summary.get("date"),
            }

        # From 08:45 to 09:00, read the live F-session futures quote.
        base = CONFIG.get("URL_BASE")
        url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-price"
        headers = build_headers("FHMIF10000000")
        if not headers:
            return None
        for code in codes:
            try:
                response = kis_request(
                    "GET", url,
                    headers=headers,
                    params={
                        "FID_COND_MRKT_DIV_CODE": "F",
                        "FID_INPUT_ISCD": code,
                    },
                    timeout=6,
                )
                data = response.json()
                if str(data.get("rt_cd") or "") != "0":
                    continue
                out = data.get("output1")
                if not isinstance(out, dict):
                    continue
                price = _safe_float(out.get("futs_prpr") or out.get("prpr"))
                prev = _safe_float(out.get("futs_prdy_clpr") or out.get("prdy_clpr"))
                pt = _safe_float(out.get("futs_prdy_vrss"))
                pct = _safe_float(out.get("futs_prdy_ctrt"))
                if price <= 0:
                    continue
                if prev > 0:
                    if abs(pt) < 1e-12:
                        pt = price - prev
                    if abs(pct) < 1e-12:
                        pct = (price / prev - 1.0) * 100.0
                return {
                    "price": price,
                    "prev": prev,
                    "pt": pt,
                    "pct": pct if prev > 0 else None,
                    "night_close": _safe_float(night_summary.get("price")) if night_summary else None,
                    "night_pct": night_summary.get("pct") if night_summary else None,
                    "code": code,
                    "session": "PREOPEN_F",
                    "market_div": "F",
                }
            except Exception as exc:
                log_event_keepalive(
                    "K200F_PREOPEN_F_QUOTE_ERROR",
                    f"⚠️ [K200F PREOPEN] {code} 주간선물 조회 실패: {type(exc).__name__}: {exc}",
                    interval_sec=900,
                )
        if night_summary:
            return {
                "price": _safe_float(night_summary.get("price")),
                "prev": _safe_float(night_summary.get("prev")),
                "pt": _safe_float(night_summary.get("pt")),
                "pct": night_summary.get("pct"),
                "night_close": _safe_float(night_summary.get("price")),
                "night_pct": night_summary.get("pct"),
                "code": selected_code,
                "session": "NIGHT_CLOSE_FALLBACK",
                "market_div": "CM",
            }
        return None

def _kor_preopen_futures_window_change(history, minutes, latest_ts):
    samples = [
        item for item in (history or [])
        if isinstance(item, dict) and item.get("market_div") == "F"
    ]
    if len(samples) < 2:
        return None
    latest = samples[-1]
    latest_price = _safe_float(latest.get("price"))
    target_ts = float(latest_ts) - float(minutes) * 60.0
    base = None
    for item in reversed(samples[:-1]):
        stamp = _safe_float(item.get("ts"))
        if stamp <= target_ts:
            base = item
            break
    if not base:
        return None
    base_ts = _safe_float(base.get("ts"))
    base_price = _safe_float(base.get("price"))
    if (
        latest_price <= 0 or base_price <= 0
        or target_ts - base_ts > max(120.0, float(minutes) * 60.0 * 0.25)
        or latest_ts - base_ts < float(minutes) * 60.0 * 0.75
    ):
        return None
    return round((latest_price / base_price - 1.0) * 100.0, 4)

def collect_kor_premarket_futures_snapshot(now_kst=None):
    """Sample the overnight K200F close once, then the 08:45-08:59 F quote every 45s."""
    now = _as_kst_datetime(now_kst)
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return None
    hhmm = now.hour * 100 + now.minute
    if not (800 <= hhmm < 900):
        return None

    session_date = now.strftime("%Y-%m-%d")
    now_ts = time.time()
    last_date = str(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_DATE") or "")
    last_ts = _safe_float(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_LAST_POLL_TS"))
    history = LIVE_CONFIG.get("_KOR_K200F_PREOPEN_HISTORY")
    history = history if isinstance(history, list) else []
    if last_date != session_date:
        history = []
        LIVE_CONFIG["_KOR_K200F_PREOPEN_HISTORY"] = history
        LIVE_CONFIG["_KOR_K200F_PREOPEN_DATE"] = session_date
        LIVE_CONFIG["_KOR_K200F_PREOPEN_LAST_POLL_TS"] = 0.0
        last_ts = 0.0

    latest_night = next(
        (
            item for item in reversed(history)
            if isinstance(item, dict) and item.get("session") == "NIGHT_CLOSE"
        ),
        None,
    )
    if hhmm < 845 and latest_night:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or latest_night)
    if hhmm >= 845 and now_ts - last_ts < 45.0:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or {}) or None

    LIVE_CONFIG["_KOR_K200F_PREOPEN_LAST_POLL_TS"] = now_ts
    quote = fetch_k200_futures_quote(now)
    if not isinstance(quote, dict) or _safe_float(quote.get("price")) <= 0:
        return None

    sample = {
        "ts": now_ts,
        "kst": now.strftime("%Y-%m-%d %H:%M:%S"),
        "session_date": session_date,
        "code": str(quote.get("code") or ""),
        "session": str(quote.get("session") or ""),
        "market_div": str(quote.get("market_div") or ""),
        "price": _safe_float(quote.get("price")),
        "prev": _safe_float(quote.get("prev")),
        "pct": quote.get("pct"),
        "night_close": quote.get("night_close"),
        "night_pct": quote.get("night_pct"),
        "quote_time": quote.get("quote_time"),
        "quote_date": quote.get("quote_date"),
    }
    if sample["session"] == "NIGHT_CLOSE" and latest_night:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or latest_night)

    if history:
        last = history[-1]
        if (
            isinstance(last, dict)
            and last.get("session") == sample["session"]
            and abs(_safe_float(last.get("price")) - sample["price"]) < 1e-12
            and now_ts - _safe_float(last.get("ts")) < 45.0
        ):
            return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or last)

    history.append(sample)
    LIVE_CONFIG["_KOR_K200F_PREOPEN_HISTORY"] = history[-50:]
    f_samples = [item for item in history if item.get("market_div") == "F"]
    latest_f = f_samples[-1] if f_samples else None
    overnight = latest_night or (
        sample if sample.get("session") == "NIGHT_CLOSE" else None
    )
    context = {
        "session_date": session_date,
        "futures_code": str((latest_f or sample).get("code") or ""),
        "futures_session": str((latest_f or sample).get("session") or ""),
        "futures_price": _safe_float((latest_f or sample).get("price")),
        "futures_pct": (
            _safe_float(latest_f.get("pct"))
            if latest_f and latest_f.get("pct") is not None else None
        ),
        "futures_overnight_pct": (
            _safe_float(overnight.get("night_pct", overnight.get("pct")))
            if overnight and overnight.get("night_pct", overnight.get("pct")) is not None else None
        ),
        "futures_preopen_change_5m_pct": _kor_preopen_futures_window_change(history, 5, now_ts),
        "futures_preopen_change_10m_pct": _kor_preopen_futures_window_change(history, 10, now_ts),
        "futures_as_of_kst": str((latest_f or sample).get("kst") or ""),
        "futures_history_count": len(history),
        "futures_contract": str((latest_f or sample).get("code") or ""),
        "futures_market_div": str((latest_f or sample).get("market_div") or ""),
        "futures_quote_date": str((latest_f or sample).get("quote_date") or ""),
    }
    LIVE_CONFIG["_KOR_K200F_PREOPEN_SNAPSHOT"] = context
    log_event_keepalive(
        "KOR_K200F_PREOPEN_SNAPSHOT",
        f"📡 [K200F PREOPEN] {context['futures_contract']} "
        f"| 세션={context['futures_session']} 현재={context['futures_price']:.2f} "
        f"| 주간선물대비={context['futures_pct'] if context['futures_pct'] is not None else 'N/A'}% "
        f"| 야간변화={context['futures_overnight_pct'] if context['futures_overnight_pct'] is not None else 'N/A'}% "
        f"| 5분={context['futures_preopen_change_5m_pct'] if context['futures_preopen_change_5m_pct'] is not None else 'N/A'}% "
        f"| 10분={context['futures_preopen_change_10m_pct'] if context['futures_preopen_change_10m_pct'] is not None else 'N/A'}%",
        interval_sec=45,
    )
    return context


def install_kis_transport_runtime(namespace):
    """Install kis_transport_runtime functions into the shared server namespace."""
    names = (
        "kis_request",
        "_restore_kis_access_token_from_disk",
        "get_access_token",
        "build_headers",
        "_safe_float",
        "_safe_int",
        "fetch_kor_bid_ask",
        "fetch_usa_bid_ask",
        "parse_usa_daytime_ws_quote",
        "get_usa_daytime_bid_ask",
        "_usa_daytime_quote_stream_active",
        "_usa_daytime_quote_stream_loop",
        "start_usa_daytime_quote_stream",
        "_format_usa_gap_data_context",
        "_usa_exchange_for_ticker",
        "_usa_kis_quote_exchange_code",
        "fetch_current_price",
        "_second_thursday",
        "kospi200_front_fut_codes",
        "_is_kor_business_date",
        "_previous_k200_night_session_date",
        "_fetch_k200_night_summary",
        "fetch_k200_futures_quote",
        "_kor_preopen_futures_window_change",
        "collect_kor_premarket_futures_snapshot",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
