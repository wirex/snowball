#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA FINAL DECISION BACKTEST
===========================

목적:
- server.log에 기록된 실제 USA [AI BRAIN]의 FINAL 방향을 사용한다.
- Gemini를 다시 호출하지 않는다.
- KIS SOXL/SOXS 1분봉으로 실제 가상 손익을 계산한다.
- Quant-only vs FINAL-filtered 결과를 동시에 비교한다.

중요:
server.log 시간은 KST.
KIS CSV datetime은 이 프로젝트에서 ET로 해석한다.

FINAL 시점의 의미:
- FINAL=BULLISH  -> 신규/유지 방향 +1
- FINAL=BEARISH  -> 신규/유지 방향 -1
- FINAL=NEUTRAL  -> 신규 진입/반전 신호 없음
  (기존 포지션은 유지하는 "HOLD-ON-NEUTRAL" 방식)
- 반대 FINAL이 나오면 다음 1분봉 OPEN에서 반전

별도로 "FLAT-ON-NEUTRAL"도 계산한다.
이는 NEUTRAL에서 현금화하는 가정이며 실제 서버의 final_judge가
entry_allowed=False라는 사실과는 다르다. 따라서 참고용으로만 본다.

AI 정보는 log의 [AI BRAIN] 요약 라인에서 추출:
Quant / AI / confidence / Risk / Regime / FINAL / 판단

