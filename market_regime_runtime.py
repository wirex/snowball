"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function
from dual_market_routing import is_market_selected
from kor_flash_crash_guard import evaluate_kor_flash_crash
from swing_structure_trade import (
    STRATEGY_ID as USA_SWING_STRATEGY_ID,
    analyze_usa_swing_trade_structure,
)
from trade_signal_contract import (
    dispatch_trade_event,
    format_strategy_snapshot,
    is_strategy_signal,
    make_strategy_signal,
    make_trade_event,
)

USA_ETF_INPUT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
USA_ETF_DISPLAY_ORDER = ("SOXX", "VIXY", "QQQ", "USO", "IEF", "UUP")
# USA direction and KOR's embedded U.S. context share the six-factor model.
KOR_US_CONTEXT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
KOR_US_CONTEXT_DISPLAY_ORDER = ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP")

# USA official direction and timing use the SOXX structure anchor.
USA_TIMING_CORE_KEYS = ("SOXX",)
USA_TIMING_PRIMARY_KEYS = ("SOXX",)
USA_TIMING_SUPPORT_MAX_STALE_BUCKETS = 0
USA_TIMING_MIN_SCORE = 15.0
USA_TIMING_CONFIRM_BARS = 2

# SOXX is the sole official direction/timing anchor. VIXY is optional diagnostic context.
USA_SWING_SOXX_MAX_BAR_AGE_SEC = 180.0
USA_SWING_VIXY_LIVE_MAX_BAR_AGE_SEC = 180.0
USA_SWING_VIXY_CACHE_MAX_BAR_AGE_SEC = 300.0
USA_SWING_PAIR_MAX_BAR_GAP_SEC = 300.0


def _market_regime_usa_timing_5m_alignment(snapshot, now_ts=None):
    """Build the eligible completed 5m sample bucket from SOXX alone."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    details = {}
    buckets = {}
    invalid = []
    current_ts = _safe_float(now_ts, 0.0) if now_ts is not None else None
    for ticker in USA_TIMING_CORE_KEYS:
        item = snapshot.get(ticker)
        if not isinstance(item, dict):
            details[ticker] = "MISSING"
            invalid.append(f"{ticker}:MISSING")
            continue
        frequency = str(item.get("trend_source_frequency") or "").strip().lower()
        stamp = _safe_float(item.get("trend_source_timestamp"), 0.0)
        if frequency != "5m":
            details[ticker] = f"FREQ={frequency or 'MISSING'}"
            invalid.append(f"{ticker}:FREQ_{frequency or 'MISSING'}")
            continue
        if stamp <= 0.0:
            details[ticker] = "NO_TIMESTAMP"
            invalid.append(f"{ticker}:NO_TIMESTAMP")
            continue
        bucket = int(stamp // 300.0)
        buckets[ticker] = bucket
        completed_at = float((bucket + 1) * 300)
        age_sec = (
            current_ts - completed_at
            if current_ts is not None and current_ts > 0.0 else None
        )
        if age_sec is not None and (age_sec < -30.0 or age_sec > 600.0):
            details[ticker] = f"B{bucket}:AGE={age_sec:.0f}s"
            invalid.append(f"{ticker}:STALE_{age_sec:.0f}s")
        else:
            details[ticker] = (
                f"B{bucket}" if age_sec is None else f"B{bucket}:AGE={age_sec:.0f}s"
            )
    if invalid:
        return {
            "bucket": None, "reason": "INVALID_" + ",".join(invalid),
            "details": details, "buckets": buckets,
        }
    primary_bucket = buckets.get("SOXX")
    if primary_bucket is None:
        return {
            "bucket": None, "reason": "SOXX_5M_BUCKET_MISSING",
            "details": details, "buckets": buckets,
        }
    return {
        "bucket": int(primary_bucket), "reason": "SOXX_5M_READY",
        "details": details, "buckets": buckets,
    }



def _market_regime_usa_timing_5m_bucket(snapshot, now_ts=None):
    """Return the eligible completed 5m bucket, or None when timing bars are not ready."""
    return _market_regime_usa_timing_5m_alignment(
        snapshot, now_ts=now_ts
    ).get("bucket")


def _market_regime_mode_selected(mode):
    """Honor explicit sheet/Telegram market selection before dual AUTO routing."""
    config = globals().get("LIVE_CONFIG")
    if not isinstance(config, dict):
        return True
    sheet_mode = (
        config.get("SHEET_CURRENT_MODE")
        or config.get("RAW_CURRENT_MODE")
        or config.get("MarketType")
    )
    return is_market_selected(
        mode,
        sheet_mode=sheet_mode,
        manual_override=config.get("MANUAL_MODE_OVERRIDE"),
        runtime_mode=config.get("CURRENT_MODE") or globals().get("CURRENT_MODE"),
        dual_monitor_enabled=config.get("DUAL_MARKET_MONITOR_ENABLED", True),
    )


def _market_regime_engine_window_active(mode, now_kst=None):
    """KOR and USA analysis run 24h; execution is gated separately."""
    return str(mode or "").upper().strip() in ("KOR", "USA")


def _market_regime_engine_window_wait_result(mode, now_kst=None):
    """Return a non-evaluated WAIT result without changing any engine state."""
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    window = (
        "24시간 (00:00~24:00 KST, 데이터 이용 가능 시 분석)"
    )
    return {
        "market": mode,
        "direction": "WAIT",
        "weight": 0.0,
        "score": None,
        "decision": "WAIT",
        "status": "OUTSIDE_ENGINE_WINDOW",
        "reason": f"{mode} Decision Engine 비가동 시간 ({window}); 현재 {now_kst:%H:%M:%S} KST",
        "evaluated": False,
    }


def _market_regime_state_default():
    return {
        "version": 1,
        "markets": {"KOR": {}, "USA": {}},
        "state_load_error": False,
    }


def _market_regime_state_load():
    global MARKET_REGIME_STATE
    with MARKET_REGIME_STATE_LOCK:
        if isinstance(MARKET_REGIME_STATE, dict):
            return MARKET_REGIME_STATE
        state = _market_regime_state_default()
        try:
            if os.path.exists(MARKET_REGIME_STATE_PATH):
                loaded = read_json_state_file(MARKET_REGIME_STATE_PATH)
                if not isinstance(loaded, dict):
                    raise ValueError("market-regime state root is not an object")
                state.update(loaded)
                if not isinstance(state.get("markets"), dict):
                    raise ValueError("market-regime markets state is not an object")
        except FileNotFoundError:
            pass
        except Exception as exc:
            state["state_load_error"] = True
            log_event_keepalive(
                "MARKET_REGIME_STATE_LOAD_ERROR",
                f"⚠️ [MARKET REGIME] 상태 파일 오류 — 신규 자동주문 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
        state.setdefault("markets", {"KOR": {}, "USA": {}})
        state["markets"].setdefault("KOR", {})
        state["markets"].setdefault("USA", {})
        state.setdefault("notifications", {"KOR": None, "USA": None})
        MARKET_REGIME_STATE = state
        return state

def _market_regime_state_save():
    state = MARKET_REGIME_STATE
    if not isinstance(state, dict):
        return False
    with MARKET_REGIME_STATE_LOCK:
        try:
            write_json_state_file_atomic(
                MARKET_REGIME_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=None,
                separators=(",", ":"),
                fsync=True,
            )
            return True
        except Exception as exc:
            log_event_keepalive(
                "MARKET_REGIME_STATE_SAVE_ERROR",
                f"⚠️ [MARKET REGIME] 상태 저장 실패 — 재진입 안전 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False

def _market_regime_record_confirmed_direction(mode, result, now_kst=None):
    """Persist KOR READY directions and only fully-confirmed USA SOXX directions."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False

    result = result if isinstance(result, dict) else {}
    if result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False

    status = str(result.get("status") or "").upper().strip()
    direction = str(result.get("direction") or "").upper().strip()
    reference = (
        result.get("composite_reference")
        if isinstance(result.get("composite_reference"), dict) else {}
    )

    if mode == "USA":
        confidence = _safe_float(reference.get("confidence"), 0.0)
        score = _safe_float(reference.get("score"), None)
        direction_source = str(result.get("direction_source") or "").upper().strip()
        sample_bucket_value = _safe_float(result.get("usa_timing_5m_bucket"), None)
        result["usa_direction_confirmation_count"] = 0
        result["usa_direction_confirmed"] = False
        if sample_bucket_value is None:
            return False
        sample_bucket = int(sample_bucket_value)
        eligible = bool(
            status == "READY"
            and direction in ("BULLISH", "BEARISH")
            and direction_source == "SOXX_STRUCTURE"
            and confidence >= 60.0
        )
    else:
        if direction not in ("BULLISH", "BEARISH"):
            return False
        if status not in ("READY", "PARTIAL"):
            return False
        score = _safe_float(result.get("score"), None)
        confidence = _safe_float(result.get("confidence"), 0.0)
        direction_source = "KOR_DECISION_ENGINE"
        if score is None:
            return False

    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    if not isinstance(markets, dict):
        return False
    market = markets.setdefault(mode, {})
    if not isinstance(market, dict):
        market = {}
        markets[mode] = market

    if mode == "USA":
        previous_bucket_value = _safe_float(
            market.get("direction_candidate_last_5m_bucket"), None
        )
        previous_bucket = (
            int(previous_bucket_value)
            if previous_bucket_value is not None else None
        )
        previous_candidate = str(
            market.get("direction_candidate") or ""
        ).upper().strip()
        try:
            previous_count = max(
                0, int(market.get("direction_candidate_count") or 0)
            )
        except (TypeError, ValueError, OverflowError):
            previous_count = 0

        if previous_bucket is not None and sample_bucket <= previous_bucket:
            # Repeated 1m refreshes inside the same completed 5m bucket are
            # not additional confirmation samples.
            already_confirmed = bool(
                eligible
                and direction == str(market.get("last_confirmed_direction") or "").upper()
                and int(_safe_float(market.get("last_confirmed_sample_count"), 0) or 0)
                    >= int(USA_TIMING_CONFIRM_BARS)
                and _safe_float(market.get("last_confirmed_sample_bucket"), None)
                    == float(sample_bucket)
                and _safe_float(market.get("last_confirmed_confidence"), 0.0)
                    >= 60.0
            )
            result["usa_direction_confirmation_count"] = (
                int(USA_TIMING_CONFIRM_BARS) if already_confirmed
                else min(previous_count, int(USA_TIMING_CONFIRM_BARS))
            )
            result["usa_direction_confirmed"] = already_confirmed
            return False

        consecutive = (
            previous_bucket is not None
            and sample_bucket == previous_bucket + 1
        )
        if eligible:
            candidate_count = (
                previous_count + 1
                if previous_candidate == direction and consecutive
                else 1
            )
            candidate_count = min(int(USA_TIMING_CONFIRM_BARS), candidate_count)
            candidate_direction = direction
        else:
            candidate_count = 0
            candidate_direction = ""

        market.update({
            "direction_candidate": candidate_direction,
            "direction_candidate_count": candidate_count,
            "direction_candidate_last_5m_bucket": sample_bucket,
        })
        result["usa_direction_confirmation_count"] = candidate_count
        result["usa_direction_confirmed"] = bool(
            eligible and candidate_count >= int(USA_TIMING_CONFIRM_BARS)
        )
        if not result["usa_direction_confirmed"]:
            _market_regime_state_save()
            return False

    now_kst = _as_kst_datetime(now_kst)
    swing = result.get("swing_structure_trade")
    swing = swing if isinstance(swing, dict) else {}
    update = {
        "last_confirmed_direction": direction,
        "last_confirmed_status": status,
        "last_confirmed_score": score,
        "last_confirmed_confidence": confidence,
        "last_confirmed_at": now_kst.isoformat(timespec="seconds"),
        "last_confirmed_direction_source": direction_source,
        "last_confirmed_source_key": str(
            result.get("data_key") or result.get("bar_key") or swing.get("source_key") or ""
        ),
    }
    if mode == "USA":
        update.update({
            "last_confirmed_sample_count": int(USA_TIMING_CONFIRM_BARS),
            "last_confirmed_sample_bucket": int(sample_bucket),
        })
    market.update(update)
    return bool(_market_regime_state_save())

def _market_regime_market_state(mode, session_date):
    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return None
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    market = markets.setdefault(mode, {})
    if str(market.get("session_date") or "") != str(session_date):
        # Flash-crash exits are risk latches, not daily direction candidates.
        # Carry both market guards across their respective date boundaries until
        # recovery and a flat KIS balance are confirmed; reset direction state.
        previous_flash_guard = {
            key: market.get(key)
            for key in (
                "kor_flash_crash_active",
                "kor_flash_crash_direction",
                "kor_flash_crash_started_at",
                "kor_flash_crash_last_source_key",
                "kor_flash_crash_reason",
                "kor_flash_crash_cooldown_until",
                "usa_flash_crash_active",
                "usa_flash_crash_direction",
                "usa_flash_crash_started_at",
                "usa_flash_crash_last_source_key",
                "usa_flash_crash_reason",
                "usa_flash_crash_cooldown_until",
            )
        }
        # A structure cycle may span the NY session-date boundary. Keep the
        # last entry direction so a continuing trend cannot trigger a second
        # BUY merely because the daily direction snapshot was rolled over.
        previous_swing_entry_direction = str(
            market.get("last_swing_entry_direction") or ""
        ).upper().strip()
        if previous_swing_entry_direction not in ("BULLISH", "BEARISH"):
            previous_swing_entry_direction = ""
        # Preserve the latest confirmed SOXX HH/HL or LH/LL snapshot across
        # market-date resets so a process restart can report the true last
        # structure state before fresh candles arrive.
        previous_swing_structure_state = {}
        previous_swing_structure_snapshot = market.get("last_swing_structure_snapshot")
        if isinstance(previous_swing_structure_snapshot, dict):
            previous_swing_structure_state["last_swing_structure_snapshot"] = dict(
                previous_swing_structure_snapshot
            )
        previous_swing_structure_notice_key = str(
            market.get("last_swing_structure_notice_key") or ""
        ).strip()
        if previous_swing_structure_notice_key:
            previous_swing_structure_state["last_swing_structure_notice_key"] = (
                previous_swing_structure_notice_key
            )
        previous_swing_structure_notice_direction = str(
            market.get("last_swing_structure_notice_direction") or ""
        ).upper().strip()
        if previous_swing_structure_notice_direction in ("BULLISH", "BEARISH"):
            previous_swing_structure_state["last_swing_structure_notice_direction"] = (
                previous_swing_structure_notice_direction
            )
        previous_direction = str(
            market.get("last_confirmed_direction") or ""
        ).upper().strip()
        previous_direction_snapshot = {}
        if previous_direction in ("BULLISH", "BEARISH"):
            previous_direction_snapshot = {
                "last_confirmed_direction": previous_direction,
                "last_confirmed_status": str(
                    market.get("last_confirmed_status") or "READY"
                ),
                "last_confirmed_score": _safe_float(
                    market.get("last_confirmed_score"), None
                ),
                "last_confirmed_confidence": _safe_float(
                    market.get("last_confirmed_confidence"), 0.0
                ),
                "last_confirmed_at": str(
                    market.get("last_confirmed_at") or ""
                ),
                "last_confirmed_direction_source": str(
                    market.get("last_confirmed_direction_source")
                    or ("SOXX_STRUCTURE" if mode == "USA" else "KOR_DECISION_ENGINE")
                ),
                "last_confirmed_source_key": str(
                    market.get("last_confirmed_source_key") or ""
                ),
                "last_confirmed_sample_count": int(
                    _safe_float(market.get("last_confirmed_sample_count"), 0) or 0
                ),
                "last_confirmed_sample_bucket": _safe_float(
                    market.get("last_confirmed_sample_bucket"), None
                ),
            }
        else:
            # Migrate a direction saved by releases before restart snapshots existed.
            legacy_direction = str(
                market.get("last_direction") or ""
            ).upper().strip()
            if legacy_direction in ("BULLISH", "BEARISH"):
                previous_direction_snapshot = {
                    "last_confirmed_direction": legacy_direction,
                    "last_confirmed_status": "LEGACY",
                    "last_confirmed_score": None,
                    "last_confirmed_confidence": 0.0,
                    "last_confirmed_at": "",
                    "last_confirmed_direction_source": (
                        "SOXX_STRUCTURE" if mode == "USA" else "KOR_DECISION_ENGINE"
                    ),
                    "last_confirmed_source_key": "",
                    "last_confirmed_sample_count": 0,
                    "last_confirmed_sample_bucket": None,
                }

        market = {
            "session_date": str(session_date),
            "last_eval_key": "",
            "last_source_key": "",
            "last_direction": "WAIT",
            "last_trade_direction": "",
            "candidate_direction": "",
            "candidate_count": 0,
            "neutral_reference_score": None,
            "neutral_score_exit_triggered": False,
            "pending_initial_direction": "",
            "pending_flip_direction": "",
            "pending_flip_reason": "",
            "last_buy_attempt_ts": 0.0,
            "last_swing_entry_direction": previous_swing_entry_direction,
            **previous_swing_structure_state,
            "last_notified_direction": "",
            "last_notified_status": "",
            "premarket_direction": "WAIT",
            "premarket_score": None,
            **previous_direction_snapshot,
            "kor_flash_crash_active": bool(
                previous_flash_guard.get("kor_flash_crash_active", False)
            ),
            "kor_flash_crash_direction": str(
                previous_flash_guard.get("kor_flash_crash_direction") or "DOWN"
                if previous_flash_guard.get("kor_flash_crash_active") else ""
            ),
            "kor_flash_crash_started_at": _safe_float(
                previous_flash_guard.get("kor_flash_crash_started_at"), 0.0
            ),
            "kor_flash_crash_last_source_key": str(
                previous_flash_guard.get("kor_flash_crash_last_source_key") or ""
            ),
            "kor_flash_crash_reason": str(
                previous_flash_guard.get("kor_flash_crash_reason") or ""
            ),
            "kor_flash_crash_cooldown_until": _safe_float(
                previous_flash_guard.get("kor_flash_crash_cooldown_until"), 0.0
            ),
            "usa_flash_crash_active": bool(
                previous_flash_guard.get("usa_flash_crash_active", False)
            ),
            "usa_flash_crash_direction": str(
                previous_flash_guard.get("usa_flash_crash_direction") or "DOWN"
                if previous_flash_guard.get("usa_flash_crash_active") else ""
            ),
            "usa_flash_crash_started_at": _safe_float(
                previous_flash_guard.get("usa_flash_crash_started_at"), 0.0
            ),
            "usa_flash_crash_last_source_key": str(
                previous_flash_guard.get("usa_flash_crash_last_source_key") or ""
            ),
            "usa_flash_crash_reason": str(
                previous_flash_guard.get("usa_flash_crash_reason") or ""
            ),
            "usa_flash_crash_cooldown_until": _safe_float(
                previous_flash_guard.get("usa_flash_crash_cooldown_until"), 0.0
            ),
        }
        markets[mode] = market
        _market_regime_state_save()
    return market


def _market_regime_local_clock(mode, now_kst):
    if mode == "KOR":
        return now_kst, now_kst.time().replace(tzinfo=None), now_kst.strftime("%Y%m%d")
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    return now_ny, now_ny.timetz().replace(tzinfo=None), now_ny.strftime("%Y%m%d")


def _market_regime_position_direction(position):
    if not isinstance(position, dict):
        return ""
    direction = str(position.get("direction") or "").upper().strip()
    if direction in ("BULLISH", "BEARISH"):
        return direction
    ticker = str(position.get("ticker") or "").upper().strip()
    if ticker in (KOR_LEV, USA_LEV):
        return "BULLISH"
    if ticker in (KOR_INV, USA_INV):
        return "BEARISH"
    return ""


def _market_regime_direction_ticker(mode, direction):
    if direction == "BULLISH":
        return KOR_LEV if mode == "KOR" else USA_LEV
    if direction == "BEARISH":
        return KOR_INV if mode == "KOR" else USA_INV
    return ""


def _market_regime_timing_price_line(mode, direction, now_kst=None):
    """Return the long ETF reference quote, independent of market direction."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return "• 현재가: 조회 대상 없음"

    # Timing alerts show a consistent long-ETF reference price in both directions.
    # This is informational only; directional targets and order routing stay unchanged.
    if mode == "KOR":
        ticker = str(KOR_LEV or "").strip()
        name = "KODEX 200"
    else:
        ticker = str(USA_LEV or "").strip()
        name = "SOXL"
    if not ticker:
        return "• 현재가: 조회 대상 없음"

    price = 0.0
    price_fetcher = globals().get("fetch_current_price")
    if callable(price_fetcher):
        try:
            price = _safe_float(price_fetcher(ticker, mode=mode), 0.0)
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    f"MARKET_TIMING_PRICE_LOOKUP_ERROR_{mode}",
                    f"⚠️ [{mode}] 매매 타이밍 현재가 조회 실패 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )

    quote_now = _as_kst_datetime(now_kst)
    if not (price > 0.0 and price < float("inf")):
        return (
            f"• 현재가: {name} ({ticker}) 조회 불가 "
            f"| 조회 시각: {quote_now:%H:%M:%S} KST"
        )

    price_text = f"₩{price:,.0f}" if mode == "KOR" else f"${price:,.2f}"
    return (
        f"• 현재가: {name} ({ticker}) {price_text} "
        f"| 조회 시각: {quote_now:%H:%M:%S} KST"
    )



def _market_regime_log_confirmed_timing_sheet(mode, direction, message):
    """Write a successfully delivered confirmed timing alert to TRADING history."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    sheet_logger = globals().get("log_to_all")
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return False
    if not callable(sheet_logger):
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_TIMING_SHEET_UNAVAILABLE_{mode}",
                f"⚠️ [{mode}] 확정 매매 타이밍 시트 기록 함수 사용 불가",
                interval_sec=60,
            )
        return False
    try:
        summary_column = globals().get("COL_SUMM", 14)
        sheet_logger(summary_column, str(message or ""), trend_direction=direction)
        return True
    except Exception as exc:
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_TIMING_SHEET_ERROR_{mode}",
                f"⚠️ [{mode}] 확정 매매 타이밍 시트 기록 요청 실패 "
                f"| {type(exc).__name__}: {str(exc)[:160]}",
                interval_sec=60,
            )
        return False



def _market_regime_signal_message(mode, direction, result, action_text):
    local_label = "KST" if mode == "KOR" else "New York"
    score_text = (
        f"점수={result.get('score'):+.1f}/100"
        if isinstance(result.get("score"), (int, float))
        else f"상승={result.get('bull_score', 0)} / 하락={result.get('bear_score', 0)}"
    )
    detail = str(result.get("reason") or result.get("conclusion") or "-")
    ticker = _market_regime_direction_ticker(mode, direction)
    target = {
        KOR_LEV: "KODEX 200", KOR_INV: "KODEX 인버스",
        USA_LEV: "SOXL", USA_INV: "SOXS",
    }.get(ticker, "관망")
    return (
        f"🧭 [{mode} 시장 종합판단] {direction}\\n"
        f"• 평가: {score_text} | 가중치={_safe_float(result.get('weight'), 0.0):.1f}/100\\n"
        f"• 선택: {target}{f' ({ticker})' if ticker else ''}\\n"
        f"• 처리: {action_text}\\n"
        f"• 근거: {detail[:420]}\\n"
        f"• 평가 주기: 새 데이터 기준 매 1분 | 시각 기준: {local_label}"
    )




def _market_regime_confirmation_progress(mode, result, now_kst=None):
    """Describe the live 2-sample entry/reversal confirmation without changing trade state.

    Status publishing runs immediately before order evaluation. When this result
    carries a new source sample, preview the count that the order evaluator will
    record so the displayed 1/2 or 2/2 matches the sample being reported.
    """
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    direction = str(result.get("direction") or "WAIT").upper().strip()
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return "• 진입 확인: 유효한 BULLISH/BEARISH 방향 대기"

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    scoreable = status == "READY" or (
        status == "PARTIAL" and confidence >= 60.0
    )
    if not scoreable:
        return (
            f"• 진입 확인: {direction} 신호는 있으나 판정 품질 미충족 "
            f"(상태={status}, 합의도={confidence:.0f}%)"
        )

    try:
        now_kst = _as_kst_datetime(now_kst)
        _, _, session_date = _market_regime_local_clock(mode, now_kst)
        market_state = _market_regime_market_state(mode, session_date)
        if not isinstance(market_state, dict):
            return "• 진입 확인: 저장 상태 조회 대기"

        pending_reconcile = LIVE_CONFIG.get("_AUTO_ON_POSITION_RECONCILE_PENDING") or {}
        if isinstance(pending_reconcile, dict) and pending_reconcile.get(mode):
            return "• 진입 확인: AUTO ON 기존 보유분 방향 대조 중 — 신규 진입 판정 보류"

        trade_state = _decision_engine_trade_state_load()
        if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
            return "• 진입 확인: 포지션 상태 조회 대기"
        positions = trade_state.get("positions") or {}
        pending_orders = trade_state.get("pending_orders") or {}
        if isinstance(pending_orders.get(mode), dict):
            return "• 진입 확인: 기존 주문 체결·잔고 대조 대기"

        position = positions.get(mode)
        held_direction = _market_regime_position_direction(position)
        if isinstance(position, dict) and held_direction == direction:
            ticker = str(position.get("ticker") or "기존 ETF")
            return (
                f"• 진입 확인: {ticker} 기존 보유 방향과 일치 "
                "— 중복 신규매수 확인 대상 아님"
            )
        if isinstance(position, dict) and held_direction not in ("BULLISH", "BEARISH"):
            return "• 진입 확인: 기존 포지션 방향 확인 대기"

        pending_flip = str(
            market_state.get("pending_flip_direction") or ""
        ).upper().strip()
        if pending_flip == direction:
            phase = "청산 후 재진입 확인"
        elif isinstance(position, dict):
            phase = "방향 전환 확인"
        else:
            last_trade_direction = str(
                market_state.get("last_trade_direction") or ""
            ).upper().strip()
            if last_trade_direction == direction:
                return (
                    f"• 진입 확인: {direction} 당일 매매 기록 있음 "
                    "— 동일 방향 중복 재진입 없음"
                )
            phase = (
                "방향 전환 재진입 확인"
                if last_trade_direction in ("BULLISH", "BEARISH")
                else "최초 진입 확인"
            )

        required = max(1, int(MARKET_REGIME_REVERSAL_CONFIRM_MINUTES or 2))
        candidate = str(
            market_state.get("candidate_direction") or ""
        ).upper().strip()
        try:
            count = max(0, int(market_state.get("candidate_count") or 0))
        except (TypeError, ValueError, OverflowError):
            count = 0

        source_key = str(
            result.get("data_key") or result.get("bar_key") or ""
        ).strip()
        last_source_key = str(market_state.get("last_source_key") or "").strip()
        if source_key and source_key != last_source_key:
            count = count + 1 if candidate == direction else 1
        elif candidate != direction:
            count = 0
        count = min(required, count)

        if count >= required:
            suffix = "방향 확인 완료 — 실제 주문은 AUTO·시간·잔고·위험 조건 별도"
        elif count > 0:
            suffix = "다음 새 완료 표본 확인 대기"
        else:
            suffix = "새 완료 표본 대기"
        return f"• {phase}: {direction} {count}/{required} — {suffix}"
    except Exception as exc:
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_REGIME_CONFIRMATION_STATUS_ERROR_{mode}",
                f"⚠️ [{mode}] 진입 확인 단계 조회 실패 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )
        return "• 진입 확인: 상태 조회 대기"


