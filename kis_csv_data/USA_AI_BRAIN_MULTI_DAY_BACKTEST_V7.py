#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA AI BRAIN MULTI-DAY BACKTEST V6
==================================

목적
----
실제 server.log에 기록된 USA AI BRAIN 판단을 여러 거래일에 걸쳐
가격 데이터와 연결하여 비교한다.

비교 모델
----------
1) QUANT-ONLY
   - AI 필터 없이 server.log의 Quant 방향을 그대로 추종
   - BULLISH -> SOXL
   - BEARISH -> SOXS
   - 방향 반전 시 다음 1분봉 OPEN에서 반전

2) FINAL-HOLD
   - 실제 server.log의 FINAL 방향 사용
   - FINAL=BULLISH -> SOXL
   - FINAL=BEARISH -> SOXS
   - FINAL=NEUTRAL -> 기존 포지션 유지
   - 반대 FINAL이 나오면 다음 1분봉 OPEN에서 반전

3) FINAL-FLAT (참고)
   - FINAL=NEUTRAL이면 다음 1분봉 OPEN에서 청산

중요한 해석
------------
- server.log 시간: KST
- KIS USA CSV의 naive datetime: 이 프로젝트에서는 ET로 해석
- Gemini 재호출 없음
- 실제 서버가 실제로 체결했다는 뜻이 아니라 "그날 기록된 판단을
  그대로 적용했을 경우"의 replay
- 당일 자동매매가 OFF였던 날도 신호 자체는 분석 가능

비용
----
KIS 왕복비용 0.50206%를 기본 적용.
각 완결 거래에 왕복비용을 한 번 차감.

