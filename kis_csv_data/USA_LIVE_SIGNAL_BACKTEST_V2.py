#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA LIVE SIGNAL BACKTEST
=========================

목적
----
현재 실시간 서버의 [QUANT] 전환 신호를 "정답 신호"로 사용하고,\nserver.log 시각은 KST로 읽은 뒤 ET로 변환한다.
KIS 과거 1분봉으로 가상 매매 손익을 계산한다.

중요
----
과거 KIS 1분봉으로 서버가 실시간으로 약 12초 간격 현재가를 샘플링해
자체 생성했던 1분 OHLC를 완전히 복원할 수 없으므로,
이번 엔진은 Supertrend를 재계산하여 live signal을 재현하려 하지 않는다.

대신:
    server.log
        ↓
    실제 [QUANT] BULLISH / BEARISH 전환
        ↓
    KIS SOXL/SOXS 1분봉
        ↓
    신호 시각 다음 1분봉 OPEN 진입
        ↓
    반대 방향 [QUANT] 전환 시 다음 1분봉 OPEN 청산
    또는 15:45 ET MARKET_CLOSE
        ↓
    비용 적용

이 방식으로:
1) 실제 서버가 낸 신호를 가격 데이터와 연결
2) 9/18 실제 서버 신호의 가상 손익 검증
3) 이후 날짜별 log를 계속 추가하면 OOS 검증 가능