def _market_regime_usa_swing_trade_basis_line(signal):
    """Explain SOXX-only official direction and retain VIXY as diagnostics."""
    if not isinstance(signal, dict):
        return "• 최종 방향: 🟡 WAIT (SOXX 구조 데이터 대기) | 구조 분석 대기"
    market_direction = str(signal.get("market_direction") or "WAIT").upper()
    direction_label = {
        "BULLISH": "🟢 BULLISH (SOXX HH/HL)",
        "BEARISH": "🔴 BEARISH (SOXX LH/LL)",
    }.get(market_direction, "🟡 WAIT (SOXX 구조 불일치 또는 미확정)")
    prefix = f"• 최종 방향: {direction_label} | 매매 근거: "
    soxx = signal.get("soxx") if isinstance(signal.get("soxx"), dict) else {}
    vixy = signal.get("vixy") if isinstance(signal.get("vixy"), dict) else {}
    trade_signal = signal.get("trade_signal") if isinstance(signal.get("trade_signal"), dict) else {}
    entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    entry_direction = str(
        signal.get("entry_direction") or entry.get("direction") or ""
    ).upper().strip()
    if entry_direction not in {"BULLISH", "BEARISH"}:
        entry_direction = ""
    def _pattern(item):
        value = str(item.get("structure_pattern") or "UNCONFIRMED").upper()
        return {
            "HH_HL": "HH/HL", "LH_LL": "LH/LL",
            "MIXED": "MIXED", "UNCONFIRMED": "미확정",
        }.get(value, value.replace("_", "/"))
    def _level_price(item, key):
        level = item.get(key)
        if not isinstance(level, dict):
            return ""
        try:
            price = float(level.get("price"))
        except (TypeError, ValueError, OverflowError):
            return ""
        if not (0.0 < price < float("inf")):
            return ""
        return f"${price:,.2f}"
    if not soxx:
        reason = str(signal.get("reason") or "SOXX 완료 1분봉 데이터 대기").strip()
        return prefix + f"구조 분석 대기 — {reason[:110]}"
    analysis_direction = entry_direction
    if not analysis_direction:
        if bool(soxx.get("bullish_setup")):
            analysis_direction = "BULLISH"
        elif bool(soxx.get("bearish_setup")):
            analysis_direction = "BEARISH"
    soxx_pattern = _pattern(soxx)
    if analysis_direction == "BULLISH" and bool(soxx.get("bullish_setup")):
        level = _level_price(soxx, "latest_hh")
        level_text = f"HH {level} " if level else "HH "
        soxx_text = f"SOXX=HH/HL({level_text}구조 확정)"
    elif analysis_direction == "BEARISH" and bool(soxx.get("bearish_setup")):
        level = _level_price(soxx, "latest_ll")
        level_text = f"LL {level} " if level else "LL "
        soxx_text = f"SOXX=LH/LL({level_text}구조 확정)"
    else:
        soxx_reason = str(soxx.get("reason") or "구조 확정 조건 미충족").strip()
        soxx_text = f"SOXX={soxx_pattern}(공식 방향 구조 미확정: {soxx_reason})"
    vixy_pattern = _pattern(vixy)
    vixy_mode = str(signal.get("vixy_data_mode") or "LIVE").upper()
    if vixy_mode == "MISSING":
        vixy_state = "참고 데이터 미수신"
    elif vixy_mode == "CACHED":
        try:
            cache_age = max(0.0, float(signal.get("vixy_cache_age_sec") or 0.0))
        except (TypeError, ValueError, OverflowError):
            cache_age = 0.0
        vixy_state = f"참고 데이터 캐시 {cache_age:.0f}s"
    elif vixy.get("bullish_setup"):
        vixy_state = "참고 HH/HL 구조"
    elif vixy.get("bearish_setup"):
        vixy_state = "참고 LH/LL 구조"
    else:
        vixy_state = "참고 구조 미확정"
    vixy_text = f"VIXY={vixy_pattern}({vixy_state}·방향 판정 미반영)"
    if entry_direction:
        ticker = str(entry.get("ticker") or ("SOXL" if entry_direction == "BULLISH" else "SOXS")).upper()
        soxx_signal = "매수" if entry_direction == "BULLISH" else "매도"
        decision_text = (
            f"SOXX 순방향 신호={soxx_signal} ({entry_direction}) "
            f"| 매수 대상 ETF={ticker} (새 구조 확정 즉시 신호)"
        )
    elif analysis_direction:
        decision_text = "구조 확정 대기"
    else:
        decision_text = "신규 진입 대기(SOXX 구조 미확정)"
    exit_details = trade_signal.get("exit_by_direction") if isinstance(trade_signal.get("exit_by_direction"), dict) else {}
    exit_items = []
    for direction, ticker, flag in (
        ("BULLISH", "SOXL", "exit_bullish_position"),
        ("BEARISH", "SOXS", "exit_bearish_position"),
    ):
        if not bool(signal.get(flag)):
            continue
        spec = exit_details.get(direction) if isinstance(exit_details.get(direction), dict) else {}
        reason = str(spec.get("reason") or "SOXX 구조 무효화").strip()
        exit_items.append(f"{ticker} 청산조건={reason[:75]}")
    line = prefix + f"{soxx_text} | {vixy_text} → {decision_text}"
    soxx_diagnostic = str(soxx.get("diagnostic") or "").strip()
    if soxx_diagnostic and not entry_direction:
        line += f" | 피벗 상세: {soxx_diagnostic}"
    if exit_items:
        line += " | " + " / ".join(exit_items)
    return line



