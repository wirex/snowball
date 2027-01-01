"""Google Sheets publisher for observation-only Market Regime ABCD events."""
from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock, Thread

from server_runtime_binding import bind_server_function
from telegram_direction_light import format_direction_labels

VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.

REGIME_SHEET_HEADERS = ("MARKET_REGIME", "REGIME_STRATEGY")
REGIME_SHEET_TOTAL_COLUMNS = 15  # Keep the existing A:O worksheet layout.
REGIME_STRATEGY_IDS = {
    "A": "A_TREND_FOLLOWING_V1",
    "B": "B_VOLATILITY_EXPANSION_V1",
    "C": "C_VOLUME_BREAKOUT_V1",
    "D": "D_NO_TRADE_V1",
}


def market_regime_abcd_signal_state(result):
    """Return a clear, non-order status for one ABCD observation."""
    if not bool(result.get("ready")):
        return "DATA_WAIT"
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    selected = str(result.get("selected_strategy") or "D").upper().strip()
    if bool(rapid.get("active")) or bool(sideways.get("active")):
        return "BLOCKED"
    if selected == "D":
        return "NO_SETUP"
    if not bool(result.get("calibration_ready")):
        return "CALIBRATING"
    entry_risk = result.get("entry_risk") if isinstance(result.get("entry_risk"), dict) else {}
    if (
        bool(result.get("entry_signal_confirmed"))
        and entry_risk
        and not bool(entry_risk.get("allowed"))
        and str(entry_risk.get("status") or "").upper() not in {"", "NOT_EVALUATED"}
    ):
        return "ENTRY_RISK_BLOCKED"
    if bool(result.get("entry_allowed")):
        return "READY"
    if bool(result.get("entry_signal_ready")):
        return "CONFIRMING"
    return "WAIT"


def market_regime_abcd_block_reason(result):
    """Return the stable machine-readable reason shown in the TRADING tab."""
    if not bool(result.get("ready")):
        return str(result.get("risk_type") or "DATA_WAIT")
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    if bool(rapid.get("active")):
        return "RAPID_MOVE"
    if bool(sideways.get("active")):
        return "STRICT_SIDEWAYS"
    if not bool(result.get("calibration_ready")):
        return "CALIBRATION"
    entry_risk = result.get("entry_risk") if isinstance(result.get("entry_risk"), dict) else {}
    if (
        bool(result.get("entry_signal_confirmed"))
        and entry_risk
        and not bool(entry_risk.get("allowed"))
        and str(entry_risk.get("status") or "").upper() not in {"", "NOT_EVALUATED"}
    ):
        return "USA_ENTRY_LOSS_PREVENTION"
    if bool(result.get("entry_signal_ready")) and not bool(result.get("entry_signal_confirmed")):
        return "CONFIRMATION_PENDING"
    if str(result.get("selected_strategy") or "D").upper().strip() == "D":
        return str(result.get("risk_type") or "NO_SETUP")
    return ""


def market_regime_abcd_sheet_signature(result):
    """Deduplicate unchanged states; price/source timestamp alone do not create rows."""
    calibration = result.get("calibration") if isinstance(result.get("calibration"), dict) else {}
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    parts = (
        str(result.get("market") or "").upper().strip(),
        str(result.get("final_trade_signal") or "WAIT").upper().strip(),
        str(result.get("detector_id") or "MARKET_REGIME_DETECTOR_V1"),
        str(result.get("selected_strategy") or "D").upper().strip(),
        str(result.get("regime") or ""),
        str(result.get("regime_direction") or result.get("candidate_direction") or "").upper(),
        str(result.get("candidate_strategy") or "").upper(),
        str(result.get("candidate_direction") or "").upper(),
        market_regime_abcd_signal_state(result),
        market_regime_abcd_block_reason(result),
        str(calibration.get("status") or ("FULL" if result.get("calibration_ready") else "PROVISIONAL")),
        str(bool(result.get("entry_signal_ready"))),
        str(bool(result.get("entry_signal_confirmed"))),
        str(bool(result.get("entry_allowed"))),
        str(bool(rapid.get("active"))),
        str(bool(sideways.get("active"))),
    )
    return "|".join(parts)


