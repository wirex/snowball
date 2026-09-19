#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 LOSS DIAGNOSTIC - KIS REALISTIC COST
============================================
현재 USA G1 전략의 OOS 거래로그를 이용해 '왜 9월에 깨지는가?'를 진단한다.

기본 입력:
  USA_G1_FLIPCONF_ALL_OOS_TRADES_KIS.csv

기본 분석:
  1) 2026-09 손실 거래 전체
  2) LONG(SOXL) / SHORT(SOXS) 비교
  3) ET 시간대별 성과
  4) 보유시간별 성과
  5) ATR STOP / MARKET CLOSE 비교
  6) flip 직후 진입시간별 성과
  7) Context 3/4 진입 당시 실제 context score / agree_count를 원본 signal과 매칭
  8) confirm_bars=0 기준과 전체 confirm 비교

주의:
  - 거래로그에 없는 값은 원본 5분봉 signal을 entry_time으로 AS-OF/정확 매칭해 복원한다.
  - 이 파일은 전략 파라미터를 최적화하지 않고, 손실 구조를 진단하기 위한 것이다.
"""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd

from usa_g1_flip_window_sweep_KIS_FIXED4 import (
    prepare,
    build_signals,
    add_flip_info,
)

DEFAULT_CSV = Path("USA_G1_FLIPCONF_ALL_OOS_TRADES_KIS.csv")


def pct_sum(s):
    return float(pd.to_numeric(s, errors="coerce").sum()) if len(s) else 0.0


def pf(s):
    s = pd.to_numeric(s, errors="coerce").dropna()
    gp = s[s > 0].sum()
    gl = -s[s < 0].sum()
    if gl == 0:
        return float("inf") if gp > 0 else 0.0
    return float(gp / gl)


def summary(df, label):
    if df.empty:
        print(f"\n[{label}] 거래 없음")
        return
    ret = pd.to_numeric(df["return_pct"], errors="coerce")
    gross = pd.to_numeric(df.get("gross_return_pct"), errors="coerce")
    wins = ret[ret > 0]
    print(f"\n[{label}]")
    print(f"거래={len(df)} | 승률={(ret > 0).mean()*100:.2f}% | PF={pf(ret):.3f} | "
          f"평균순={ret.mean():.3f}% | 총순={ret.sum():.3f}%")
    if gross.notna().any():
        print(f"평균총={gross.mean():.3f}% | 총총={gross.sum():.3f}% | "
              f"최악={ret.min():.3f}% | 최고={ret.max():.3f}%")


def grouped_report(df, key, label, sort_index=False):
    if df.empty:
        return
    g = df.groupby(key, dropna=False).agg(
        trades=("return_pct", "size"),
        winrate_pct=("return_pct", lambda s: (s > 0).mean() * 100),
        avg_net_pct=("return_pct", "mean"),
        sum_net_pct=("return_pct", "sum"),
        avg_gross_pct=("gross_return_pct", "mean"),
    )
    g["PF"] = df.groupby(key, dropna=False)["return_pct"].apply(pf).values
    if sort_index:
        g = g.sort_index()
    else:
        g = g.sort_values("sum_net_pct")
    print(f"\n[{label}]")
    print(g.to_string())
    return g


def normalize_dt(s):
    return pd.to_datetime(s, utc=True, errors="coerce")


def load_trades(path):
    x = pd.read_csv(path)
    if "entry_time" not in x.columns:
        raise ValueError("entry_time 컬럼이 없습니다.")
    x["entry_time"] = normalize_dt(x["entry_time"])
    if "exit_time" in x.columns:
        x["exit_time"] = normalize_dt(x["exit_time"])
    for c in ["return_pct", "gross_return_pct", "hold_bars", "minutes_since_flip_entry",
              "confirm_bars", "direction", "entry", "entry_atr", "stop_price"]:
        if c in x.columns:
            x[c] = pd.to_numeric(x[c], errors="coerce")
    x["time_ny"] = x["entry_time"].dt.tz_convert("America/New_York")
    x["date_ny"] = x["time_ny"].dt.date
    x["month"] = x["time_ny"].dt.strftime("%Y-%m")
    x["hour_et"] = x["time_ny"].dt.hour
    x["minute_et"] = x["time_ny"].dt.minute
    x["time_bucket"] = x["hour_et"].astype(str).str.zfill(2) + ":" + (x["minute_et"] // 30 * 30).astype(int).astype(str).str.zfill(2)
    x["side"] = np.where(x["direction"] > 0, "LONG / SOXL", "SHORT / SOXS")
    x["hold_min"] = x["hold_bars"] * 5
    x["hold_bucket"] = pd.cut(
        x["hold_min"],
        bins=[-np.inf, 15, 30, 60, 120, 240, 480, np.inf],
        labels=["0-15m", "16-30m", "31-60m", "61-120m", "121-240m", "241-480m", "480m+"],
    )
    x["flip_entry_bucket"] = pd.cut(
        x["minutes_since_flip_entry"],
        bins=[-np.inf, 10, 20, 30, 40, 50, np.inf],
        labels=["<=10m", "11-20m", "21-30m", "31-40m", "41-50m", "50m+"],
    )
    return x


def add_signal_features(trades):
    print("\n[signal 복원] 원본 5분봉 signal을 준비합니다...")
    z = add_flip_info(build_signals(prepare())).copy()
    z["dt"] = pd.to_datetime(z["dt"], utc=True)
    cols = [
        "dt", "st_prev", "context_strength_pct", "context_agree_count",
        "nq_ret15", "soxx_ret15", "nvda_ret15", "mu_ret15",
        "nq_prev", "soxx_prev", "nvda_prev", "mu_prev",
        "regime_id", "minutes_since_flip",
    ]
    cols = [c for c in cols if c in z.columns]
    sig = z[cols].sort_values("dt").drop_duplicates("dt")

    # Entry는 정확히 master row 시가에서 일어나므로 exact match를 우선한다.
    out = trades.merge(sig, left_on="entry_time", right_on="dt", how="left")
    out = out.drop(columns=["dt"], errors="ignore")

    miss = out["context_strength_pct"].isna().sum() if "context_strength_pct" in out.columns else len(out)
    print(f"signal 매칭 누락 = {miss}/{len(out)}")
    return out


def print_detail(df, n=30):
    if df.empty:
        return
    cols = [
        "entry_time", "side", "entry", "exit", "return_pct", "gross_return_pct",
        "reason", "hold_min", "minutes_since_flip_entry", "entry_atr", "stop_price",
        "context_strength_pct", "context_agree_count",
        "nq_ret15", "soxx_ret15", "nvda_ret15", "mu_ret15",
    ]
    cols = [c for c in cols if c in df.columns]
    y = df.sort_values("return_pct").head(n)
    print(y[cols].to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV,
                    help="OOS trade CSV path")
    ap.add_argument("--month", default="2026-09",
                    help="분석 월, 기본 2026-09")
    ap.add_argument("--confirm", type=int, default=0,
                    help="기본 분석 confirm_bars, 기본 0")
    ap.add_argument("--no-signal", action="store_true",
                    help="원본 signal 복원 생략")
    args = ap.parse_args()

    print("=" * 120)
    print("🔎 USA G1 LOSS DIAGNOSTIC - KIS REALISTIC COST")
    print("=" * 120)
    print(f"입력 = {args.csv.resolve()}")

    if not args.csv.exists():
        raise FileNotFoundError(
            f"파일이 없습니다: {args.csv.resolve()}\n"
            "usa_g1_flip_confirmation_sweep_KIS_FIXED4.py를 먼저 실행한 뒤 다시 실행하세요."
        )

    t = load_trades(args.csv)
    print(f"전체 OOS trade rows = {len(t):,}")
    print(f"confirm_bars = {sorted(t['confirm_bars'].dropna().unique().tolist()) if 'confirm_bars' in t else 'N/A'}")

    base = t[t["confirm_bars"].eq(args.confirm)].copy() if "confirm_bars" in t.columns else t.copy()
    if base.empty:
        raise ValueError(f"confirm_bars={args.confirm} 거래가 없습니다.")

    summary(base, f"BASE confirm={args.confirm}")

    sep = base[base["month"].eq(args.month)].copy()
    summary(sep, f"{args.month} 전체")

    print("\n" + "-" * 120)
    print(f"1) {args.month} 최악 거래")
    print_detail(sep, n=50)

    grouped_report(sep, "side", "2) LONG / SHORT")
    grouped_report(sep, "reason", "3) 청산 사유")
    grouped_report(sep, "time_bucket", "4) 진입 시간대 (ET, 30분)", sort_index=True)
    grouped_report(sep, "hold_bucket", "5) 보유시간")
    grouped_report(sep, "flip_entry_bucket", "6) Flip 이후 진입 시점")

    # 날짜별로 특정 날짜에 손실이 몰리는지 확인
    grouped_report(sep, "date_ny", "7) 날짜별", sort_index=True)

    if not args.no_signal:
        with_sig = add_signal_features(base)
        sep = with_sig[with_sig["month"].eq(args.month)].copy()

        print("\n" + "-" * 120)
        grouped_report(sep, "context_agree_count", "8) Context agree count")

        # 점수 구간은 표본 확인용이다.
        sep["strength_bucket"] = pd.cut(
            sep["context_strength_pct"],
            bins=[-np.inf, 0.10, 0.20, 0.30, 0.40, 0.60, np.inf],
            labels=["<=0.10", "0.11-0.20", "0.21-0.30", "0.31-0.40", "0.41-0.60", ">0.60"],
        )
        grouped_report(sep, "strength_bucket", "9) Context strength")

        # 방향별 context 평균
        print("\n[10) 9월 진입 당시 Context 평균")
        ctx_cols = [c for c in ["nq_ret15", "soxx_ret15", "nvda_ret15", "mu_ret15", "context_strength_pct"] if c in sep.columns]
        if ctx_cols:
            print(sep.groupby("side")[ctx_cols].mean().to_string())

        print("\n[11) 9월 손실 거래 중 Context score 낮은 거래")
        low = sep[sep["return_pct"] < 0].sort_values("context_strength_pct")
        print_detail(low, n=min(30, len(low)))

        out_path = Path("USA_G1_LOSS_DIAGNOSTIC_TRADES_KIS.csv")
        with_sig.to_csv(out_path, index=False)
        print(f"\n복원된 진단 CSV 저장: {out_path.resolve()}")
    else:
        with_sig = base

    print("\n" + "=" * 120)
    print("✅ 진단 완료")
    print("다음 단계는 이 결과에서 손실이 집중된 '시간대 / 방향 / Context / 보유시간' 중 하나만 필터로 검증합니다.")
    print("=" * 120)


if __name__ == "__main__":
    main()
