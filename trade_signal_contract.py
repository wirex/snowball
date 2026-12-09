"""Stable, platform-neutral contract between a trading strategy and SnowBall.

Strategies return data only. SnowBall owns order authorization, Telegram delivery,
worksheet persistence, position reconciliation, and all broker/risk safeguards.
"""
from __future__ import annotations

import math
import re
from copy import deepcopy


TRADE_SIGNAL_SCHEMA_VERSION = 1
STRATEGY_ID_PATTERN = re.compile(r"^[A-Z0-9_.-]{3,80}$")
VALID_MARKETS = frozenset({"KOR", "USA"})
VALID_DIRECTIONS = frozenset({"BULLISH", "BEARISH"})


def _text(value, *, limit=240):
    return str(value or "").strip()[:limit]


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def make_strategy_signal(
    *,
    market,
    strategy_id,
    source_key="",
    status="WAIT",
    entry=None,
    exit_by_direction=None,
    evidence=None,
    reason="",
):
    """Build the stable strategy-output schema consumed by platform adapters.

    entry describes a qualified entry candidate. exit_by_direction describes
    whether a position in each direction should be closed. The strategy never
    submits orders and never calls Telegram or Google Sheets.
    """
    market_value = _text(market, limit=8).upper()
    strategy_value = _text(strategy_id, limit=80).upper()
    status_value = _text(status, limit=16).upper()
    if market_value not in VALID_MARKETS:
        raise ValueError("market must be KOR or USA")
    if not STRATEGY_ID_PATTERN.fullmatch(strategy_value):
        raise ValueError("strategy_id must be a stable uppercase identifier")
    if status_value not in {"READY", "WAIT"}:
        raise ValueError("status must be READY or WAIT")

    raw_entry = entry if isinstance(entry, dict) else {}
    direction = _text(raw_entry.get("direction"), limit=16).upper()
    if direction and direction not in VALID_DIRECTIONS:
        raise ValueError("entry direction must be BULLISH, BEARISH, or empty")
    ticker = _text(raw_entry.get("ticker"), limit=24).upper()
    if direction and not ticker:
        raise ValueError("an entry ticker is required for a directional entry")
    if not direction:
        ticker = ""

    entry_value = {
        "direction": direction,
        "ticker": ticker,
        "signal_key": _text(raw_entry.get("signal_key"), limit=240),
        "reason_code": _text(raw_entry.get("reason_code"), limit=80),
        "reason": _text(raw_entry.get("reason"), limit=400),
    }

    raw_exits = exit_by_direction if isinstance(exit_by_direction, dict) else {}
    exits = {}
    for direction_key in ("BULLISH", "BEARISH"):
        raw_exit = raw_exits.get(direction_key)
        raw_exit = raw_exit if isinstance(raw_exit, dict) else {}
        signal_direction = _text(
            raw_exit.get("signal_direction"), limit=16
        ).upper()
        if signal_direction and signal_direction not in VALID_DIRECTIONS:
            raise ValueError("exit signal_direction must be BULLISH, BEARISH, or empty")
        exits[direction_key] = {
            "triggered": bool(raw_exit.get("triggered", False)),
            "signal_direction": signal_direction,
            "signal_key": _text(raw_exit.get("signal_key"), limit=240),
            "reason_code": _text(raw_exit.get("reason_code"), limit=80),
            "reason": _text(raw_exit.get("reason"), limit=400),
        }

    evidence_value = deepcopy(evidence) if isinstance(evidence, dict) else {}
    observations = evidence_value.get("observations")
    if not isinstance(observations, list):
        evidence_value["observations"] = []
    else:
        evidence_value["observations"] = [
            deepcopy(item) for item in observations if isinstance(item, dict)
        ][:12]
    evidence_value["summary"] = _text(evidence_value.get("summary"), limit=400)
    evidence_value["confirmation"] = _text(
        evidence_value.get("confirmation"), limit=420
    )

    return {
        "schema_version": TRADE_SIGNAL_SCHEMA_VERSION,
        "market": market_value,
        "strategy_id": strategy_value,
        "source_key": _text(source_key, limit=240),
        "status": status_value,
        "entry": entry_value,
        "exit_by_direction": exits,
        "evidence": evidence_value,
        "reason": _text(reason, limit=400),
    }


def is_strategy_signal(value):
    """Return True only for a structurally valid current strategy contract."""
    if not isinstance(value, dict):
        return False
    if value.get("schema_version") != TRADE_SIGNAL_SCHEMA_VERSION:
        return False
    if str(value.get("market") or "").upper() not in VALID_MARKETS:
        return False
    if not STRATEGY_ID_PATTERN.fullmatch(str(value.get("strategy_id") or "").upper()):
        return False
    if str(value.get("status") or "").upper() not in {"READY", "WAIT"}:
        return False
    if not isinstance(value.get("entry"), dict):
        return False
    if not isinstance(value.get("exit_by_direction"), dict):
        return False
    return True