AI FINAL은 사용하지 않는다.
"""

import argparse
import re
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import numpy as np


NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

DATA_DIR = Path("/Users/wirex/src/trading/kis_csv_data")
DEFAULT_LOG = Path("/Users/wirex/src/trading/server.log")

# 실제 KIS 왕복 비용 0.50206% = one-way 0.25103%
ONE_WAY_COST_PCT = 0.25103

# 서버의 장마감 청산 시각
MARKET_CLOSE_HOUR = 15
MARKET_CLOSE_MINUTE = 45

INITIAL_EQUITY = 1_000_000.0


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--date",
        help="YYYYMMDD. 생략하면 log 전체에서 자동 처리",
    )
    p.add_argument(
        "--server-log",
        default=str(DEFAULT_LOG),
    )
    p.add_argument(
        "--equity",
        type=float,
        default=INITIAL_EQUITY,
    )
    return p.parse_args()


def parse_live_quant_transitions(log_path: Path, target_date=None):
    """
    server.log에서:
        [QUANT] X -> Y
    전환만 추출한다.

    Gemini 처리 완료 시각인
        [매매신호 1회]
    를 사용하지 않는다.
    """
    text = log_path.read_text(encoding="utf-8", errors="ignore")

    pattern = re.compile(
        r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]"
        r".*?\[QUANT\]\s+"
        r"(NEUTRAL|BULLISH|BEARISH)"
        r"\s*→\s*"
        r"(NEUTRAL|BULLISH|BEARISH)"
        r".*?\bmode=USA\b"
    )

    rows = []

    for m in pattern.finditer(text):
        # server.log timestamp는 서버 로컬시간(KST)이다.
        # 반드시 KST로 해석한 뒤 America/New_York으로 변환한다.
        ts_kst = pd.Timestamp(
            datetime.strptime(
                m.group(1),
                "%Y-%m-%d %H:%M:%S",
            )
        ).tz_localize("Asia/Seoul")

        ts = ts_kst.tz_convert(NY)

        old = m.group(2)
        new = m.group(3)

        if target_date:
            # target_date는 미국 거래일(ET 기준)
            d = ts.strftime("%Y%m%d")
            if d != target_date:
                continue

        # 실제 방향 전환만 사용
        if new not in ("BULLISH", "BEARISH"):
            continue

        if old == new:
            continue

        rows.append({
            "signal_time_kst": ts_kst,
            "signal_time_ny": ts,
            "old_direction": old,
            "new_direction": new,
        })

    if not rows:
        return pd.DataFrame(
            columns=[
                "signal_time_kst",
                "signal_time_ny",
                "old_direction",
                "new_direction",
            ]
        )

    df = (
        pd.DataFrame(rows)
        .drop_duplicates(
            subset=[
                "signal_time_ny",
                "old_direction",
                "new_direction",
            ]
        )
        .sort_values("signal_time_ny")
        .reset_index(drop=True)
    )

    return df


def load_day_bars(ticker, date_yyyymmdd):
    path = DATA_DIR / f"USA_{ticker}_{date_yyyymmdd}.csv"

    if not path.exists():
        raise FileNotFoundError(str(path))

    df = pd.read_csv(path)

    if "datetime" not in df.columns:
        raise ValueError(f"{path}: datetime 컬럼 없음")

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce",
    )

    # KIS CSV의 naive timestamp는 ET로 해석
    df["time_ny"] = (
        df["datetime"]
        .dt.tz_localize(NY)
    )

    for c in ["open", "high", "low", "close"]:
        if c not in df.columns:
            raise ValueError(f"{path}: {c} 컬럼 없음")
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
            == date_yyyymmdd
        ]
        .sort_values("time_ny")
        .drop_duplicates("time_ny")
        .reset_index(drop=True)
    )

    # 정규장만
    t = df["time_ny"].dt.time

    df = df[
        (t >= datetime(2000,1,1,9,30).time()) &
        (t <= datetime(2000,1,1,15,59).time())
    ].reset_index(drop=True)

    return df


def next_bar_open(df, ts):
    """
    signal_time 이후 최초 1분봉 OPEN.
    """
    x = df[df["time_ny"] > ts]

    if x.empty:
        return None

    return x.iloc[0]


def exact_or_next_bar(df, ts):
    """
    해당 시각의 1분봉이 있으면 그 봉,
    없으면 다음 봉.
    """
    x = df[df["time_ny"] >= ts]

    if x.empty:
        return None

    return x.iloc[0]


def close_price_at_1545(df):
    """
    서버의 15:45 ET 강제청산에 맞춰
    15:45 1분봉 CLOSE를 사용한다.
    """
    x = df[
        (df["time_ny"].dt.hour == 15) &
        (df["time_ny"].dt.minute == 45)
    ]

    if x.empty:
        # 혹시 15:45가 없으면 마지막 15:xx
        x = df[
            (df["time_ny"].dt.hour == 15) &
            (df["time_ny"].dt.minute >= 45)
        ]

    if x.empty:
        return None

    return x.iloc[0]


def trade_return(direction, entry_px, exit_px):
    """
    direction:
      +1 = SOXL
      -1 = SOXS

    비용:
      진입 1회 + 청산 1회
      = 0.50206%
    """
    gross = (
        (exit_px - entry_px)
        / entry_px
        * direction
    )

    net = gross - (
        2.0 * ONE_WAY_COST_PCT / 100.0
    )

    return gross * 100.0, net * 100.0


def process_day(
    signals,
    soxl,
    soxs,
):
    """
    실제 live Quant 전환 sequence를 사용해서
    다음 OPEN 체결 기준으로 가상매매.
    """

    trades = []

    position = 0
    entry_px = None
    entry_time = None
    entry_symbol = None

    for _, sig in signals.iterrows():

        direction_text = sig["new_direction"]
        signal_time = sig["signal_time_ny"]

        desired = (
            1
            if direction_text == "BULLISH"
            else -1
        )

        # 최초 진입
        if position == 0:

            src = (
                soxl
                if desired == 1
                else soxs
            )

            bar = next_bar_open(
                src,
                signal_time,
            )

            if bar is None:
                continue

            position = desired
            entry_px = float(bar["open"])
            entry_time = bar["time_ny"]
            entry_symbol = (
                "SOXL"
                if desired == 1
                else "SOXS"
            )

            continue

        # 같은 방향은 무시
        if desired == position:
            continue

        # 반대방향 전환:
        # 기존 포지션 다음 1분봉 OPEN 청산
        old_src = (
            soxl
            if position == 1
            else soxs
        )

        exit_bar = next_bar_open(
            old_src,
            signal_time,
        )

        if exit_bar is None:
            continue

        exit_px = float(exit_bar["open"])
        exit_time = exit_bar["time_ny"]

        gross_pct, net_pct = trade_return(
            position,
            entry_px,
            exit_px,
        )

        trades.append({
            "entry_time": entry_time,
            "exit_time": exit_time,
            "entry_symbol": entry_symbol,
            "direction": position,
            "entry": entry_px,
            "exit": exit_px,
            "gross_pct": gross_pct,
            "net_pct": net_pct,
            "reason": "QUANT_FLIP",
        })

        # 새 방향으로 즉시 전환 진입
        new_src = (
            soxl
            if desired == 1
            else soxs
        )

        new_bar = next_bar_open(
            new_src,
            signal_time,
        )

        if new_bar is None:
            position = 0
            entry_px = None
            entry_time = None
            entry_symbol = None
            continue

        position = desired
        entry_px = float(new_bar["open"])
        entry_time = new_bar["time_ny"]
        entry_symbol = (
            "SOXL"
            if desired == 1
            else "SOXS"
        )

    # 정규장 15:45 강제 청산
    if position != 0 and entry_px is not None:

        src = (
            soxl
            if position == 1
            else soxs
        )

        exit_bar = close_price_at_1545(src)

        if exit_bar is not None:

            exit_px = float(exit_bar["close"])
            exit_time = exit_bar["time_ny"]

            gross_pct, net_pct = trade_return(
                position,
                entry_px,
                exit_px,
            )

            trades.append({
                "entry_time": entry_time,
                "exit_time": exit_time,
                "entry_symbol": entry_symbol,
                "direction": position,
                "entry": entry_px,
                "exit": exit_px,
                "gross_pct": gross_pct,
                "net_pct": net_pct,
                "reason": "MARKET_CLOSE",
            })

    return pd.DataFrame(trades)


def main():
    args = parse_args()

    log_path = Path(args.server_log)

    if not log_path.exists():
        raise FileNotFoundError(
            f"server.log 없음: {log_path}"
        )

    target = args.date

    signals = parse_live_quant_transitions(
        log_path,
        target,
    )

    print("=" * 110)
    print("🚀 USA LIVE SIGNAL BACKTEST")
    print("=" * 110)
    print("정답 신호 = server.log [QUANT] USA")
    print(f"LOG      = {log_path}")
    print(f"DATA_DIR = {DATA_DIR}")
    print(f"COST     = roundtrip {2*ONE_WAY_COST_PCT:.5f}%")
    print("=" * 110)

    if signals.empty:
        print("❌ USA QUANT 전환 신호가 없습니다.")
        return

    signals["date"] = (
        signals["signal_time_ny"]
        .dt.strftime("%Y%m%d")
    )

    all_trades = []

    for date, day_sig in signals.groupby("date"):

        try:
            soxl = load_day_bars(
                "SOXL",
                date,
            )

            soxs = load_day_bars(
                "SOXS",
                date,
            )

        except Exception as e:
            print(f"⚠️ {date} 데이터 없음: {e}")
            continue

        print(
            f"\n📅 {date} | "
            f"QUANT transitions={len(day_sig)} | "
            f"SOXL={len(soxl)} | SOXS={len(soxs)}"
        )

        for _, r in day_sig.iterrows():
            print(
                f"  KST={r['signal_time_kst']} | "
                f"ET={r['signal_time_ny']} | "
                f"{r['old_direction']} → "
                f"{r['new_direction']}"
            )

        td = process_day(
            day_sig,
            soxl,
            soxs,
        )

        if not td.empty:
            td["date"] = date
            all_trades.append(td)

    if not all_trades:
        print("\n❌ 가상 거래 없음")
        return

    trades = pd.concat(
        all_trades,
        ignore_index=True,
    )

    trades = trades.sort_values(
        "entry_time"
    ).reset_index(drop=True)

    equity = float(args.equity)
    peak = equity
    mdd = 0.0

    equity_values = []

    for _, t in trades.iterrows():
        equity *= (
            1.0 + float(t["net_pct"]) / 100.0
        )

        peak = max(
            peak,
            equity,
        )

        if peak > 0:
            dd = equity / peak - 1.0
            mdd = min(
                mdd,
                dd,
            )

        equity_values.append(equity)

    wins = (
        trades["net_pct"] > 0
    ).sum()

    total = len(trades)

    gross_profit = trades.loc[
        trades["net_pct"] > 0,
        "net_pct",
    ].sum()

    gross_loss = -trades.loc[
        trades["net_pct"] < 0,
        "net_pct",
    ].sum()

    pf = (
        gross_profit / gross_loss
        if gross_loss > 0
        else float("inf")
    )

    total_return = (
        equity / float(args.equity)
        - 1.0
    ) * 100.0

    print("\n" + "=" * 110)
    print("📈 RESULT")
    print("=" * 110)
    print(f"initial equity = {args.equity:,.2f}")
    print(f"final equity   = {equity:,.2f}")
    print(f"return         = {total_return:+.4f}%")
    print(f"MDD            = {mdd*100:+.4f}%")
    print(f"trades         = {total}")
    print(f"winrate        = {wins/total*100:.2f}%")
    print(f"PF             = {pf:.4f}")
    print("=" * 110)

    print("\n[TRADE LOG]")
    print(
        trades[
            [
                "entry_time",
                "exit_time",
                "entry_symbol",
                "direction",
                "entry",
                "exit",
                "gross_pct",
                "net_pct",
                "reason",
            ]
        ].to_string(index=False)
    )

    out_dir = Path("/Users/wirex/src/trading")

    signals_out = (
        out_dir
        / "USA_LIVE_SIGNAL_BACKTEST_SIGNALS.csv"
    )
    trades_out = (
        out_dir
        / "USA_LIVE_SIGNAL_BACKTEST_TRADES.csv"
    )

    signals.to_csv(
        signals_out,
        index=False,
        encoding="utf-8-sig",
    )

    trades.to_csv(
        trades_out,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n✅ OUTPUT")
    print(signals_out)
    print(trades_out)


if __name__ == "__main__":
    main()