포지션
------
전체 자산을 각 거래마다 해당 상품에 투자하는 단순화 모델.
기존 V2와 동일한 비교 목적의 가상 계좌 모델.
"""

import argparse
import re
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


NY = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

DEFAULT_DATA_DIR = Path("/Users/wirex/src/trading/kis_csv_data")
DEFAULT_SERVER_LOG = Path("/Users/wirex/src/trading/server.log")

ONE_WAY_COST_PCT = 0.25103
ROUND_TRIP_COST_PCT = ONE_WAY_COST_PCT * 2.0
DEFAULT_INITIAL_EQUITY = 1_000_000.0


SIGNAL_COLUMNS = [
    "time_kst",
    "time_ny",
    "quant",
    "ai",
    "confidence",
    "risk",
    "regime",
    "final",
    "reason",
]


def parse_args():
    p = argparse.ArgumentParser(
        description="USA AI BRAIN multi-day replay backtest"
    )

    p.add_argument(
        "--date",
        help="단일 거래일 YYYYMMDD",
    )

    p.add_argument(
        "--start",
        help="시작일 YYYYMMDD",
    )

    p.add_argument(
        "--end",
        help="종료일 YYYYMMDD",
    )

    p.add_argument(
        "--server-log",
        default=str(DEFAULT_SERVER_LOG),
    )

    p.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
    )

    p.add_argument(
        "--equity",
        type=float,
        default=DEFAULT_INITIAL_EQUITY,
    )

    return p.parse_args()


def norm_dir(value):
    value = str(value or "").strip().upper()

    if value in ("BULLISH", "BEARISH", "NEUTRAL"):
        return value

    return "NEUTRAL"


def parse_target_dates(args):
    if args.date:
        return [str(args.date)]

    if args.start and args.end:
        start = datetime.strptime(
            args.start,
            "%Y%m%d",
        ).date()

        end = datetime.strptime(
            args.end,
            "%Y%m%d",
        ).date()

        if end < start:
            raise ValueError(
                "--end가 --start보다 빠릅니다."
            )

        rng = pd.date_range(
            start=start,
            end=end,
            freq="D",
        )

        return [
            d.strftime("%Y%m%d")
            for d in rng
        ]

    if args.start or args.end:
        raise ValueError(
            "--start와 --end를 같이 지정하거나 --date를 사용하세요."
        )

    return None


def parse_ai_final_lines(log_path, target_dates=None):
    """
    server.log의 AI BRAIN summary line을 파싱한다.

    실제 기록 예:
    [2026-09-19 00:29:29] 🧠 [AI BRAIN ...] |
    • 시장: USA | • Quant: BULLISH | • AI: BULLISH |
    신뢰도 85% | • Risk: LOW | Regime: TRENDING_UP |
    • GEMINI 호출: ... | • FINAL: BULLISH |
    • 판단: ...
    """

    text = log_path.read_text(
        encoding="utf-8",
        errors="ignore",
    )

    wanted = set(target_dates or [])

    rows = []

    for line in text.splitlines():

        if "🧠 [AI BRAIN" not in line:
            continue

        if "• 시장: USA" not in line:
            continue

        if "• Quant:" not in line:
            continue

        if "• AI:" not in line:
            continue

        if "• FINAL:" not in line:
            continue

        ts_match = re.search(
            r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]",
            line,
        )

        q_match = re.search(
            r"• Quant:\s*(BULLISH|BEARISH|NEUTRAL)",
            line,
            re.IGNORECASE,
        )

        ai_match = re.search(
            r"• AI:\s*(BULLISH|BEARISH|NEUTRAL)",
            line,
            re.IGNORECASE,
        )

        conf_match = re.search(
            r"신뢰도\s*(\d+)\s*%",
            line,
        )

        risk_match = re.search(
            r"• Risk:\s*([A-Z_]+)",
            line,
            re.IGNORECASE,
        )

        regime_match = re.search(
            r"Regime:\s*([A-Z_]+)",
            line,
            re.IGNORECASE,
        )

        final_match = re.search(
            r"• FINAL:\s*(BULLISH|BEARISH|NEUTRAL)",
            line,
            re.IGNORECASE,
        )

        reason_match = re.search(
            r"• 판단:\s*(.*)$",
            line,
        )

        if (
            not ts_match
            or not q_match
            or not ai_match
            or not final_match
        ):
            continue

        ts_kst = pd.Timestamp(
            datetime.strptime(
                ts_match.group(1),
                "%Y-%m-%d %H:%M:%S",
            )
        ).tz_localize(KST)

        ts_ny = ts_kst.tz_convert(NY)

        date_key = ts_ny.strftime("%Y%m%d")

        if wanted and date_key not in wanted:
            continue

        rows.append({
            "time_kst": ts_kst,
            "time_ny": ts_ny,
            "quant": norm_dir(q_match.group(1)),
            "ai": norm_dir(ai_match.group(1)),
            "confidence": (
                int(conf_match.group(1))
                if conf_match
                else 0
            ),
            "risk": (
                str(risk_match.group(1)).upper()
                if risk_match
                else "UNKNOWN"
            ),
            "regime": (
                str(regime_match.group(1)).upper()
                if regime_match
                else "UNKNOWN"
            ),
            "final": norm_dir(
                final_match.group(1)
            ),
            "reason": (
                reason_match.group(1).strip()
                if reason_match
                else ""
            ),
        })

    if not rows:
        return pd.DataFrame(
            columns=SIGNAL_COLUMNS
        )

    df = (
        pd.DataFrame(rows)
        .drop_duplicates(
            subset=[
                "time_kst",
                "quant",
                "ai",
                "confidence",
                "final",
            ],
        )
        .sort_values("time_ny")
        .reset_index(drop=True)
    )

    return df


def discover_price_file(data_dir, ticker, date_key):
    """
    현재 collector 형식:
      USA_SOXL_YYYYMMDD.csv
      USA_SOXS_YYYYMMDD.csv

    우선 정확한 파일명을 사용하고,
    없으면 recursive glob으로 대체 탐색한다.
    """

    data_dir = Path(data_dir)

    direct = data_dir / (
        f"USA_{ticker}_{date_key}.csv"
    )

    if direct.exists():
        return direct

    matches = list(
        data_dir.rglob(
            f"USA_{ticker}_{date_key}.csv"
        )
    )

    if matches:
        return matches[0]

    return None


def load_bars(
    data_dir,
    ticker,
    date_key,
):
    path = discover_price_file(
        data_dir,
        ticker,
        date_key,
    )

    if path is None:
        raise FileNotFoundError(
            f"USA_{ticker}_{date_key}.csv"
        )

    df = pd.read_csv(path)

    required = [
        "datetime",
        "open",
        "high",
        "low",
        "close",
    ]

    missing = [
        c for c in required
        if c not in df.columns
    ]

    if missing:
        raise ValueError(
            f"{path}: missing columns={missing}"
        )

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce",
    )

    # KIS USA CSV naive timestamp -> ET
    df["time_ny"] = (
        df["datetime"]
        .dt.tz_localize(NY)
    )

    for c in [
        "open",
        "high",
        "low",
        "close",
    ]:
        df[c] = pd.to_numeric(
            df[c],
            errors="coerce",
        )

    df = df.dropna(
        subset=[
            "time_ny",
            "open",
            "high",
            "low",
            "close",
        ]
    )

    df = (
        df[
            df["time_ny"].dt.strftime("%Y%m%d")
            == date_key
        ]
        .sort_values("time_ny")
        .drop_duplicates("time_ny")
        .reset_index(drop=True)
    )

    # Regular US session only: 09:30 ~ 15:59 ET
    t = df["time_ny"].dt.time

    df = df[
        (t >= datetime(
            2000,
            1,
            1,
            9,
            30,
        ).time())
        & (
            t <= datetime(
                2000,
                1,
                1,
                15,
                59,
            ).time()
        )
    ].reset_index(drop=True)

    return df


def next_open(df, ts):
    x = df[
        df["time_ny"] > ts
    ]

    if x.empty:
        return None

    return x.iloc[0]


def close_1545(df):
    x = df[
        (df["time_ny"].dt.hour == 15)
        & (df["time_ny"].dt.minute == 45)
    ]

    if x.empty:
        return None

    return x.iloc[0]


def trade_result(
    direction,
    entry,
    exit_px,
):
    gross_pct = (
        (exit_px - entry)
        / entry
        * direction
        * 100.0
    )

    net_pct = (
        gross_pct
        - ROUND_TRIP_COST_PCT
    )

    return gross_pct, net_pct


def simulate_signal_stream(
    signals,
    soxl,
    soxs,
    mode,
):
    """
    mode:
      QUANT
      FINAL_HOLD
      FINAL_FLAT
    """

    if mode not in (
        "QUANT",
        "FINAL_HOLD",
        "FINAL_FLAT",
    ):
        raise ValueError(mode)

    trades = []

    position = 0
    entry_px = None
    entry_time = None
    entry_symbol = None
    entry_source_time = None

    for _, sig in signals.iterrows():

        ts = sig["time_ny"]

        if mode == "QUANT":
            desired_dir = norm_dir(
                sig["quant"]
            )

        else:
            desired_dir = norm_dir(
                sig["final"]
            )

        # -------------------------------------------------
        # FINAL_FLAT only:
        # FINAL=NEUTRAL -> exit
        # -------------------------------------------------
        if (
            mode == "FINAL_FLAT"
            and desired_dir == "NEUTRAL"
            and position != 0
            and entry_px is not None
        ):
            src = (
                soxl
                if position == 1
                else soxs
            )

            bar = next_open(
                src,
                ts,
            )

            if bar is not None:
                exit_px = float(
                    bar["open"]
                )

                gross, net = trade_result(
                    position,
                    entry_px,
                    exit_px,
                )

                trades.append({
                    "source_time": sig[
                        "time_ny"
                    ],
                    "entry_source_time":
                        entry_source_time,
                    "entry_time":
                        entry_time,
                    "exit_time":
                        bar["time_ny"],
                    "entry_symbol":
                        entry_symbol,
                    "direction":
                        position,
                    "entry":
                        entry_px,
                    "exit":
                        exit_px,
                    "gross_pct":
                        gross,
                    "net_pct":
                        net,
                    "trigger":
                        "NEUTRAL_EXIT",
                })

                position = 0
                entry_px = None
                entry_time = None
                entry_symbol = None
                entry_source_time = None

            continue

        if desired_dir == "NEUTRAL":
            # QUANT에서는 일반적으로 발생하지 않음.
            # FINAL_HOLD에서는 단순 유지.
            continue

        desired = (
            1
            if desired_dir == "BULLISH"
            else -1
        )

        # -------------------------------------------------
        # Flat -> Entry
        # -------------------------------------------------
        if position == 0:

            src = (
                soxl
                if desired == 1
                else soxs
            )

            bar = next_open(
                src,
                ts,
            )

            if bar is None:
                continue

            position = desired
            entry_px = float(
                bar["open"]
            )
            entry_time = bar["time_ny"]
            entry_source_time = ts
            entry_symbol = (
                "SOXL"
                if desired == 1
                else "SOXS"
            )

            continue

        # -------------------------------------------------
        # Same direction -> Hold
        # -------------------------------------------------
        if desired == position:
            continue

        # -------------------------------------------------
        # Opposite direction -> close + reverse
        # -------------------------------------------------
        old_src = (
            soxl
            if position == 1
            else soxs
        )

        exit_bar = next_open(
            old_src,
            ts,
        )

        if exit_bar is None:
            continue

        exit_px = float(
            exit_bar["open"]
        )

        gross, net = trade_result(
            position,
            entry_px,
            exit_px,
        )

        trades.append({
            "source_time": ts,
            "entry_source_time":
                entry_source_time,
            "entry_time":
                entry_time,
            "exit_time":
                exit_bar["time_ny"],
            "entry_symbol":
                entry_symbol,
            "direction":
                position,
            "entry":
                entry_px,
            "exit":
                exit_px,
            "gross_pct":
                gross,
            "net_pct":
                net,
            "trigger":
                "REVERSE",
        })

        new_src = (
            soxl
            if desired == 1
            else soxs
        )

        new_bar = next_open(
            new_src,
            ts,
        )

        if new_bar is None:
            position = 0
            entry_px = None
            entry_time = None
            entry_symbol = None
            entry_source_time = None
            continue

        position = desired
        entry_px = float(
            new_bar["open"]
        )
        entry_time = new_bar["time_ny"]
        entry_source_time = ts
        entry_symbol = (
            "SOXL"
            if desired == 1
            else "SOXS"
        )

    # -----------------------------------------------------
    # Forced EOD close
    # -----------------------------------------------------
    if (
        position != 0
        and entry_px is not None
    ):
        src = (
            soxl
            if position == 1
            else soxs
        )

        bar = close_1545(src)

        if bar is not None:

            exit_px = float(
                bar["close"]
            )

            gross, net = trade_result(
                position,
                entry_px,
                exit_px,
            )

            trades.append({
                "source_time": pd.NaT,
                "entry_source_time":
                    entry_source_time,
                "entry_time":
                    entry_time,
                "exit_time":
                    bar["time_ny"],
                "entry_symbol":
                    entry_symbol,
                "direction":
                    position,
                "entry":
                    entry_px,
                "exit":
                    exit_px,
                "gross_pct":
                    gross,
                "net_pct":
                    net,
                "trigger":
                    "EOD_1545",
            })

    return pd.DataFrame(trades)


def summarize_trade_list(
    trades,
    initial_equity,
):
    if trades is None or trades.empty:
        return {
            "final_equity":
                initial_equity,
            "return_pct":
                0.0,
            "mdd_pct":
                0.0,
            "trades":
                0,
            "wins":
                0,
            "losses":
                0,
            "winrate_pct":
                0.0,
            "gross_profit_pct":
                0.0,
            "gross_loss_abs_pct":
                0.0,
            "PF":
                0.0,
        }

    equity = float(
        initial_equity
    )

    peak = equity
    mdd = 0.0

    for net_pct in trades[
        "net_pct"
    ].astype(float):

        equity *= (
            1.0
            + net_pct / 100.0
        )

        peak = max(
            peak,
            equity,
        )

        if peak > 0:
            mdd = min(
                mdd,
                equity / peak
                - 1.0,
            )

    wins = int(
        (
            trades["net_pct"]
            > 0
        ).sum()
    )

    losses = int(
        (
            trades["net_pct"]
            < 0
        ).sum()
    )

    gp = float(
        trades.loc[
            trades["net_pct"] > 0,
            "net_pct",
        ].sum()
    )

    gl = float(
        -trades.loc[
            trades["net_pct"] < 0,
            "net_pct",
        ].sum()
    )

    pf = (
        gp / gl
        if gl > 0
        else float("inf")
    )

    return {
        "final_equity":
            equity,
        "return_pct":
            (
                equity
                / initial_equity
                - 1.0
            )
            * 100.0,
        "mdd_pct":
            mdd * 100.0,
        "trades":
            len(trades),
        "wins":
            wins,
        "losses":
            losses,
        "winrate_pct":
            wins / len(trades)
            * 100.0,
        "gross_profit_pct":
            gp,
        "gross_loss_abs_pct":
            gl,
        "PF":
            pf,
    }


def classify_primary_block(reason, final_dir):
    """
    FINAL=NEUTRAL 이벤트의 주된 차단 이유를
    서로 겹치지 않게 1개만 분류한다.

    실제 FINAL reason을 우선 사용한다.
    """
    if norm_dir(final_dir) != "NEUTRAL":
        return "ACTION"

    reason_text = str(reason or "")
    upper = reason_text.upper()

    if "AI HIGH RISK" in upper:
        return "HIGH_RISK"

    if "AI CONFIDENCE" in upper:
        return "CONFIDENCE_LOW"

    if "AI NEUTRAL" in upper:
        return "AI_NEUTRAL"

    if "EVENT RISK" in upper:
        return "EVENT_RISK"

    if "충돌" in reason_text or "CONFLICT" in upper:
        return "QUANT_AI_CONFLICT"

    return "OTHER"


def event_statistics(signals):
    """
    AI BRAIN 이벤트를 다음처럼 구분한다.

    1) FINAL 방향 이벤트:
       FINAL=BULLISH 또는 BEARISH의 발생 횟수

    2) FINAL 신규 방향 전환:
       이전 FINAL actionable 상태와 실제 방향이 달라진 횟수

    3) FINAL 반복:
       FINAL 방향은 나왔지만 기존 actionable 방향과 동일한 횟수

    4) Primary block:
       FINAL=NEUTRAL 이벤트마다 실제 FINAL reason 기준으로
       하나의 주된 차단 원인을 배정한다.

    raw condition count(HIGH RISK, confidence<70, AI NEUTRAL)는
    서로 겹칠 수 있으므로 합산하지 않는다.
    """

    signals = signals.copy()

    total = len(signals)

    final_bull = int(
        (
            signals["final"]
            == "BULLISH"
        ).sum()
    )

    final_bear = int(
        (
            signals["final"]
            == "BEARISH"
        ).sum()
    )

    final_neutral = int(
        (
            signals["final"]
            == "NEUTRAL"
        ).sum()
    )

    high_risk = int(
        (
            signals["risk"]
            == "HIGH"
        ).sum()
    )

    confidence_lt_70 = int(
        (
            signals["confidence"]
            < 70
        ).sum()
    )

    ai_neutral = int(
        (
            signals["ai"]
            == "NEUTRAL"
        ).sum()
    )

    quant_ai_conflict = int(
        (
            (signals["quant"] != "NEUTRAL")
            & (signals["ai"] != "NEUTRAL")
            & (
                signals["quant"]
                != signals["ai"]
            )
        ).sum()
    )

    signals["primary_block"] = [
        classify_primary_block(
            reason=reason,
            final_dir=final_dir,
        )
        for reason, final_dir in zip(
            signals["reason"],
            signals["final"],
        )
    ]

    block_counts = {}

    for key in (
        "HIGH_RISK",
        "CONFIDENCE_LOW",
        "AI_NEUTRAL",
        "EVENT_RISK",
        "QUANT_AI_CONFLICT",
        "OTHER",
    ):
        block_counts[key] = int(
            (
                signals["primary_block"]
                == key
            ).sum()
        )

    # FINAL actionable: BULLISH/BEARISH 발생 횟수
    final_direction_events = (
        final_bull
        + final_bear
    )

    # FINAL-HOLD 기준의 상태 변화:
    # NEUTRAL은 기존 포지션 상태를 바꾸지 않음.
    prev_actionable = "NEUTRAL"
    final_new_actions = 0
    final_repeats = 0

    for value in signals["final"].astype(str):

        current = norm_dir(value)

        if current not in (
            "BULLISH",
            "BEARISH",
        ):
            continue

        if current != prev_actionable:
            final_new_actions += 1
        else:
            final_repeats += 1

        prev_actionable = current

    filter_rate = (
        (
            total
            - final_direction_events
        )
        / total
        * 100.0
        if total
        else 0.0
    )

    return {
        "events":
            total,
        "final_bull":
            final_bull,
        "final_bear":
            final_bear,
        "final_neutral":
            final_neutral,
        "final_direction_events":
            final_direction_events,
        "final_actionable":
            final_new_actions,
        "final_action_repeats":
            final_repeats,
        "filter_rate_pct":
            filter_rate,
        "high_risk":
            high_risk,
        "confidence_lt_70":
            confidence_lt_70,
        "ai_neutral":
            ai_neutral,
        "quant_ai_conflict":
            quant_ai_conflict,
        "primary_block_counts":
            block_counts,
    }


def aggregate_equity(
    all_trades,
    initial_equity,
):
    """
    여러 거래일의 모든 완결 거래를 시간순으로 연결하여
    누적 복리 / trade-level MDD / 전체 PF / 승률을 계산한다.
    """

    if all_trades is None or all_trades.empty:
        return {
            "final_equity": initial_equity,
            "return_pct": 0.0,
            "mdd_pct": 0.0,
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "winrate_pct": 0.0,
            "gross_profit_pct": 0.0,
            "gross_loss_abs_pct": 0.0,
            "PF": 0.0,
        }

    df = all_trades.copy()

    # exit_time은 timezone-aware datetime일 수도 있고
    # 문자열일 수도 있으므로 안전하게 변환한다.
    df["__exit_sort"] = pd.to_datetime(
        df["exit_time"],
        errors="coerce",
    )

    df["__entry_sort"] = pd.to_datetime(
        df["entry_time"],
        errors="coerce",
    )

    df = (
        df
        .sort_values(
            ["__exit_sort", "__entry_sort"],
            na_position="last",
        )
        .reset_index(drop=True)
    )

    equity = float(initial_equity)
    peak = equity
    mdd = 0.0

    wins = 0
    losses = 0
    gross_profit = 0.0
    gross_loss_abs = 0.0

    for value in df["net_pct"].astype(float):

        equity *= (
            1.0
            + value / 100.0
        )

        peak = max(
            peak,
            equity,
        )

        if peak > 0:
            drawdown = (
                equity / peak
                - 1.0
            )
            mdd = min(
                mdd,
                drawdown,
            )

        if value > 0:
            wins += 1
            gross_profit += value

        elif value < 0:
            losses += 1
            gross_loss_abs += -value

    total_trades = len(df)

    pf = (
        gross_profit / gross_loss_abs
        if gross_loss_abs > 0
        else float("inf")
    )

    return {
        "final_equity": equity,
        "return_pct": (
            equity / initial_equity
            - 1.0
        ) * 100.0,
        "mdd_pct": mdd * 100.0,
        "trades": total_trades,
        "wins": wins,
        "losses": losses,
        "winrate_pct": (
            wins / total_trades * 100.0
            if total_trades
            else 0.0
        ),
        "gross_profit_pct": gross_profit,
        "gross_loss_abs_pct": gross_loss_abs,
        "PF": pf,
    }


def fmt_pf(value):
    try:
        value = float(value)
    except Exception:
        return "0.0000"

    if np.isfinite(value):
        return f"{value:.4f}"

    return "inf"


def print_day_summary(
    date_key,
    stats,
):
    q = stats["quant"]
    f = stats["final_hold"]
    fl = stats["final_flat"]

    total_events = int(
        stats["events"]
    )

    direction_events = int(
        stats.get(
            "final_direction_events",
            0,
        )
    )

    new_actions = int(
        stats.get(
            "final_actionable",
            0,
        )
    )

    repeats = int(
        stats.get(
            "final_action_repeats",
            0,
        )
    )

    filter_rate = (
        (
            total_events
            - direction_events
        )
        / total_events
        * 100.0
    )

    print(
        f"{date_key} | "
        f"events={total_events} | "
        f"FINAL dir={direction_events} | "
        f"action={new_actions} | "
        f"repeat={repeats} | "
        f"filter={filter_rate:.1f}% | "
        f"Q={q['return_pct']:+.3f}% "
        f"({q['trades']}t) | "
        f"FINAL={f['return_pct']:+.3f}% "
        f"({f['trades']}t) | "
        f"FLAT={fl['return_pct']:+.3f}% "
        f"({fl['trades']}t)"
    )


def main():

    args = parse_args()

    log_path = Path(
        args.server_log
    )

    data_dir = Path(
        args.data_dir
    )

    if not log_path.exists():
        raise FileNotFoundError(
            log_path
        )

    if not data_dir.exists():
        raise FileNotFoundError(
            data_dir
        )

    target_dates = parse_target_dates(
        args
    )

    signals = parse_ai_final_lines(
        log_path,
        target_dates=target_dates,
    )

    print("=" * 120)
    print("🚀 USA AI BRAIN MULTI-DAY BACKTEST")
    print("=" * 120)
    print(
        "신호 원본 = server.log [AI BRAIN]"
    )
    print(
        "Gemini 재호출 = 없음"
    )
    print(
        f"LOG  = {log_path}"
    )
    print(
        f"DATA = {data_dir}"
    )
    print(
        f"ROUNDTRIP COST = "
        f"{ROUND_TRIP_COST_PCT:.5f}%"
    )
    print("=" * 120)

    if signals.empty:
        print(
            "❌ 조건에 맞는 USA AI BRAIN "
            "FINAL 기록이 없습니다."
        )
        return

    available_dates = sorted(
        signals["time_ny"]
        .dt.strftime("%Y%m%d")
        .unique()
    )

    print(
        "발견된 AI BRAIN 거래일:",
        ", ".join(available_dates),
    )

    daily_rows = []
    all_q = []
    all_f = []
    all_fl = []
    all_signals = []

    for date_key in available_dates:

        day_sig = signals[
            signals["time_ny"]
            .dt.strftime("%Y%m%d")
            == date_key
        ].copy()

        try:
            soxl = load_bars(
                data_dir,
                "SOXL",
                date_key,
            )

            soxs = load_bars(
                data_dir,
                "SOXS",
                date_key,
            )

        except Exception as e:
            print(
                f"⚠️ {date_key}: "
                f"가격 데이터 없음 → 건너뜀 | {e}"
            )
            continue

        if len(soxl) < 10 or len(soxs) < 10:
            print(
                f"⚠️ {date_key}: "
                f"가격 데이터가 너무 적음 "
                f"SOXL={len(soxl)} "
                f"SOXS={len(soxs)} → 건너뜀"
            )
            continue

        q_trades = simulate_signal_stream(
            day_sig,
            soxl,
            soxs,
            "QUANT",
        )

        f_trades = simulate_signal_stream(
            day_sig,
            soxl,
            soxs,
            "FINAL_HOLD",
        )

        fl_trades = simulate_signal_stream(
            day_sig,
            soxl,
            soxs,
            "FINAL_FLAT",
        )

        q_sum = summarize_trade_list(
            q_trades,
            args.equity,
        )

        f_sum = summarize_trade_list(
            f_trades,
            args.equity,
        )

        fl_sum = summarize_trade_list(
            fl_trades,
            args.equity,
        )

        ev = event_statistics(
            day_sig
        )

        day_stats = {
            "date": date_key,
            "events":
                ev["events"],
            "filter_rate_pct":
                ev["filter_rate_pct"],
            "high_risk":
                ev["high_risk"],
            "confidence_lt_70":
                ev["confidence_lt_70"],
            "ai_neutral":
                ev["ai_neutral"],
            "quant_ai_conflict":
                ev["quant_ai_conflict"],
            "final_neutral":
                ev["final_neutral"],
            "final_actionable":
                ev["final_actionable"],
            "final_direction_events":
                ev["final_direction_events"],
            "final_action_repeats":
                ev["final_action_repeats"],
            "primary_block_counts":
                ev["primary_block_counts"],
            "quant":
                q_sum,
            "final_hold":
                f_sum,
            "final_flat":
                fl_sum,
        }

        daily_rows.append(
            day_stats
        )

        if not q_trades.empty:
            q_trades = q_trades.copy()
            q_trades["date"] = date_key
            all_q.append(q_trades)

        if not f_trades.empty:
            f_trades = f_trades.copy()
            f_trades["date"] = date_key
            all_f.append(f_trades)

        if not fl_trades.empty:
            fl_trades = fl_trades.copy()
            fl_trades["date"] = date_key
            all_fl.append(fl_trades)

        all_signals.append(
            day_sig
        )

    if not daily_rows:
        print(
            "❌ AI BRAIN 날짜와 "
            "SOXL/SOXS 가격 데이터가 겹치지 않습니다."
        )
        return

    print("\n" + "=" * 120)
    print("📅 DAILY COMPARISON")
    print("=" * 120)

    for item in daily_rows:
        print_day_summary(
            item["date"],
            item,
        )

    # ---------------------------------------------
    # 모든 날짜의 실제 거래를 합쳐서
    # trade-level 누적 복리 / MDD 계산
    # ---------------------------------------------
    combined_q = (
        pd.concat(
            all_q,
            ignore_index=True,
        )
        if all_q
        else pd.DataFrame()
    )

    combined_f = (
        pd.concat(
            all_f,
            ignore_index=True,
        )
        if all_f
        else pd.DataFrame()
    )

    combined_fl = (
        pd.concat(
            all_fl,
            ignore_index=True,
        )
        if all_fl
        else pd.DataFrame()
    )

    total_q = aggregate_equity(
        combined_q,
        args.equity,
    )

    total_f = aggregate_equity(
        combined_f,
        args.equity,
    )

    total_fl = aggregate_equity(
        combined_fl,
        args.equity,
    )

    total_events = sum(
        x["events"]
        for x in daily_rows
    )

    total_direction_events = sum(
        x.get(
            "final_direction_events",
            0,
        )
        for x in daily_rows
    )

    total_final_actions = sum(
        x.get(
            "final_actionable",
            0,
        )
        for x in daily_rows
    )

    total_final_repeats = sum(
        x.get(
            "final_action_repeats",
            0,
        )
        for x in daily_rows
    )

    total_high_risk = sum(
        x["high_risk"]
        for x in daily_rows
    )

    total_conf_lt_70 = sum(
        x["confidence_lt_70"]
        for x in daily_rows
    )

    total_ai_neutral = sum(
        x["ai_neutral"]
        for x in daily_rows
    )

    total_conflict = sum(
        x["quant_ai_conflict"]
        for x in daily_rows
    )

    block_total = {
        "HIGH_RISK": 0,
        "CONFIDENCE_LOW": 0,
        "AI_NEUTRAL": 0,
        "EVENT_RISK": 0,
        "QUANT_AI_CONFLICT": 0,
        "OTHER": 0,
    }

    for item in daily_rows:
        counts = item.get(
            "primary_block_counts",
            {},
        )

        for key in block_total:
            block_total[key] += int(
                counts.get(key, 0)
            )

    avg_filter = (
        (
            (
                total_events
                - total_direction_events
            )
            / total_events
            * 100.0
        )
        if total_events
        else 0.0
    )

    print("\n" + "=" * 120)
    print("📊 MULTI-DAY RESULT")
    print("=" * 120)

    print(
        f"{'QUANT-ONLY':22s} | "
        f"return={total_q['return_pct']:+8.4f}% | "
        f"MDD={total_q['mdd_pct']:+8.4f}% | "
        f"trades={total_q['trades']:3d} | "
        f"WR={total_q['winrate_pct']:6.2f}% | "
        f"PF={fmt_pf(total_q['PF'])}"
    )

    print(
        f"{'FINAL HOLD-ON-NEUTRAL':22s} | "
        f"return={total_f['return_pct']:+8.4f}% | "
        f"MDD={total_f['mdd_pct']:+8.4f}% | "
        f"trades={total_f['trades']:3d} | "
        f"WR={total_f['winrate_pct']:6.2f}% | "
        f"PF={fmt_pf(total_f['PF'])}"
    )

    print(
        f"{'FINAL FLAT-ON-NEUTRAL':22s} | "
        f"return={total_fl['return_pct']:+8.4f}% | "
        f"MDD={total_fl['mdd_pct']:+8.4f}% | "
        f"trades={total_fl['trades']:3d} | "
        f"WR={total_fl['winrate_pct']:6.2f}% | "
        f"PF={fmt_pf(total_fl['PF'])}"
    )

    print("\n" + "=" * 120)
    print("🧠 AI FILTER STATISTICS")
    print("=" * 120)

    print(
        f"AI BRAIN 이벤트       : "
        f"{total_events}"
    )

    print(
        f"FINAL 방향 이벤트     : "
        f"{total_direction_events}"
    )

    print(
        f"FINAL 신규 방향 전환  : "
        f"{total_final_actions}"
    )

    print(
        f"FINAL 기존 방향 반복  : "
        f"{total_final_repeats}"
    )

    print(
        f"필터링 비율           : "
        f"{avg_filter:.2f}%"
    )

    print(
        f"HIGH RISK             : "
        f"{total_high_risk}"
    )

    print(
        f"confidence < 70%      : "
        f"{total_conf_lt_70}"
    )

    print(
        f"AI NEUTRAL             : "
        f"{total_ai_neutral}"
    )

    print(
        f"Quant / AI 충돌        : "
        f"{total_conflict}"
    )

    print("\n" + "=" * 120)
    print("📌 핵심 비교")
    print("=" * 120)

    print(
        f"Quant-only 대비 FINAL 수익률 차이 : "
        f"{total_f['return_pct'] - total_q['return_pct']:+.4f}%p"
    )

    print(
        f"Quant-only 대비 FINAL MDD 차이     : "
        f"{total_f['mdd_pct'] - total_q['mdd_pct']:+.4f}%p"
    )

    print(
        f"Quant-only 거래수 → FINAL 거래수   : "
        f"{total_q['trades']} → {total_f['trades']}"
    )

    print("\n" + "=" * 120)
    print("🔎 FINAL FILTER BLOCK BREAKDOWN")
    print("=" * 120)

    print(
        f"HIGH RISK 차단       : "
        f"{block_total['HIGH_RISK']}"
    )

    print(
        f"Confidence < 70 차단 : "
        f"{block_total['CONFIDENCE_LOW']}"
    )

    print(
        f"AI NEUTRAL 차단      : "
        f"{block_total['AI_NEUTRAL']}"
    )

    print(
        f"EVENT RISK 차단      : "
        f"{block_total['EVENT_RISK']}"
    )

    print(
        f"Quant/AI 충돌 차단   : "
        f"{block_total['QUANT_AI_CONFLICT']}"
    )

    print(
        f"기타 차단            : "
        f"{block_total['OTHER']}"
    )

    print(
        f"Primary block 합계   : "
        f"{sum(block_total.values())}"
    )

    print(
        "※ Primary block은 FINAL=NEUTRAL 이벤트마다 "
        "주된 원인을 하나만 배정한 중복 없는 통계입니다."
    )

    print(
        "※ HIGH RISK / confidence / AI NEUTRAL은 "
        "raw 조건 통계이므로 서로 겹칠 수 있습니다."
    )

    print(
        "※ 실제 FINAL 방향 전환 수와 FINAL 방향 이벤트 수는 "
        "서로 다른 값입니다."
    )

    print(
        "※ FINAL-HOLD는 NEUTRAL에서 기존 포지션을 유지하는 "
        "가상 replay입니다."
    )

    print(
        "※ MULTI-DAY MDD/PF/수익률은 모든 날짜의 거래를 "
        "시간순으로 연결한 누적 계산입니다."
    )

    print(
        "※ filter 비율은 "
        "'FINAL 방향 이벤트가 아닌 이벤트 / 전체 AI 이벤트' 기준입니다."
    )

    print(
        "※ 같은 FINAL 방향이 반복되면 신규 action으로 세지 않습니다."
    )

    print(
        "※ 실제 체결 결과가 아니라 server.log의 판단을 "
        "가격 데이터에 연결한 replay입니다."
    )

    print("=" * 120)

    out_dir = data_dir.parent

    signal_out = (
        out_dir
        / "USA_AI_BRAIN_MULTI_DAY_SIGNALS.csv"
    )

    daily_out = (
        out_dir
        / "USA_AI_BRAIN_MULTI_DAY_DAILY.csv"
    )

    q_out = (
        out_dir
        / "USA_AI_BRAIN_MULTI_DAY_QUANT_TRADES.csv"
    )

    f_out = (
        out_dir
        / "USA_AI_BRAIN_MULTI_DAY_FINAL_HOLD_TRADES.csv"
    )

    fl_out = (
        out_dir
        / "USA_AI_BRAIN_MULTI_DAY_FINAL_FLAT_TRADES.csv"
    )

    all_signal_df = (
        pd.concat(
            all_signals,
            ignore_index=True,
        )
        if all_signals
        else pd.DataFrame(
            columns=SIGNAL_COLUMNS
        )
    )

    if not all_signal_df.empty:
        all_signal_df["primary_block"] = [
            classify_primary_block(
                reason=r,
                final_dir=f,
            )
            for r, f in zip(
                all_signal_df["reason"],
                all_signal_df["final"],
            )
        ]

    all_signal_df.to_csv(
        signal_out,
        index=False,
        encoding="utf-8-sig",
    )

    daily_export = []

    for item in daily_rows:

        row = {
            "date":
                item["date"],
            "events":
                item["events"],
            "filter_rate_pct":
                item["filter_rate_pct"],
            "high_risk":
                item["high_risk"],
            "confidence_lt_70":
                item["confidence_lt_70"],
            "ai_neutral":
                item["ai_neutral"],
            "quant_ai_conflict":
                item["quant_ai_conflict"],
            "final_neutral":
                item.get(
                    "final_neutral",
                    0,
                ),
            "final_actionable":
                item.get(
                    "final_actionable",
                    0,
                ),
            "final_direction_events":
                item.get(
                    "final_direction_events",
                    0,
                ),
            "final_action_repeats":
                item.get(
                    "final_action_repeats",
                    0,
                ),
        }

        for block_key, block_count in item.get(
            "primary_block_counts",
            {},
        ).items():
            row[
                f"block_{block_key.lower()}"
            ] = block_count

        for prefix in (
            "quant",
            "final_hold",
            "final_flat",
        ):
            s = item[prefix]

            row[
                f"{prefix}_return_pct"
            ] = s["return_pct"]

            row[
                f"{prefix}_mdd_pct"
            ] = s["mdd_pct"]

            row[
                f"{prefix}_trades"
            ] = s["trades"]

            row[
                f"{prefix}_winrate_pct"
            ] = s["winrate_pct"]

            row[
                f"{prefix}_PF"
            ] = (
                s["PF"]
                if np.isfinite(s["PF"])
                else np.nan
            )

        daily_export.append(row)

    pd.DataFrame(
        daily_export
    ).to_csv(
        daily_out,
        index=False,
        encoding="utf-8-sig",
    )

    if all_q:
        pd.concat(
            all_q,
            ignore_index=True,
        ).to_csv(
            q_out,
            index=False,
            encoding="utf-8-sig",
        )

    if all_f:
        pd.concat(
            all_f,
            ignore_index=True,
        ).to_csv(
            f_out,
            index=False,
            encoding="utf-8-sig",
        )

    if all_fl:
        pd.concat(
            all_fl,
            ignore_index=True,
        ).to_csv(
            fl_out,
            index=False,
            encoding="utf-8-sig",
        )

    print("\n✅ OUTPUT")
    print(signal_out)
    print(daily_out)
    print(q_out)
    print(f_out)
    print(fl_out)


if __name__ == "__main__":
    main()