def market_regime_abcd_sheet_summary(result):
    """Keep detailed ABCD status in the existing TRADING SUMMARY column."""
    market = str(result.get("market") or "").upper().strip()
    selected = str(result.get("selected_strategy") or "D").upper().strip()
    strategy_id = str(
        result.get("strategy_id") or REGIME_STRATEGY_IDS.get(selected, REGIME_STRATEGY_IDS["D"])
    )
    candidate = str(result.get("candidate_strategy") or "-").upper()
    candidate_direction = str(result.get("candidate_direction") or "WAIT").upper()
    regime_direction = str(
        result.get("regime_direction") or result.get("candidate_direction")
        or result.get("direction") or "WAIT"
    ).upper()
    calibration = result.get("calibration") if isinstance(result.get("calibration"), dict) else {}
    calibration_status = str(
        calibration.get("status") or ("FULL" if result.get("calibration_ready") else "PROVISIONAL")
    ).upper()
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    summary = (
        f"[MARKET REGIME ABCD] {market} | AUTHORITY=OFFICIAL "
        f"| final_signal={str(result.get('final_trade_signal') or 'WAIT').upper()} "
        f"| strategy={strategy_id} | observed_direction={regime_direction} "
        f"| candidate={candidate}:{candidate_direction} "
        f"| signal={market_regime_abcd_signal_state(result)} "
        f"| block={market_regime_abcd_block_reason(result) or '-'} "
        f"| calibration={calibration_status} "
        f"| rapid={bool(rapid.get('active'))} sideways={bool(sideways.get('active'))} "
        f"| entry_allowed={bool(result.get('entry_allowed'))} "
        f"| reason={str(result.get('reason') or '-')[:140]}"
    )
    return format_direction_labels(summary)