def format_strategy_snapshot(strategy_signal):
    """Render a compact generic file-log line for any compliant strategy."""
    if not is_strategy_signal(strategy_signal):
        return "⚠️ [TRADE STRATEGY] invalid strategy signal contract"
    entry = strategy_signal.get("entry") or {}
    direction = str(entry.get("direction") or "WAIT")
    ticker = str(entry.get("ticker") or "-")
    evidence = strategy_signal.get("evidence") or {}
    observations = []
    for item in evidence.get("observations") or []:
        if not isinstance(item, dict):
            continue
        symbol = _text(item.get("symbol"), limit=16).upper()
        pattern = _text(item.get("structure"), limit=32) or "N/A"
        price = _number(item.get("price"))
        price_text = f"{price:.4f}" if price is not None else "N/A"
        observations.append(f"{symbol}={pattern}@{price_text}")
    exit_summary = ",".join(
        direction_key
        for direction_key, item in (strategy_signal.get("exit_by_direction") or {}).items()
        if isinstance(item, dict) and item.get("triggered")
    ) or "-"
    detail = " ".join(observations) or _text(evidence.get("summary"), limit=160) or "-"
    diagnostic = _text(evidence.get("confirmation"), limit=420)
    diagnostic_text = f" | diagnostic={diagnostic}" if diagnostic else ""
    return (
        f"📐 [TRADE STRATEGY] {strategy_signal['market']} "
        f"| id={strategy_signal['strategy_id']} "
        f"| status={strategy_signal['status']} "
        f"| entry={direction}:{ticker} | exit={exit_summary} "
        f"| evidence={detail} | {strategy_signal.get('reason') or '-'}"
        f"{diagnostic_text}"
    )


def make_trade_event(
    strategy_signal,
    *,
    action,
    ticker,
    direction,
    held_direction="",
    next_direction="",
    reason_code="",
    reason="",
    signal_key="",
    confirmation="",
):
    """Create a channel-neutral, confirmed BUY/SELL event from a strategy signal."""
    if not is_strategy_signal(strategy_signal):
        raise ValueError("invalid strategy signal contract")
    action_value = _text(action, limit=8).upper()
    if action_value not in {"BUY", "SELL"}:
        raise ValueError("trade event action must be BUY or SELL")
    direction_value = _text(direction, limit=16).upper()
    if direction_value not in VALID_DIRECTIONS:
        raise ValueError("trade event direction must be BULLISH or BEARISH")
    ticker_value = _text(ticker, limit=24).upper()
    if not ticker_value:
        raise ValueError("trade event ticker is required")
    held_value = _text(held_direction, limit=16).upper()
    next_value = _text(next_direction, limit=16).upper()
    if held_value and held_value not in VALID_DIRECTIONS:
        raise ValueError("held_direction must be BULLISH, BEARISH, or empty")
    if next_value and next_value not in VALID_DIRECTIONS:
        raise ValueError("next_direction must be BULLISH, BEARISH, or empty")

    return {
        "schema_version": TRADE_SIGNAL_SCHEMA_VERSION,
        "market": strategy_signal["market"],
        "strategy_id": strategy_signal["strategy_id"],
        "action": action_value,
        "ticker": ticker_value,
        "direction": direction_value,
        "held_direction": held_value,
        "next_direction": next_value,
        "source_key": strategy_signal.get("source_key", ""),
        "signal_key": _text(signal_key, limit=240),
        "reason_code": _text(reason_code, limit=80),
        "reason": _text(reason, limit=400),
        "confirmation": _text(
            confirmation or (strategy_signal.get("evidence") or {}).get("confirmation"),
            limit=160,
        ),
        "evidence": deepcopy(strategy_signal.get("evidence") or {}),
    }


