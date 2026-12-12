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
    reference_quote=None,
):
    """Create a confirmed BUY/SELL event plus an optional SOXL reference quote."""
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

    result = {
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
        "reference_quote": {},
    }
    raw_quote = reference_quote if isinstance(reference_quote, dict) else {}
    quote_symbol = _text(raw_quote.get("symbol") or "SOXL", limit=16).upper()
    quote_price = _number(raw_quote.get("price"))
    quote_change = _number(raw_quote.get("day_change_pct"))
    quote_age = _number(raw_quote.get("quote_age_sec"))
    if (
        strategy_signal["market"] == "USA"
        and quote_symbol == "SOXL"
        and quote_price is not None
        and quote_price > 0
    ):
        result["reference_quote"] = {
            "symbol": "SOXL",
            "price": quote_price,
            "currency": "$",
            "day_change_pct": quote_change,
            "quote_age_sec": quote_age,
        }
    return result


def format_trade_event(event):
    """Render USA leveraged trade events with the active strategy and explicit order ticker."""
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
            raise ValueError("USA leveraged ETF event requires BULLISH or BEARISH direction")
        action = _text(event.get("action"), limit=8).upper()
        if action not in {"BUY", "SELL"}:
            raise ValueError("USA leveraged ETF event requires BUY or SELL action")
        held = _text(event.get("held_direction"), limit=16).upper()
        next_direction = _text(event.get("next_direction"), limit=16).upper()
        signal_word = "매수 방향" if direction == "BULLISH" else "매도 방향"
        action_korean = "매수" if action == "BUY" else "매도"
        reference_quote = (
            event.get("reference_quote")
            if isinstance(event.get("reference_quote"), dict) else {}
        )
        reference_price = _number(reference_quote.get("price"))
        reference_change = _number(reference_quote.get("day_change_pct"))
        if reference_price is not None and reference_price > 0:
            reference_text = f"• SOXL 현재가: ${reference_price:,.2f}"
            if reference_change is not None:
                reference_text += f" | 전일 대비 {reference_change:+.2f}%"
            else:
                reference_text += " | 전일 대비 N/A"
            reference_age = _number(reference_quote.get("quote_age_sec"))
            if reference_age is not None and reference_age >= 5.0:
                reference_text += f" | 시세 {reference_age:.0f}초 전"
        else:
            reference_text = "• SOXL 현재가: 가격 N/A | 전일 대비 N/A"
        if action == "BUY":
            event_label = f"신규 매수 신호 — {ticker} 매수 (BUY)"
        elif held in VALID_DIRECTIONS:
            event_label = f"보유 {held} 포지션 청산 — {ticker} 매도 (SELL)"
        else:
            event_label = f"보유 포지션 청산 — {ticker} 매도 (SELL)"
        if strategy_id == "STEADY_TREND_REVERSAL_V1":
            strategy_label = "STR V1.1"
            direction_label = "SOXL STR 방향"
        elif strategy_id == "USA_RAPID_MOVE_V1":
            strategy_label = "RAPID MOVE V1"
            direction_label = "SOXL 급등락 우선 방향"
        else:
            strategy_label = "VERTEX DETECTION"
            direction_label = "SOXL Vertex Detection 방향"
        lines = [
            f"{direction_lights[direction]} [USA] [{strategy_label} SIGNAL] {direction}",
            f"• 알고리즘: {strategy_id}",
            f"• {direction_label}: {direction_lights[direction]} {signal_word} ({direction})",
            reference_text,
            f"• 주문 종목: {ticker} — {action_korean} ({action})",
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
    if reason:
        lines.append(f"• 근거: {reason}")

    evidence = event.get("evidence") or {}
    for item in evidence.get("observations") or []:
        if not isinstance(item, dict):
            continue
        symbol = _text(item.get("symbol"), limit=16).upper()
        if is_usa_leveraged_event and symbol != "SOXL":
            continue
        structure = _text(item.get("structure"), limit=32) or "N/A"
        price = _number(item.get("price"))
        currency = _text(item.get("currency"), limit=4)
        levels = item.get("levels") if isinstance(item.get("levels"), dict) else {}
        level_parts = []
        for level_name, level_value in levels.items():
            level_number = _number(level_value)
            if level_number is not None:
                level_parts.append(f"{_text(level_name, limit=8)} {currency}{level_number:,.4f}")
        level_text = " | " + ", ".join(level_parts) if level_parts else ""
        if is_usa_leveraged_event and symbol == "SOXL":
            # SOXL contributes the structure classification and pivot levels.
            # The displayed live reference price is the same SOXL instrument.
            lines.append(f"• SOXL 구조: {structure}{level_text}")
        else:
            price_text = f"{currency}{price:,.4f}" if price is not None else "가격 N/A"
            lines.append(f"• {symbol}: {structure} | 현재가 {price_text}{level_text}")

    confirmation = _text(event.get("confirmation"), limit=160)
    if confirmation:
        lines.append(f"• 확인: {confirmation}")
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