주의:
실제 서버가 9/18 당일 자동매매 OFF였으므로, 아래 결과는
"실제 체결 결과"가 아니라 "그날 기록된 FINAL 의사결정을
강제로 따랐을 경우의 가상 결과"다.
"""

import argparse
import re
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import numpy as np


NY = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

DATA_DIR = Path("/Users/wirex/src/trading/kis_csv_data")
DEFAULT_LOG = Path("/Users/wirex/src/trading/server.log")

ONE_WAY_COST_PCT = 0.25103
ROUND_TRIP_COST_PCT = ONE_WAY_COST_PCT * 2.0
INITIAL_EQUITY = 1_000_000.0


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--date", help="YYYYMMDD, 미국 거래일 기준")
    p.add_argument("--server-log", default=str(DEFAULT_LOG))
    p.add_argument("--equity", type=float, default=INITIAL_EQUITY)
    return p.parse_args()


def norm_dir(x):
    x = str(x or "").strip().upper()
    return x if x in ("BULLISH", "BEARISH", "NEUTRAL") else "NEUTRAL"


def parse_ai_final_lines(log_path: Path, target_date=None):
    """
    server.log의 AI BRAIN 요약 라인을 읽는다.

    server.log는 실제로 다음처럼 한 줄에 기록된다:
      [KST] 🧠 [AI BRAIN ...] | • 시장: USA |
      • Quant: BULLISH | • AI: NEUTRAL | 신뢰도 50% |
      • Risk: MEDIUM | Regime: SIDEWAYS | ... |
      • FINAL: NEUTRAL | • 판단: ...

    각 필드를 독립적으로 추출하여 버전 문자열이나 부가 텍스트
    때문에 전체 정규식이 실패하지 않도록 한다.
    """

    text = log_path.read_text(
        encoding="utf-8",
        errors="ignore",
    )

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

        if not ts_match or not q_match or not ai_match or not final_match:
            continue

        ts_kst = pd.Timestamp(
            datetime.strptime(
                ts_match.group(1),
                "%Y-%m-%d %H:%M:%S",
            )
        ).tz_localize(KST)

        ts_ny = ts_kst.tz_convert(NY)

        if target_date:
            if ts_ny.strftime("%Y%m%d") != target_date:
                continue

        rows.append({
            "time_kst": ts_kst,
            "time_ny": ts_ny,
            "quant": norm_dir(q_match.group(1)),
            "ai": norm_dir(ai_match.group(1)),
            "confidence": int(
                conf_match.group(1)
            ) if conf_match else 0,
            "risk": (
                str(risk_match.group(1)).upper()
                if risk_match else "UNKNOWN"
            ),
            "regime": (
                str(regime_match.group(1)).upper()
                if regime_match else "UNKNOWN"
            ),
            "final": norm_dir(final_match.group(1)),
            "reason": (
                (reason_match.group(1) or "").strip()
                if reason_match else ""
            ),
        })

    if not rows:
        return pd.DataFrame(
            columns=[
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


def load_bars(ticker, date_yyyymmdd):
    path = DATA_DIR / f"USA_{ticker}_{date_yyyymmdd}.csv"

    if not path.exists():
        raise FileNotFoundError(path)

    df = pd.read_csv(path)

    required = ["datetime", "open", "high", "low", "close"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{path}: missing {missing}")

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce",
    )

    # KIS CSV naive timestamp -> ET
    df["time_ny"] = df["datetime"].dt.tz_localize(NY)

    for c in ["open", "high", "low", "close"]:
        df[c] = pd.to_numeric(
            df[c],
            errors="coerce",
        )

    df = df.dropna(
        subset=["time_ny", "open", "high", "low", "close"]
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

    # NY regular session only
    t = df["time_ny"].dt.time

    df = df[
        (t >= datetime(2000, 1, 1, 9, 30).time())
        & (t <= datetime(2000, 1, 1, 15, 59).time())
    ].reset_index(drop=True)

    return df


def next_open(df, ts):
    x = df[df["time_ny"] > ts]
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


def apply_trade_return(direction, entry, exit):
    gross_pct = (
        (exit - entry) / entry * direction * 100.0
    )
    net_pct = gross_pct - ROUND_TRIP_COST_PCT
    return gross_pct, net_pct


def simulate(signals, soxl, soxs, flat_on_neutral=False):
    """
    FINAL direction sequence를 가격에 연결한다.

    HOLD-ON-NEUTRAL:
        FINAL=NEUTRAL이면 기존 포지션 유지

    FLAT-ON-NEUTRAL:
        FINAL=NEUTRAL이면 다음 1분봉 OPEN 청산
    """

    trades = []

    position = 0
    entry_px = None
    entry_time = None
    entry_symbol = None

    for _, sig in signals.iterrows():

        final_dir = norm_dir(sig["final"])
        ts = sig["time_ny"]

        # -----------------------------------------
        # NEUTRAL
        # -----------------------------------------
        if final_dir == "NEUTRAL":

            if (
                flat_on_neutral
                and position != 0
                and entry_px is not None
            ):
                src = soxl if position == 1 else soxs
                bar = next_open(src, ts)

                if bar is not None:
                    exit_px = float(bar["open"])
                    exit_time = bar["time_ny"]

                    gross, net = apply_trade_return(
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
                        "gross_pct": gross,
                        "net_pct": net,
                        "reason": "FINAL_NEUTRAL",
                    })

                    position = 0
                    entry_px = None
                    entry_time = None
                    entry_symbol = None

            continue

        desired = (
            1 if final_dir == "BULLISH" else -1
        )

        # -----------------------------------------
        # Flat -> enter
        # -----------------------------------------
        if position == 0:

            src = soxl if desired == 1 else soxs
            bar = next_open(src, ts)

            if bar is None:
                continue

            position = desired
            entry_px = float(bar["open"])
            entry_time = bar["time_ny"]
            entry_symbol = (
                "SOXL" if desired == 1 else "SOXS"
            )

            continue

        # -----------------------------------------
        # Same direction -> hold
        # -----------------------------------------
        if desired == position:
            continue

        # -----------------------------------------
        # Opposite direction -> reverse
        # -----------------------------------------
        old_src = soxl if position == 1 else soxs
        exit_bar = next_open(old_src, ts)

        if exit_bar is None:
            continue

        exit_px = float(exit_bar["open"])
        exit_time = exit_bar["time_ny"]

        gross, net = apply_trade_return(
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
            "gross_pct": gross,
            "net_pct": net,
            "reason": "FINAL_FLIP",
        })

        new_src = soxl if desired == 1 else soxs
        new_bar = next_open(new_src, ts)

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
            "SOXL" if desired == 1 else "SOXS"
        )

    # -----------------------------------------
    # Final day forced close at 15:45 ET
    # -----------------------------------------
    if position != 0 and entry_px is not None:

        src = soxl if position == 1 else soxs
        bar = close_1545(src)

        if bar is not None:
            exit_px = float(bar["close"])
            exit_time = bar["time_ny"]

            gross, net = apply_trade_return(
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
                "gross_pct": gross,
                "net_pct": net,
                "reason": "MARKET_CLOSE",
            })

    return pd.DataFrame(trades)


def summarize(trades, initial):
    if trades.empty:
        return {
            "final_equity": initial,
            "return_pct": 0.0,
            "mdd_pct": 0.0,
            "trades": 0,
            "winrate_pct": 0.0,
            "PF": 0.0,
        }

    equity = float(initial)
    peak = equity
    mdd = 0.0

    for x in trades["net_pct"].astype(float):
        equity *= 1.0 + x / 100.0
        peak = max(peak, equity)

        if peak > 0:
            mdd = min(
                mdd,
                equity / peak - 1.0,
            )

    wins = int(
        (trades["net_pct"] > 0).sum()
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

    pf = gp / gl if gl > 0 else float("inf")

    return {
        "final_equity": equity,
        "return_pct": (
            equity / initial - 1.0
        ) * 100.0,
        "mdd_pct": mdd * 100.0,
        "trades": len(trades),
        "winrate_pct": wins / len(trades) * 100.0,
        "PF": pf,
    }


def print_signal_table(signals):
    print("\n[ACTUAL FINAL DECISIONS]")
    print("-" * 120)

    if signals.empty:
        print("없음")
        return

    cols = [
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

    for _, r in signals.iterrows():
        print(
            f"{r['time_kst']} | "
            f"ET={r['time_ny'].strftime('%H:%M:%S')} | "
            f"Q={r['quant']:8s} | "
            f"AI={r['ai']:8s} {r['confidence']:3d}% | "
            f"RISK={r['risk']:6s} | "
            f"REG={r['regime']:13s} | "
            f"FINAL={r['final']:8s} | "
            f"{r['reason'][:70]}"
        )


def main():

    args = parse_args()
    log_path = Path(args.server_log)

    if not log_path.exists():
        raise FileNotFoundError(log_path)

    signals = parse_ai_final_lines(
        log_path,
        args.date,
    )

    print("=" * 120)
    print("🚀 USA FINAL DECISION BACKTEST")
    print("=" * 120)
    print("신호 원본 = server.log [AI BRAIN] FINAL")
    print("Gemini 재호출 = 없음")
    print(f"LOG = {log_path}")
    print(f"DATA = {DATA_DIR}")
    print(f"ROUNDTRIP COST = {ROUND_TRIP_COST_PCT:.5f}%")
    print("=" * 120)

    if signals.empty:
        print("❌ AI BRAIN USA FINAL 데이터가 없습니다.")
        return

    dates = sorted(
        signals["time_ny"]
        .dt.strftime("%Y%m%d")
        .unique()
    )

    all_hold = []
    all_flat = []
    all_signal_rows = []

    for date in dates:

        try:
            soxl = load_bars("SOXL", date)
            soxs = load_bars("SOXS", date)
        except Exception as e:
            print(f"⚠️ {date} 가격 데이터 없음: {e}")
            continue

        day_sig = signals[
            signals["time_ny"].dt.strftime("%Y%m%d")
            == date
        ].copy()

        if day_sig.empty:
            continue

        print(
            f"\n📅 {date} | "
            f"FINAL events={len(day_sig)} | "
            f"SOXL={len(soxl)} | SOXS={len(soxs)}"
        )

        print_signal_table(day_sig)

        hold = simulate(
            day_sig,
            soxl,
            soxs,
            flat_on_neutral=False,
        )

        flat = simulate(
            day_sig,
            soxl,
            soxs,
            flat_on_neutral=True,
        )

        if not hold.empty:
            hold["date"] = date
            all_hold.append(hold)

        if not flat.empty:
            flat["date"] = date
            all_flat.append(flat)

        all_signal_rows.append(day_sig)

    if all_signal_rows:
        final_signals = pd.concat(
            all_signal_rows,
            ignore_index=True,
        )
    else:
        final_signals = signals.iloc[0:0].copy()

    hold_trades = (
        pd.concat(all_hold, ignore_index=True)
        if all_hold else pd.DataFrame()
    )

    flat_trades = (
        pd.concat(all_flat, ignore_index=True)
        if all_flat else pd.DataFrame()
    )

    hold_s = summarize(
        hold_trades,
        args.equity,
    )

    flat_s = summarize(
        flat_trades,
        args.equity,
    )

    print("\n" + "=" * 120)
    print("📊 FINAL-BASED RESULT")
    print("=" * 120)

    def row(name, s):
        pf = (
            f"{s['PF']:.4f}"
            if np.isfinite(s["PF"])
            else "inf"
        )

        print(
            f"{name:22s} | "
            f"return={s['return_pct']:+8.4f}% | "
            f"MDD={s['mdd_pct']:+8.4f}% | "
            f"trades={s['trades']:3d} | "
            f"WR={s['winrate_pct']:6.2f}% | "
            f"PF={pf}"
        )

    row(
        "FINAL HOLD-ON-NEUTRAL",
        hold_s,
    )

    row(
        "FINAL FLAT-ON-NEUTRAL",
        flat_s,
    )

    print("\n" + "=" * 120)
    print("📌 해석")
    print("=" * 120)
    print(
        "FINAL HOLD-ON-NEUTRAL = "
        "NEUTRAL에서 기존 포지션 유지, 반대 FINAL에서만 반전"
    )
    print(
        "FINAL FLAT-ON-NEUTRAL = "
        "NEUTRAL에서 다음 1분봉 OPEN 청산"
    )
    print(
        "※ 실제 9/18 서버는 자동매매 OFF였으므로 "
        "실제 체결 기록이 아니라 의사결정 replay입니다."
    )
    print("=" * 120)

    out_dir = Path("/Users/wirex/src/trading")

    final_signals.to_csv(
        out_dir / "USA_FINAL_DECISION_SIGNALS.csv",
        index=False,
        encoding="utf-8-sig",
    )

    if not hold_trades.empty:
        hold_trades.to_csv(
            out_dir / "USA_FINAL_DECISION_HOLD_TRADES.csv",
            index=False,
            encoding="utf-8-sig",
        )

    if not flat_trades.empty:
        flat_trades.to_csv(
            out_dir / "USA_FINAL_DECISION_FLAT_TRADES.csv",
            index=False,
            encoding="utf-8-sig",
        )

    print("\n✅ OUTPUT")
    print(
        out_dir
        / "USA_FINAL_DECISION_SIGNALS.csv"
    )
    print(
        out_dir
        / "USA_FINAL_DECISION_HOLD_TRADES.csv"
    )
    print(
        out_dir
        / "USA_FINAL_DECISION_FLAT_TRADES.csv"
    )


if __name__ == "__main__":
    main()