def _market_regime_usa_structure_direction_result(result):
    """Use SOXX structure as the single official USA direction authority.

    The six-ETF composite, including VIXY, remains diagnostic only.
    """
    source = result if isinstance(result, dict) else {}
    output = dict(source)
    swing = output.get("swing_structure_trade")
    swing = swing if isinstance(swing, dict) else {}
    reference = {
        "direction": str(output.get("direction") or "NEUTRAL").upper(),
        "status": str(output.get("status") or "DATA_WAIT").upper(),
        "score": _safe_float(output.get("score"), None),
        "confidence": _safe_float(output.get("confidence"), 0.0),
    }
    direction = str(swing.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    output["composite_reference"] = reference
    output["direction_source"] = "SOXX_STRUCTURE"
    output["direction"] = direction
    output["status"] = "READY" if direction in {"BULLISH", "BEARISH"} else "WAIT"
    output["confidence"] = 100.0 if direction in {"BULLISH", "BEARISH"} else 0.0
    source_key = str(swing.get("source_key") or "").strip()
    if source_key:
        output["data_key"] = source_key
        output["bar_key"] = source_key
        output["evaluated"] = True
        output["duplicate_bar"] = False
    else:
        output["evaluated"] = False
        output["duplicate_bar"] = False
    output["reason"] = str(
        swing.get("market_direction_reason")
        or swing.get("reason")
        or "SOXX 구조 방향 확인 대기"
    )
    return output



def _market_regime_status_message(
    mode, result, now_kst=None, include_quality_diagnostics=True
):
    """Build Decision Engine status; optionally omit long per-route diagnostics."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    direction = str(result.get("direction") or "NEUTRAL").upper()
    status = str(result.get("status") or "DATA_WAIT").upper()
    is_usa_structure_direction = (
        mode == "USA"
        and str(result.get("direction_source") or "") == "SOXX_STRUCTURE"
    )
    reference = (
        result.get("composite_reference")
        if isinstance(result.get("composite_reference"), dict) else {}
    )
    score = _safe_float(
        reference.get("score") if is_usa_structure_direction else result.get("score"),
        None,
    )
    now_kst = _as_kst_datetime(now_kst)
    if mode == "KOR":
        local_clock = now_kst.time().replace(tzinfo=None)
        trading_day = now_kst.weekday() < 5 and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        session = "REGULAR" if trading_day and dtime(9, 0) <= local_clock < dtime(15, 30) else "CLOSED"
    else:
        session = get_usa_session(now_kst)

    labels = {
        "BULLISH": "BULLISH 🟢", "BEARISH": "BEARISH 🔴",
        "NEUTRAL": "NEUTRAL 🟡", "WAIT": "WAIT ⏳",
    }
    direction_light = {
        "BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡",
        "WAIT": "🟡",
    }.get(direction, "🟡")
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"
    confidence = _safe_float(
        reference.get("confidence") if is_usa_structure_direction else result.get("confidence"),
        None,
    )
    confidence_text = (
        f"{confidence:.0f}%"
        if status in {"READY", "PARTIAL"} and confidence is not None
        else "산출 보류"
    )
    if is_usa_structure_direction:
        reference_direction = str(reference.get("direction") or "NEUTRAL").upper()
        reference_confidence = _safe_float(reference.get("confidence"), 0.0)
        reference_confidence_text = (
            f"{reference_confidence:.0f}%"
            if reference.get("status") in {"READY", "PARTIAL"} else "산출 보류"
        )
        swing = (
            result.get("swing_structure_trade")
            if isinstance(result.get("swing_structure_trade"), dict) else {}
        )
        entry_direction = str(swing.get("entry_direction") or "").upper()
        if direction == "BULLISH":
            structure_progress = (
                "• 진입 단계: 새 HH/HL 구조 확정 — SOXL 매수 방향 신호"
                if entry_direction == "BULLISH"
                else "• 진입 단계: SOXX HH/HL 구조 확정 대기"
            )
        elif direction == "BEARISH":
            structure_progress = (
                "• 진입 단계: 새 LH/LL 구조 확정 — SOXS 매수 방향 신호"
                if entry_direction == "BEARISH"
                else "• 진입 단계: SOXX LH/LL 구조 확정 대기"
            )
        else:
            soxx_detail_item = swing.get("soxx")
            soxx_detail_item = (
                soxx_detail_item if isinstance(soxx_detail_item, dict) else {}
            )
            soxx_detail = str(soxx_detail_item.get("reason") or "").strip()
            structure_progress = (
                f"• 진입 단계: SOXX 구조 대기 — {soxx_detail}"
                if soxx_detail
                else "• 진입 단계: SOXX 구조 불일치·미확정 대기"
            )
        lines = [
            f"{direction_light} [USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE] 최종 방향: {labels.get(direction, direction)}",
            f"• 구조 판정: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            structure_progress,
            f"• 6개 ETF 통합 점수(참고용): {score_text} | 참고 모델 방향: {reference_direction} | 합의도: {reference_confidence_text} — 실제 방향·주문 판정에는 미반영",
            "• 공식 방향 기준: SOXX HH/HL = BULLISH | SOXX LH/LL = BEARISH | MIXED·불일치·미확정 = WAIT",
            "• 항목별 ETF 점수 (참고용 — 최종 방향 및 주문 판정에 미반영)",
            "• 참고 점수 계산: 완료봉 추세 60% + 확인된 1m/5m/15m 모멘텀 40%",
        ]
    else:
        lines = [
            f"{direction_light} [{mode}] [DIRECTION] [DECISION ENGINE] 총점 {score_text} | 현재 상태: {labels.get(direction, direction)}",
            f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            _market_regime_confirmation_progress(mode, result, now_kst=now_kst),
            f"• 방향 합의도: {confidence_text} (가중치 기준 동일 방향 지지율; 예측 확률 아님)",
            "• 항목별 평가 점수 (시장기여 점수 / 전체 가중치)",
            "• 계산 방식: 공통 예측엔진 | 완료봉 추세 60% + 확인된 1m/5m/15m 모멘텀 40% | 누락 가중치는 0점, 모멘텀 미수신은 추세 점수 사용",
        ]

    factors = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
    weights = details.get("factor_weights") if isinstance(details.get("factor_weights"), dict) else {}
    effective_weights = (
        details.get("effective_factor_weights")
        if isinstance(details.get("effective_factor_weights"), dict) else {}
    )
    rows = details.get("factor_rows") if isinstance(details.get("factor_rows"), dict) else {}
    if mode == "KOR":
        factor_labels = {
            "K200F": "KOSPI200 선물",
            "SAMSUNG": "삼성전자",
            "SK_HYNIX": "SK하이닉스",
            "US_MARKET": "미국시장 종합",
            "FOREIGN_FLOW": "외국인 선물·현물 수급",
            "USDKRW": "원/달러 환율",
        }

        for key in (
            "K200F", "SAMSUNG", "SK_HYNIX",
            "US_MARKET", "FOREIGN_FLOW", "USDKRW",
        ):
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            factor_weight = _safe_float(weights.get(key), 0.0)
            effective_weight = _safe_float(
                effective_weights.get(key, factor_weight), factor_weight
            )
            if value is None:
                reason = str(row.get("reason") or row.get("trend_reason") or "").strip()
                suffix = f"N/A ({reason})" if reason else "N/A"
            else:
                raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
                raw_label = f"{raw_signal_score:+.1f}→{value:+.1f}"
                weight_label = (
                    f"{factor_weight:.0f}%"
                    if abs(factor_weight - round(factor_weight)) < 0.05
                    else f"{factor_weight:.1f}%"
                )
                if effective_weight + 0.001 < factor_weight:
                    weight_label += f"(합의 {effective_weight:.1f}%)"
                weighted_contribution = value * factor_weight / 100.0
                suffix = (
                    f"{raw_label} | {weight_label} 반영 "
                    f"{weighted_contribution:+.2f}점"
                )
            price_suffix = ""
            if key in {"K200F", "SAMSUNG", "SK_HYNIX", "USDKRW"}:
                price = _safe_float(
                    row.get("last_value", row.get("last")), None
                )
                previous_close = _safe_float(row.get("previous_close"), None)
                previous_cycle = str(
                    row.get("previous_close_cycle_key") or ""
                ).strip()
                if price is not None and price > 0:
                    previous_date = (
                        f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                        if len(previous_cycle) >= 10
                        and previous_cycle[4:5] == "-"
                        else "전일"
                    )
                    if key == "K200F":
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = f"{change:+.2f}pt"
                            price_suffix = (
                                f" | {price:,.2f}pt "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} {previous_close:,.2f}pt)"
                            )
                        else:
                            price_suffix = f" | {price:,.2f}pt"
                    elif key == "USDKRW":
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = (
                                f"+₩{abs(change):,.2f}"
                                if change >= 0 else f"-₩{abs(change):,.2f}"
                            )
                            price_suffix = (
                                f" | ₩{price:,.2f} "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} ₩{previous_close:,.2f})"
                            )
                        else:
                            price_suffix = f" | ₩{price:,.2f}"
                    else:
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = (
                                f"+₩{abs(change):,.0f}"
                                if change >= 0 else f"-₩{abs(change):,.0f}"
                            )
                            price_suffix = (
                                f" | ₩{price:,.0f} "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} ₩{previous_close:,.0f})"
                            )
                        else:
                            price_suffix = f" | ₩{price:,.0f}"
            lines.append(
                f"  - {contribution_light} {factor_labels[key]}: {suffix}{price_suffix}"
            )
        us_scores = details.get("us_market_scores") if isinstance(details.get("us_market_scores"), dict) else {}
        us_weights = details.get("us_market_weights") if isinstance(details.get("us_market_weights"), dict) else {}
        us_rows = details.get("us_market_rows") if isinstance(details.get("us_market_rows"), dict) else {}
        us_effective_weights = (
            details.get("us_market_effective_weights")
            if isinstance(details.get("us_market_effective_weights"), dict) else {}
        )
    else:
        names = {
            "QQQ": "QQQ 나스닥 ETF", "SOXX": "SOXX 반도체 ETF",
            "VIXY": "VIXY 변동성 ETF", "USO": "USO 원유 ETF",
            "IEF": "IEF 미국채 ETF", "UUP": "UUP 달러 ETF",
        }

        for key in USA_ETF_DISPLAY_ORDER:
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
            # component_scores are already normalized into market contribution:
            # positive helps broad risk assets, negative is adverse. Raw quote changes
            # shown below are informational only and never determine the traffic light.
            # Match the traffic light to the one-decimal contribution shown
            # in the message. Tiny signed values rendered as +0.0/-0.0 are neutral.
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            base_weight = _safe_float(weights.get(key), 0.0)
            effective_weight = _safe_float(
                effective_weights.get(key, base_weight), base_weight
            )
            # The total Decision Engine score uses the fixed base factor weight.
            # Effective weight is used only for directional-consensus confidence.
            weighted_contribution = (
                value * base_weight / 100.0 if value is not None else 0.0
            )
            raw_label = (
                f"{raw_signal_score:+.1f}→{value:+.1f}"
                if value is not None and raw_signal_score is not None
                else "N/A"
            )
            weight_label = f"{base_weight:.0f}%"
            if effective_weight + 0.001 < base_weight:
                weight_label += f"(합의 {effective_weight:.1f}%)"
            suffix = (
                f"{raw_label} | {weight_label} 반영 "
                f"{weighted_contribution:+.2f}점"
            )
            price = _safe_float(row.get("last_value"), None)
            previous_close = _safe_float(row.get("previous_close"), None)
            previous_cycle = str(row.get("previous_close_cycle_key") or "").strip()
            if price is None:
                price_suffix = ""
            elif previous_close is None or previous_close <= 0:
                price_suffix = f" | ${price:,.2f}"
            else:
                price_change = price - previous_close
                price_change_pct = price_change / previous_close * 100.0
                price_change_text = (
                    f"+${abs(price_change):,.2f}"
                    if price_change >= 0
                    else f"-${abs(price_change):,.2f}"
                )
                previous_date = (
                    f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                    if len(previous_cycle) >= 10
                    and previous_cycle[4:5] == "-"
                    else "전일"
                )
                price_suffix = (
                    f" | ${price:,.2f} "
                    f"({price_change_pct:+.2f}%, {price_change_text} vs "
                    f"{previous_date} ${previous_close:,.2f})"
                )
            lines.append(
                f"  - {contribution_light} {names[key]}: {suffix}{price_suffix}"
            )
        us_scores = factors
        us_weights = weights
        us_rows = rows
        us_effective_weights = effective_weights

    if mode == "KOR" and us_scores:
        lines.append("• 미국시장 세부 항목")
        names = {
            "QQQ": "QQQ 나스닥 ETF", "SOXX": "SOXX 반도체 ETF",
            "VIXY": "VIXY 변동성 ETF", "USO": "USO 원유 ETF",
            "IEF": "IEF 미국채 ETF", "UUP": "UUP 달러 ETF",
        }

        lines.append("  - VIXY·USO·UUP는 역방향 보정")
        for key in KOR_US_CONTEXT_DISPLAY_ORDER:
            value = _safe_float(us_scores.get(key), None)
            row = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
            raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            base_weight = _safe_float(us_weights.get(key), 0.0)
            effective_weight = _safe_float(
                us_effective_weights.get(key, base_weight), base_weight
            )
            weighted_contribution = (
                value * base_weight / 100.0 if value is not None else 0.0
            )
            raw_label = (
                f"{raw_signal_score:+.1f}→{value:+.1f}"
                if value is not None and raw_signal_score is not None
                else "N/A"
            )
            weight_label = f"{base_weight:.0f}%"
            if effective_weight + 0.001 < base_weight:
                weight_label += f"(합의 {effective_weight:.1f}%)"
            suffix = (
                f"{raw_label} | {weight_label} 반영 "
                f"{weighted_contribution:+.2f}점"
            )
            price = _safe_float(row.get("last_value"), None)
            previous_close = _safe_float(row.get("previous_close"), None)
            previous_cycle = str(row.get("previous_close_cycle_key") or "").strip()
            if price is None:
                price_suffix = ""
            elif previous_close is None or previous_close <= 0:
                price_suffix = f" | ${price:,.2f}"
            else:
                price_change = price - previous_close
                price_change_pct = price_change / previous_close * 100.0
                price_change_text = (
                    f"+${abs(price_change):,.2f}"
                    if price_change >= 0
                    else f"-${abs(price_change):,.2f}"
                )
                previous_date = (
                    f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                    if len(previous_cycle) >= 10
                    and previous_cycle[4:5] == "-"
                    else "전일"
                )
                price_suffix = (
                    f" | ${price:,.2f} "
                    f"({price_change_pct:+.2f}%, {price_change_text} vs "
                    f"{previous_date} ${previous_close:,.2f})"
                )
            lines.append(
                f"  - {contribution_light} {names[key]}: {suffix}{price_suffix}"
            )
            if key == "SOXX":
                lines.append("  - VIXY는 역방향 보정")

    # Show trend readiness, sparse-fit quality, and per-route fetch diagnostics.
    if mode == "USA" and include_quality_diagnostics:
        quality_items = []
        for key in USA_ETF_DISPLAY_ORDER:
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            bars = int(_safe_float(row.get("trend_bars"), 0) or 0)
            required = int(_safe_float(row.get("trend_required_bars"), 10) or 10)
            score_text = f"{value:+.1f}점" if value is not None else "N/A"
            trend_ready = "Y" if bool(row.get("trend_ready")) else "N"
            source_exchange = str(row.get("source_exchange") or "-")
            item = (
                f"{key}:{score_text}, ex={source_exchange}, "
                f"trend_ready={trend_ready}, bars={bars}/{required}"
            )
            if row.get("trend_basis") == "SUPPORT_SPARSE_5M_REGRESSION":
                item += ", trend=SUPPORT_SPARSE_5M_REGRESSION"
                trend_r2 = _safe_float(row.get("trend_quality_r2"), None)
                trend_quality = _safe_float(
                    row.get("trend_quality_factor"), None
                )
                signal_quality = _safe_float(
                    row.get("signal_quality_factor"), None
                )
                if trend_r2 is not None and trend_quality is not None:
                    item += (
                        f", R²={trend_r2:.2f}"
                        f", 추세신뢰도={trend_quality * 100:.0f}%"
                    )
                if signal_quality is not None and signal_quality < 0.9999:
                    item += f", 종합신호신뢰도={signal_quality * 100:.0f}%"
            # Route diagnostics explain exchange selection, API response parsing,
            # and actual candle counts without imposing age-based score gates.
            route_diagnostics = row.get("exchange_diagnostics")
            if isinstance(route_diagnostics, list):
                route_summaries = []
                for route in route_diagnostics:
                    if not isinstance(route, dict):
                        continue
                    route_exchange = str(route.get("exchange") or "?")
                    route_status = str(route.get("status") or "UNKNOWN")
                    route_bars = int(_safe_float(route.get("trend_bars"), 0) or 0)
                    route_summary = f"{route_exchange}:{route_status}/{route_bars}x5m"
                    for label, fetch_key in (("5m", "five_minute_fetch"), ("1m", "one_minute_fetch")):
                        fetch = route.get(fetch_key)
                        if not isinstance(fetch, dict) or not fetch:
                            continue
                        ok = bool(fetch.get("success"))
                        raw_count = int(_safe_float(fetch.get("raw_rows"), 0) or 0)
                        parsed_count = int(_safe_float(fetch.get("parsed_rows"), 0) or 0)
                        code = str(fetch.get("message_code") or "-")
                        message = str(fetch.get("message") or "").strip()
                        fields = str(fetch.get("output2_fields") or "").strip()
                        detail = (
                            f"{label}={'OK' if ok else 'FAIL'}"
                            f"(raw={raw_count},parsed={parsed_count},code={code}"
                        )
                        if message:
                            detail += f",msg={message[:65]}"
                        if fields and fields != "[]":
                            detail += f",fields={fields[:65]}"
                        route_summary += " " + detail + ")"
                    route_summaries.append(route_summary)
                if route_summaries:
                    item += " routes=[" + ";".join(route_summaries[:4]) + "]"
            route_errors = row.get("exchange_errors")
            if isinstance(route_errors, list) and route_errors:
                item += " route_err=" + ";".join(str(error) for error in route_errors)[:100]
            reason = str(row.get("trend_reason") or "").strip()
            if reason:
                item += f" (추세 사유: {reason[:140]})"
            quality_items.append(item)
        if quality_items:
            lines.append("• 추세 품질 진단: " + " | ".join(quality_items)[:1800])

    # Show actual feed provenance so KIS data and external fallbacks are visible.
    source_rows = us_rows if mode == "KOR" else rows
    if isinstance(source_rows, dict):
        source_items = []
        source_labels = {
            "QQQ": "NASDAQ ETF",
            "SOXX": "반도체 ETF",
            "VIXY": "변동성 ETF",
            "USO": "원유 ETF",
            "IEF": "미국 국채 ETF",
            "UUP": "달러 ETF",
        }
        source_input_keys = (
            KOR_US_CONTEXT_KEYS if mode == "KOR" else USA_ETF_DISPLAY_ORDER
        )
        for key in source_input_keys:
            row = source_rows.get(key) if isinstance(source_rows.get(key), dict) else {}
            source = str(row.get("source") or "").strip()
            symbol = str(row.get("proxy_symbol") or row.get("symbol") or "").strip()
            if source:
                label = source_labels.get(key, key)
                source_items.append(f"{label}({key})={symbol or key}({source})")
        if source_items:
            lines.append("• 데이터 출처: " + " | ".join(source_items))

    source_errors = details.get("source_errors")
    if isinstance(source_errors, dict) and source_errors:
        diagnostic_items = []
        diagnostic_keys = (
            (*KOR_US_CONTEXT_KEYS, "KIS")
            if mode == "KOR" else (*USA_ETF_DISPLAY_ORDER, "KIS")
        )
        for key in diagnostic_keys:
            # ETF collector errors are keyed as ETF:<symbol>; support both
            # that canonical form and the older plain-symbol form.
            message = str(
                source_errors.get(key)
                or source_errors.get(f"ETF:{key}")
                or ""
            ).strip()
            if message:
                diagnostic_items.append(f"{key}: {message[:280]}")
        if diagnostic_items:
            lines.append("• 수집 진단: " + " | ".join(diagnostic_items)[:1600])

    missing = details.get("missing")
    if isinstance(missing, list) and missing:
        lines.append("• 미수신 입력: " + ", ".join(str(item) for item in missing))
    lines.append("• 판단 근거: " + str(result.get("reason") or "없음"))
    if mode == "USA":
        lines.append(
            _market_regime_usa_swing_trade_basis_line(
                result.get("swing_structure_trade")
            )
        )
    lines.append("• 실제 주문: /auto ON 및 독립적인 주문·리스크 조건 통과 시에만 허용")
    return "\n".join(lines)
def _market_regime_notify_fast_usa_timing(result, previous, source_key, now_kst):
    """Send a separate alert-only USA lead signal from two confirmed 1m samples."""
    result = result if isinstance(result, dict) else {}
    previous = previous if isinstance(previous, dict) else {}
    details = result.get("details")
    details = details if isinstance(details, dict) else {}
    signal = result.get("fast_timing_signal") or details.get("fast_timing_signal")
    signal = signal if isinstance(signal, dict) else {}

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    signal_direction = str(signal.get("direction") or "").upper().strip()
    signal_ready = (
        status in {"READY", "PARTIAL"}
        and bool(signal.get("ready"))
        and signal_direction in {"BULLISH", "BEARISH"}
    )
    if not signal_ready:
        signal_direction = ""

    # A single completed source sample can only be counted once.
    if str(source_key or "") == str(
        previous.get("telegram_fast_last_source_key") or ""
    ):
        hold = str(previous.get("telegram_fast_hold_direction") or "").upper()
        main_direction = str(result.get("direction") or "").upper()
        return False, hold in {"BULLISH", "BEARISH"} and hold != main_direction

    previous["telegram_fast_last_source_key"] = str(source_key or "")
    candidate = str(
        previous.get("telegram_fast_candidate_direction") or ""
    ).upper()
    try:
        candidate_count = max(
            0, int(previous.get("telegram_fast_candidate_count") or 0)
        )
    except (TypeError, ValueError, OverflowError):
        candidate_count = 0

    if signal_direction:
        candidate_count = candidate_count + 1 if candidate == signal_direction else 1
        previous["telegram_fast_candidate_direction"] = signal_direction
        previous["telegram_fast_candidate_count"] = min(2, candidate_count)
        previous["telegram_fast_neutral_count"] = 0
    else:
        previous["telegram_fast_candidate_direction"] = ""
        previous["telegram_fast_candidate_count"] = 0
        try:
            neutral_count = int(previous.get("telegram_fast_neutral_count") or 0) + 1
        except (TypeError, ValueError, OverflowError):
            neutral_count = 1
        previous["telegram_fast_neutral_count"] = min(3, neutral_count)
        if neutral_count >= 3:
            previous.pop("telegram_fast_hold_direction", None)
            previous.pop("telegram_fast_last_alert_direction", None)

    main_direction = str(result.get("direction") or "NEUTRAL").upper().strip()
    hold_direction = str(
        previous.get("telegram_fast_hold_direction") or ""
    ).upper().strip()
    sent = False

    if signal_direction and candidate_count >= 2:
        if signal_direction == main_direction:
            # The full engine has caught up; let its normal alert path proceed.
            previous.pop("telegram_fast_hold_direction", None)
            hold_direction = ""
        else:
            last_fast_alert = str(
                previous.get("telegram_fast_last_alert_direction") or ""
            ).upper()
            if last_fast_alert == signal_direction:
                # Keep suppressing a contradictory full-engine alert, but do not repeat.
                hold_direction = signal_direction
                previous["telegram_fast_hold_direction"] = signal_direction
            else:
                action = "BUY" if signal_direction == "BULLISH" else "SELL"
                label = "매수" if action == "BUY" else "매도"
                icon = "🟢" if action == "BUY" else "🔴"
                fast_score = _safe_float(signal.get("score"), None)
                fast_score_text = (
                    f"{fast_score:+.2f}/100"
                    if fast_score is not None else "산출 불가"
                )
                core_scores = signal.get("core_scores")
                core_scores = core_scores if isinstance(core_scores, dict) else {}
                qqq_score = _safe_float(core_scores.get("QQQ"), None)
                soxx_score = _safe_float(core_scores.get("SOXX"), None)
                core_text = (
                    f"QQQ={qqq_score:+.1f} | SOXX={soxx_score:+.1f}"
                    if qqq_score is not None and soxx_score is not None
                    else "QQQ/SOXX 동시 확인"
                )
                main_score = _safe_float(result.get("score"), None)
                main_score_text = (
                    f"{main_score:+.2f}/100"
                    if main_score is not None else "산출 불가"
                )
                main_light = {
                    "BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"
                }.get(main_direction, "⚪")
                lines = [
                    f"⚡ {icon} [USA] [DIRECTION] [FAST TIMING] "
                    f"[빠른 매매 타이밍] 조기 {label} 신호 확정",
                    f"• 단기 방향: {icon} {signal_direction} | 선행 신호: {action}",
                    f"• 단기 모멘텀: {fast_score_text} | {core_text}",
                    f"• 종합 Decision Engine: {main_light} {main_direction} "
                    f"| 총점: {main_score_text} | 합의도: "
                    f"{_safe_float(result.get('confidence'), 0.0):.0f}%",
                    _market_regime_timing_price_line(
                        "USA", signal_direction, now_kst=now_kst
                    ),
                    "• 확인 근거: QQQ와 SOXX 모두 KIS 완료 1분·5분 모멘텀이 같은 방향이며 "
                    "서로 다른 완료 1분 표본 2개에서 연속 확인",
                    "• 이 알림은 자동주문을 실행하지 않는 선행 신호입니다. "
                    "실제 주문은 기본 Decision Engine 방향과 기존 /auto·시간·세션·리스크 조건을 "
                    "별도로 통과해야 합니다.",
                ]
                try:
                    message = "\n".join(lines)
                    sent = bool(
                        send_telegram_message(
                            message, apply_direction_light=False
                        )
                    )
                except Exception as exc:
                    sent = False
                    log_event_keepalive(
                        "USA_FAST_TIMING_TELEGRAM_ERROR",
                        f"⚠️ [USA FAST TIMING] Telegram 전송 오류 "
                        f"| {type(exc).__name__}: {exc}",
                        interval_sec=60,
                    )
                if sent:
                    _market_regime_log_confirmed_timing_sheet(
                        "USA", signal_direction, message
                    )
                    now_kst = _as_kst_datetime(now_kst)
                    hold_direction = signal_direction
                    previous.update({
                        "telegram_fast_last_alert_direction": signal_direction,
                        "telegram_fast_hold_direction": signal_direction,
                        "last_timing_action": action,
                        "last_timing_direction": signal_direction,
                        "last_timing_source_key": source_key,
                        "last_timing_at": now_kst.isoformat(timespec="seconds"),
                    })
                    log_to_file(
                        f"✅ [USA FAST TIMING] 조기 {label} 신호 Telegram 전송 "
                        f"| direction={signal_direction} | score={fast_score_text} "
                        f"| source={source_key}"
                    )
                else:
                    # A failed send must not arm the contradictory-alert hold.
                    hold_direction = str(
                        previous.get("telegram_fast_hold_direction") or ""
                    ).upper()

    if hold_direction in {"BULLISH", "BEARISH"} and hold_direction == main_direction:
        previous.pop("telegram_fast_hold_direction", None)
        hold_direction = ""
    suppress_main = (
        hold_direction in {"BULLISH", "BEARISH"}
        and main_direction in {"BULLISH", "BEARISH"}
        and hold_direction != main_direction
    )
    return bool(sent), bool(suppress_main)


def _market_regime_notify_direction_change(mode, result, now_kst=None):
    """Send KOR timing as before; require two consecutive completed 5m bars for USA."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if mode not in ("KOR", "USA"):
        return False
    if result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False

    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    if not source_key:
        return False

    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return False
    notifications = state.get("notifications")
    if not isinstance(notifications, dict):
        notifications = {}
        state["notifications"] = notifications
    previous = notifications.get(mode)
    previous = previous if isinstance(previous, dict) else {}

    # The one-minute FAST path must not bypass USA completed-5m confirmation.
    fast_sent, suppress_main_alert = False, False

    if source_key == str(previous.get("telegram_last_source_key") or ""):
        return False

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    direction = str(result.get("direction") or "WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    score = _safe_float(result.get("score"), None)
    now_kst = _as_kst_datetime(now_kst)

    is_usa_soxx_structure_direction = (
        mode == "USA"
        and str(result.get("direction_source") or "") == "SOXX_STRUCTURE"
    )
    if mode == "USA" and not is_usa_soxx_structure_direction:
        fast_sent, suppress_main_alert = _market_regime_notify_fast_usa_timing(
            result, previous, source_key, now_kst
        )

    usa_consecutive_5m_sample = False
    usa_sample_bucket = None
    if mode == "USA":
        sample_bucket_value = _safe_float(
            result.get("usa_timing_5m_bucket"), None
        )
        if sample_bucket_value is None:
            alignment_detail = str(
                result.get("usa_timing_5m_diagnostic") or "5분봉 정렬 정보 없음"
            )
            alignment_logger = globals().get("log_event_keepalive")
            if callable(alignment_logger):
                alignment_logger(
                    "USA_TIMING_ALIGNMENT_WAIT",
                    f"⏳ [MARKET TIMING] USA 방향 알림 대기 "
                    f"| 사유={alignment_detail[:240]}",
                    interval_sec=60,
                )
            previous.update({
                "telegram_last_source_key": source_key,
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                "telegram_neutral_count": 0,
                "telegram_neutral_score": None,
                "telegram_neutral_candidate_action": "",
                "telegram_neutral_candidate_count": 0,
                "telegram_neutral_candidate_deltas": [],
            })
            previous.pop("telegram_last_5m_bucket", None)
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)

        usa_sample_bucket = int(sample_bucket_value)
        previous_bucket_value = _safe_float(
            previous.get("telegram_last_5m_bucket"), None
        )
        if previous_bucket_value is not None:
            previous_bucket = int(previous_bucket_value)
            if usa_sample_bucket <= previous_bucket:
                # Each completed 5m bar is counted once, regardless of 1m refreshes.
                previous["telegram_last_source_key"] = source_key
                notifications[mode] = previous
                _market_regime_state_save()
                return bool(fast_sent)
            usa_consecutive_5m_sample = usa_sample_bucket == previous_bucket + 1

        previous["telegram_last_5m_bucket"] = usa_sample_bucket
        previous["telegram_last_5m_sample_key"] = f"USA5M:{usa_sample_bucket}"

    neutral_reset = {
        "telegram_neutral_count": 0,
        "telegram_neutral_score": None,
        "telegram_neutral_candidate_action": "",
        "telegram_neutral_candidate_count": 0,
        "telegram_neutral_candidate_deltas": [],
    }

    if mode == "USA":
        score_qualifies = is_usa_soxx_structure_direction or (
            score is not None
            and (
                (direction == "BULLISH" and score >= USA_TIMING_MIN_SCORE)
                or (direction == "BEARISH" and score <= -USA_TIMING_MIN_SCORE)
            )
        )
        usa_directional_ready = (
            status == "READY"
            and confidence >= 60.0
            and score_qualifies
        )
        if not usa_directional_ready:
            wait_reason = (
                f"status={status} confidence={confidence:.1f}% "
                f"score={score if score is not None else 'N/A'} "
                f"direction={direction}"
            )
            wait_logger = globals().get("log_event_keepalive")
            if callable(wait_logger):
                wait_logger(
                    "USA_TIMING_DIRECTION_QUALIFICATION_WAIT",
                    f"⏳ [MARKET TIMING] USA 방향 알림 조건 미충족 | {wait_reason}",
                    interval_sec=60,
                )
            previous.update({
                "telegram_last_source_key": source_key,
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                **neutral_reset,
            })
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)
        directional_ready = True
        neutral_ready = False
    else:
        # Preserve the existing KOR timing policy and two-distinct-sample behavior.
        directional_ready = status == "READY" or (
            status == "PARTIAL" and confidence >= 60.0
        )
        neutral_ready = (
            status in {"READY", "PARTIAL"}
            and score is not None
            and confidence >= 60.0
        )

    if direction not in {"BULLISH", "BEARISH", "NEUTRAL"}:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)
    if direction in {"BULLISH", "BEARISH"} and not directional_ready:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)
    if direction == "NEUTRAL" and not neutral_ready:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    action = ""
    confirmation_text = ""

    if direction in {"BULLISH", "BEARISH"}:
        candidate = str(
            previous.get("telegram_candidate_direction") or ""
        ).upper()
        try:
            candidate_count = max(
                0, int(previous.get("telegram_candidate_count") or 0)
            )
        except (TypeError, ValueError, OverflowError):
            candidate_count = 0

        if mode == "USA":
            candidate_count = (
                candidate_count + 1
                if candidate == direction and usa_consecutive_5m_sample
                else 1
            )
            required_samples = USA_TIMING_CONFIRM_BARS
            confirmation_text = (
                "서로 다른 연속 완료 5분봉 2개에서 같은 방향 연속 확인"
            )
        else:
            candidate_count = candidate_count + 1 if candidate == direction else 1
            required_samples = 2
            confirmation_text = "서로 다른 완료 표본 2개에서 같은 방향 연속 확인"

        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": direction,
            "telegram_candidate_count": min(required_samples, candidate_count),
            **neutral_reset,
        })
        if candidate_count < required_samples:
            if mode == "USA":
                progress_logger = globals().get("log_to_file")
                if callable(progress_logger):
                    progress_logger(
                        f"⏳ [MARKET TIMING] USA {direction} 확인 진행 "
                        f"{candidate_count}/{required_samples} "
                        f"| score={score:+.2f} 합의도={confidence:.0f}% "
                        f"| 5m_bucket={usa_sample_bucket}"
                    )
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)
        action = "BUY" if direction == "BULLISH" else "SELL"
    else:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    if mode == "KOR":
        windows_getter = globals().get("get_trade_allowed_windows")
        live_config = globals().get("LIVE_CONFIG")
        try:
            if not callable(windows_getter):
                raise RuntimeError("KOR trade-window policy is unavailable")
            settings = live_config if isinstance(live_config, dict) else {}
            kor_window = (windows_getter(settings) or {}).get("KOR") or {}
            cutoff = kor_window.get("end" if action == "BUY" else "sell_end")
            if cutoff is None or not hasattr(cutoff, "strftime"):
                raise RuntimeError("KOR timing alert cutoff is unavailable")
            timing_alert_allowed = now_kst.strftime("%H%M") < cutoff.strftime("%H%M")
        except Exception as exc:
            timing_alert_allowed = False
            log_event_keepalive(
                "KOR_TIMING_ALERT_WINDOW_ERROR",
                f"⚠️ [KOR TIMING] 마감시간 확인 실패 — 타이밍 알림 차단 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )
        if not timing_alert_allowed:
            previous.update({
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                **neutral_reset,
            })
            notifications[mode] = previous
            _market_regime_state_save()
            return False

    if suppress_main_alert:
        suppress_logger = globals().get("log_event_keepalive")
        if callable(suppress_logger):
            suppress_logger(
                f"USA_TIMING_MAIN_ALERT_SUPPRESSED_{direction}",
                f"⏭️ [MARKET TIMING] USA 기본 방향 알림 보류 "
                f"| 선행 FAST 알림 방향과 충돌 | 현재={direction}",
                interval_sec=300,
            )
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    action_label = "매수 타이밍" if action == "BUY" else "매도 타이밍"
    action_icon = "🟢" if action == "BUY" else "🔴"
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"

    previous_timing_action = str(previous.get("last_timing_action") or "").upper()
    previous_alert_direction = str(previous.get("last_timing_direction") or "").upper()
    if previous_timing_action == action and (
        (direction == "NEUTRAL" and previous_alert_direction == "NEUTRAL")
        or (direction != "NEUTRAL" and previous_alert_direction == direction)
    ):
        notifications[mode] = previous
        _market_regime_state_save()
        return False

    if is_usa_soxx_structure_direction:
        structure_label = (
            "SOXX HH/HL = BULLISH"
            if direction == "BULLISH"
            else "SOXX LH/LL = BEARISH"
        )
        lines = [
            (
                f"{action_icon} [USA] [DIRECTION] [DECISION ENGINE] "
                f"[매매 타이밍] [SOXX STRUCTURE] {direction} 방향 확정"
            ),
            f"• 공식 방향: {structure_label}",
            f"• 방향 확인: {direction} {USA_TIMING_CONFIRM_BARS}/{USA_TIMING_CONFIRM_BARS} 완료 "
            "(서로 다른 연속 완료 5분봉 기준)",
            "• 판정 기준: SOXX HH/HL·LH/LL 구조만 공식 방향으로 사용합니다.",
            "• 신규 진입: SOXX BOS 및 서로 다른 완료 1분봉 2회 확인 후 별도 진행",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            "• 이 메시지는 방향 상태 알림이며 신규 매수·매도 주문 지시가 아닙니다.",
        ]
    else:
        if mode == "USA":
            confirmation_line = (
                f"• 방향 확인: {direction} {USA_TIMING_CONFIRM_BARS}/"
                f"{USA_TIMING_CONFIRM_BARS} 완료 (서로 다른 연속 완료 5분봉 기준)"
            )
            qualification_line = (
                "• 확정 조건: READY · 합의도 60% 이상 · 총점 ±15 이상 · "
                "SOXX 완료 5분봉"
            )
        else:
            confirmation_line = (
                f"• 방향 확인: {direction} 2/2 완료 (서로 다른 완료 표본 기준)"
            )
            qualification_line = ""

        lines = [
            f"{action_icon} [{mode}] [DIRECTION] [DECISION ENGINE] [매매 타이밍] {action_label} 확정",
            f"• 시장 판단: {direction} | 알림 동작: {action}",
            f"• 총점: {score_text} | 방향 합의도: {confidence:.0f}%",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            confirmation_line,
            f"• 확인 근거: {confirmation_text}",
        ]
        if qualification_line:
            lines.append(qualification_line)
        lines.append(
            "• 이 메시지는 시장 타이밍 알림이며 실제 주문은 /auto, 워크시트 시간, 세션, 리스크 조건을 별도로 통과해야 합니다."
        )
        lines.insert(3, _market_regime_timing_price_line(mode, direction, now_kst=now_kst))

    message = "\n".join(lines)

    try:
        sent = bool(send_telegram_message(message, apply_direction_light=False))
    except Exception as exc:
        sent = False
        log_event_keepalive(
            f"MARKET_TIMING_TELEGRAM_ERROR_{mode}",
            f"⚠️ [MARKET TIMING] {mode} {action_label} Telegram 오류 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
    if not sent:
        delivery_logger = globals().get("log_event_keepalive")
        if callable(delivery_logger):
            delivery_logger(
                f"MARKET_TIMING_TELEGRAM_NOT_DELIVERED_{mode}",
                f"⚠️ [MARKET TIMING] {mode} {action_label} 확정 후 Telegram 미전달 "
                f"| direction={direction} score={score_text} "
                f"consensus={confidence:.0f}% source={source_key}",
                interval_sec=60,
            )
        notifications[mode] = previous
        _market_regime_state_save()
        return False

    if not is_usa_soxx_structure_direction:
        _market_regime_log_confirmed_timing_sheet(mode, direction, message)
    previous.update({
        "last_timing_action": action,
        "last_timing_direction": direction,
        "last_timing_source_key": source_key,
        "last_timing_at": now_kst.isoformat(timespec="seconds"),
    })
    notifications[mode] = previous
    _market_regime_state_save()
    sample_label = (
        f" | 5m_bucket={usa_sample_bucket}" if mode == "USA" else ""
    )
    log_to_file(
        f"✅ [MARKET TIMING] {mode} {action_label} Telegram 전송 "
        f"| direction={direction} | score={score_text} | source={source_key}"
        f"{sample_label}"
    )
    return True

def _market_regime_read_last_usa_status_message_from_log():
    """Recover the previous full USA status from the active/dated server logs.

    This is a one-time migration path for state files created before
    last_status_messages was persisted. It reads only existing SnowBall logs.
    """
    import os
    import re

    active_path = str(globals().get("LOG_ACTIVE_FILE") or "").strip()
    log_dir = str(globals().get("LOG_DIR") or "").strip()
    paths = []
    if active_path:
        paths.append(active_path)
    if log_dir and os.path.isdir(log_dir):
        try:
            archives = sorted(
                (
                    os.path.join(log_dir, name)
                    for name in os.listdir(log_dir)
                    if re.fullmatch(r"server_\d{8}\.log", name)
                ),
                reverse=True,
            )
            paths.extend(archives[:2])
        except OSError:
            pass

    timestamp_pattern = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s*(.*)$")
    title_marker = "[USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE]"
    matches = []
    for path in paths:
        try:
            if not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(0, os.SEEK_END)
                file_size = handle.tell()
                handle.seek(max(0, file_size - 4 * 1024 * 1024), os.SEEK_SET)
                lines = handle.read().splitlines()
        except (OSError, UnicodeError):
            continue

        current_log_time = ""
        for index, raw_line in enumerate(lines):
            match = timestamp_pattern.match(raw_line)
            if match:
                current_log_time = match.group(1)
                clean_line = match.group(2)
            else:
                clean_line = raw_line
            if title_marker not in clean_line or "최종 방향:" not in clean_line:
                continue

            message_lines = [clean_line]
            for following in lines[index + 1:]:
                if timestamp_pattern.match(following):
                    break
                message_lines.append(following)
            message = "\n".join(message_lines).strip()
            evaluation_match = re.search(
                r"평가 시각:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) KST",
                message,
            )
            evaluated_at = (
                evaluation_match.group(1).replace(" ", "T") + "+09:00"
                if evaluation_match else current_log_time.replace(" ", "T") + "+09:00"
                if current_log_time else ""
            )
            direction_match = re.search(
                r"최종 방향:\s*(BULLISH|BEARISH|WAIT)",
                clean_line,
            )
            status_match = re.search(r"구조 판정:\s*([A-Z_]+)", message)
            matches.append({
                "message": message,
                "created_at": evaluated_at,
                "direction": direction_match.group(1) if direction_match else "WAIT",
                "status": status_match.group(1) if status_match else "UNKNOWN",
                "source_key": "",
                "direction_source": "SOXX_STRUCTURE",
                "recovered_from_log": True,
            })

    if not matches:
        return None
    matches.sort(key=lambda item: str(item.get("created_at") or ""))
    return matches[-1]


def _market_regime_startup_direction_notice(mode, result=None, now_kst=None):
    """Send a live restart direction; only KOR may use a saved direction snapshot."""
    mode = str(mode or "").upper().strip()
    pending = LIVE_CONFIG.get("_STARTUP_DIRECTION_NOTICE_PENDING")
    if mode not in ("KOR", "USA") or not isinstance(pending, set) or mode not in pending:
        return False
    if not _market_regime_mode_selected(mode):
        return False

    now_kst = _as_kst_datetime(now_kst)
    result = result if isinstance(result, dict) else {}
    status = str(result.get("status") or "").upper().strip()
    direction = str(result.get("direction") or "").upper().strip()
    is_usa_structure_direction = (
        mode == "USA"
        and str(result.get("direction_source") or "") == "SOXX_STRUCTURE"
    )
    reference = (
        result.get("composite_reference")
        if isinstance(result.get("composite_reference"), dict) else {}
    )
    score = _safe_float(
        reference.get("score") if is_usa_structure_direction else result.get("score"),
        None,
    )
    if mode == "USA":
        # SOXX structure alone defines the current direction. Reference-model
        # consensus and 5m persistence confirmation must not suppress a valid
        # HH/HL or LH/LL direction notice; entry confirmation remains separate.
        has_current_direction = bool(
            result.get("evaluated")
            and not result.get("duplicate_bar")
            and is_usa_structure_direction
            and status == "READY"
            and direction in {"BULLISH", "BEARISH"}
        )
    else:
        has_current_direction = bool(
            result.get("evaluated")
            and not result.get("duplicate_bar")
            and status in {"READY", "PARTIAL"}
            and direction in {"BULLISH", "BEARISH"}
            and score is not None
        )

    restored_direction = False
    restored_at = ""
    restored_last_status = ""
    restored_sample_count = 0
    restored_sample_bucket = None
    confidence = 0.0
    restored_usa_structure = None
    if mode == "USA":
        # Prefer the exact last full Decision Engine status captured by the prior
        # process. This is the historical final message the user expects on restart.
        try:
            saved_status_state = _market_regime_state_load()
            saved_status_messages = (
                saved_status_state.get("last_status_messages")
                if isinstance(saved_status_state, dict)
                and not bool(saved_status_state.get("state_load_error"))
                else {}
            )
            saved_status = (
                saved_status_messages.get("USA")
                if isinstance(saved_status_messages, dict) else {}
            )
            saved_status = saved_status if isinstance(saved_status, dict) else {}
            saved_message = str(saved_status.get("message") or "").strip()
            saved_message_at = str(saved_status.get("created_at") or "").strip()
            if not saved_message:
                log_reader = globals().get(
                    "_market_regime_read_last_usa_status_message_from_log"
                )
                recovered_status = log_reader() if callable(log_reader) else None
                if isinstance(recovered_status, dict):
                    saved_status = recovered_status
                    saved_message = str(saved_status.get("message") or "").strip()
                    saved_message_at = str(saved_status.get("created_at") or "").strip()
            if (
                saved_message
                and "[USA] [DIRECTION] [DECISION ENGINE]" in saved_message.splitlines()[0]
                and "[SOXX STRUCTURE]" in saved_message.splitlines()[0]
            ):
                saved_lines = saved_message.splitlines()
                saved_title = saved_lines[0].strip()
                saved_body = "\n".join(saved_lines[1:]).strip()
                restore_header = (
                    "🧾 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 이전 최종 상태 복원"
                )
                restore_intro = (
                    f"• 원본 최종 메시지 제목: {saved_title}\n"
                    f"• 원본 평가 시각: {saved_message_at or '기록 없음'} KST\n"
                    "• 아래 본문은 재시작 직전 마지막 Decision Engine 최종 평가를 저장된 그대로 복원한 내용입니다.\n"
                )
                restore_footer = (
                    "\n• 이 알림은 저장된 이전 평가 메시지 복원입니다. 신규 방향 판정·매수·매도 주문 지시가 아닙니다.\n"
                    "• 최신 SOXX 완료봉 평가는 복원 메시지 다음부터 새로 진행합니다."
                )
                restore_message = "\n".join(
                    part for part in (restore_header, restore_intro + saved_body + restore_footer)
                    if part
                )
                # Stay below Telegram's message limit while preserving the leading
                # decision, structure, ETF scores, and trade-basis details.
                if len(restore_message) > 3900:
                    available = max(500, 3900 - len(restore_header) - len(restore_intro) - len(restore_footer) - 80)
                    saved_body = saved_body[:available].rstrip()
                    saved_body += "\n• 긴 참고 진단의 후반부는 Telegram 메시지 길이 제한으로 생략했습니다."
                    restore_message = "\n".join(
                        part for part in (
                            restore_header,
                            restore_intro + saved_body + restore_footer,
                        ) if part
                    )
                sent = False
                try:
                    sent = bool(send_telegram_message(
                        restore_message, apply_direction_light=False
                    ))
                except Exception as exc:
                    log_event_keepalive(
                        "STARTUP_USA_FULL_STATUS_RESTORE_ERROR",
                        "⚠️ [USA] 이전 최종 메시지 복원 전송 실패 "
                        f"| {type(exc).__name__}: {str(exc)[:140]}",
                        interval_sec=60,
                    )
                    return False
                if not sent:
                    log_to_file(
                        "⚠️ [USA] 이전 최종 메시지 복원 미전송 — 시작 알림 대기 상태 유지"
                    )
                    return False
                if bool(saved_status.get("recovered_from_log")):
                    try:
                        state = _market_regime_state_load()
                        if isinstance(state, dict) and not bool(state.get("state_load_error")):
                            saved_messages = state.setdefault("last_status_messages", {})
                            if not isinstance(saved_messages, dict):
                                saved_messages = {}
                                state["last_status_messages"] = saved_messages
                            saved_messages["USA"] = {
                                key: value for key, value in saved_status.items()
                                if key != "recovered_from_log"
                            }
                            _market_regime_state_save()
                    except Exception as migration_error:
                        log_to_file(
                            "⚠️ [USA] 로그에서 복원한 마지막 메시지 상태 저장 실패 "
                            f"| {type(migration_error).__name__}: {str(migration_error)[:120]}"
                        )
                pending.discard("USA")
                LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
                log_to_file(
                    "✅ [USA] 이전 최종 Decision Engine 메시지 복원 전송 완료 "
                    f"| direction={saved_status.get('direction') or 'WAIT'} "
                    f"| evaluated_at={saved_message_at or 'UNKNOWN'}"
                )
                return True
        except Exception as saved_status_error:
            log_to_file(
                "⚠️ [USA] 이전 최종 메시지 복원 경로 오류 — 저장된 피벗 복원으로 전환 "
                f"| {type(saved_status_error).__name__}: {str(saved_status_error)[:140]}"
            )

    if mode == "USA" and not has_current_direction:
        # Backward-compatible fallback: restore the persisted SOXX HH/HL or LH/LL structure.
        # Do not use the separate ETF-score direction snapshot as a substitute.
        try:
            saved_state = _market_regime_state_load()
            saved_markets = (
                saved_state.get("markets")
                if isinstance(saved_state, dict)
                and not bool(saved_state.get("state_load_error"))
                else {}
            )
            saved_market = (
                saved_markets.get("USA")
                if isinstance(saved_markets, dict) else {}
            )
            saved_market = saved_market if isinstance(saved_market, dict) else {}
            saved_snapshot = saved_market.get("last_swing_structure_snapshot")
            if isinstance(saved_snapshot, dict):
                saved_direction = str(
                    saved_snapshot.get("direction") or ""
                ).upper().strip()
                saved_pattern = str(
                    saved_snapshot.get("pattern") or ""
                ).upper().strip()
                expected_pattern = (
                    "HH_HL" if saved_direction == "BULLISH"
                    else "LH_LL" if saved_direction == "BEARISH"
                    else ""
                )

                def _startup_pivot(raw, expected_label):
                    if not isinstance(raw, dict):
                        return None
                    price = _safe_float(raw.get("price"), None)
                    index = _safe_float(raw.get("index"), None)
                    timestamp = _safe_float(raw.get("timestamp"), None)
                    if (
                        price is None or price <= 0.0
                        or index is None or index < 0.0
                        or timestamp is None or timestamp <= 0.0
                    ):
                        return None
                    return {
                        "label": expected_label,
                        "index": int(index),
                        "timestamp": timestamp,
                        "price": price,
                    }

                high_label, low_label = (
                    ("HH", "HL") if saved_direction == "BULLISH"
                    else ("LH", "LL")
                )
                saved_high = _startup_pivot(saved_snapshot.get("high"), high_label)
                saved_low = _startup_pivot(saved_snapshot.get("low"), low_label)
                if (
                    saved_direction in ("BULLISH", "BEARISH")
                    and saved_pattern == expected_pattern
                    and saved_high is not None
                    and saved_low is not None
                ):
                    restored_usa_structure = {
                        "direction": saved_direction,
                        "pattern": saved_pattern,
                        "high": saved_high,
                        "low": saved_low,
                        "confirmed_at": str(
                            saved_snapshot.get("confirmed_at") or ""
                        ).strip(),
                        "structure_key": str(
                            saved_snapshot.get("structure_key") or ""
                        ).strip(),
                        "legacy": False,
                    }
            if restored_usa_structure is None:
                # Upgrade compatibility: older builds saved the last
                # delivered structure direction/key but not its pivot values.
                legacy_direction = str(
                    saved_market.get("last_swing_structure_notice_direction") or ""
                ).upper().strip()
                if legacy_direction in ("BULLISH", "BEARISH"):
                    restored_usa_structure = {
                        "direction": legacy_direction,
                        "pattern": (
                            "HH_HL" if legacy_direction == "BULLISH" else "LH_LL"
                        ),
                        "high": None,
                        "low": None,
                        "confirmed_at": "",
                        "structure_key": str(
                            saved_market.get("last_swing_structure_notice_key") or ""
                        ).strip(),
                        "legacy": True,
                    }
            if restored_usa_structure is None:
                # Some prior versions persisted the confirmed SOXX direction
                # without the separate structure-notice snapshot. Accept it
                # only when it is explicitly SOXX-sourced and passed the
                # same confidence + two-distinct-5m-sample confirmation gate.
                confirmed_direction = str(
                    saved_market.get("last_confirmed_direction") or ""
                ).upper().strip()
                confirmed_source = str(
                    saved_market.get("last_confirmed_direction_source") or ""
                ).upper().strip()
                confirmed_confidence = _safe_float(
                    saved_market.get("last_confirmed_confidence"), 0.0
                )
                confirmed_samples = int(
                    _safe_float(saved_market.get("last_confirmed_sample_count"), 0) or 0
                )
                confirmed_bucket = _safe_float(
                    saved_market.get("last_confirmed_sample_bucket"), None
                )
                if (
                    confirmed_direction in ("BULLISH", "BEARISH")
                    and confirmed_source == "SOXX_STRUCTURE"
                    and confirmed_confidence >= 60.0
                    and confirmed_samples >= int(USA_TIMING_CONFIRM_BARS)
                    and confirmed_bucket is not None
                ):
                    restored_usa_structure = {
                        "direction": confirmed_direction,
                        "pattern": (
                            "HH_HL" if confirmed_direction == "BULLISH" else "LH_LL"
                        ),
                        "high": None,
                        "low": None,
                        "confirmed_at": str(
                            saved_market.get("last_confirmed_at") or ""
                        ).strip(),
                        "structure_key": str(
                            saved_market.get("last_confirmed_source_key") or ""
                        ).strip(),
                        "legacy": True,
                    }
        except Exception as restore_error:
            log_to_file(
                f"⚠️ [USA] 재시작 마지막 SOXX 구조 복원 실패 "
                f"| {type(restore_error).__name__}: {restore_error}"
            )

    # The generic last-confirmed direction remains KOR-only. USA uses the
    # dedicated SOXX structure snapshot above, never the ETF-score direction.
    if not has_current_direction and mode != "USA":
        try:
            saved_state = _market_regime_state_load()
            saved_markets = (
                saved_state.get("markets")
                if isinstance(saved_state, dict)
                and not bool(saved_state.get("state_load_error"))
                else {}
            )
            saved_market = (
                saved_markets.get(mode)
                if isinstance(saved_markets, dict) else {}
            )
            saved_market = saved_market if isinstance(saved_market, dict) else {}
            saved_direction = str(
                saved_market.get("last_confirmed_direction")
                or saved_market.get("last_direction")
                or ""
            ).upper().strip()
            saved_source = str(
                saved_market.get("last_confirmed_direction_source") or ""
            ).upper().strip()
            saved_confidence = _safe_float(
                saved_market.get("last_confirmed_confidence"), 0.0
            )
            try:
                saved_sample_count = max(
                    0, int(saved_market.get("last_confirmed_sample_count") or 0)
                )
            except (TypeError, ValueError, OverflowError):
                saved_sample_count = 0
            saved_sample_bucket = _safe_float(
                saved_market.get("last_confirmed_sample_bucket"), None
            )
            if mode == "USA" and saved_direction in ("BULLISH", "BEARISH"):
                saved_usa_direction_is_confirmed = bool(
                    saved_source == "SOXX_STRUCTURE"
                    and saved_confidence >= 60.0
                    and saved_sample_count >= int(USA_TIMING_CONFIRM_BARS)
                    and saved_sample_bucket is not None
                )
                if not saved_usa_direction_is_confirmed:
                    log_to_file(
                        f"⚠️ [USA] 저장 방향 복원 제외 "
                        f"| direction={saved_direction} "
                        f"| confidence={saved_confidence:.1f}% "
                        f"| confirmation={saved_sample_count}/{USA_TIMING_CONFIRM_BARS} "
                        f"| source={saved_source or 'UNKNOWN'} "
                        "| reason=CONFIRMATION_REQUIREMENTS_NOT_MET"
                    )
                    saved_direction = ""
            if saved_direction in ("BULLISH", "BEARISH"):
                direction = saved_direction
                restored_direction = True
                restored_at = str(saved_market.get("last_confirmed_at") or "").strip()
                restored_last_status = str(
                    saved_market.get("last_confirmed_status") or "LEGACY"
                ).upper().strip()
                is_usa_structure_direction = (
                    mode == "USA" and saved_source == "SOXX_STRUCTURE"
                )
                score = _safe_float(
                    saved_market.get("last_confirmed_score"), None
                )
                confidence = saved_confidence
                restored_sample_count = saved_sample_count
                restored_sample_bucket = saved_sample_bucket
                status = "RESTORED"
        except Exception as restore_error:
            log_to_file(
                f"⚠️ [{mode}] 재시작 마지막 확정 방향 복원 실패 "
                f"| {type(restore_error).__name__}: {restore_error}"
            )

    has_direction = has_current_direction or restored_direction
    session = get_usa_session(now_kst) if mode == "USA" else (
        "REGULAR"
        if now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= now_kst.time().replace(tzinfo=None) < dtime(15, 30)
        else "CLOSED"
    )

    if restored_usa_structure is not None:
        saved_direction = restored_usa_structure["direction"]
        saved_pattern = restored_usa_structure["pattern"]
        if saved_direction == "BULLISH":
            light = "🟢"
            direction_label = "BULLISH (상승)"
            structure_label = "HH/HL 상승 구조"
            prior_action = "SOXL 매수(BUY) / SOXS 보유 시 매도(SELL)"
        else:
            light = "🔴"
            direction_label = "BEARISH (하락)"
            structure_label = "LH/LL 하락 구조"
            prior_action = "SOXS 매수(BUY) / SOXL 보유 시 매도(SELL)"

        high = restored_usa_structure.get("high")
        low = restored_usa_structure.get("low")
        if isinstance(high, dict) and isinstance(low, dict):
            pivot_line = (
                "• 마지막 SOXX 피벗: {} #{} {}{} | {} #{} {}{}".format(
                    high["label"], high["index"], "$", format(high["price"], ",.4f"),
                    low["label"], low["index"], "$", format(low["price"], ",.4f"),
                )
            )
        else:
            pivot_line = "• 피벗 가격: 이전 버전에서 상세 피벗은 저장되지 않았습니다."

        confirmed_at = restored_usa_structure.get("confirmed_at") or "기록 없음"
        quote = {}
        quote_loader = globals().get("_market_regime_usa_soxl_reference_quote")
        quote_formatter = globals().get("_market_regime_usa_soxl_quote_text")
        try:
            if callable(quote_loader):
                quote = quote_loader()
            quote_text = (
                quote_formatter(quote)
                if callable(quote_formatter) else "N/A"
            )
        except Exception:
            quote_text = "N/A"

        message = (
            f"{light} [USA] [DIRECTION] [STARTUP STRUCTURE] 재시작 후 마지막 구조 상태 복원\n"
            f"• 이전 마지막 확정 방향: {direction_label}\n"
            f"• 이전 마지막 SOXX 구조: {structure_label}\n"
            f"{pivot_line}\n"
            f"• 마지막 구조 확정 시각: {confirmed_at} KST\n"
            f"• SOXL 현재가: {quote_text}\n"
            f"• 과거 구조의 매매 방향: {prior_action}\n"
            f"• 세션: {session} | 복원 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST\n"
            "• 이 알림은 저장된 과거 상태 복원입니다. 신규 매매 신호나 주문 지시가 아닙니다.\n"
            "• 최신 SOXX 완료봉을 다시 확인하기 전까지 새 진입 판단은 대기합니다."
        )
        try:
            sent = bool(send_telegram_message(message, apply_direction_light=False))
        except Exception as exc:
            log_event_keepalive(
                "STARTUP_USA_STRUCTURE_RESTORE_ERROR",
                f"⚠️ [USA] 재시작 마지막 구조 알림 전송 실패 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            return False
        if not sent:
            return False

        pending.discard("USA")
        LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
        log_to_file(
            "✅ [USA] 재시작 마지막 SOXX 구조 상태 복원 알림 전송 완료 "
            f"| direction={saved_direction} | pattern={saved_pattern} "
            f"| legacy={restored_usa_structure.get('legacy', False)}"
        )
        return True

    if not has_direction:
        # No saved direction is available: send one immediate WAIT notice.
        # A successful delivery below consumes this process's startup latch.
        wait_sent = LIVE_CONFIG.get("_STARTUP_DIRECTION_WAIT_NOTICE_SENT")
        if not isinstance(wait_sent, set):
            wait_sent = set()
            LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = wait_sent
        if mode in wait_sent:
            return False

        status_text = status if status else "INITIALIZING"
        if (
            mode == "USA"
            and is_usa_structure_direction
            and direction in ("BULLISH", "BEARISH")
        ):
            status_text = "최신 SOXX 완료봉 재평가 대기"
        startup_wait_guidance = (
            "• SOXX HH/HL·LH/LL 구조 확인 전까지 공식 방향은 WAIT입니다.\n"
            "• 신규 진입: BOS 및 완료 1분봉 2회 확인 후 진행\n"
            if mode == "USA"
            else "• 첫 유효한 상승·하락 방향이 계산되면 별도 알림을 전송합니다.\n"
        )
        startup_label = "[DECISION ENGINE]"
        score_label = "6개 ETF 참고 점수" if is_usa_structure_direction else "총점 참고"
        score_text = (
            f" | {score_label}: {score:+.2f}/100"
            if score is not None else ""
        )
        message = (
            f"🧭 [{mode}] [DIRECTION] {startup_label} [STARTUP DIRECTION] "
            "재시작 후 현재 방향 확인 대기\n"
            "• 현재 방향: 최신 완료봉 데이터 확인 중\n"
            f"• 판정 상태: 방향 산출 대기 ({status_text}){score_text}\n"
            f"{startup_wait_guidance}"
            f"• 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST\n"
            "• 상태 안내 전용이며 신규 매수·매도 주문 지시가 아닙니다."
        )
        try:
            sent = bool(send_telegram_message(message, apply_direction_light=False))
        except Exception as exc:
            log_event_keepalive(
                f"STARTUP_DIRECTION_WAIT_NOTICE_ERROR_{mode}",
                f"⚠️ [{mode}] 재시작 방향 확인 대기 텔레그램 전송 실패 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            return False
        if not sent:
            return False

        wait_sent.add(mode)
        LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = wait_sent

        # The one-shot startup message (restored state or WAIT) is not a
        # trade signal. Normal new-structure alerts remain independent.
        pending.discard(mode)
        LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
        log_to_file(
            f"✅ [{mode}] 재시작 방향 확인 대기 텔레그램 전송 완료 "
            f"| startup_notice_pending=NO | reason=WAIT_NOTICE_SENT"
        )
        return True

    confidence = (
        confidence
        if restored_direction
        else _safe_float(
            reference.get("confidence") if is_usa_structure_direction else result.get("confidence"),
            0.0,
        )
    )
    if restored_direction:
        confirmation_progress = (
            "• 진입 조건: 새 완료봉 데이터로 최신 구조 방향 재확인 중"
        )
    elif is_usa_structure_direction:
        confirmation_progress = (
            "• 진입 조건: SOXX 구조 방향 확정 후 BOS 및 "
            "완료 1분봉 2회 확인을 통과해야 진입"
        )
    else:
        confirmation_progress = _market_regime_confirmation_progress(
            mode, result, now_kst=now_kst
        )

    light = "🟢" if direction == "BULLISH" else "🔴"
    label = "BULLISH (상승)" if direction == "BULLISH" else "BEARISH (하락)"
    confidence_text = (
        f" | 6개 ETF 참고 합의도: {confidence:.0f}%"
        if is_usa_structure_direction and confidence > 0
        else (
            f" | 방향 합의도: {confidence:.0f}%"
            if status == "READY" or confidence > 0 else ""
        )
    )
    startup_label = "[DECISION ENGINE]"
    score_label = "6개 ETF 참고 점수" if is_usa_structure_direction else "종합 점수"
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"
    status_text = (
        f"저장 복원 (마지막 판정 {restored_last_status or '확정'})"
        if restored_direction else status
    )
    restored_note = ""
    if restored_direction:
        restored_note = (
            "\n• 방향 기준: 저장된 마지막 확정 방향"
            + (f" | 저장 시각: {restored_at.replace('T', ' ', 1)}" if restored_at else "")
            + f"\n• 확정 근거: 연속 완료 5분봉 {restored_sample_count}/{USA_TIMING_CONFIRM_BARS}"
            + "\n• 현재 방향은 새 완료봉 데이터로 재확인 중입니다."
        )
    direction_line = (
        f"• 마지막 확정 방향(저장 복원): {label}"
        if restored_direction else f"• 현재 방향: {label}"
    )
    startup_title = (
        "재시작 후 마지막 확정 방향 복원"
        if restored_direction else "재시작 후 현재 방향 확인"
    )
    message = (
        f"{light} [{mode}] [DIRECTION] {startup_label} [STARTUP DIRECTION] "
        f"{startup_title}\n"
        f"{direction_line}\n"
        f"• {score_label}: {score_text} | 구조 판정: {status_text}"
        f"{confidence_text}\n"
        f"{confirmation_progress}\n"
        f"• 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST"
        f"{restored_note}"
        "\n• 공식 방향은 SOXX HH/HL·LH/LL 구조로만 판정합니다."
    )
    try:
        sent = bool(send_telegram_message(message, apply_direction_light=False))
    except Exception as exc:
        log_event_keepalive(
            f"STARTUP_DIRECTION_NOTICE_ERROR_{mode}",
            f"⚠️ [{mode}] 재시작 현재 방향 텔레그램 전송 실패 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return False
    if not sent:
        return False

    # Startup direction is a Telegram/file-log status notice only.
    # It is not an /auto on trade event and must never create a worksheet row.
    pending.discard(mode)
    LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
    score_log = f"{score:+.2f}" if score is not None else "N/A"
    log_to_file(
        f"✅ [{mode}] 재시작 현재 방향 텔레그램 전송 완료 "
        f"| direction={direction} | score={score_log} "
        f"| source={'RESTORED' if restored_direction else 'CURRENT'} "
        f"| status={status_text}"
    )
    return True



def _market_regime_notify_structure_break(mode, result, now_kst=None):
    """Publish fresh USA QQQ/SOXX BOS/CHoCH events; never changes trading state."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if (
        mode != "USA"
        or result.get("evaluated") is False
        or bool(result.get("duplicate_bar"))
    ):
        return False

    details = result.get("details")
    details = details if isinstance(details, dict) else {}
    factor_rows = details.get("factor_rows")
    factor_rows = factor_rows if isinstance(factor_rows, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    events = []

    # HH/HL and LH/LL swing-pivot structure is authoritative only on the two
    # liquid USA anchors. Supporting ETFs remain score inputs, not BOS anchors.
    for ticker in ("QQQ", "SOXX"):
        row = factor_rows.get(ticker)
        row = row if isinstance(row, dict) else {}
        event = row.get("structure_event")
        if not isinstance(event, dict):
            continue
        event_type = str(event.get("type") or "").upper().strip()
        direction = str(event.get("direction") or "").upper().strip()
        event_ts = _safe_float(event.get("timestamp"), None)
        level = _safe_float(event.get("level"), None)
        close = _safe_float(event.get("close"), None)
        if (
            event_type not in {"BOS", "CHOCH"}
            or direction not in {"BULLISH", "BEARISH"}
            or event_ts is None
            or level is None
            or close is None
            or event_ts <= 0.0
            or level <= 0.0
            or close <= 0.0
        ):
            continue

        # Source timestamps mark the opening of the completed 5-minute bar.
        # Reject old/replayed breaks during startup or market-data gaps.
        completed_bar_age = now_ts - (event_ts + 300.0)
        if completed_bar_age < -30.0 or completed_bar_age > 600.0:
            continue

        pattern = str(
            event.get("structure_pattern") or row.get("structure_pattern") or ""
        ).upper().strip()
        event_key = str(event.get("key") or "").strip() or (
            f"{event_ts:.3f}:{event_type}:{direction}:{level:.8f}"
        )
        events.append({
            "ticker": ticker,
            "type": event_type,
            "direction": direction,
            "level": level,
            "close": close,
            "timestamp": event_ts,
            "pattern": pattern,
            "key": f"{ticker}:{event_key}",
        })

    if not events:
        return False

    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False
    notifications = state.setdefault("notifications", {"KOR": None, "USA": None})
    if not isinstance(notifications, dict):
        notifications = {}
        state["notifications"] = notifications
    previous = notifications.get(mode)
    previous = previous if isinstance(previous, dict) else {}
    sent_keys = previous.get("structure_break_event_keys")
    sent_keys = [str(item) for item in sent_keys] if isinstance(sent_keys, list) else []
    sent_key_set = set(sent_keys)
    new_events = [event for event in events if event["key"] not in sent_key_set]
    if not new_events:
        return False

    lines = ["📐 [USA] [STRUCTURE BREAK] 완료 5분봉 구조 돌파 확정"]
    for event in new_events:
        bullish = event["direction"] == "BULLISH"
        light = "🟢" if bullish else "🔴"
        if event["type"] == "BOS":
            event_label = "상승 BOS 상향 돌파" if bullish else "하락 BOS 하향 이탈"
        else:
            event_label = "상승 CHoCH 전환" if bullish else "하락 CHoCH 전환"
        pattern_label = (
            "HH/HL" if event["pattern"] == "HH_HL"
            else "LH/LL" if event["pattern"] == "LH_LL"
            else event["pattern"] or "미확인"
        )
        bar_time = datetime.fromtimestamp(
            event["timestamp"], tz=timezone.utc
        ).astimezone(ZoneInfo("Asia/Seoul"))
        lines.extend([
            f"{light} {event['ticker']} | {event_label}",
            f"• 기존 구조: {pattern_label}",
            f"• 기준 스윙 가격: ${event['level']:,.2f} | 완료봉 종가: ${event['close']:,.2f}",
            f"• 완료봉 시각: {bar_time:%Y-%m-%d %H:%M:%S} KST",
        ])
    lines.append("• 판정: 완료 5분봉 종가가 확정 스윙 기준선을 교차한 경우만 알림")
    lines.append("• 관찰 전용: 공식 방향·매수·매도·청산 주문은 변경하지 않습니다.")
    message = "\n".join(lines)

    # BOS/CHoCH is retained as a file-only diagnostic; it is not an
    # independent USA order signal and does not send Telegram.
    file_logger = globals().get("log_to_file")
    if callable(file_logger):
        file_logger(message)

    previous["structure_break_event_keys"] = (sent_keys + [
        event["key"] for event in new_events
    ])[-100:]
    notifications[mode] = previous
    _market_regime_state_save()
    if callable(file_logger):
        file_logger(
            "📝 [USA STRUCTURE DIAGNOSTIC] 파일 로그 기록 "
            + " | ".join(
                f"{event['ticker']}:{event['type']}:{event['direction']}"
                f"@{event['level']:.2f}"
                for event in new_events
            )
        )
    return True





def _market_regime_swing_level_crossings(previous_price, current_price, levels):
    """Return strict price-cross events for the active HH/HL/LH/LL levels."""
    previous = _safe_float(previous_price, None)
    current = _safe_float(current_price, None)
    if previous is None or current is None or previous <= 0.0 or current <= 0.0:
        return []

    labels = {
        ("HH", "UP"): ("BULLISH", "HH 상향 통과 — 상승 돌파 시도"),
        ("HH", "DOWN"): ("BEARISH", "HH 아래 재진입 — 상향 돌파 유지 실패"),
        ("HL", "DOWN"): ("BEARISH", "HL 하향 통과 — 상승 지지 이탈 시도"),
        ("HL", "UP"): ("BULLISH", "HL 상향 회복 — 지지선 재탈환"),
        ("LH", "UP"): ("BULLISH", "LH 상향 통과 — 하락 저항 돌파 시도"),
        ("LH", "DOWN"): ("BEARISH", "LH 아래 복귀 — 하락 저항 유지"),
        ("LL", "DOWN"): ("BEARISH", "LL 하향 통과 — 하락 지속 시도"),
        ("LL", "UP"): ("BULLISH", "LL 상향 회복 — 하락 이탈 실패 가능성"),
    }
    events = []
    for name in ("HH", "HL", "LH", "LL"):
        level_item = levels.get(name) if isinstance(levels, dict) else None
        if not isinstance(level_item, dict):
            continue
        level_price = _safe_float(level_item.get("price"), None)
        if level_price is None or level_price <= 0.0:
            continue
        cross = ""
        if previous <= level_price < current:
            cross = "UP"
        elif previous >= level_price > current:
            cross = "DOWN"
        if not cross:
            continue
        direction, description = labels[(name, cross)]
        events.append({
            "level_name": name,
            "level_price": level_price,
            "level_timestamp": _safe_float(level_item.get("timestamp"), 0.0),
            "cross": cross,
            "direction": direction,
            "description": description,
        })
    return events


def _market_regime_notify_live_swing_levels(mode, signal, now_kst=None):
    """Observe live SOXX crossings and confirm each attempt on the next completed 1m close.

    This is observation-only: it never calls the order engine, changes the
    official direction, or writes a TRADING worksheet row. Live prices come
    from the already-refreshed USA quote cache; no extra KIS quote request.
    """
    mode = str(mode or "").upper().strip()
    if mode != "USA":
        return False
    signal = signal if isinstance(signal, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()

    session = str(signal.get("session") or "").upper().strip()
    session_reader = globals().get("get_usa_session")
    if callable(session_reader):
        try:
            session = str(session_reader(now_kst) or "").upper().strip()
        except Exception:
            return False
    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return False

    soxx = signal.get("soxx")
    soxx = soxx if isinstance(soxx, dict) else {}
    pattern = str(soxx.get("structure_pattern") or "").upper().strip()
    if pattern not in {"HH_HL", "LH_LL"} or not bool(soxx.get("ready")):
        return False

    level_names = ("HH", "HL") if pattern == "HH_HL" else ("LH", "LL")
    key_by_name = {
        "HH": "latest_hh", "HL": "latest_hl",
        "LH": "latest_lh", "LL": "latest_ll",
    }
    levels = {}
    signature_parts = [pattern]
    for name in level_names:
        item = soxx.get(key_by_name[name])
        if not isinstance(item, dict):
            return False
        level_price = _safe_float(item.get("price"), None)
        if level_price is None or level_price <= 0.0:
            return False
        levels[name] = item
        signature_parts.append(
            f"{name}:{_safe_float(item.get('timestamp'), 0.0):.3f}:{level_price:.8f}"
        )
    level_signature = "|".join(signature_parts)

    source_bar_ts = _safe_float(signal.get("soxx_source_timestamp"), None)
    if source_bar_ts is None or source_bar_ts <= 0.0:
        return False
    source_bar_age = max(0.0, now_ts - (source_bar_ts + 60.0))
    if source_bar_age > float(USA_SWING_SOXX_MAX_BAR_AGE_SEC):
        return False

    quote_store = globals().get("USA_LIVE_QUOTE")
    quote = quote_store.get("SOXX") if isinstance(quote_store, dict) else None
    if not isinstance(quote, dict):
        return False
    quote_price = _safe_float(quote.get("price"), None)
    quote_ts = _safe_float(quote.get("ts"), None)
    if quote_price is None or quote_price <= 0.0 or quote_ts is None or quote_ts <= 0.0:
        return False
    quote_age = now_ts - quote_ts
    if quote_age < -2.0 or quote_age > 8.0:
        return False

    completed_close = _safe_float(signal.get("soxx_completed_bar_close"), None)
    completed_bar_ts = _safe_float(signal.get("soxx_completed_bar_timestamp"), None)
    if completed_close is not None and completed_close <= 0.0:
        completed_close = None
    if completed_bar_ts is not None and completed_bar_ts <= 0.0:
        completed_bar_ts = None

    config = globals().get("LIVE_CONFIG")
    if not isinstance(config, dict):
        config = {}
        globals()["LIVE_CONFIG"] = config
    monitor = config.get("_USA_LIVE_SWING_MONITOR")
    if not isinstance(monitor, dict) or monitor.get("level_signature") != level_signature:
        # Seed silently after startup or a confirmed pivot change.
        config["_USA_LIVE_SWING_MONITOR"] = {
            "level_signature": level_signature,
            "previous_price": quote_price,
            "last_quote_ts": quote_ts,
            "previous_close": completed_close,
            "last_completed_bar_ts": completed_bar_ts,
            "pending_close_confirmations": [],
        }
        return False

    pending = []
    pending_close = monitor.get("pending_close_confirmations")
    if not isinstance(pending_close, list):
        pending_close = []
    monitor["pending_close_confirmations"] = pending_close
    previous_bar_ts = _safe_float(monitor.get("last_completed_bar_ts"), 0.0)
    previous_close = _safe_float(monitor.get("previous_close"), None)

    # Resolve live crossings first on the next newly completed 1-minute candle.
    # A close on the expected side confirms the break; a close back through the
    # level explicitly confirms that the intrabar attempt failed.
    if (
        completed_bar_ts is not None
        and completed_close is not None
        and completed_bar_ts > previous_bar_ts
    ):
        resolved_crosses = set()
        remaining_pending = []
        for item in pending_close:
            if not isinstance(item, dict):
                continue
            base_bar_ts = _safe_float(item.get("base_bar_ts"), previous_bar_ts)
            if completed_bar_ts <= base_bar_ts:
                remaining_pending.append(item)
                continue
            level_price = _safe_float(item.get("level_price"), None)
            cross = str(item.get("cross") or "").upper().strip()
            if level_price is None or cross not in {"UP", "DOWN"}:
                continue
            held_beyond = (
                completed_close > level_price
                if cross == "UP"
                else completed_close < level_price
            )
            event = dict(item)
            event.update({
                "confirmation": "CONFIRMED" if held_beyond else "FAILED",
                "event_timestamp": completed_bar_ts + 60.0,
                "current_price": completed_close,
            })
            event["description"] = (
                f"{str(event.get('description') or '').strip()} — "
                + (
                    "완료 1분봉 종가가 기준선 통과 방향을 유지"
                    if held_beyond
                    else "완료 1분봉 종가가 기준선 반대편으로 복귀"
                )
            )
            pending.append(event)
            resolved_crosses.add((
                str(event.get("level_name") or ""),
                cross,
            ))
        monitor["pending_close_confirmations"] = remaining_pending

        # Also catch a close-only crossing when the live quote sampler missed it.
        if previous_close is not None:
            for event in _market_regime_swing_level_crossings(
                previous_close, completed_close, levels
            ):
                event_key = (event["level_name"], event["cross"])
                if event_key in resolved_crosses:
                    continue
                event.update({
                    "confirmation": "CLOSE",
                    "event_timestamp": completed_bar_ts + 60.0,
                    "current_price": completed_close,
                })
                event["description"] = (
                    f"{event['description']} — 완료 1분봉 종가 기준 통과"
                )
                pending.append(event)

        monitor["previous_close"] = completed_close
        monitor["last_completed_bar_ts"] = completed_bar_ts

    # Process the latest cached quote after resolving the previous candle.
    # A quote gap over 8 seconds only re-seeds the price baseline; it cannot
    # fabricate a late "live" crossing across a period we did not observe.
    previous_quote_ts = _safe_float(monitor.get("last_quote_ts"), 0.0)
    previous_price = _safe_float(monitor.get("previous_price"), None)
    if quote_ts > previous_quote_ts and previous_price is not None:
        if quote_ts - previous_quote_ts <= 8.0:
            live_crossings = _market_regime_swing_level_crossings(
                previous_price, quote_price, levels
            )
            for event in live_crossings:
                event.update({
                    "confirmation": "LIVE",
                    "event_timestamp": quote_ts,
                    "current_price": quote_price,
                })
                pending.append(event)
                monitor["pending_close_confirmations"].append({
                    "level_name": event["level_name"],
                    "level_price": event["level_price"],
                    "level_timestamp": event["level_timestamp"],
                    "cross": event["cross"],
                    "direction": event["direction"],
                    "description": event["description"],
                    "base_bar_ts": _safe_float(
                        monitor.get("last_completed_bar_ts"), 0.0
                    ),
                })
        monitor["previous_price"] = quote_price
        monitor["last_quote_ts"] = quote_ts

    if not pending:
        return False

    sender = globals().get("send_telegram_message")
    file_logger = globals().get("log_to_file")
    delivered_any = False
    pattern_label = "HH/HL" if pattern == "HH_HL" else "LH/LL"
    for event in pending:
        confirmation = str(event.get("confirmation") or "")
        if confirmation == "FAILED":
            light = "🟡"
            title = "⚠️ [USA] [SOXX STRUCTURE FAILED] 1분봉 돌파 실패 확정"
            status_line = "• 판정: 완료 1분봉 종가가 기준선 반대편으로 복귀 — 돌파 시도 실패"
        elif confirmation == "CONFIRMED":
            light = "🟢" if event["cross"] == "UP" else "🔴"
            title = "🧾 [USA] [SOXX STRUCTURE CONFIRMED] 1분봉 돌파 유지 확정"
            status_line = "• 판정: 완료 1분봉 종가가 기준선 통과 방향을 유지"
        elif confirmation == "LIVE":
            light = "🟢" if event["direction"] == "BULLISH" else "🔴"
            title = "📡 [USA] [SOXX LIVE STRUCTURE] 실시간 기준선 통과"
            status_line = "• 상태: 실시간 통과 감지 — 완료 1분봉 종가 미확정"
        else:
            light = "🟢" if event["direction"] == "BULLISH" else "🔴"
            title = "🧾 [USA] [SOXX STRUCTURE CONFIRMED] 완료 1분봉 종가 통과"
            status_line = "• 상태: 실시간 관측 없이 완료 1분봉 종가에서 기준선 통과 감지"

        level_name = event["level_name"]
        soxx_structure_price = f"USD {event['current_price']:,.4f}"
        level_price = f"USD {event['level_price']:,.4f}"
        soxl_quote = _market_regime_usa_soxl_reference_quote()
        soxl_quote_text = _market_regime_usa_soxl_quote_text(soxl_quote)
        message = "\n".join([
            f"{light} {title}",
            f"• SOXX 구조: {pattern_label} | 기준선: {level_name} {level_price}",
            f"• SOXX 구조 확인 가격: {soxx_structure_price}",
            f"• SOXL 현재가: {soxl_quote_text}",
            f"• 감지: {event['description']}",
            status_line,
            f"• 세션: {session} | 감지 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            "• 처리: 구조 관찰 전용 — 공식 방향·Decision Engine·SOXL/SOXS 주문에는 직접 영향 없음",
        ])
        try:
            sent = bool(sender(message, apply_direction_light=False)) if callable(sender) else False
        except Exception as exc:
            sent = False
            event_logger = globals().get("log_event_keepalive")
            if callable(event_logger):
                event_logger(
                    "USA_LIVE_SWING_TELEGRAM_ERROR",
                    f"⚠️ [SOXX LIVE STRUCTURE] Telegram 전송 실패: {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=60,
                )
        if callable(file_logger):
            file_logger(
                f"{message}\n• Telegram 전송: {'성공' if sent else '실패/미설정'}"
            )
        delivered_any = delivered_any or sent
    return delivered_any

def _market_regime_publish_status(mode, result, now_kst=None):
    """Log the market status to runtime files and send one fresh startup direction summary."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    if mode in ("KOR", "USA"):
        _market_regime_record_confirmed_direction(mode, result, now_kst=now_kst)
        # Restart delivery is independent of repeated status suppression.
        _market_regime_startup_direction_notice(mode, result, now_kst=now_kst)
    # KOR and USA publish only their confirmed market-direction timing alerts.
    # USA's notifier uses the SOXX-only 5m bucket carried by the structure result.
    if mode in ("KOR", "USA"):
        _market_regime_notify_direction_change(mode, result, now_kst=now_kst)

    # USA status publication follows the SOXX-only structure source key,
    # not the six-ETF composite bar key. It also publishes WAIT when structure
    # data is missing or stale, while suppressing repeated identical status lines.
    if mode == "USA":
        swing = (
            result.get("swing_structure_trade")
            if isinstance(result.get("swing_structure_trade"), dict) else {}
        )
        swing_source_key = str(swing.get("source_key") or "").strip()
        session = str(swing.get("session") or get_usa_session(now_kst))
        wait_reason = str(swing.get("reason") or "구조 데이터 대기")

        # The full USA reference model is diagnostic only. Keep one detailed
        # file-log snapshot per five-minute wall-clock bucket even when the
        # official SOXX structure status key has not changed (for example,
        # during AFTER/CLOSED sessions). This path never writes to Sheets,
        # sends Telegram, or changes direction/order decisions.
        live_config = globals().get("LIVE_CONFIG")
        file_logger = globals().get("log_to_file")
        status_builder = globals().get("_market_regime_status_message")
        if (
            isinstance(live_config, dict)
            and callable(file_logger)
            and callable(status_builder)
        ):
            diagnostic_bucket = now_kst.replace(
                minute=(now_kst.minute // 5) * 5,
                second=0,
                microsecond=0,
            ).strftime("%Y%m%d%H%M")
            last_diagnostic_bucket = str(
                live_config.get("_USA_STRUCTURE_REFERENCE_DIAGNOSTIC_BUCKET") or ""
            )
            if diagnostic_bucket != last_diagnostic_bucket:
                try:
                    diagnostic_message = status_builder(
                        "USA",
                        result,
                        now_kst=now_kst,
                        include_quality_diagnostics=True,
                    )
                    file_logger(
                        "📚 [USA] [SOXX STRUCTURE EDGE] [REFERENCE DIAGNOSTICS] "
                        "참고 정보 — 파일 로그 전용(공식 방향·매매·주문 미사용)\n"
                        + str(diagnostic_message or "")
                    )
                    live_config[
                        "_USA_STRUCTURE_REFERENCE_DIAGNOSTIC_BUCKET"
                    ] = diagnostic_bucket
                except Exception as exc:
                    event_logger = globals().get("log_event_keepalive")
                    if callable(event_logger):
                        event_logger(
                            "USA_STRUCTURE_REFERENCE_LOG_ERROR",
                            "⚠️ [USA STRUCTURE REFERENCE] 파일 진단 로그 실패: "
                            f"{type(exc).__name__}: {str(exc)[:120]}",
                            interval_sec=300,
                        )

        status_key = (
            swing_source_key
            if swing_source_key
            else f"WAIT:{session}:{wait_reason.split('(')[0]}"
        )
        state = _market_regime_state_load()
        if not isinstance(state, dict) or bool(state.get("state_load_error")):
            return False
        notifications = state.get("notifications")
        if not isinstance(notifications, dict):
            notifications = {}
            state["notifications"] = notifications
        previous = notifications.get("USA")
        previous = previous if isinstance(previous, dict) else {}
        if str(previous.get("usa_structure_status_key") or "") == status_key:
            return False
        previous["usa_structure_status_key"] = status_key
        notifications["USA"] = previous
        _market_regime_state_save()
    elif result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False

    _market_regime_notify_structure_break(mode, result, now_kst=now_kst)
    message = _market_regime_status_message(mode, result, now_kst=now_kst)
    if mode == "USA":
        # Keep the exact last full Decision Engine message for the next process
        # restart. The compact pivot snapshot remains a backward-compatible fallback.
        try:
            state = _market_regime_state_load()
            if isinstance(state, dict) and not bool(state.get("state_load_error")):
                saved_messages = state.setdefault("last_status_messages", {})
                if not isinstance(saved_messages, dict):
                    saved_messages = {}
                    state["last_status_messages"] = saved_messages
                swing = (
                    result.get("swing_structure_trade")
                    if isinstance(result.get("swing_structure_trade"), dict) else {}
                )
                saved_messages["USA"] = {
                    "message": str(message or ""),
                    "created_at": now_kst.isoformat(timespec="seconds"),
                    "direction": str(result.get("direction") or "WAIT").upper(),
                    "status": str(result.get("status") or "DATA_WAIT").upper(),
                    "source_key": str(swing.get("source_key") or ""),
                    "direction_source": str(result.get("direction_source") or ""),
                }
                if not _market_regime_state_save():
                    log_event_keepalive(
                        "USA_LAST_STATUS_SNAPSHOT_SAVE_FAILED",
                        "⚠️ [USA] 마지막 최종 상태 메시지 저장 실패 — 구조 피벗 스냅샷 복원은 유지",
                        interval_sec=300,
                    )
        except Exception as snapshot_error:
            log_event_keepalive(
                "USA_LAST_STATUS_SNAPSHOT_SAVE_ERROR",
                "⚠️ [USA] 마지막 최종 상태 메시지 저장 오류 "
                f"| {type(snapshot_error).__name__}: {str(snapshot_error)[:120]}",
                interval_sec=300,
            )
    log_to_all(
        COL_SUMM,
        message,
        trend_direction=str(result.get("direction") or "NEUTRAL"),
    )
    return True


def _market_regime_try_buy(
    mode, direction, reason, now_kst, market_state, signal_key, risk_flip=False
):
    """Submit a normal or explicitly authorized opposite-ETF risk-flip BUY."""
    if direction not in ("BULLISH", "BEARISH"):
        return False
    _flash_guard_prefix = "kor" if mode == "KOR" else "usa"
    _flash_active = bool(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_active")
    )
    _flash_market_direction = str(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_direction") or ""
    ).upper()
    _expected_risk_buy_direction = (
        "BEARISH" if _flash_market_direction == "DOWN"
        else "BULLISH" if _flash_market_direction == "UP"
        else ""
    )
    _risk_flip_allowed = bool(
        risk_flip and _flash_active
        and direction == _expected_risk_buy_direction
    )
    _flash_cooldown_active = time.time() < _safe_float(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_cooldown_until"), 0.0
    )
    if mode in ("KOR", "USA") and (
        (_flash_active or _flash_cooldown_active) and not _risk_flip_allowed
    ):
        _flash_market_label = "국장" if mode == "KOR" else "미국장"
        log_event_keepalive(
            f"{mode}_FLASH_CRASH_BUY_BLOCK",
            f"🛡️ [{mode} 급변 방어] {_flash_market_label} 위험 전환 매수 외 신규 진입 차단",
            interval_sec=60,
        )
        return False
    if not _market_regime_engine_window_active(mode, now_kst):
        return False
    if (
        BUY_DISABLED
        or TRADING_SHUTDOWN_TODAY
        or STOP_LOSS_IN_PROGRESS
        or bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR"))
    ):
        return False
    if not is_regular_auto_trade_session(mode, "BUY", now_kst):
        return False
    last_attempt = _safe_float(market_state.get("last_buy_attempt_ts"), 0.0)
    if time.time() - last_attempt < 50.0:
        return False

    ticker = _market_regime_direction_ticker(mode, direction)
    if not ticker:
        return False
    market_state["last_buy_attempt_ts"] = time.time()
    _market_regime_state_save()
    submitted = _daily_single_trade_submit_buy(
        mode,
        ticker,
        signal_key,
        direction,
        reason,
        now_kst,
        regime_entry=True,
    )
    fast_state = _decision_engine_trade_state_load()
    position = (fast_state.get("positions") or {}).get(mode)
    pending = (fast_state.get("pending_orders") or {}).get(mode)
    accepted_or_pending = bool(submitted or isinstance(position, dict) or isinstance(pending, dict))
    if accepted_or_pending:
        market_state["last_trade_direction"] = direction
        market_state["pending_initial_direction"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["last_trade_at"] = now_kst.isoformat(timespec="seconds")
        _market_regime_state_save()
    return accepted_or_pending


def _market_regime_usa_transition_action(held_direction, direction):
    """Map a READY USA direction to the action for the currently held ETF."""
    held = str(held_direction or "").upper().strip()
    current = str(direction or "").upper().strip()
    if current not in ("BULLISH", "BEARISH"):
        return "WAIT"
    if held not in ("BULLISH", "BEARISH"):
        return "OPEN"
    return "HOLD" if held == current else "FLIP"


def _market_regime_exit_request_matches(position, reason):
    """Return True only when this exact exit reason is already persisted."""
    if not isinstance(position, dict) or not bool(position.get("exit_requested")):
        return False
    return str(position.get("exit_reason") or "").strip() == str(reason or "").strip()


def _market_regime_auto_on_mismatch_exit(mode, direction, result, now_kst, state):
    """Exit a retained opposite-direction USA holding on the first fresh qualified sample after /auto on.

    This is an exit-only recovery check. It does not bypass broker reconciliation,
    manual-position protection, session gates, or the order manager's duplicate guards.
    """
    mode = str(mode or "").upper().strip()
    pending_key = "_AUTO_ON_POSITION_RECONCILE_PENDING"
    pending_modes = LIVE_CONFIG.get(pending_key)
    if not isinstance(pending_modes, dict) or not pending_modes.get(mode):
        return False
    direction = str(direction or "").upper().strip()
    status = str((result or {}).get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float((result or {}).get("confidence"), 0.0)
    scoreable = status in {"READY", "PARTIAL"} and (
        status != "PARTIAL" or confidence >= 60.0
    )
    if not scoreable:
        log_event_keepalive(
            f"AUTO_ON_POSITION_RECONCILE_WAIT_{mode}",
            f"⏳ [/auto on] [{mode}] 방향 데이터가 아직 유효하지 않아 "
            "잔여 보유분 방향 대조 대기 — 신규 자동진입도 기존 검증 유지",
            interval_sec=60,
        )
        return True
    if direction not in ("BULLISH", "BEARISH"):
        # NEUTRAL is not evidence that an existing directional holding is wrong.
        return False

    position = (state.get("positions") or {}).get(mode)
    if mode == "USA" and not isinstance(position, dict):
        # On restart, account holdings may not yet exist in the Decision Engine ledger.
        # Verify the real KIS balance before deciding whether to adopt and liquidate.
        holdings = _decision_engine_market_holdings("USA")
        if holdings is None:
            log_event_keepalive(
                "AUTO_ON_POSITION_RECONCILE_BALANCE_WAIT_USA",
                "⏳ [/auto on] [USA] KIS 잔고 확인 실패 — "
                "기존 SOXL/SOXS 보유분 방향 대조 및 신규진입 대기",
                interval_sec=60,
            )
            return True

        target_ticker = USA_LEV if direction == "BULLISH" else USA_INV
        opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV
        target_qty = _decision_engine_holding_qty("USA", holdings, target_ticker)
        opposite_qty = _decision_engine_holding_qty("USA", holdings, opposite_ticker)
        if target_qty > 0 and opposite_qty > 0:
            log_event_keepalive(
                "AUTO_ON_POSITION_RECONCILE_BOTH_SIDES_USA",
                f"🛡️ [/auto on] [USA] SOXL/SOXS 동시 보유 확인 "
                f"| SOXL={_decision_engine_holding_qty('USA', holdings, USA_LEV):,}주 "
                f"| SOXS={_decision_engine_holding_qty('USA', holdings, USA_INV):,}주 "
                "| 수동 확인 전 자동 청산·신규진입 보류",
                interval_sec=60,
            )
            return True
        if opposite_qty > 0:
            if not _daily_single_trade_adopt_opposite_account_holding(
                "USA", state, direction, now_kst
            ):
                # This includes /b-managed or explicitly protected shares and
                # positions whose account metadata is not safe enough to adopt.
                return True
            position = (state.get("positions") or {}).get("USA")

    if isinstance(position, dict):
        held_direction = _market_regime_position_direction(position)
        ticker = str(position.get("ticker") or "").upper().strip()
        if held_direction in ("BULLISH", "BEARISH") and held_direction != direction:
            reason = "AUTO_ON_OPPOSITE_HOLDING_EXIT"
            if not _market_regime_exit_request_matches(position, reason):
                log_event_keepalive(
                    f"AUTO_ON_OPPOSITE_HOLDING_EXIT_{mode}_{ticker}",
                    f"🔴 [/auto on] [{mode}] 보유 방향 불일치 확인 "
                    f"| 현재 방향={direction} | 보유={ticker}({held_direction}) "
                    "| 기존 보유분 즉시 청산 요청",
                    interval_sec=300,
                )
            _decision_engine_process_exit(mode, ticker, reason, now_kst)

            # Keep retrying/reconciling until KIS confirms that the holding is flat.
            current_position = (state.get("positions") or {}).get(mode)
            current_pending = (state.get("pending_orders") or {}).get(mode)
            if not isinstance(current_position, dict) and not isinstance(current_pending, dict):
                pending_modes.pop(mode, None)
                if pending_modes:
                    LIVE_CONFIG[pending_key] = pending_modes
                else:
                    LIVE_CONFIG.pop(pending_key, None)
            return True

    # The account is flat or already aligned with the latest qualified direction.
    pending_modes.pop(mode, None)
    if pending_modes:
        LIVE_CONFIG[pending_key] = pending_modes
    else:
        LIVE_CONFIG.pop(pending_key, None)
    log_event_keepalive(
        f"AUTO_ON_POSITION_RECONCILE_DONE_{mode}",
        f"✅ [/auto on] [{mode}] 기존 보유분 방향 대조 완료 — 반대 방향 잔여 포지션 없음",
        interval_sec=300,
    )
    return False


def _market_regime_usa_neutral_confirmation(market_state, required_samples=2):
    """Count one already-deduplicated READY sample toward a USA neutral exit."""
    if not isinstance(market_state, dict):
        return False
    try:
        required = max(1, int(required_samples))
    except (TypeError, ValueError, OverflowError):
        required = 2
    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    if candidate == "NEUTRAL":
        count = int(market_state.get("candidate_count") or 0) + 1
    else:
        count = 1
    count = min(required, count)
    market_state["candidate_direction"] = "NEUTRAL"
    market_state["candidate_count"] = count
    return count >= required


def _market_regime_clear_usa_neutral_score_state(market_state):
    """Clear the rolling neutral-score comparison after a non-neutral/invalid sample."""
    if not isinstance(market_state, dict):
        return
    market_state["neutral_reference_score"] = None
    market_state["neutral_score_exit_triggered"] = False


def _market_regime_usa_neutral_score_exit_confirmation(
    market_state, held_direction, score
):
    """Exit a USA ETF only when successive NEUTRAL scores weaken its held direction.

    BULLISH holdings exit on a lower score; BEARISH holdings exit on a higher
    score. Equal or improving scores update the reference and keep the position.
    Once deterioration is confirmed, keep returning True until the caller clears
    the state after direction recovery or a non-scoreable sample.
    """
    if not isinstance(market_state, dict):
        return False
    held = str(held_direction or "").upper().strip()
    if held not in ("BULLISH", "BEARISH"):
        return False
    try:
        current_score = float(score)
    except (TypeError, ValueError, OverflowError):
        market_state["neutral_reference_score"] = None
        market_state["neutral_score_exit_triggered"] = False
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False
    if current_score != current_score or abs(current_score) == float("inf"):
        market_state["neutral_reference_score"] = None
        market_state["neutral_score_exit_triggered"] = False
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False

    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    previous_raw = market_state.get("neutral_reference_score")
    try:
        previous_score = float(previous_raw)
        previous_valid = (
            previous_score == previous_score
            and abs(previous_score) != float("inf")
        )
    except (TypeError, ValueError, OverflowError):
        previous_score = None
        previous_valid = False

    try:
        prior_count = max(0, int(market_state.get("candidate_count") or 0))
    except (TypeError, ValueError, OverflowError):
        prior_count = 0

    already_triggered = bool(market_state.get("neutral_score_exit_triggered"))
    if already_triggered:
        should_exit = True
        count = prior_count + 1 if candidate == "NEUTRAL" else 1
    elif candidate == "NEUTRAL" and previous_valid:
        count = prior_count + 1
        if held == "BULLISH":
            should_exit = current_score < previous_score
        else:
            should_exit = current_score > previous_score
    else:
        count = 1
        should_exit = False

    market_state["candidate_direction"] = "NEUTRAL"
    market_state["candidate_count"] = count
    # Roll the baseline on every sample; after a trigger, the sticky flag remains
    # set so the caller can retry an exit that was blocked by /auto or session gates.
    market_state["neutral_reference_score"] = current_score
    market_state["neutral_score_exit_triggered"] = bool(should_exit)
    return bool(should_exit)


def _market_regime_initial_entry_confirmation(
    market_state, direction, required_samples=2
):
    """Require consecutive, distinct valid samples before a first market entry."""
    if not isinstance(market_state, dict):
        return False
    target = str(direction or "").upper().strip()
    if target not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False
    try:
        required = max(1, int(required_samples))
    except (TypeError, ValueError, OverflowError):
        required = 2
    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    try:
        count = int(market_state.get("candidate_count") or 0)
    except (TypeError, ValueError, OverflowError):
        count = 0
    count = count + 1 if candidate == target else 1
    market_state["candidate_direction"] = target
    market_state["candidate_count"] = min(required, count)
    return market_state["candidate_count"] >= required


def _market_regime_apply_direction(mode, result, now_kst=None):
    """Apply directions; USA trades can carry across sessions and NY calendar dates."""

    mode = str(mode or "").upper().strip()
    if not MARKET_REGIME_TRADING_ENABLED or mode not in ("KOR", "USA"):
        return False
    if not _market_regime_mode_selected(mode):
        return False
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active(mode, now_kst):
        return False
    local_now, local_clock, session_date = _market_regime_local_clock(mode, now_kst)
    minute_key = local_now.strftime("%Y%m%d%H%M")
    result = result if isinstance(result, dict) else {}
    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    market_state = _market_regime_market_state(mode, session_date)
    if market_state is None:
        return False
    if not source_key:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_clear_usa_neutral_score_state(market_state)
        market_state["last_direction"] = "WAIT"
        market_state["last_result_direction"] = "WAIT"
        _market_regime_state_save()
        return False
    if str(market_state.get("last_source_key") or "") == source_key:
        return False
    market_state["last_source_key"] = source_key
    market_state["last_eval_key"] = minute_key
    market_state["last_score"] = result.get("score")
    market_state["last_result_direction"] = str(result.get("direction") or "WAIT").upper()

    if mode == "KOR":
        # The worksheet order window is also the KOR direction-to-order time boundary.
        _kor_trade_window = get_trade_allowed_windows(LIVE_CONFIG)["KOR"]
        entry_start = _kor_trade_window["start"]
        close_start = _kor_trade_window["end"]
        # Market-timing evaluation continues outside the order window.
        # Actual BUY/SELL submission remains protected by independent order gates.
    else:
        # USA direction management runs on every supported data session.
        # The final order gate applies the centralized blackout timetable and session calendar.
        entry_start = None

    fast_state = _decision_engine_trade_state_load()
    if bool(fast_state.get("state_load_error")):
        _market_regime_state_save()
        return False
    if _decision_engine_reconcile_pending(mode, fast_state) == "WAIT":
        _market_regime_state_save()
        return False

    # Reconcile pre-existing KIS strategy ETF holdings before considering another entry.
    _startup_adopter = globals().get("_account_adopt_startup_strategy_holding")
    if callable(_startup_adopter):
        _startup_adopter(mode, fast_state, now_kst)
    position = (fast_state.get("positions") or {}).get(mode)
    _startup_blocks = LIVE_CONFIG.get("_ACCOUNT_ADOPTION_BLOCKS") or {}
    _startup_block = (
        _startup_blocks.get(mode) if isinstance(_startup_blocks, dict) else None
    )
    if _startup_block and not isinstance(position, dict):
        _block_reason = str(_startup_block.get("reason") or "ACCOUNT_RECONCILIATION")
        _block_tickers = ", ".join(_startup_block.get("tickers") or [])
        log_event_keepalive(
            f"MARKET_REGIME_STARTUP_HOLDING_BLOCK_{mode}",
            f"🛡️ [{mode}] 기존 계좌 보유분 상태 미확정 | {_block_tickers or '종목 확인 중'} "
            f"| {_block_reason} | 신규 자동진입 보류",
            interval_sec=120,
        )
        _market_regime_state_save()
        return False
    if isinstance((fast_state.get("pending_orders") or {}).get(mode), dict):
        _market_regime_state_save()
        return False
    held_direction = _market_regime_position_direction(position)
    if not isinstance(position, dict):
        # A completed exit must not leave the previous holding's neutral-score
        # trigger active for a later, unrelated entry.
        _market_regime_clear_usa_neutral_score_state(market_state)

    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    scoreable_status = status in {"READY", "PARTIAL"} and (
        status != "PARTIAL" or confidence >= 60.0
    )
    # Explicit /auto on authorizes an immediate exit-only reconciliation of
    # retained opposite-direction holdings before normal two-sample flip logic.
    if _market_regime_auto_on_mismatch_exit(
        mode, direction, result, now_kst, fast_state
    ):
        _market_regime_state_save()
        return False
    # ETF trend scores are the only direction inputs; no spot-VIX emergency override.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()

    structure_immediate = bool(
        mode == "USA" and result.get("structure_confirmed")
    )

    # Discard legacy CASH requests; neutral exits use the two-sample confirmation below.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if pending_flip == "CASH":
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        pending_flip = ""
        _market_regime_state_save()

    # An opposite direction is completed only after SELL -> verified flat -> BUY.
    if pending_flip in ("BULLISH", "BEARISH"):
        if isinstance(position, dict):
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker,
                str(market_state.get("pending_flip_reason") or "Decision Engine 추세 반전"),
                now_kst,
            )
            _market_regime_state_save()
            return False

        if not scoreable_status:
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if direction == "NEUTRAL":
            # Preserve the pending reversal through one temporary neutral sample,
            # but cancel the new-side entry after two distinct neutral samples.
            neutral_confirmed = _market_regime_usa_neutral_confirmation(
                market_state, MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
            )
            if neutral_confirmed:
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                log_event_keepalive(
                    f"MARKET_REGIME_FLIP_CANCEL_NEUTRAL_{mode}",
                    f"🟡 [{mode}] 뉴트럴 2회 연속 확인 — 반대 ETF 신규 진입 취소, 현금 대기",
                    interval_sec=60,
                )
            else:
                log_event_keepalive(
                    f"MARKET_REGIME_FLIP_WAIT_NEUTRAL_{mode}",
                    f"⏸️ [{mode}] 뉴트럴 1/{MARKET_REGIME_REVERSAL_CONFIRM_MINUTES}회 — "
                    "반대 ETF 진입은 잠시 대기",
                    interval_sec=60,
                )
            _market_regime_state_save()
            return False
        if direction != pending_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False

        # A renewed non-neutral target breaks any pending neutral sequence.
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        if mode == "KOR" and local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, pending_flip, now_kst
        ):
            market_state["last_trade_direction"] = pending_flip
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
        signal_key = f"{mode}:{session_date}:REGIME_FLIP:{source_key}:{pending_flip}"
        reason = str(market_state.get("pending_flip_reason") or result.get("reason") or "종합 시장점수 반전")
        return _market_regime_try_buy(
            mode, pending_flip, reason, now_kst, market_state, signal_key
        )

    # READY or consensus-qualified PARTIAL samples may participate in decisions.
    if not scoreable_status:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_clear_usa_neutral_score_state(market_state)
        _market_regime_state_save()
        return False

    # In AUTO, first bring an opposite-direction SOXL/SOXS account holding
    # under the Decision Engine ledger. The normal two-sample reversal logic
    # then sells it; no reverse BUY can happen before the SELL is reconciled.
    if (
        mode == "USA"
        and not isinstance(position, dict)
        and direction in ("BULLISH", "BEARISH")
        and _daily_single_trade_adopt_opposite_account_holding(
            mode, fast_state, direction, now_kst
        )
    ):
        position = (fast_state.get("positions") or {}).get(mode)
        held_direction = _market_regime_position_direction(position)

    # If no opposite position was adopted, adopt matching-direction shares
    # without adding to the position.
    if (
        mode == "USA"
        and not isinstance(position, dict)
        and direction in ("BULLISH", "BEARISH")
        and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        )
    ):
        position = (fast_state.get("positions") or {}).get(mode)
        held_direction = _market_regime_position_direction(position)
        market_state["last_trade_direction"] = held_direction

    market_state["last_direction"] = direction

    if isinstance(position, dict):
        if mode == "USA" and held_direction in ("BULLISH", "BEARISH"):
            transition_action = _market_regime_usa_transition_action(
                held_direction, direction
            )
            if transition_action == "HOLD":
                # The held trend has resumed; discard any unfinished neutral-score comparison.
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_clear_usa_neutral_score_state(market_state)
                _market_regime_state_save()
                return False

            if direction == "NEUTRAL":
                previous_neutral_score = market_state.get("neutral_reference_score")
                current_neutral_score = result.get("score")
                neutral_exit_confirmed = _market_regime_usa_neutral_score_exit_confirmation(
                    market_state, held_direction, current_neutral_score
                )
                count = int(market_state.get("candidate_count") or 1)
                ticker = str(position.get("ticker") or "").upper().strip()

                try:
                    current_display = f"{float(current_neutral_score):+.2f}"
                except (TypeError, ValueError, OverflowError):
                    current_display = "N/A"
                if previous_neutral_score is None:
                    score_comparison = f"첫 NEUTRAL 점수 {current_display} 저장"
                else:
                    try:
                        score_comparison = (
                            f"점수 {float(previous_neutral_score):+.2f} → {current_display}"
                        )
                    except (TypeError, ValueError, OverflowError):
                        score_comparison = f"현재 점수 {current_display}"

                if not neutral_exit_confirmed:
                    hold_reason = (
                        "상승 보유 점수 반등/유지"
                        if held_direction == "BULLISH"
                        else "하락 보유 점수 하락/유지"
                    )
                    log_event_keepalive(
                        f"MARKET_REGIME_NEUTRAL_HOLD_{mode}",
                        f"⏸️ [{mode}] {ticker or 'ETF'} NEUTRAL 점수 확인 {count}회 "
                        f"| {score_comparison} — {hold_reason}, 기존 포지션 보유",
                        interval_sec=60,
                    )
                    _market_regime_state_save()
                    return False

                neutral_exit_reason = "MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION"
                if ticker:
                    # Notify once, but retry the exit manager on every fresh neutral
                    # score while the trigger remains sticky and an exit is pending.
                    if not _market_regime_exit_request_matches(
                        position, neutral_exit_reason
                    ):
                        log_event_keepalive(
                            f"MARKET_REGIME_NEUTRAL_EXIT_{mode}",
                            f"🟡 [{mode}] {held_direction} 보유 중 NEUTRAL 점수 악화 확인 "
                            f"| {score_comparison} — {ticker} 청산 요청 저장",
                            interval_sec=300,
                        )
                    _decision_engine_process_exit(
                        mode, ticker, neutral_exit_reason, now_kst
                    )
                _market_regime_state_save()
                return False

            # Opposite-direction reversal uses its existing two-sample confirmation;
            # discard the neutral-score baseline before counting the reversal.
            _market_regime_clear_usa_neutral_score_state(market_state)

            if transition_action != "FLIP":
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_state_save()
                return False

            # The Decision Engine's BULLISH/BEARISH classification is the
            # entry/flip threshold; no separate ±35 strong-trend gate is applied.
            target = direction
            candidate = str(market_state.get("candidate_direction") or "")
            if candidate == target:
                market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
            else:
                market_state["candidate_direction"] = target
                market_state["candidate_count"] = 1
            _market_regime_state_save()

            if int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES:
                return False

            market_state["pending_flip_direction"] = target
            market_state["pending_flip_reason"] = str(
                result.get("reason") or "반대 방향 신호 2회 확인"
            )
            _market_regime_state_save()
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{target}", now_kst
            )
            _market_regime_state_save()
            return False

        # KOR continues to use the original two-sample opposite-direction rule.
        if direction not in ("BULLISH", "BEARISH"):
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if direction == held_direction:
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False

        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        _market_regime_state_save()

        if int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES:
            return False

        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = str(result.get("reason") or "서로 다른 데이터 표본에서 반대 방향 2회 확인")
        _market_regime_state_save()
        ticker = str(position.get("ticker") or "").upper().strip()
        _decision_engine_process_exit(
            mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{direction}", now_kst
        )
        _market_regime_state_save()
        return False

    if direction not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_direction"] = "WAIT"
        _market_regime_state_save()
        return False

    # Any READY BULLISH/BEARISH Decision Engine direction may open the mapped ETF.

    last_trade_direction = str(market_state.get("last_trade_direction") or "").upper().strip()
    if last_trade_direction in ("BULLISH", "BEARISH") and direction == last_trade_direction:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()
        return False

    if last_trade_direction in ("BULLISH", "BEARISH") and direction != last_trade_direction:
        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        if (
            not structure_immediate
            and int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
        ):
            _market_regime_state_save()
            return False
        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = str(result.get("reason") or "청산 후 반대 방향 2회 확인")
        _market_regime_state_save()
        if mode == "KOR" and local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        ):
            market_state["last_trade_direction"] = direction
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
        return _market_regime_try_buy(
            mode, direction, market_state["pending_flip_reason"], now_kst,
            market_state, f"{mode}:{session_date}:REGIME_REENTRY:{source_key}:{direction}"
        )

    # Ordinary Decision Engine entries need two completed samples. A newly
    # confirmed SOXX structure is already the trigger and bypasses that delay.
    if not structure_immediate and not _market_regime_initial_entry_confirmation(
        market_state, direction, MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
    ):
        count = int(market_state.get("candidate_count") or 1)
        log_event_keepalive(
            f"MARKET_REGIME_INITIAL_CONFIRM_{mode}",
            f"⏳ [{mode}] 최초 진입 {direction} {count}/"
            f"{MARKET_REGIME_REVERSAL_CONFIRM_MINUTES}회 확인 — 매수 대기",
            interval_sec=60,
        )
        _market_regime_state_save()
        return False
    market_state["candidate_direction"] = ""
    market_state["candidate_count"] = 0
    _market_regime_state_save()


    # AUTO state does not change direction confirmation or signal processing.
    # The downstream broker executor alone decides whether a KIS order is sent.
    if mode == "KOR" and local_clock < entry_start:
        _market_regime_state_save()
        return False
    signal_key = f"{mode}:{session_date}:REGIME_INITIAL:{source_key}:{direction}"
    return _market_regime_try_buy(
        mode, direction, str(result.get("reason") or "시장 종합점수 최초 판단"),
        now_kst, market_state, signal_key
    )


def _market_regime_kor_result(now_kst, market):
    """Score only KIS KOSPI200 futures, Samsung, Hynix and the compact US context."""
    now_ts = now_kst.timestamp()
    local_clock = now_kst.time().replace(tzinfo=None)
    is_kor_regular = bool(
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= local_clock < dtime(15, 30)
    )
    domestic = _market_regime_fetch_kor_bluechips(force=False)
    us_market = _market_regime_fetch_kor_us_context(force=False, now_ts=now_ts)
    domestic = dict(domestic) if isinstance(domestic, dict) else {}
    snapshot = {
        "off_session": not is_kor_regular,
        "usa_session": get_usa_session(now_kst),
        "futures": domestic.get("futures"),
        "stocks": domestic.get("stocks") if isinstance(domestic.get("stocks"), dict) else {},
        "us_market": us_market if isinstance(us_market, dict) else {},
        "foreign_flow": (
            dict(market.get("flow_context"))
            if isinstance(market, dict) and isinstance(market.get("flow_context"), dict)
            else None
        ),
        "foreign_flow_history": [
            dict(item)
            for item in (market.get("flow_history") or [])
            if isinstance(item, dict)
        ] if isinstance(market, dict) else [],
        "usdkrw": (
            dict(market.get("fx_context"))
            if isinstance(market, dict) and isinstance(market.get("fx_context"), dict)
            else None
        ),
    }
    key_parts = []
    for item in (
        snapshot.get("futures"),
        snapshot["stocks"].get("SAMSUNG"),
        snapshot["stocks"].get("SK_HYNIX"),
        *(snapshot["us_market"].get(key) for key in KOR_US_CONTEXT_KEYS),
        snapshot.get("foreign_flow"),
        snapshot.get("usdkrw"),
    ):
        stamp = _safe_float((item or {}).get("timestamp"), 0.0)
        key_parts.append(str(int(stamp) // 60) if stamp > 0 else "NA")
    session_key = (
        f"KOR_{'REGULAR' if is_kor_regular else 'OFF'}:"
        f"USA_{snapshot['usa_session']}"
    )
    data_bar_key = ":".join(key_parts)
    # A session transition must trigger a fresh score even when the market
    # feeds have not produced a new completed bar at that exact boundary.
    if data_bar_key.replace("NA", "") == "":
        completed_bar_key = (
            f"NO_DATA:{session_key}:{now_kst.strftime('%Y%m%d%H%M')}"
        )
    else:
        completed_bar_key = f"{session_key}:{data_bar_key}"
    result = DECISION_ENGINE.evaluate_minute(
        "KOR", completed_bar_key, snapshot=snapshot
    )
    # Independent KOR crash-risk assessment; never changes the baseline score.
    assessor = globals().get("_kor_crash_warning_assess")
    if callable(assessor) and isinstance(result, dict):
        try:
            result["_kor_crash_warning"] = assessor(
                snapshot, result, now_ts=now_ts
            )
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "KOR_CRASH_WARNING_ASSESS_ERROR",
                    f"⚠️ [KOR CRASH EARLY WARNING] 계산 오류 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )
    index_etf = domestic.get("index_etf")
    index_bars = (
        index_etf.get("minute_bars")
        if isinstance(index_etf, dict) else None
    )
    index_age = _safe_float((index_etf or {}).get("age_sec"), 9999.0)
    if (
        is_kor_regular
        and isinstance(index_bars, list)
        and index_age <= 120.0
    ):
        result["flash_crash"] = evaluate_kor_flash_crash(index_bars)
    else:
        result["flash_crash"] = {
            "ready": False, "warning": False, "confirmed": False,
            "recovered": False, "reason": "정규장 KODEX 200 완료봉 대기",
        }
    return result


def _market_regime_flash_flip_action(mode, market_state, now_kst, risk, recovering=False):
    """Sell the adverse ETF, verify the real account is flat, then buy its inverse."""
    mode = str(mode or "").upper().strip()
    prefix = "kor" if mode == "KOR" else "usa"
    if mode not in ("KOR", "USA"):
        return "잘못된 시장"

    market_direction = str(
        market_state.get(f"{prefix}_flash_crash_direction") or ""
    ).upper()
    if market_direction not in ("DOWN", "UP"):
        return "급변 방향 확인 대기"

    long_ticker = KOR_LEV if mode == "KOR" else USA_LEV
    inverse_ticker = KOR_INV if mode == "KOR" else USA_INV
    # A market DOWN move hurts the long ETF; a market UP move hurts the inverse ETF.
    sell_ticker = long_ticker if market_direction == "DOWN" else inverse_ticker
    buy_ticker = inverse_ticker if market_direction == "DOWN" else long_ticker
    sell_direction = "BULLISH" if sell_ticker == long_ticker else "BEARISH"
    buy_direction = "BEARISH" if buy_ticker == inverse_ticker else "BULLISH"

    fast_state = _decision_engine_trade_state_load()
    if (
        not isinstance(fast_state, dict)
        or bool(fast_state.get("state_load_error"))
    ):
        log_event_keepalive(
            f"{mode}_FLASH_FLIP_STATE_WAIT",
            f"🛡️ [{mode} 급변 전환] 주문 상태 확인 실패 — 반대 ETF 매수 보류",
            interval_sec=60,
        )
        return "주문 상태 확인 실패 — 전환 대기"

    pending_orders = fast_state.get("pending_orders") or {}
    if isinstance(pending_orders.get(mode), dict):
        _decision_engine_reconcile_pending(mode, fast_state)
        refreshed = _decision_engine_trade_state_load()
        if (
            not isinstance(refreshed, dict)
            or bool(refreshed.get("state_load_error"))
            or isinstance((refreshed.get("pending_orders") or {}).get(mode), dict)
        ):
            return "기존 매도/매수 주문 체결 확인 대기"
        fast_state = refreshed

    position = (fast_state.get("positions") or {}).get(mode)
    ticker = (
        str(position.get("ticker") or "").upper().strip()
        if isinstance(position, dict) else ""
    )
    held_direction = _market_regime_position_direction(position)
    holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"{mode}_FLASH_FLIP_BALANCE_WAIT",
            f"🛡️ [{mode} 급변 전환] KIS 실제 잔고 확인 실패 — 매수 보류",
            interval_sec=60,
        )
        return "KIS 잔고 확인 실패 — 전환 대기"

    sell_qty = _decision_engine_holding_qty(mode, holdings, sell_ticker)
    buy_qty = _decision_engine_holding_qty(mode, holdings, buy_ticker)

    if recovering:
        # Recovery closes the temporary protective ETF before normal strategy
        # control resumes. Do not open the other side on a recovery-only signal.
        if isinstance(position, dict):
            if ticker in (long_ticker, inverse_ticker):
                _decision_engine_process_exit(
                    mode, ticker,
                    f"{mode}_FLASH_CRASH:RECOVERY:{market_direction}:"
                    + str(market_state.get(f"{prefix}_flash_crash_last_source_key") or "CONFIRMED"),
                    now_kst,
                )
                return f"{ticker} 회복 청산 요청 — 잔고 확인 대기"
            return "다른 포지션 관리 중 — 급변 잠금 유지"
        if sell_qty > 0 or buy_qty > 0:
            return (
                f"계좌 잔고 미청산 확인 — {sell_ticker}={sell_qty}주, "
                f"{buy_ticker}={buy_qty}주; 자동 해제 보류"
            )
        market_state[f"{prefix}_flash_crash_active"] = False
        market_state[f"{prefix}_flash_crash_direction"] = ""
        market_state[f"{prefix}_flash_crash_reason"] = ""
        market_state[f"{prefix}_flash_crash_cooldown_until"] = now_kst.timestamp() + 180.0
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()
        log_to_file(
            f"🟡 [{mode} 급변 방어 해제] {sell_ticker}/{buy_ticker} 잔고 모두 0주 "
            "— 일반 Decision Engine으로 복귀, 3분 추가 대기"
        )
        return "회복 및 양쪽 잔고 0주 확인 — 3분 후 일반 매매 재개"

    # An old adverse ETF must be fully sold before the inverse ETF can be bought.
    if isinstance(position, dict):
        if ticker == sell_ticker and held_direction == sell_direction:
            _decision_engine_process_exit(
                mode, ticker,
                f"{mode}_FLASH_CRASH:{market_direction}:"
                + str(market_state.get(f"{prefix}_flash_crash_last_source_key") or "CONFIRMED"),
                now_kst,
            )
            return f"{sell_ticker} 매도 요청 — 실제 잔고 0주 확인 후 {buy_ticker} 매수"
        if ticker == buy_ticker and held_direction == buy_direction:
            if buy_qty > 0:
                return f"{buy_ticker} 기존 보유 확인 — 추가 매수 없음"
            return f"{buy_ticker} 내부 포지션과 실제 잔고 불일치 — 추가 주문 보류"
        return f"{ticker or '기존 포지션'} 상태 확인 필요 — 반대 ETF 매수 보류"

    if sell_qty > 0:
        return f"{sell_ticker} 계좌 잔고 {sell_qty}주 미청산 — {buy_ticker} 매수 대기"
    if buy_qty > 0:
        if mode == "USA":
            _daily_single_trade_adopt_matching_account_holding(
                mode, fast_state, buy_direction, now_kst
            )
        return f"{buy_ticker} 기존 계좌 보유 {buy_qty}주 확인 — 중복 매수 안 함"

    reason_key = str(
        market_state.get(f"{prefix}_flash_crash_reason")
        or risk.get("reason") or "급변 확정"
    )
    source_key = str(
        market_state.get(f"{prefix}_flash_crash_last_source_key")
        or risk.get("source_key") or "CONFIRMED"
    )
    session_date = str(market_state.get("session_date") or now_kst.strftime("%Y%m%d"))
    signal_key = (
        f"{mode}:{session_date}:FLASH_FLIP:{market_direction}:{source_key}:{buy_ticker}"
    )
    reason = (
        f"{reason_key} — 급변 방향 {market_direction}, "
        f"{sell_ticker} 청산 확인 후 {buy_ticker} 반대 ETF 진입"
    )
    submitted = _market_regime_try_buy(
        mode, buy_direction, reason, now_kst, market_state, signal_key,
        risk_flip=True,
    )
    return (
        f"{buy_ticker} 반대 ETF 매수 주문/체결 확인 진행"
        if submitted else f"{buy_ticker} 매수 조건 미충족 또는 주문 대기"
    )


def _market_regime_apply_kor_flash_crash(result, now_kst=None):
    """Switch KOR ETFs after confirmed one-minute market direction changes."""
    now_kst = _as_kst_datetime(now_kst)
    risk = result.get("flash_crash") if isinstance(result, dict) else {}
    risk = risk if isinstance(risk, dict) else {}
    market_state = _market_regime_market_state("KOR", now_kst.strftime("%Y%m%d"))
    if market_state is None:
        return False

    active = bool(market_state.get("kor_flash_crash_active"))
    active_direction = str(market_state.get("kor_flash_crash_direction") or "").upper()
    confirmed_down = bool(risk.get("ready") and risk.get("confirmed_down"))
    confirmed_up = bool(risk.get("ready") and risk.get("confirmed_up"))
    new_direction = str(risk.get("direction") or "").upper()
    if confirmed_down and not confirmed_up:
        new_direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        new_direction = "UP"
    elif confirmed_down and confirmed_up and new_direction not in ("DOWN", "UP"):
        new_direction = "UP" if _safe_float(risk.get("change_3m_pct"), 0.0) > 0 else "DOWN"
    if new_direction not in ("DOWN", "UP"):
        new_direction = ""

    newly_confirmed = bool(
        new_direction and (not active or new_direction != active_direction)
    )
    if newly_confirmed:
        active = True
        active_direction = new_direction
        market_state["kor_flash_crash_active"] = True
        market_state["kor_flash_crash_direction"] = active_direction
        market_state["kor_flash_crash_started_at"] = now_kst.timestamp()
        market_state["kor_flash_crash_last_source_key"] = str(risk.get("source_key") or "")
        market_state["kor_flash_crash_reason"] = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "KODEX 200 급변"
        )
        market_state["kor_flash_crash_cooldown_until"] = 0.0
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()

    if not active:
        return False

    recovered = bool(
        risk.get("ready")
        and risk.get("recovered_up" if active_direction == "UP" else "recovered_down")
    )
    action = _market_regime_flash_flip_action(
        "KOR", market_state, now_kst, risk,
        recovering=bool(recovered and not newly_confirmed),
    )

    if newly_confirmed:
        movement = "급등" if active_direction == "UP" else "급락"
        target_sell = KOR_LEV if active_direction == "DOWN" else KOR_INV
        target_buy = KOR_INV if active_direction == "DOWN" else KOR_LEV
        send_telegram_message(
            f"🔴 [KOR][DIRECTION FLIP] KODEX 200 {movement} 확정"
            f"\n• 1분 기준 지표: {_safe_float(risk.get('price'), 0.0):,.0f}원"
            f" | 3분: {_safe_float(risk.get('change_3m_pct'), 0.0):+.2f}%"
            f" | 5분: {_safe_float(risk.get('change_5m_pct'), 0.0):+.2f}%"
            f"\n• 실행 순서: {target_sell} 매도 → 실제 잔고 0주 확인 → {target_buy} 매수"
            f"\n• 현재 처리: {action}"
        )
        log_to_file(
            f"🔴 [KOR DIRECTION FLIP] {active_direction} | "
            f"SELL {target_sell} -> verified flat -> BUY {target_buy} | {action}"
        )
    return True


def _market_regime_kor_tick(now_kst=None, market=None):
    """Score and publish KOR after applying its bidirectional rapid-move guard."""
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("KOR"):
        return None
    if not _market_regime_engine_window_active("KOR", now_kst):
        return _market_regime_engine_window_wait_result("KOR", now_kst)
    result = _market_regime_kor_result(now_kst, market)
    warning = result.pop("_kor_crash_warning", None) if isinstance(result, dict) else None
    publisher = globals().get("_kor_crash_warning_publish")
    if isinstance(warning, dict) and callable(publisher):
        try:
            publisher(warning, now_kst=now_kst)
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "KOR_CRASH_WARNING_PUBLISH_ERROR",
                    f"⚠️ [KOR CRASH EARLY WARNING] 알림 처리 오류 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )
    _market_regime_apply_kor_flash_crash(result, now_kst=now_kst)
    _market_regime_publish_status("KOR", result, now_kst=now_kst)
    _market_regime_apply_direction("KOR", result, now_kst=now_kst)
    return result


def _market_regime_usa_flash_crash_snapshot(now_kst=None):
    """Build bidirectional USA risk from completed SOXX and QQQ 1m candles."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session = get_usa_session(now_kst)

    def _empty_result(reason, soxx=None, qqq=None):
        return {
            "ready": False,
            "profile": "USA",
            "symbol": "SOXX",
            "warning": False,
            "warning_down": False,
            "warning_up": False,
            "confirmed": False,
            "confirmed_down": False,
            "confirmed_up": False,
            "emergency": False,
            "emergency_down": False,
            "emergency_up": False,
            "recovered": False,
            "recovered_down": False,
            "recovered_up": False,
            "direction": "",
            "reason": reason,
            "reason_down": reason,
            "reason_up": reason,
            "session": session,
            "soxx": soxx if isinstance(soxx, dict) else {},
            "qqq": qqq if isinstance(qqq, dict) else {},
        }

    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return _empty_result(f"미국장 활성 세션 아님({session})")

    bar_reader = globals().get("_symbol_market_db_get_bars")
    evaluator = globals().get("evaluate_kor_flash_crash")
    if not callable(bar_reader) or not callable(evaluator):
        return _empty_result("KIS 1분봉 DB 또는 급변 감지기 미설치")

    def _read_risk(symbol):
        try:
            bars = bar_reader(
                symbol, 1, max_bars=240,
                now_ts=now_ts, cycle_key=None,
            )
        except Exception as exc:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 1분봉 DB 오류: {type(exc).__name__}",
                "symbol": symbol,
                "session": session,
            }
        if not isinstance(bars, list) or len(bars) < 20:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": (
                    f"{symbol} 완료 1분봉 부족"
                    f"({len(bars) if isinstance(bars, list) else 0}/20)"
                ),
                "symbol": symbol,
                "session": session,
            }
        try:
            latest_stamp = float(bars[-1].get("timestamp") or 0)
        except (TypeError, ValueError, AttributeError):
            latest_stamp = 0.0
        # Market DB timestamps identify the start of each completed minute.
        age_sec = (
            max(0.0, now_ts - (latest_stamp + 60.0))
            if latest_stamp > 0 else 999999.0
        )
        if age_sec > 180.0:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 완료 1분봉 오래됨({age_sec:.0f}s)",
                "age_sec": age_sec,
                "symbol": symbol,
                "session": session,
            }
        try:
            risk = evaluator(bars, profile="USA")
            risk = dict(risk) if isinstance(risk, dict) else {}
        except Exception as exc:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 급변 감지 계산 오류: {type(exc).__name__}",
                "symbol": symbol,
                "session": session,
            }
        risk["age_sec"] = age_sec
        risk["symbol"] = symbol
        risk["session"] = session
        return risk

    soxx = _read_risk("SOXX")
    qqq = _read_risk("QQQ")
    if not bool(soxx.get("ready")):
        return _empty_result(
            str(soxx.get("reason") or "SOXX 완료 1분봉 대기"),
            soxx=soxx,
            qqq=qqq,
        )

    # SOXX remains the primary trigger. QQQ may confirm only an emergency
    # move in the same direction while SOXX is already warning that way.
    qqq_confirms_down = bool(
        qqq.get("ready")
        and qqq.get("emergency_down")
        and soxx.get("warning_down")
    )
    qqq_confirms_up = bool(
        qqq.get("ready")
        and qqq.get("emergency_up")
        and soxx.get("warning_up")
    )

    confirmed_down = bool(soxx.get("confirmed_down") or qqq_confirms_down)
    confirmed_up = bool(soxx.get("confirmed_up") or qqq_confirms_up)

    if confirmed_down and not confirmed_up:
        direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        direction = "UP"
    else:
        direction = str(soxx.get("direction") or "").upper()
        if direction not in ("DOWN", "UP"):
            direction = ""

    reason_down = str(
        soxx.get("reason_down") or soxx.get("reason") or "SOXX 하락 확정 조건 미충족"
    )
    reason_up = str(
        soxx.get("reason_up") or soxx.get("reason") or "SOXX 상승 확정 조건 미충족"
    )
    if qqq_confirms_down:
        reason_down += f" / QQQ 교차확인: {qqq.get('reason_down') or qqq.get('reason') or '급격한 하락'}"
    if qqq_confirms_up:
        reason_up += f" / QQQ 교차확인: {qqq.get('reason_up') or qqq.get('reason') or '급격한 상승'}"

    if direction == "DOWN":
        reason = reason_down
    elif direction == "UP":
        reason = reason_up
    else:
        reason = str(soxx.get("reason") or "SOXX 급변 확정 조건 미충족")

    warning_down = bool(soxx.get("warning_down"))
    warning_up = bool(soxx.get("warning_up"))
    emergency_down = bool(soxx.get("emergency_down") or qqq_confirms_down)
    emergency_up = bool(soxx.get("emergency_up") or qqq_confirms_up)
    recovered_down = bool(soxx.get("recovered_down"))
    recovered_up = bool(soxx.get("recovered_up"))

    return {
        "ready": True,
        "profile": "USA",
        "symbol": "SOXX",
        "price": soxx.get("price"),
        "timestamp": soxx.get("timestamp"),
        "source_key": str(soxx.get("source_key") or ""),
        "change_1m_pct": soxx.get("change_1m_pct"),
        "change_3m_pct": soxx.get("change_3m_pct"),
        "change_5m_pct": soxx.get("change_5m_pct"),
        "drawdown_15m_pct": soxx.get("drawdown_15m_pct"),
        "runup_15m_pct": soxx.get("runup_15m_pct"),
        "volume_ratio": soxx.get("volume_ratio"),
        "warning": bool(warning_down or warning_up),
        "warning_down": warning_down,
        "warning_up": warning_up,
        "confirmed": bool(confirmed_down or confirmed_up),
        "confirmed_down": confirmed_down,
        "confirmed_up": confirmed_up,
        "emergency": bool(emergency_down or emergency_up),
        "emergency_down": emergency_down,
        "emergency_up": emergency_up,
        "recovered": bool(recovered_down or recovered_up),
        "recovered_down": recovered_down,
        "recovered_up": recovered_up,
        "direction": direction,
        "reason": reason,
        "reason_down": reason_down,
        "reason_up": reason_up,
        "session": session,
        "soxx": soxx,
        "qqq": qqq,
    }


def _market_regime_apply_usa_flash_crash(result, now_kst=None):
    """Maintain USA flash risk as a warning-only latch, separate from official direction."""
    now_kst = _as_kst_datetime(now_kst)
    risk = result.get("flash_crash") if isinstance(result, dict) else {}
    risk = risk if isinstance(risk, dict) else {}
    _ny_now, _ny_clock, market_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", market_date)
    if market_state is None:
        return False

    active = bool(market_state.get("usa_flash_crash_active"))
    active_direction = str(
        market_state.get("usa_flash_crash_direction") or ""
    ).upper()
    confirmed_down = bool(risk.get("ready") and risk.get("confirmed_down"))
    confirmed_up = bool(risk.get("ready") and risk.get("confirmed_up"))
    new_direction = str(risk.get("direction") or "").upper()
    if confirmed_down and not confirmed_up:
        new_direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        new_direction = "UP"
    elif confirmed_down and confirmed_up and new_direction not in ("DOWN", "UP"):
        new_direction = (
            "UP" if _safe_float(risk.get("change_3m_pct"), 0.0) > 0 else "DOWN"
        )
    if new_direction not in ("DOWN", "UP"):
        new_direction = ""

    newly_confirmed = bool(
        new_direction and (not active or new_direction != active_direction)
    )
    if newly_confirmed:
        active = True
        active_direction = new_direction
        market_state["usa_flash_crash_active"] = True
        market_state["usa_flash_crash_direction"] = active_direction
        market_state["usa_flash_crash_started_at"] = now_kst.timestamp()
        market_state["usa_flash_crash_last_source_key"] = str(
            risk.get("source_key") or risk.get("timestamp") or "CONFIRMED"
        )
        market_state["usa_flash_crash_reason"] = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "SOXX 급변"
        )
        market_state["usa_flash_crash_cooldown_until"] = 0.0
        # Do not touch candidate_direction/count, pending flips, or official
        # last_direction. Those belong exclusively to the Decision Engine.
        _market_regime_state_save()

    if not active:
        return False

    recovered = bool(
        risk.get("ready")
        and risk.get("recovered_up" if active_direction == "UP" else "recovered_down")
    )
    if recovered and not newly_confirmed:
        market_state["usa_flash_crash_active"] = False
        market_state["usa_flash_crash_direction"] = ""
        market_state["usa_flash_crash_reason"] = ""
        market_state["usa_flash_crash_cooldown_until"] = now_kst.timestamp() + 180.0
        _market_regime_state_save()
        log_to_file(
            "🟡 [USA FLASH WARNING RECOVERY] 급변 경고 해제 "
            "— 기존 보유 방향 유지, 공식 Decision Engine으로 복귀; 신규 매수 3분 대기"
        )
        return False

    if newly_confirmed:
        movement = "급등" if active_direction == "UP" else "급락"
        official_direction = str(
            result.get("direction") or "NEUTRAL"
        ).upper().strip()
        composite_reference = (
            result.get("composite_reference")
            if isinstance(result.get("composite_reference"), dict) else {}
        )
        official_score = _safe_float(composite_reference.get("score"), None)
        official_score_text = (
            f"{official_score:+.2f}/100"
            if official_score is not None else "산출 불가"
        )
        direction_light = {
            "BULLISH": "🟢",
            "BEARISH": "🔴",
            "NEUTRAL": "🟡",
        }.get(official_direction, "⚪")
        reason = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "SOXX 급변 확정"
        )
        soxl_quote = _market_regime_usa_soxl_reference_quote()
        soxl_quote_text = _market_regime_usa_soxl_quote_text(soxl_quote)
        message = "\n".join([
            f"⚠️ [USA] [FLASH WARNING] SOXX {movement} 위험 확정",
            f"• 단기 위험 방향: {active_direction} | SOXL 현재가: {soxl_quote_text}",
            f"• 급변 감지 변화(SOXX): 1분 {_safe_float(risk.get('change_1m_pct'), 0.0):+.2f}% "
            f"| 3분 {_safe_float(risk.get('change_3m_pct'), 0.0):+.2f}% "
            f"| 5분 {_safe_float(risk.get('change_5m_pct'), 0.0):+.2f}%",
            f"• 공식 방향(SOXX 구조): {direction_light} {official_direction}",
            f"• 6개 ETF 참고 점수: {official_score_text} (방향·주문 판정에 미반영)",
            f"• 감지 근거: {reason}",
            "• 처리: 급변 경고 전용 — 공식 방향과 2회 확인 카운터를 변경하지 않습니다.",
            "• 주문: Flash 신호로 SOXL/SOXS 자동 전환·청산·매수를 실행하지 않습니다.",
            "• 안전조치: 급변 경고 활성 및 회복 후 3분 동안 신규 매수를 차단합니다.",
        ])
        try:
            sent = bool(
                send_telegram_message(message, apply_direction_light=False)
            )
        except Exception as exc:
            sent = False
            log_event_keepalive(
                "USA_FLASH_WARNING_TELEGRAM_ERROR",
                f"⚠️ [USA FLASH WARNING] Telegram 전송 오류 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=60,
            )
        log_to_file(
            f"⚠️ [USA FLASH WARNING] {active_direction} | "
            f"official={official_direction} | score={official_score_text} "
            f"| telegram_sent={sent} "
            f"| source={market_state.get('usa_flash_crash_last_source_key') or '-'}"
        )
    return True




def _market_regime_usa_swing_structure_snapshot(snapshot, now_kst=None):
    """Read strict SOXX bars and optional same-cycle VIXY diagnostic bars."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session = get_usa_session(now_kst)

    def _wait(reason, **extra):
        wait_reason = str(reason or "구조 데이터 대기")
        return {
            "ready": False, "entry_direction": "",
            "exit_bullish_position": False, "exit_bearish_position": False,
            "reason": wait_reason, "session": session,
            "trade_signal": make_strategy_signal(
                market="USA",
                strategy_id=USA_SWING_STRATEGY_ID,
                status="WAIT",
                reason=wait_reason,
            ),
            **extra,
        }

    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return _wait(f"미국장 구조 감시 가능 세션 아님({session})")

    bar_reader = globals().get("_symbol_market_db_get_bars")
    if not callable(bar_reader):
        return _wait("SOXX SQLite 1분봉 조회기 미설치")
    try:
        from market_regime_strategy import usa_market_cycle_key
        cycle_key = usa_market_cycle_key(now_ts) or None
    except Exception:
        cycle_key = None
    # A missing cycle key must never broaden the query to previous-day bars.
    if not cycle_key:
        return _wait("미국 거래 사이클 키 확인 불가 — 이전 거래일 데이터 재사용 차단")

    rows, prices, stamps, ages = {}, {}, {}, {}
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    vixy_data_mode = "MISSING"
    vixy_data_reason = "VIXY 현재 거래일 완료 1분봉 없음"

    for ticker in ("SOXX", "VIXY"):
        try:
            bars = bar_reader(
                ticker, 1, max_bars=600, now_ts=now_ts,
                cycle_key=cycle_key,
            )
        except Exception as exc:
            if ticker == "SOXX":
                return _wait(
                    f"SOXX 완료 1분봉 조회 오류({type(exc).__name__})",
                    symbol=ticker,
                )
            bars = []
            vixy_data_reason = (
                f"VIXY 완료 1분봉 조회 오류({type(exc).__name__})"
            )

        if ticker == "SOXX":
            if not isinstance(bars, list) or len(bars) < 12:
                count = len(bars) if isinstance(bars, list) else 0
                return _wait(
                    f"SOXX 완료 1분봉 부족({count}/12)", symbol=ticker
                )
            latest = bars[-1] if isinstance(bars[-1], dict) else {}
            stamp = _safe_float(latest.get("timestamp"), 0.0)
            age = max(0.0, now_ts - (stamp + 60.0)) if stamp > 0 else 999999.0
            if stamp <= 0.0 or age > USA_SWING_SOXX_MAX_BAR_AGE_SEC:
                return _wait(
                    f"SOXX 완료 1분봉 지연({age:.0f}s)",
                    symbol=ticker, age_sec=age,
                )
            item = snapshot.get(ticker)
            item = item if isinstance(item, dict) else {}
            price = _safe_float(item.get("last"), 0.0)
            if price <= 0.0:
                price = _safe_float(latest.get("close"), 0.0)
            if price <= 0.0:
                return _wait(f"SOXX 현재가 조회 불가", symbol=ticker)
            rows[ticker], prices[ticker] = bars, price
            stamps[ticker], ages[ticker] = stamp, age
            continue

        # Failed/empty fetches preserve previously successful rows in the
        # symbol database. The cycle_key filter above limits reuse to today's
        # DAY→PREMARKET→REGULAR→AFTER cycle, never the prior US trading day.
        if not isinstance(bars, list) or len(bars) < 12:
            count = len(bars) if isinstance(bars, list) else 0
            vixy_data_reason = f"VIXY 현재 거래일 완료 1분봉 부족({count}/12)"
            continue

        latest = bars[-1] if isinstance(bars[-1], dict) else {}
        stamp = _safe_float(latest.get("timestamp"), 0.0)
        age = max(0.0, now_ts - (stamp + 60.0)) if stamp > 0 else 999999.0
        if stamp <= 0.0 or age > USA_SWING_VIXY_CACHE_MAX_BAR_AGE_SEC:
            vixy_data_reason = f"VIXY 마지막 정상 완료 1분봉 만료({age:.0f}s)"
            continue

        if age > USA_SWING_VIXY_LIVE_MAX_BAR_AGE_SEC:
            # Do not use a potentially stale snapshot quote. The last completed
            # close is evidence for structure only, not a live price trigger.
            price = _safe_float(latest.get("close"), 0.0)
            vixy_data_mode = "CACHED"
            vixy_data_reason = (
                f"마지막 정상 VIXY 완료 1분봉 캐시 사용({age:.0f}s)"
            )
        else:
            item = snapshot.get(ticker)
            item = item if isinstance(item, dict) else {}
            price = _safe_float(item.get("last"), 0.0)
            if price <= 0.0:
                price = _safe_float(latest.get("close"), 0.0)
            vixy_data_mode = "LIVE"
            vixy_data_reason = "VIXY 정상 수신"

        if price <= 0.0:
            vixy_data_mode = "MISSING"
            vixy_data_reason = "VIXY 마지막 정상 완료봉 현재가 없음"
            continue
        rows[ticker], prices[ticker] = bars, price
        stamps[ticker], ages[ticker] = stamp, age

    # Only SOXX completed bars advance trade/direction confirmation.
    source_key = f"SOXX:{int(stamps['SOXX'])}"
    vixy_price_is_fresh = vixy_data_mode == "LIVE"
    signal = analyze_usa_swing_trade_structure(
        rows["SOXX"], rows.get("VIXY", []),
        soxx_price=prices["SOXX"],
        vixy_price=prices.get("VIXY"),
        source_key=source_key,
        vixy_price_is_fresh=vixy_price_is_fresh,
    )
    signal.update({
        "session": session,
        "cycle_key": str(cycle_key),
        "source_key": source_key,
        "soxx_age_sec": ages["SOXX"],
        "vixy_age_sec": ages.get("VIXY"),
        "vixy_data_mode": vixy_data_mode,
        "vixy_data_reason": vixy_data_reason,
        "vixy_cache_age_sec": (
            ages.get("VIXY") if vixy_data_mode == "CACHED" else None
        ),
        "vixy_price_is_fresh": vixy_price_is_fresh,
        "soxx_source_timestamp": stamps["SOXX"],
        "soxx_completed_bar_timestamp": _safe_float(
            rows["SOXX"][-1].get("timestamp"), 0.0
        ),
        "soxx_completed_bar_close": _safe_float(
            rows["SOXX"][-1].get("close"), 0.0
        ),
    })

    # VIXY is optional diagnostic context and never gates official direction,
    # SOXX BOS entries, or SOXX structure-based exits.
    strategy_signal = signal.get("trade_signal")
    if isinstance(strategy_signal, dict):
        evidence = strategy_signal.get("evidence")
        if not isinstance(evidence, dict):
            evidence = {}
            strategy_signal["evidence"] = evidence
        if vixy_data_mode == "CACHED":
            status_note = (
                f"VIXY 캐시 {ages['VIXY']:.0f}s; 참고 표시 전용, "
                "공식 방향·진입·청산 판정에는 미반영"
            )
        elif vixy_data_mode == "MISSING":
            status_note = (
                f"{vixy_data_reason}; 공식 방향·진입·청산 판정에는 미반영"
            )
        else:
            status_note = "VIXY 정상 참고 데이터; 공식 방향·진입·청산 판정에는 미반영"
        evidence["summary"] = (
            f"{str(evidence.get('summary') or signal.get('reason') or '').strip()} "
            f"| {status_note}"
        ).strip()[:400]
        strategy_signal["reason"] = evidence["summary"]
        observations = evidence.get("observations")
        if isinstance(observations, list):
            for observation in observations:
                if isinstance(observation, dict) and observation.get("symbol") == "VIXY":
                    observation["data_mode"] = vixy_data_mode
                    observation["age_sec"] = ages.get("VIXY")
                    observation["price_exit_enabled"] = vixy_price_is_fresh
                    break
    return signal


def _market_regime_usa_swing_exit_details(signal, held_direction):
    """Describe SOXX-only structure failures that exit an existing position."""
    signal = signal if isinstance(signal, dict) else {}
    soxx = signal.get("soxx") if isinstance(signal.get("soxx"), dict) else {}
    held = str(held_direction or "").upper().strip()
    if held == "BULLISH":
        if soxx.get("bearish_setup"):
            return "SOXX_OPPOSITE_STRUCTURE", "SOXX LH/LL 하락 구조 확정"
    elif held == "BEARISH":
        if soxx.get("bullish_setup"):
            return "SOXX_OPPOSITE_STRUCTURE", "SOXX HH/HL 상승 구조 확정"
    return "", ""



def _market_regime_usa_soxl_reference_quote():
    """Read the live SOXL quote used for non-structure USA price displays.

    SOXX remains the sole source of HH/HL and LH/LL structure decisions.
    This helper only reads the existing KIS quote path and never affects signals.
    """
    fetcher = globals().get("fetch_current_price")
    fetched_price = 0.0
    if callable(fetcher):
        try:
            fetched_price = float(fetcher("SOXL", mode="USA") or 0.0)
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    "⚠️ [SOXL REFERENCE QUOTE] KIS 조회 실패 "
                    "| {}: {}".format(type(exc).__name__, str(exc)[:120])
                )

    quote_cache = globals().get("USA_LIVE_QUOTE")
    snapshot = quote_cache.get("SOXL") if isinstance(quote_cache, dict) else None
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    try:
        cached_price = float(snapshot.get("price") or 0.0)
    except (TypeError, ValueError, OverflowError):
        cached_price = 0.0
    try:
        quote_ts = float(snapshot.get("ts") or 0.0)
    except (TypeError, ValueError, OverflowError):
        quote_ts = 0.0
    clock = globals().get("time")
    now_ts = float(clock.time()) if callable(getattr(clock, "time", None)) else 0.0
    quote_age = (
        max(0.0, now_ts - quote_ts)
        if quote_ts > 0 and now_ts > 0 else None
    )

    if fetched_price > 0.0:
        price = fetched_price
        # fetch_current_price returns a live quote or its sub-second quote cache.
        quote_age = 0.0
    elif cached_price > 0.0 and quote_age is not None and quote_age <= 120.0:
        price = cached_price
    else:
        price = 0.0

    try:
        previous_close = float(snapshot.get("prior_close") or 0.0)
    except (TypeError, ValueError, OverflowError):
        previous_close = 0.0
    try:
        day_change_pct = float(snapshot.get("day_change_pct"))
        if not (day_change_pct == day_change_pct and abs(day_change_pct) < float("inf")):
            day_change_pct = None
    except (TypeError, ValueError, OverflowError):
        day_change_pct = None
    if day_change_pct is None and price > 0.0 and previous_close > 0.0:
        day_change_pct = ((price / previous_close) - 1.0) * 100.0

    return {
        "symbol": "SOXL",
        "price": price if price > 0.0 else None,
        "currency": "$",
        "previous_close": previous_close if previous_close > 0.0 else None,
        "day_change_pct": day_change_pct,
        "quote_age_sec": quote_age,
    }


def _market_regime_usa_soxl_quote_text(quote):
    """Format the SOXL reference quote without relabelling SOXX."""
    quote = quote if isinstance(quote, dict) else {}
    try:
        price = float(quote.get("price"))
    except (TypeError, ValueError, OverflowError):
        price = 0.0
    if not (price > 0.0 and price < float("inf")):
        return "가격 N/A | 전일 대비 N/A"
    text = "$" + format(price, ",.2f")
    try:
        change = float(quote.get("day_change_pct"))
        if change == change and abs(change) < float("inf"):
            text += " | 전일 대비 {:+.2f}%".format(change)
        else:
            text += " | 전일 대비 N/A"
    except (TypeError, ValueError, OverflowError):
        text += " | 전일 대비 N/A"
    try:
        age = float(quote.get("quote_age_sec"))
        if age >= 5.0 and age < float("inf"):
            text += " | 시세 {:.0f}초 전".format(age)
    except (TypeError, ValueError, OverflowError):
        pass
    return text


def _market_regime_notify_usa_swing_structure(signal, market_state):
    """Send one Telegram structure notice for each newly confirmed SOXX pivot pair.

    Structure notices are distinct from BUY/SELL trade events. The pivot pair
    itself is the directional signal; this notifier never submits an order.
    """
    signal = signal if isinstance(signal, dict) else {}
    market_state = market_state if isinstance(market_state, dict) else {}
    trade_signal = signal.get("trade_signal")
    if not isinstance(trade_signal, dict):
        return False
    if str(trade_signal.get("status") or "").upper() != "READY":
        return False
    if str(trade_signal.get("strategy_id") or "").upper() != "SOXX_STRUCTURE_EDGE_V1":
        return False

    soxx = signal.get("soxx")
    soxx = soxx if isinstance(soxx, dict) else {}
    pattern = str(soxx.get("structure_pattern") or "").upper().strip()
    if pattern == "HH_HL" and bool(soxx.get("bullish_setup")):
        direction = "BULLISH"
        light = "🟢"
        high_name, low_name = "HH", "HL"
        high_pivot = soxx.get("latest_hh")
        low_pivot = soxx.get("latest_hl")
        pair_detail = "고점 HH + 저점 HL 동시 확정"
        next_step = "새 HH/HL 구조 확정 — 순방향 매매 신호: SOXL 매수 (BUY)"
    elif pattern == "LH_LL" and bool(soxx.get("bearish_setup")):
        direction = "BEARISH"
        light = "🔴"
        high_name, low_name = "LH", "LL"
        high_pivot = soxx.get("latest_lh")
        low_pivot = soxx.get("latest_ll")
        pair_detail = "고점 LH + 저점 LL 동시 확정"
        next_step = "새 LH/LL 구조 확정 — 순방향 매매 신호: SOXS 매수 (BUY)"
    else:
        return False

    if not isinstance(high_pivot, dict) or not isinstance(low_pivot, dict):
        return False

    def _pivot_fields(pivot):
        try:
            price = float(pivot.get("price"))
            index = int(float(pivot.get("index")))
            timestamp = int(float(pivot.get("timestamp")))
        except (TypeError, ValueError, OverflowError):
            return None
        if not (price > 0.0 and timestamp > 0 and index >= 0):
            return None
        return index, timestamp, price

    high_fields = _pivot_fields(high_pivot)
    low_fields = _pivot_fields(low_pivot)
    if high_fields is None or low_fields is None:
        return False

    structure_key = "{}:{}:{}:{:.8f}:{}:{}:{:.8f}".format(
        pattern,
        high_fields[0], high_fields[1], high_fields[2],
        low_fields[0], low_fields[1], low_fields[2],
    )
    if str(market_state.get("last_swing_structure_notice_key") or "") == structure_key:
        return False

    soxl_quote = _market_regime_usa_soxl_reference_quote()
    soxl_quote_text = _market_regime_usa_soxl_quote_text(soxl_quote)
    lines = [
        "{} [USA] [SOXX STRUCTURE CONFIRMED] {}".format(light, direction),
        "• 알고리즘: SOXX_STRUCTURE_EDGE_V1",
        "• 구조 판정: SOXX {} 구조".format(
            "HH/HL 상승" if direction == "BULLISH" else "LH/LL 하락"
        ),
        "• 확정 조건: {}".format(pair_detail),
        "• SOXX 피벗 가격: {} #{} {}{} | {} #{} {}{}".format(
            high_name, high_fields[0], "$", format(high_fields[2], ",.4f"),
            low_name, low_fields[0], "$", format(low_fields[2], ",.4f"),
        ),
        "• SOXL 현재가: {}".format(soxl_quote_text),
        "• 매매 방향: {}".format(next_step),
        "• 이 메시지는 새 구조 확정 알림입니다. 실제 주문·체결은 /auto·거래시간·잔고·미체결 주문·리스크 확인을 통과해야 합니다.",
    ]
    message = "\n".join(lines)
    sender = globals().get("send_telegram_message")
    sent = False
    try:
        if callable(sender):
            sent = sender(message, apply_direction_light=False) is not False
    except Exception as exc:
        logger = globals().get("log_to_file")
        if callable(logger):
            logger(
                "⚠️ [USA STRUCTURE NOTICE] Telegram 전송 실패 "
                "| {}: {}".format(type(exc).__name__, str(exc)[:140])
            )
        return False

    if not sent:
        logger = globals().get("log_to_file")
        if callable(logger):
            logger(
                "⚠️ [USA STRUCTURE NOTICE] Telegram 전송 미확인 "
                "| direction={} | structure={}".format(direction, structure_key)
            )
        return False

    market_state["last_swing_structure_notice_key"] = structure_key
    market_state["last_swing_structure_notice_direction"] = direction
    confirmed_at = ""
    current_time_builder = globals().get("_as_kst_datetime")
    try:
        if callable(current_time_builder):
            confirmed_at = current_time_builder().isoformat(timespec="seconds")
    except Exception:
        confirmed_at = ""
    market_state["last_swing_structure_snapshot"] = {
        "version": 1,
        "direction": direction,
        "pattern": pattern,
        "high": {
            "label": high_name,
            "index": high_fields[0],
            "timestamp": high_fields[1],
            "price": high_fields[2],
        },
        "low": {
            "label": low_name,
            "index": low_fields[0],
            "timestamp": low_fields[1],
            "price": low_fields[2],
        },
        "structure_key": structure_key,
        "source_key": str(trade_signal.get("source_key") or ""),
        "confirmed_at": confirmed_at,
    }
    saver = globals().get("_market_regime_state_save")
    if callable(saver):
        saver()
    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            "✅ [USA STRUCTURE NOTICE] SOXX {} Telegram 전송 "
            "| direction={} | structure={}".format(
                pattern, direction, structure_key
            )
        )
    return True


def _market_regime_apply_usa_swing_structure(signal, now_kst=None):
    """Trade immediately on each new confirmed SOXX HH/HL or LH/LL pivot pair."""
    now_kst = _as_kst_datetime(now_kst)
    signal = signal if isinstance(signal, dict) else {}
    if not _market_regime_mode_selected("USA"):
        return False
    if not _market_regime_engine_window_active("USA", now_kst):
        return False

    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False

    trade_signal = signal.get("trade_signal")
    if not is_strategy_signal(trade_signal) or trade_signal.get("market") != "USA":
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["swing_entry_candidate_direction"] = ""
        market_state["swing_entry_candidate_count"] = 0
        market_state["swing_entry_candidate_key"] = ""
        _market_regime_state_save()
        if callable(globals().get("log_to_file")):
            log_to_file("⚠️ [USA TRADE ADAPTER] invalid strategy signal contract — fail closed")
        return False

    # A strategy-ID change resets only candidate/dedup state. Platform holdings,
    # pending orders, and risk state remain owned by the execution layer.
    strategy_marker = str(trade_signal.get("strategy_id") or "").upper().strip()
    if str(market_state.get("usa_trade_signal_strategy") or "") != strategy_marker:
        market_state["usa_trade_signal_strategy"] = strategy_marker
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_source_key"] = ""
        market_state["last_strategy_source_key"] = ""
        market_state["last_swing_entry_alert_key"] = ""
        market_state["last_swing_entry_direction"] = ""
        market_state["swing_entry_candidate_direction"] = ""
        market_state["swing_entry_candidate_count"] = 0
        market_state["swing_entry_candidate_key"] = ""
        _market_regime_state_save()

    source_key = str(trade_signal.get("source_key") or "").strip()
    if not source_key:
        # Missing/stale SOXX data breaks consecutive confirmation.
        if str(trade_signal.get("status") or "").upper() != "READY":
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            market_state["swing_entry_candidate_direction"] = ""
            market_state["swing_entry_candidate_count"] = 0
            market_state["swing_entry_candidate_key"] = ""
            _market_regime_state_save()
        return False
    if str(market_state.get("last_strategy_source_key") or "") == source_key:
        return False
    market_state["last_strategy_source_key"] = source_key

    file_logger = globals().get("log_to_file")
    if callable(file_logger):
        file_logger(format_strategy_snapshot(trade_signal))

    # Record and notify each newly confirmed SOXX pivot pair before account/order gates.
    # BUY/SELL dispatch and actual order execution are handled separately below.
    structure_notifier = globals().get("_market_regime_notify_usa_swing_structure")
    if callable(structure_notifier):
        structure_notifier(signal, market_state)

    if str(trade_signal.get("status") or "").upper() != "READY":
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["swing_entry_candidate_direction"] = ""
        market_state["swing_entry_candidate_count"] = 0
        market_state["swing_entry_candidate_key"] = ""
        _market_regime_state_save()
        return False

    fast_state = _decision_engine_trade_state_load()
    if not isinstance(fast_state, dict) or bool(fast_state.get("state_load_error")):
        _market_regime_state_save()
        return False
    if _decision_engine_reconcile_pending("USA", fast_state) == "WAIT":
        _market_regime_state_save()
        return False
    if isinstance((fast_state.get("pending_orders") or {}).get("USA"), dict):
        _market_regime_state_save()
        return False

    position = (fast_state.get("positions") or {}).get("USA")
    entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    entry_direction = str(entry.get("direction") or "").upper().strip()
    entry_ticker = str(entry.get("ticker") or "").upper().strip()
    if entry_direction not in {"BULLISH", "BEARISH"}:
        entry_direction = ""
        entry_ticker = ""
    else:
        expected_ticker = _market_regime_direction_ticker("USA", entry_direction)
        if not entry_ticker or entry_ticker != expected_ticker:
            if callable(file_logger):
                file_logger(
                    f"⚠️ [USA TRADE ADAPTER] strategy ticker mismatch "
                    f"| direction={entry_direction} | expected={expected_ticker} | received={entry_ticker}"
                )
            entry_direction = ""
            entry_ticker = ""

    if not isinstance(position, dict) and entry_direction:
        adopter = globals().get("_daily_single_trade_adopt_opposite_account_holding")
        if callable(adopter):
            try:
                adopter("USA", fast_state, entry_direction, now_kst)
            except Exception as exc:
                if callable(file_logger):
                    file_logger(
                        f"⚠️ [USA SWING STRUCTURE] 기존 반대 잔고 인수 실패 "
                        f"| {type(exc).__name__}: {str(exc)[:120]}"
                    )
        fast_state = _decision_engine_trade_state_load()
        position = (fast_state.get("positions") or {}).get("USA")
        if not isinstance(position, dict):
            adopter = globals().get("_daily_single_trade_adopt_matching_account_holding")
            if callable(adopter):
                try:
                    adopter("USA", fast_state, entry_direction, now_kst)
                except Exception as exc:
                    if callable(file_logger):
                        file_logger(
                            f"⚠️ [USA SWING STRUCTURE] 기존 동일방향 잔고 인수 실패 "
                            f"| {type(exc).__name__}: {str(exc)[:120]}"
                        )
            fast_state = _decision_engine_trade_state_load()
            position = (fast_state.get("positions") or {}).get("USA")

    held_direction = _market_regime_position_direction(position)
    if isinstance(position, dict):
        exit_by_direction = trade_signal.get("exit_by_direction") or {}
        exit_spec = exit_by_direction.get(held_direction)
        exit_spec = exit_spec if isinstance(exit_spec, dict) else {}
        should_exit = bool(
            exit_spec.get("triggered")
            or (
                entry_direction
                and held_direction in {"BULLISH", "BEARISH"}
                and entry_direction != held_direction
            )
        )
        if not should_exit:
            market_state["swing_entry_candidate_direction"] = ""
            market_state["swing_entry_candidate_count"] = 0
            market_state["swing_entry_candidate_key"] = ""
            _market_regime_state_save()
            return False

        exit_code = str(exit_spec.get("reason_code") or "STRUCTURE_EXIT")
        exit_detail = str(exit_spec.get("reason") or "전략이 보유 방향의 청산 조건을 확인")
        event_direction = str(
            exit_spec.get("signal_direction") or entry_direction or held_direction
        ).upper().strip()
        if entry_direction and entry_direction != held_direction:
            exit_code = "OPPOSITE_ENTRY_SIGNAL"
            exit_detail = str(entry.get("reason") or f"반대 방향 {entry_direction} 진입 신호 확인")
            event_direction = entry_direction
        exit_event_key = str(
            exit_spec.get("signal_key")
            or entry.get("signal_key")
            or source_key
        )
        reason = f"USA_SWING_STRUCTURE:{exit_code}:{exit_event_key}"
        previous_reason = str(market_state.get("swing_exit_requested_reason") or "")
        if previous_reason != reason:
            ticker = str(position.get("ticker") or "").upper().strip()
            market_state["swing_exit_requested_reason"] = reason
            if entry_direction and entry_direction != held_direction:
                market_state["pending_flip_direction"] = entry_direction
                market_state["pending_flip_reason"] = reason
            else:
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
            _market_regime_state_save()
            event = make_trade_event(
                trade_signal,
                action="SELL",
                ticker=ticker or "USA_POSITION",
                direction=event_direction,
                held_direction=held_direction,
                next_direction=entry_direction if entry_direction != held_direction else "",
                reason_code=exit_code,
                reason=exit_detail,
                signal_key=exit_event_key,
                confirmation=(
                    "새 SOXX LH/LL 구조 확정 — SOXL 매도 후 SOXS 순방향 전환"
                    if event_direction == "BEARISH"
                    else "새 SOXX HH/HL 구조 확정 — SOXS 매도 후 SOXL 순방향 전환"
                ),
                reference_quote=_market_regime_usa_soxl_reference_quote(),
            )
            delivery = dispatch_trade_event(
                event,
                telegram_sender=globals().get("send_telegram_message"),
                sheet_writer=globals().get("log_to_sheet_col"),
                sheet_column=globals().get("COL_DECI"),
            )
            for delivery_error in delivery.get("errors") or []:
                if callable(file_logger):
                    file_logger(f"⚠️ [TRADE SIGNAL DELIVERY] {delivery_error}")
        _decision_engine_process_exit(
            "USA", str(position.get("ticker") or "").upper().strip(),
            reason, now_kst,
        )
        _market_regime_state_save()
        return True

    if not entry_direction:
        market_state["swing_entry_candidate_direction"] = ""
        market_state["swing_entry_candidate_count"] = 0
        market_state["swing_entry_candidate_key"] = ""
        _market_regime_state_save()
        return False

    trade_result = {
        "market": "USA",
        "direction": entry_direction,
        "status": "READY",
        "score": 20.0 if entry_direction == "BULLISH" else -20.0,
        "confidence": 100.0,
        "data_key": source_key,
        "bar_key": source_key,
        "evaluated": True,
        "duplicate_bar": False,
        "reason": str(entry.get("reason") or trade_signal.get("reason") or "SOXX 구조 확정 신호"),
        "structure_confirmed": True,
    }
    before_direction = str(market_state.get("candidate_direction") or "")
    before_count = _safe_float(market_state.get("candidate_count"), 0.0)
    _market_regime_apply_direction("USA", trade_result, now_kst=now_kst)

    refreshed_state = _market_regime_market_state("USA", session_date) or {}
    confirmed = bool(
        trade_result.get("structure_confirmed")
        or (before_direction == entry_direction and before_count >= 1.0)
        or str(refreshed_state.get("last_trade_direction") or "").upper() == entry_direction
        or str(refreshed_state.get("pending_initial_direction") or "").upper() == entry_direction
        or str(refreshed_state.get("pending_flip_direction") or "").upper() == entry_direction
    )
    setup_key = str(entry.get("signal_key") or source_key)
    last_cycle_entry_direction = str(
        refreshed_state.get("last_swing_entry_direction") or ""
    ).upper().strip()
    if confirmed and last_cycle_entry_direction == entry_direction:
        if callable(file_logger):
            file_logger(
                f"⏭️ [USA SOXX CYCLE GUARD] 동일 방향 사이클의 최초 매수/진입은 이미 처리됨 "
                f"| direction={entry_direction} | setup={setup_key} "
                "| 추가 진입 신호 차단"
            )
        return True
    if confirmed and last_cycle_entry_direction != entry_direction:
        # Emit one BUY event for this newly confirmed pivot pair. Mark the
        # directional cycle as traded only after the order is accepted/pending;
        # AUTO OFF and temporary order gates can therefore retry on later ticks.
        signal_already_sent = (
            str(refreshed_state.get("last_swing_entry_alert_key") or "") == setup_key
        )
        if str(refreshed_state.get("last_trade_direction") or "").upper() == entry_direction:
            refreshed_state["last_swing_entry_direction"] = entry_direction
        if not signal_already_sent:
            refreshed_state["last_swing_entry_alert_key"] = setup_key
            _market_regime_state_save()
            ticker = entry_ticker or _market_regime_direction_ticker("USA", entry_direction)
            pattern = "HH/HL" if entry_direction == "BULLISH" else "LH/LL"
            event = make_trade_event(
                trade_signal,
                action="BUY",
                ticker=ticker,
                direction=entry_direction,
                reason_code=str(entry.get("reason_code") or "SOXX_STRUCTURE_ENTRY"),
                reason=str(entry.get("reason") or trade_signal.get("reason") or ""),
                signal_key=setup_key,
                confirmation=f"새 SOXX {pattern} 구조 확정 — 구조 확인 즉시 매매 신호",
                reference_quote=_market_regime_usa_soxl_reference_quote(),
            )
            delivery = dispatch_trade_event(
                event,
                telegram_sender=globals().get("send_telegram_message"),
                sheet_writer=globals().get("log_to_sheet_col"),
                sheet_column=globals().get("COL_DECI"),
            )
            for delivery_error in delivery.get("errors") or []:
                if callable(file_logger):
                    file_logger(f"⚠️ [TRADE SIGNAL DELIVERY] {delivery_error}")
    return bool(confirmed)



def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("USA"):
        return None
    tick_started = time.perf_counter()
    if not _market_regime_engine_window_active("USA", now_kst):
        return _market_regime_engine_window_wait_result("USA", now_kst)
    session = get_usa_session(now_kst)
    fetch_started = time.perf_counter()
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch, allow_fetch=True, range_period="5d", now_ts=now_kst.timestamp()
    )
    fetch_elapsed = time.perf_counter() - fetch_started
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    # USA analysis runs 24 hours. Data age does not block or discount scores;
    # only absent snapshots and incomplete trend/momentum inputs remain unavailable.
    completed_bar_parts = []
    for key in USA_ETF_INPUT_KEYS:
        item = snapshot.get(key)
        stamp = _safe_float((item or {}).get("timestamp"), 0.0)
        completed_bar_parts.append(
            str(int(stamp) // 60) if stamp > 0 else "NA"
        )
    completed_bar_key = ":".join(completed_bar_parts)
    if completed_bar_key.replace("NA", "") == "":
        completed_bar_key = (
            "NO_DATA:" + now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M")
        )
    score_started = time.perf_counter()
    result = DECISION_ENGINE.evaluate_minute(
        "USA", completed_bar_key, snapshot=snapshot
    )
    timing_5m_alignment = _market_regime_usa_timing_5m_alignment(
        snapshot, now_ts=now_kst.timestamp()
    )
    result["usa_timing_5m_bucket"] = timing_5m_alignment.get("bucket")
    result["usa_timing_5m_diagnostic"] = (
        f"{timing_5m_alignment.get('reason') or 'UNKNOWN'} "
        + " ".join(
            f"{ticker}={detail}"
            for ticker, detail in sorted(
                (timing_5m_alignment.get("details") or {}).items()
            )
        )
    )
    result["flash_crash"] = _market_regime_usa_flash_crash_snapshot(now_kst=now_kst)
    result["swing_structure_trade"] = _market_regime_usa_swing_structure_snapshot(
        snapshot, now_kst=now_kst
    )
    score_elapsed = time.perf_counter() - score_started

    # Compare the AI candidate in parallel only. The baseline result above
    # remains the sole input to status publishing, direction, and order routing.
    shadow_started = time.perf_counter()
    try:
        market_date = now_kst.astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%Y-%m-%d")
        adaptive_enabled = bool(
            globals().get("USA_ADAPTIVE_WEIGHTS_ENABLED", False)
        )
        if adaptive_enabled:
            market_date = now_kst.astimezone(
                ZoneInfo("America/New_York")
            ).strftime("%Y-%m-%d")
            profile_getter = globals().get("_adaptive_weights_profile_for_day")
            sample_writer = globals().get("_adaptive_weights_record_shadow")
            outcome_resolver = globals().get("_adaptive_weights_resolve_shadow_outcomes")
            adaptive_profile = (
                profile_getter(market_date) if callable(profile_getter) else None
            )
            if (
                adaptive_profile
                and callable(sample_writer)
                and result.get("evaluated")
                and not result.get("duplicate_bar")
            ):
                from decision_engine import _normalize_result
                from forecast_engine import score_usa_decision

                adaptive_shadow_raw = score_usa_decision(
                    snapshot,
                    now_ts=now_kst.timestamp(),
                    adaptive_profile=adaptive_profile,
                )
                adaptive_shadow_result = _normalize_result(
                    "USA", adaptive_shadow_raw
                )
                sample_writer(
                    market_date,
                    completed_bar_key,
                    result,
                    adaptive_shadow_result,
                    snapshot,
                )
            bar_reader = globals().get("_symbol_market_db_get_bars")
            if callable(bar_reader) and callable(outcome_resolver):
                soxx_shadow_bars = bar_reader(
                    "SOXX", 1, max_bars=1200,
                    now_ts=now_kst.timestamp(), cycle_key=None,
                )
                outcome_resolver(soxx_shadow_bars)
    except Exception as shadow_exc:
        shadow_logger = globals().get("log_event_keepalive")
        if callable(shadow_logger):
            shadow_logger(
                "USA_ADAPTIVE_WEIGHTS_SHADOW_ERROR",
                f"⚠️ [USA ADAPTIVE WEIGHTS] Shadow 계산/기록 실패 "
                f"| {type(shadow_exc).__name__}: {str(shadow_exc)[:120]} "
                "| 실시간 기준 점수·주문 경로는 유지",
                interval_sec=300,
            )
    shadow_elapsed = time.perf_counter() - shadow_started

    result = _market_regime_usa_structure_direction_result(result)
    publish_started = time.perf_counter()
    _market_regime_apply_usa_flash_crash(result, now_kst=now_kst)
    _market_regime_publish_status("USA", result, now_kst=now_kst)
    publish_elapsed = time.perf_counter() - publish_started

    apply_started = time.perf_counter()
    if session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        _market_regime_apply_usa_swing_structure(
            result.get("swing_structure_trade"), now_kst=now_kst
        )
    apply_elapsed = time.perf_counter() - apply_started

    input_ages = []
    for input_key in USA_ETF_INPUT_KEYS:
        row = snapshot.get(input_key)
        stamp = _safe_float((row or {}).get("timestamp"), 0.0)
        age_text = (
            f"{max(0.0, now_kst.timestamp() - stamp):.0f}s"
            if stamp > 0.0 else "NO_DATA"
        )
        input_ages.append(f"{input_key}:{age_text}")

    total_elapsed = time.perf_counter() - tick_started
    log_to_file(
        f"⏱️ [USA DECISION ENGINE TIMING] {now_kst:%Y-%m-%d %H:%M:%S} KST "
        f"| fetch={fetch_elapsed:.2f}s"
        f" | score={score_elapsed:.2f}s"
        f" | shadow={shadow_elapsed:.2f}s"
        f" | publish={publish_elapsed:.2f}s"
        f" | order_check={apply_elapsed:.2f}s"
        f" | total={total_elapsed:.2f}s"
        f" | evaluated={bool(result.get('evaluated'))}"
        f" | status={result.get('status') or '-'}"
        f" | direction={result.get('direction') or '-'}"
        f" | timing_5m_bucket={result.get('usa_timing_5m_bucket') or 'WAIT'}"
        f" | timing_5m_detail={result.get('usa_timing_5m_diagnostic') or 'UNAVAILABLE'}"
        f" | inputs={' '.join(input_ages)}"
    )
    return result
def usa_market_regime_thread():
    """Run USA Decision Engine analysis continuously, 24 hours a day."""
    log_to_file(
        "🇺🇸 [USA DECISION ENGINE] 실행 예약 시작 "
        "| 분석시간=24시간 (00:00~24:00 KST) "
        "| 데이터가 존재하면 매분 평가, 데이터 공백에는 기존 상태를 유지하고 DATA_WAIT 표시 "
        "| DAYMARKET/PREMARKET/REGULAR/AFTER 완료봉 연속 사용 "
        "| 추세필터=완료 5분봉 구조 "
        "| 공식 방향=SOXX HH/HL·LH/LL 구조 "
        "| 6개 ETF 점수=참고용 진단 "
        "| 자동주문은 지원 세션 중 중앙 매매 금지 시간표 밖에서만 허용"
    )
    last_minute_key = ""
    last_window_active = None
    last_structure_signal = None
    while True:
        try:
            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("USA", now_kst)
            if window_active != last_window_active:
                status = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🇺🇸 [USA DECISION ENGINE] {status} "
                    f"| 분석시간=24시간 | 현재={now_kst:%H:%M:%S}"
                )
                last_window_active = window_active

            now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
            minute_key = now_ny.strftime("%Y%m%d%H%M")
            if minute_key != last_minute_key:
                tick_result = _market_regime_usa_tick(
                    now_kst=now_kst,
                    force_fetch=False,
                    allow_fetch=True,
                )
                if isinstance(tick_result, dict):
                    candidate_signal = tick_result.get("swing_structure_trade")
                    if isinstance(candidate_signal, dict):
                        last_structure_signal = candidate_signal
                last_minute_key = minute_key

            # The quote cache is refreshed by the existing USA data worker.
            # Read it every loop; unchanged quote timestamps are ignored by the observer.
            if isinstance(last_structure_signal, dict):
                try:
                    _market_regime_notify_live_swing_levels(
                        "USA", last_structure_signal, now_kst=now_kst
                    )
                except Exception as monitor_exc:
                    log_event_keepalive(
                        "USA_LIVE_SWING_MONITOR_ERROR",
                        f"⚠️ [SOXX LIVE STRUCTURE] 감시 오류 — 다음 가격 표본에서 재시도: "
                        f"{type(monitor_exc).__name__}: {str(monitor_exc)[:120]}",
                        interval_sec=60,
                    )
            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [USA DECISION ENGINE] 평가 오류 — 다음 주기에 재시도: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)