def build_market_regime_abcd_sheet_row(result, timestamp_text, summary_text=""):
    """Build one A:O observer row; column B mirrors the canonical final trade signal."""
    market = str(result.get("market") or "").upper().strip()
    symbol = str(result.get("market_data_symbol") or ("069500" if market == "KOR" else "SOXX"))
    # Column B is the single official trade signal; regime direction stays diagnostic-only.
    direction = str(result.get("final_trade_signal") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    regime_direction = str(
        result.get("regime_direction") or result.get("candidate_direction") or "WAIT"
    ).upper().strip()
    if regime_direction not in {"BULLISH", "BEARISH"}:
        regime_direction = "WAIT"
    close_value = result.get("latest_close")
    try:
        close_value = float(close_value)
        if not (close_value > 0 and close_value < float("inf")):
            close_value = ""
    except (TypeError, ValueError, OverflowError):
        close_value = ""

    row = [""] * REGIME_SHEET_TOTAL_COLUMNS
    row[0] = str(timestamp_text)
    row[1] = direction
    row[2] = str(result.get("detector_id") or "MARKET_REGIME_DETECTOR_V1")
    row[3] = symbol
    row[4] = close_value
    row[5] = market
    row[6] = str(result.get("regime") or "DATA_WAIT")
    selected_strategy = str(result.get("selected_strategy") or "D").upper().strip()
    row[7] = str(
        result.get("strategy_id")
        or REGIME_STRATEGY_IDS.get(selected_strategy, REGIME_STRATEGY_IDS["D"])
    )
    # I:L remain empty; M shows entry readiness while B carries the one canonical direction.
    row[12] = "READY" if direction in {"BULLISH", "BEARISH"} else "WAIT"
    row[13] = str(summary_text or market_regime_abcd_sheet_summary(result))
    return row


def log_market_regime_abcd_to_sheet(result, now_kst=None):
    """Asynchronously insert state transitions into the existing TRADING worksheet."""
    if not isinstance(result, dict):
        return False
    market = str(result.get("market") or "").upper().strip()
    if market not in {"KOR", "USA"}:
        return False

    normalizer = globals().get("_as_kst_datetime")
    if callable(normalizer):
        stamp = normalizer(now_kst)
    else:
        stamp = globals()["_market_regime_sheet_datetime"].now(
            globals()["_market_regime_sheet_timezone"].utc
        )
    timestamp_text = stamp.strftime("%Y-%m-%d %H:%M:%S")
    summary = market_regime_abcd_sheet_summary(result)
    row = build_market_regime_abcd_sheet_row(result, timestamp_text, summary)
    signature = market_regime_abcd_sheet_signature(result)

    state_lock = globals().get("MARKET_REGIME_ABCD_SHEET_LOCK")
    last_keys = globals().get("MARKET_REGIME_ABCD_SHEET_LAST_KEYS")
    pending_keys = globals().get("MARKET_REGIME_ABCD_SHEET_PENDING_KEYS")
    if state_lock is None or not isinstance(last_keys, dict) or not isinstance(pending_keys, dict):
        return False
    with state_lock:
        if last_keys.get(market) == signature or pending_keys.get(market) == signature:
            return False
        pending_keys[market] = signature

    def _worker():
        inserted = False
        try:
            quota_check = globals().get("_sheet_quota_is_blocked")
            if callable(quota_check) and quota_check():
                return
            client_getter = globals().get("get_gspread_client")
            client = client_getter() if callable(client_getter) else None
            if client is None:
                return
            config = globals().get("CONFIG") or {}
            spreadsheet_id = config.get("SPREADSHEET_ID")
            if not spreadsheet_id:
                raise RuntimeError("CONFIG.SPREADSHEET_ID is missing")
            sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")

            insert_lock = globals().get("SHEET_LOG_INSERT_LOCK")
            if insert_lock is None:
                insert_lock = globals()["_market_regime_sheet_Lock"]()
            with insert_lock:
                header_values = list(sheet.row_values(1) or [])
                padded_headers = header_values + [""] * max(
                    0, REGIME_SHEET_TOTAL_COLUMNS - len(header_values)
                )
                existing = padded_headers[6:8]  # Only the currently unused G:H cells.
                conflicts = [
                    (REGIME_SHEET_HEADERS[index], value)
                    for index, value in enumerate(existing)
                    if value and value != REGIME_SHEET_HEADERS[index]
                ]
                if conflicts:
                    raise RuntimeError(f"TRADING G:H header conflict: {conflicts!r}")
                if existing != list(REGIME_SHEET_HEADERS):
                    sheet.update(
                        "G1:H1",
                        [list(REGIME_SHEET_HEADERS)],
                        value_input_option="RAW",
                    )
                sheet.insert_row(row, 2, value_input_option="USER_ENTERED")
                inserted = True
                with state_lock:
                    last_keys[market] = signature
        except Exception as exc:
            message = f"{type(exc).__name__}: {str(exc)[:240]}"
            if "429" in message or "Quota exceeded" in message:
                quota_mark = globals().get("_sheet_quota_mark_blocked")
                if callable(quota_mark):
                    quota_mark("ABCD TRADING WRITE 429")
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(f"❌ [TRADING_SHEET][ABCD] {market} 기록 실패: {message}")
        finally:
            with state_lock:
                if pending_keys.get(market) == signature:
                    pending_keys.pop(market, None)
            if not inserted:
                logger = globals().get("log_to_file")
                if callable(logger):
                    logger(f"⚠️ [TRADING_SHEET][ABCD] {market} 행 저장되지 않음 — 다음 상태 평가에서 재시도")

    thread_class = globals()["_market_regime_sheet_Thread"]
    worker_thread = thread_class(target=_worker, daemon=True)
    worker_thread.start()
    return True


def install_market_regime_sheet_runtime(namespace):
    """Install the sheet publisher into the shared server namespace."""
    namespace.setdefault("_market_regime_sheet_Thread", Thread)
    namespace.setdefault("_market_regime_sheet_Lock", Lock)
    namespace.setdefault("_market_regime_sheet_datetime", datetime)
    namespace.setdefault("_market_regime_sheet_timezone", timezone)
    namespace.setdefault("MARKET_REGIME_ABCD_SHEET_LOCK", Lock())
    namespace.setdefault("MARKET_REGIME_ABCD_SHEET_LAST_KEYS", {})
    namespace.setdefault("MARKET_REGIME_ABCD_SHEET_PENDING_KEYS", {})
    namespace.setdefault("MARKET_REGIME_ABCD_SHEET_HEADERS", REGIME_SHEET_HEADERS)
    namespace.setdefault("REGIME_SHEET_HEADERS", REGIME_SHEET_HEADERS)
    namespace.setdefault("REGIME_SHEET_TOTAL_COLUMNS", REGIME_SHEET_TOTAL_COLUMNS)
    namespace.setdefault("REGIME_STRATEGY_IDS", dict(REGIME_STRATEGY_IDS))
    namespace.setdefault("format_direction_labels", format_direction_labels)
    names = (
        "market_regime_abcd_signal_state",
        "market_regime_abcd_block_reason",
        "market_regime_abcd_sheet_signature",
        "market_regime_abcd_sheet_summary",
        "build_market_regime_abcd_sheet_row",
        "log_market_regime_abcd_to_sheet",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }