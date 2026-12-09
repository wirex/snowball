"""KOR crash-risk early warning, isolated from Decision Engine orders."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from server_runtime_binding import bind_server_function


VERSION = "12.09.10"

KOR_CRASH_WARNING_LIMITS = {
    "domestic_max_age_sec": 180.0,
    "foreign_flow_max_age_sec": 600.0,
    "foreign_flow_min_gap_sec": 120.0,
    "foreign_flow_max_gap_sec": 600.0,
    "foreign_spot_min_deterioration_qty": 200.0,
    "foreign_spot_deterioration_ratio": 0.04,
    "futures_1m_shock_pct": -0.25,
    "futures_5m_shock_pct": -0.45,
    "futures_15m_shock_pct": -0.80,
    "bluechip_1m_shock_pct": -0.30,
    "usdkrw_15m_stress_pct": 0.25,
    "watch_score": 40,
    "high_score": 65,
    "critical_score": 85,
    "recovery_samples": 3,
    "recovery_score": 25,
}


def _kor_crash_number(value, default=None):
    try:
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def _kor_crash_row_is_fresh(row, now_ts, max_age_sec=None):
    if not isinstance(row, dict):
        return False
    stamp = _kor_crash_number(row.get("timestamp"), None)
    if stamp is None or stamp <= 0:
        return False
    age = max(0.0, float(now_ts) - stamp)
    limit = float(
        max_age_sec
        if max_age_sec is not None
        else KOR_CRASH_WARNING_LIMITS["domestic_max_age_sec"]
    )
    source = str(row.get("source") or "").upper()
    return age <= limit and (not source or source.startswith("KIS") or source == "KIS_CONTEXT")


def _kor_crash_history_flow_delta(snapshot, now_ts):
    current = snapshot.get("foreign_flow")
    if not isinstance(current, dict):
        return None
    current_ts = _kor_crash_number(current.get("timestamp"), None)
    current_spot = _kor_crash_number(current.get("spot_foreign_net_qty"), None)
    if current_ts is None or current_spot is None:
        return None
    if now_ts - current_ts > KOR_CRASH_WARNING_LIMITS["foreign_flow_max_age_sec"]:
        return None

    history = snapshot.get("foreign_flow_history")
    history = history if isinstance(history, list) else []
    candidates = []
    for item in history:
        if not isinstance(item, dict):
            continue
        stamp = _kor_crash_number(item.get("timestamp"), None)
        value = _kor_crash_number(item.get("spot_foreign_net_qty"), None)
        if stamp is None or value is None:
            continue
        gap = current_ts - stamp
        if (
            KOR_CRASH_WARNING_LIMITS["foreign_flow_min_gap_sec"]
            <= gap
            <= KOR_CRASH_WARNING_LIMITS["foreign_flow_max_gap_sec"]
        ):
            candidates.append((gap, stamp, value))
    if not candidates:
        return None
    # Compare with the closest valid sample in the 2–10 minute lookback.
    _gap, prior_ts, prior_spot = min(candidates, key=lambda item: item[0])
    delta = current_spot - prior_spot
    threshold = max(
        KOR_CRASH_WARNING_LIMITS["foreign_spot_min_deterioration_qty"],
        abs(prior_spot) * KOR_CRASH_WARNING_LIMITS["foreign_spot_deterioration_ratio"],
    )
    if delta <= -threshold:
        return {
            "delta_qty": round(delta, 2),
            "lookback_sec": round(current_ts - prior_ts, 1),
            "prior_net_qty": prior_spot,
            "current_net_qty": current_spot,
            "threshold_qty": round(threshold, 2),
        }
    return None


def _kor_crash_warning_assess(snapshot, decision_result, now_ts=None):
    """Score early KOR stress from already-collected KIS/flow inputs; never orders.

    The WATCH tier intentionally detects fragile positive composites before the
    main direction flips. HIGH/CRITICAL tiers require fast futures/blue-chip stress.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    result = decision_result if isinstance(decision_result, dict) else {}
    now_value = _kor_crash_number(now_ts, None)
    if now_value is None:
        now_value = datetime.now(ZoneInfo("Asia/Seoul")).timestamp()

    no_alert = {
        "level": "NONE",
        "risk_score": 0,
        "signals": [],
        "source_key": str(result.get("data_key") or ""),
        "evaluated": not (
            result.get("evaluated") is False or bool(result.get("duplicate_bar"))
        ),
    }
    if (
        snapshot.get("off_session")
        or no_alert["evaluated"] is False
        or str(result.get("status") or "").upper() in {"DATA_WAIT", "ERROR"}
    ):
        # Closed sessions and non-evaluated snapshots are not evidence of recovery.
        no_alert["evaluated"] = False
        return no_alert

    futures = snapshot.get("futures")
    stocks = snapshot.get("stocks") if isinstance(snapshot.get("stocks"), dict) else {}
    samsung = stocks.get("SAMSUNG")
    hynix = stocks.get("SK_HYNIX")
    if not _kor_crash_row_is_fresh(futures, now_value):
        # Missing/stale futures cannot confirm either a crash or recovery.
        no_alert["evaluated"] = False
        return no_alert

    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    components = (
        details.get("component_scores")
        if isinstance(details.get("component_scores"), dict)
        else result.get("component_scores")
        if isinstance(result.get("component_scores"), dict)
        else {}
    )
    weights = (
        details.get("factor_weights")
        if isinstance(details.get("factor_weights"), dict)
        else details.get("effective_factor_weights")
        if isinstance(details.get("effective_factor_weights"), dict)
        else result.get("factor_weights")
        if isinstance(result.get("factor_weights"), dict)
        else {}
    )

    def component(key):
        return _kor_crash_number(components.get(key), None)

    k200_score = component("K200F")
    samsung_score = component("SAMSUNG")
    hynix_score = component("SK_HYNIX")
    us_market_score = component("US_MARKET")
    risk_score = 0
    signals = []
    metrics = {}

    # A positive KOR composite can be fragile when nearly all positive
    # domestic contribution comes from one heavyweight while K200F/Hynix lag.
    domestic_contributions = {}
    for key, score in (
        ("K200F", k200_score),
        ("SAMSUNG", samsung_score),
        ("SK_HYNIX", hynix_score),
    ):
        weight = _kor_crash_number(weights.get(key), None)
        if score is not None and weight is not None and score > 0 and weight > 0:
            domestic_contributions[key] = score * weight
    positive_total = sum(domestic_contributions.values())
    leader = (
        max(domestic_contributions, key=domestic_contributions.get)
        if domestic_contributions else ""
    )
    leader_share = (
        domestic_contributions.get(leader, 0.0) / positive_total
        if positive_total > 0 else 0.0
    )
    metrics["positive_leader"] = leader
    metrics["positive_leader_share_pct"] = round(leader_share * 100.0, 1)
    weak_domestic_support = (
        (k200_score is not None and k200_score <= 10.0)
        or (hynix_score is not None and hynix_score <= 10.0)
    )
    if (
        leader
        and leader_share >= 0.70
        and weak_domestic_support
        and us_market_score is not None
        and us_market_score <= -8.0
    ):
        risk_score += 25
        leader_labels = {
            "K200F": "KOSPI200 선물",
            "SAMSUNG": "삼성전자",
            "SK_HYNIX": "SK하이닉스",
        }
        k200_text = f"{k200_score:+.1f}" if k200_score is not None else "N/A"
        hynix_text = f"{hynix_score:+.1f}" if hynix_score is not None else "N/A"
        signals.append(
            f"국내 상승 기여가 {leader_labels.get(leader, leader)} 한 종목에 "
            f"{leader_share * 100.0:.1f}% 집중 "
            f"(KOSPI200 {k200_text}, SK하이닉스 {hynix_text})"
        )

    # Weak QQQ/SOXX/overall U.S. context is a risk confirmation, not a standalone
    # KOR sell signal. Require fresh core ETF snapshots before counting it.
    us_market = snapshot.get("us_market")
    us_market = us_market if isinstance(us_market, dict) else {}
    qqq = us_market.get("QQQ")
    soxx = us_market.get("SOXX")
    fresh_us_core = (
        _kor_crash_row_is_fresh(qqq, now_value, 180.0)
        and _kor_crash_row_is_fresh(soxx, now_value, 180.0)
    )
    if fresh_us_core and us_market_score is not None and us_market_score <= -8.0:
        risk_score += 20
        signals.append(f"미국시장 위험 기여 {us_market_score:+.1f}점 (QQQ·SOXX 최신 데이터)")

    # Cumulative investor net quantity is compared with an earlier sample;
    # stale or too-close samples are deliberately ignored.
    flow_delta = _kor_crash_history_flow_delta(snapshot, now_value)
    if flow_delta:
        risk_score += 15
        metrics["foreign_spot_flow"] = flow_delta
        signals.append(
            "외국인 현물 순매도 악화 "
            f"{flow_delta['delta_qty']:+,.0f}주 / "
            f"{flow_delta['lookback_sec'] / 60.0:.1f}분"
        )

    # Immediate futures shock is the highest-priority fast trigger. The main
    # composite may still be bullish because its completed trend leg is slower.
    futures_age_ok = _kor_crash_row_is_fresh(futures, now_value)
    futures_1m = _kor_crash_number(futures.get("change_1m_pct"), None) if futures_age_ok else None
    futures_5m = _kor_crash_number(futures.get("change_5m_pct"), None) if futures_age_ok else None
    futures_15m = _kor_crash_number(futures.get("change_15m_pct"), None) if futures_age_ok else None
    if (
        (futures_1m is not None and futures_1m <= KOR_CRASH_WARNING_LIMITS["futures_1m_shock_pct"])
        or (futures_5m is not None and futures_5m <= KOR_CRASH_WARNING_LIMITS["futures_5m_shock_pct"])
        or (futures_15m is not None and futures_15m <= KOR_CRASH_WARNING_LIMITS["futures_15m_shock_pct"])
        or (k200_score is not None and k200_score <= -15.0)
    ):
        risk_score += 35
        metrics["k200f_returns_pct"] = {
            "1m": futures_1m, "5m": futures_5m, "15m": futures_15m,
        }
        signals.append(
            "KOSPI200 선물 급격한 하방 압력 "
            f"(점수={k200_score if k200_score is not None else float('nan'):+.1f}, "
            f"1m={futures_1m if futures_1m is not None else 'N/A'}%, "
            f"5m={futures_5m if futures_5m is not None else 'N/A'}%)"
        )

    # K200F plus a sharply weaker heavyweight is a domestic cross-check.
    # One negative stock alone is not called a market-wide breakdown.
    samsung_fresh = _kor_crash_row_is_fresh(samsung, now_value)
    hynix_fresh = _kor_crash_row_is_fresh(hynix, now_value)
    samsung_1m = _kor_crash_number(samsung.get("change_1m_pct"), None) if samsung_fresh else None
    hynix_1m = _kor_crash_number(hynix.get("change_1m_pct"), None) if hynix_fresh else None
    severe_hynix_and_futures = (
        k200_score is not None and k200_score <= -10.0
        and hynix_score is not None and hynix_score <= -30.0
    )
    severe_both_prices = (
        samsung_1m is not None and hynix_1m is not None
        and samsung_1m <= KOR_CRASH_WARNING_LIMITS["bluechip_1m_shock_pct"]
        and hynix_1m <= KOR_CRASH_WARNING_LIMITS["bluechip_1m_shock_pct"]
    )
    if severe_hynix_and_futures or severe_both_prices:
        risk_score += 25
        metrics["bluechip_1m_returns_pct"] = {
            "SAMSUNG": samsung_1m, "SK_HYNIX": hynix_1m,
        }
        signals.append(
            "국내 대형주 동반/연계 급락 "
            f"(삼성전자 1m={samsung_1m if samsung_1m is not None else 'N/A'}%, "
            f"SK하이닉스 1m={hynix_1m if hynix_1m is not None else 'N/A'}%)"
        )

    fx = snapshot.get("usdkrw")
    if (
        isinstance(fx, dict)
        and _kor_crash_row_is_fresh(fx, now_value, 300.0)
        and _kor_crash_number(fx.get("change_15m_pct"), None) is not None
        and _kor_crash_number(fx.get("change_15m_pct"), 0.0)
        >= KOR_CRASH_WARNING_LIMITS["usdkrw_15m_stress_pct"]
    ):
        fx_change = _kor_crash_number(fx.get("change_15m_pct"), 0.0)
        risk_score += 10
        metrics["usdkrw_change_15m_pct"] = fx_change
        signals.append(f"원/달러 15분 상승 {fx_change:+.3f}% (원화 약세 압력)")

    if risk_score >= KOR_CRASH_WARNING_LIMITS["critical_score"]:
        level = "CRITICAL"
    elif risk_score >= KOR_CRASH_WARNING_LIMITS["high_score"]:
        level = "HIGH"
    elif risk_score >= KOR_CRASH_WARNING_LIMITS["watch_score"]:
        level = "WATCH"
    else:
        level = "NONE"

    source_key = str(
        result.get("data_key")
        or result.get("bar_key")
        or f"{int(now_value // 60)}"
    )
    return {
        "level": level,
        "risk_score": min(100, int(risk_score)),
        "signals": signals,
        "metrics": metrics,
        "source_key": source_key,
        "evaluated": no_alert["evaluated"],
        "direction": str(result.get("direction") or "NEUTRAL"),
        "decision_score": _kor_crash_number(result.get("score"), None),
    }