def format_trade_event(event):
    """Render USA leveraged trade events with SOXL-facing labels and SOXX strategy identity.

    The strategy remains based on SOXX structure, while user-facing signal labels and
    displayed observation values are presented as SOXL.
    """
    if not isinstance(event, dict) or event.get("schema_version") != TRADE_SIGNAL_SCHEMA_VERSION:
        raise ValueError("invalid trade event")
    market = _text(event.get("market"), limit=8).upper()
    strategy_id = _text(event.get("strategy_id"), limit=80).upper()
    ticker = _text(event.get("ticker"), limit=24).upper()
    direction = _text(event.get("direction"), limit=16).upper()
    direction_lights = {
        "BULLISH": "🟢",
        "BEARISH": "🔴",
        "NEUTRAL": "🟡",
    }
    is_usa_leveraged_event = market == "USA" and ticker in {"SOXL", "SOXS"}
    if is_usa_leveraged_event:
        if direction not in {"BULLISH", "BEARISH"}:
            raise ValueError("USA SOXX signal event requires BULLISH or BEARISH direction")
        action = _text(event.get("action"), limit=8).upper()
        if action not in {"BUY", "SELL"}:
            raise ValueError("USA SOXX signal event requires BUY or SELL action")
        held = _text(event.get("held_direction"), limit=16).upper()
        next_direction = _text(event.get("next_direction"), limit=16).upper()
        signal_word = "매수 방향" if direction == "BULLISH" else "매도 방향"
        if action == "BUY":
            event_label = "신규 진입 신호 (BUY)"
        elif held in VALID_DIRECTIONS:
            event_label = f"보유 {held} 포지션 청산 (SELL)"
        else:
            event_label = "보유 포지션 청산 (SELL)"
        lines = [
            f"{direction_lights[direction]} [USA] [SOXL SIGNAL] {direction}",
            f"• 알고리즘: {strategy_id}",
            f"• SOXL 순방향: {direction_lights[direction]} {signal_word} ({direction})",
            f"• 이벤트: {event_label}",
        ]
        if next_direction in VALID_DIRECTIONS:
            lines.append(f"• 전환 방향: {next_direction}")
    else:
        action = _text(event.get("action"), limit=8).upper()
        icon = "🟢" if action == "BUY" else "🔴"
        lines = [
            f"{icon} [{market}] [매매] {action} {ticker}",
            f"• 알고리즘: {strategy_id}",
            f"• 기초시장 방향: {direction_lights.get(direction, '⚪')} {direction}",
        ]
        held = _text(event.get("held_direction"), limit=16).upper()
        next_direction = _text(event.get("next_direction"), limit=16).upper()
        if held and action != "SELL":
            lines.append(f"• 보유 방향: {held}")
        if next_direction:
            lines.append(f"• 다음 진입 후보: {next_direction}")

    code = _text(event.get("reason_code"), limit=80)
    if code:
        lines.append(f"• 사유 코드: {code}")
    reason = _text(event.get("reason"), limit=400)
    if is_usa_leveraged_event:
        reason = reason.replace("SOXX", "SOXL")
    if reason:
        lines.append(f"• 근거: {reason}")

    evidence = event.get("evidence") or {}
    for item in evidence.get("observations") or []:
        if not isinstance(item, dict):
            continue
        symbol = _text(item.get("symbol"), limit=16).upper()
        if is_usa_leveraged_event and symbol != "SOXX":
            continue
        structure = _text(item.get("structure"), limit=32) or "N/A"
        price = _number(item.get("price"))
        currency = _text(item.get("currency"), limit=4)
        price_text = f"{currency}{price:,.4f}" if price is not None else "가격 N/A"
        levels = item.get("levels") if isinstance(item.get("levels"), dict) else {}
        level_parts = []
        for level_name, level_value in levels.items():
            level_number = _number(level_value)
            if level_number is not None:
                level_parts.append(f"{_text(level_name, limit=8)} {currency}{level_number:,.4f}")
        level_text = " | " + ", ".join(level_parts) if level_parts else ""
        display_symbol = "SOXL" if is_usa_leveraged_event and symbol == "SOXX" else symbol
        lines.append(f"• {display_symbol}: {structure} | 현재가 {price_text}{level_text}")

    confirmation = _text(event.get("confirmation"), limit=160)
    if is_usa_leveraged_event:
        confirmation = confirmation.replace("SOXX", "SOXL")
    if confirmation:
        lines.append(f"• 확인: {confirmation}")
    signal_key = _text(event.get("signal_key"), limit=240)
    if signal_key:
        lines.append(f"• 신호 ID: {signal_key}")
    lines.append(
        "• 실제 주문은 /auto, 거래시간, 위험관리, 잔고 및 주문 검증 조건을 별도로 통과해야 합니다."
    )
    return "\n".join(lines)


def dispatch_trade_event(
    event,
    *,
    telegram_sender=None,
    sheet_writer=None,
    sheet_column=None,
):
    """Send the same confirmed event to enabled channels without coupling strategy code.

    A failure in one channel does not suppress delivery to the other channel.
    """
    message = format_trade_event(event)
    result = {
        "message": message,
        "telegram_sent": False,
        "sheet_written": False,
        "errors": [],
    }
    if callable(telegram_sender):
        try:
            telegram_result = telegram_sender(message, apply_direction_light=False)
            if telegram_result is False:
                result["errors"].append("telegram:not_sent")
            else:
                result["telegram_sent"] = True
        except Exception as exc:
            result["errors"].append(
                f"telegram:{type(exc).__name__}:{str(exc)[:160]}"
            )
    if callable(sheet_writer) and sheet_column is not None:
        try:
            sheet_result = sheet_writer(
                sheet_column,
                message,
                dedup_sec=0,
                trend_direction=event.get("direction"),
            )
            result["sheet_written"] = bool(sheet_result)
            if not result["sheet_written"]:
                result["errors"].append("sheet:not_queued")
        except Exception as exc:
            result["errors"].append(
                f"sheet:{type(exc).__name__}:{str(exc)[:160]}"
            )
    return result