def install_market_regime_runtime(namespace):
    namespace.setdefault("is_market_selected", is_market_selected)
    namespace.setdefault("USA_ETF_DISPLAY_ORDER", USA_ETF_DISPLAY_ORDER)
    namespace.setdefault("USA_TIMING_CORE_KEYS", USA_TIMING_CORE_KEYS)
    namespace.setdefault("USA_TIMING_PRIMARY_KEYS", USA_TIMING_PRIMARY_KEYS)
    namespace.setdefault(
        "USA_TIMING_SUPPORT_MAX_STALE_BUCKETS",
        USA_TIMING_SUPPORT_MAX_STALE_BUCKETS,
    )
    namespace.setdefault("USA_TIMING_MIN_SCORE", USA_TIMING_MIN_SCORE)
    namespace.setdefault("USA_TIMING_CONFIRM_BARS", USA_TIMING_CONFIRM_BARS)
    names = (
        "_market_regime_record_confirmed_direction", "_market_regime_startup_direction_notice", "_market_regime_mode_selected", "_market_regime_engine_window_active", "_market_regime_engine_window_wait_result",
        "_market_regime_usa_timing_5m_alignment",
        "_market_regime_usa_timing_5m_bucket",
        "_market_regime_usa_structure_direction_result",
        "_market_regime_state_default", "_market_regime_state_load",
        "_market_regime_state_save", "_market_regime_market_state",
        "_market_regime_local_clock", "_market_regime_position_direction",
        "_market_regime_exit_request_matches", "_market_regime_auto_on_mismatch_exit",
        "_market_regime_direction_ticker", "_market_regime_timing_price_line",
        "_market_regime_log_confirmed_timing_sheet",
        "_market_regime_signal_message", "_market_regime_confirmation_progress",
        "_market_regime_status_message", "_market_regime_read_last_usa_status_message_from_log",
        "_market_regime_notify_fast_usa_timing",
        "_market_regime_notify_direction_change",
        "_market_regime_notify_structure_break",
        "_market_regime_swing_level_crossings",
        "_market_regime_notify_live_swing_levels",
        "_market_regime_usa_swing_structure_snapshot",
        "_market_regime_usa_swing_trade_basis_line",
        "_market_regime_usa_swing_exit_details",
        "_market_regime_usa_soxl_reference_quote",
        "_market_regime_usa_soxl_quote_text",
        "_market_regime_notify_usa_swing_structure",
        "_market_regime_apply_usa_swing_structure",
        "_market_regime_publish_status",
        "_market_regime_try_buy", "_market_regime_usa_transition_action",
        "_market_regime_usa_neutral_confirmation",
        "_market_regime_clear_usa_neutral_score_state",
        "_market_regime_usa_neutral_score_exit_confirmation",
        "_market_regime_initial_entry_confirmation", "_market_regime_apply_direction",
        "_market_regime_kor_result",
        "_market_regime_flash_flip_action",
        "_market_regime_apply_kor_flash_crash",
        "_market_regime_kor_tick",
        "_market_regime_usa_flash_crash_snapshot",
        "_market_regime_apply_usa_flash_crash",
        "_market_regime_usa_tick", "usa_market_regime_thread",
    )
    # Rebound functions resolve globals from server.py, not this module.
    # Export shared helpers and input-key constants into that same namespace.
    return {
        "USA_ETF_INPUT_KEYS": USA_ETF_INPUT_KEYS,
        "USA_ETF_DISPLAY_ORDER": USA_ETF_DISPLAY_ORDER,
        "KOR_US_CONTEXT_KEYS": KOR_US_CONTEXT_KEYS,
        "KOR_US_CONTEXT_DISPLAY_ORDER": KOR_US_CONTEXT_DISPLAY_ORDER,
        "USA_TIMING_CORE_KEYS": USA_TIMING_CORE_KEYS,
        "USA_TIMING_MIN_SCORE": USA_TIMING_MIN_SCORE,
        "USA_TIMING_CONFIRM_BARS": USA_TIMING_CONFIRM_BARS,
        "USA_SWING_SOXX_MAX_BAR_AGE_SEC": USA_SWING_SOXX_MAX_BAR_AGE_SEC,
        "USA_SWING_VIXY_LIVE_MAX_BAR_AGE_SEC": USA_SWING_VIXY_LIVE_MAX_BAR_AGE_SEC,
        "USA_SWING_VIXY_CACHE_MAX_BAR_AGE_SEC": USA_SWING_VIXY_CACHE_MAX_BAR_AGE_SEC,
        "USA_SWING_PAIR_MAX_BAR_GAP_SEC": USA_SWING_PAIR_MAX_BAR_GAP_SEC,
        "USA_SWING_STRATEGY_ID": USA_SWING_STRATEGY_ID,
        "analyze_usa_swing_trade_structure": analyze_usa_swing_trade_structure,
        "evaluate_kor_flash_crash": evaluate_kor_flash_crash,
        "dispatch_trade_event": dispatch_trade_event,
        "format_strategy_snapshot": format_strategy_snapshot,
        "is_strategy_signal": is_strategy_signal,
        "make_strategy_signal": make_strategy_signal,
        "make_trade_event": make_trade_event,
        **{
            name: bind_server_function(globals()[name], namespace)
            for name in names
        },
    }