def _kor_crash_warning_publish(warning, now_kst=None):
    """Send one alert per risk episode; escalation is allowed, orders are not."""
    warning = warning if isinstance(warning, dict) else {}
    if warning.get("evaluated") is False:
        return False
    level = str(warning.get("level") or "NONE").upper()
    ranks = {"NONE": 0, "WATCH": 1, "HIGH": 2, "CRITICAL": 3}
    rank = ranks.get(level, 0)
    live_config = globals().get("LIVE_CONFIG")
    if not isinstance(live_config, dict):
        live_config = {}
    state = live_config.setdefault("_KOR_CRASH_WARNING_STATE", {})
    if not isinstance(state, dict):
        state = {}
        live_config["_KOR_CRASH_WARNING_STATE"] = state

    source_key = str(warning.get("source_key") or "").strip()
    if not source_key or source_key == str(state.get("last_source_key") or ""):
        return False
    state["last_source_key"] = source_key

    active_rank = ranks.get(str(state.get("active_level") or "NONE").upper(), 0)
    if rank == 0:
        recovery_score = int(KOR_CRASH_WARNING_LIMITS["recovery_score"])
        current_score = int(_kor_crash_number(warning.get("risk_score"), 0) or 0)
        if current_score <= recovery_score:
            state["recovery_count"] = int(state.get("recovery_count") or 0) + 1
        else:
            state["recovery_count"] = 0
        if state["recovery_count"] >= KOR_CRASH_WARNING_LIMITS["recovery_samples"]:
            state["active_level"] = "NONE"
            state["recovery_count"] = 0
        return False

    state["recovery_count"] = 0
    if rank <= active_rank:
        return False

    now_kst = now_kst or datetime.now(ZoneInfo("Asia/Seoul"))
    if getattr(now_kst, "tzinfo", None) is None:
        now_kst = now_kst.replace(tzinfo=ZoneInfo("Asia/Seoul"))
    else:
        now_kst = now_kst.astimezone(ZoneInfo("Asia/Seoul"))

    labels = {
        "WATCH": "🟡 사전 경계",
        "HIGH": "🔴 급락 위험 높음",
        "CRITICAL": "🚨 급락 위험 매우 높음",
    }
    direction = str(warning.get("direction") or "NEUTRAL")
    score = warning.get("decision_score")
    score_text = f"{score:+.2f}/100" if isinstance(score, (int, float)) else "산출 불가"
    signal_lines = [
        f"  - {item}" for item in (warning.get("signals") or [])
    ]
    message = (
        f"{'🚨' if level == 'CRITICAL' else '🔴' if level == 'HIGH' else '🟡'} "
        f"[KOR] [CRASH EARLY WARNING] {labels.get(level, level)} "
        f"| 위험점수 {int(warning.get('risk_score') or 0)}/100\n"
        f"• 기존 Decision Engine: {direction} | 점수 {score_text}\n"
        f"• 선행 위험 근거:\n"
        + ("\n".join(signal_lines) if signal_lines else "  - 복합 위험 신호 확인")
        + f"\n• 감지 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST"
        + "\n• 이 경보는 위험 알림 전용이며 기존 방향 점수·자동 주문·자동 매도를 변경하지 않습니다."
    )
    sender = globals().get("send_telegram_message")
    if not callable(sender):
        return False
    try:
        sent = sender(message, apply_direction_light=False)
    except Exception:
        return False
    if sent is False:
        return False
    state["active_level"] = level
    state["last_alert_ts"] = now_kst.timestamp()
    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            f"⚠️ [KOR CRASH EARLY WARNING] {level} "
            f"| risk={warning.get('risk_score')}/100 | source={source_key}"
        )
    return True


def install_kor_crash_warning_runtime(namespace):
    """Bind the KOR crash-risk assessor and alert publisher into server.py."""
    # Rebound functions use the server namespace as __globals__; preserve the
    # imports they need when running with an isolated namespace (including tests).
    namespace.setdefault("datetime", datetime)
    namespace.setdefault("ZoneInfo", ZoneInfo)
    names = (
        "_kor_crash_number",
        "_kor_crash_row_is_fresh",
        "_kor_crash_history_flow_delta",
        "_kor_crash_warning_assess",
        "_kor_crash_warning_publish",
    )
    return {
        "VERSION": VERSION,
        "KOR_CRASH_WARNING_LIMITS": KOR_CRASH_WARNING_LIMITS,
        **{
            name: bind_server_function(globals()[name], namespace)
            for name in names
        },
    }
