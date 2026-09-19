import os, sys, importlib.util
from pathlib import Path
import pandas as pd
import numpy as np

HERE = Path(__file__).resolve().parent
BASE = HERE / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
if not BASE.exists():
    # same-directory fallback if copied beside source
    BASE = HERE / "work_usa_g1" / BASE.name

if not BASE.exists():
    raise FileNotFoundError(f"기준 백테스트 파일을 찾을 수 없습니다: {BASE}")

spec = importlib.util.spec_from_file_location("usa_g1_base", BASE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

GATE = "gate_2of4"
DELAYS = [70, 75, 80, 85, 90, 95, 100, 105]
INITIAL = float(getattr(mod, "INITIAL", 10_000_000))
SIZE = 0.25
ATR = 1.5


def ensure_time_ny(z):
    z2 = z.copy()
    z2["dt"] = pd.to_datetime(z2["dt"], utc=True, errors="coerce")
    if "time_ny" not in z2.columns:
        z2["time_ny"] = z2["dt"].dt.tz_convert("America/New_York")
    else:
        z2["time_ny"] = pd.to_datetime(z2["time_ny"], utc=True, errors="coerce").dt.tz_convert("America/New_York")
    return z2


def apply_delay(z, delay_min):
    z2 = ensure_time_ny(z)
    if delay_min <= 0:
        return z2
    ny = z2["time_ny"]
    mins = (ny.dt.hour - 9) * 60 + ny.dt.minute - 30
    blocked = (mins >= 0) & (mins < delay_min)
    z2.loc[blocked, GATE] = False
    return z2


def normalize_trades(tdf):
    if tdf is None or tdf.empty:
        return pd.DataFrame(columns=["entry_time","exit_time","entry_symbol","direction","entry","exit","return_pct","reason","hold_bars"])
    x = tdf.copy()
    for c in ["entry_time", "exit_time"]:
        if c in x:
            x[c] = pd.to_datetime(x[c], utc=True, errors="coerce")
    x["entry_hm_et"] = x["entry_time"].dt.tz_convert("America/New_York").dt.strftime("%H:%M")
    x["entry_date_et"] = x["entry_time"].dt.tz_convert("America/New_York").dt.date.astype(str)
    return x


def sequential_equity(tdf):
    equity = INITIAL
    rows = []
    if tdf.empty:
        return pd.DataFrame(columns=["entry_time","entry_date_et","return_pct","pnl_equity","equity_after"])
    for _, r in tdf.sort_values("entry_time").iterrows():
        ret = float(r["return_pct"]) / 100.0
        pnl = equity * SIZE * ret
        equity += pnl
        rows.append({
            "entry_time": r["entry_time"],
            "entry_date_et": r["entry_date_et"],
            "entry_symbol": r.get("entry_symbol", ""),
            "return_pct": float(r["return_pct"]),
            "pnl_equity": pnl,
            "equity_after": equity,
        })
    return pd.DataFrame(rows)


def metrics(tdf):
    if tdf.empty:
        return dict(trades=0, avg=0, wins=0, losses=0, sum_ret=0, best=0, worst=0, pf=0, winrate=0)
    wins = tdf.loc[tdf.return_pct > 0, "return_pct"]
    losses = tdf.loc[tdf.return_pct < 0, "return_pct"]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else np.inf
    return dict(
        trades=len(tdf),
        avg=tdf.return_pct.mean(),
        wins=len(wins),
        losses=len(losses),
        sum_ret=tdf.return_pct.sum(),
        best=tdf.return_pct.max(),
        worst=tdf.return_pct.min(),
        pf=pf,
        winrate=(tdf.return_pct > 0).mean()*100,
    )


def daily_report(tdf):
    s = sequential_equity(tdf)
    if s.empty:
        return pd.DataFrame(columns=["entry_date_et","trades","pnl_equity","return_contrib_pct"])
    g = s.groupby("entry_date_et", as_index=False).agg(
        trades=("return_pct","size"),
        pnl_equity=("pnl_equity","sum"),
    )
    g["return_contrib_pct"] = g["pnl_equity"] / INITIAL * 100.0
    return g


def trade_key(df):
    return set(
        (r.entry_time, r.exit_time, r.entry_symbol, round(float(r.entry), 6), round(float(r.exit), 6))
        for r in df.itertuples()
    )


def main():
    print("="*110)
    print("USA G1 ENTRY DELAY TRADE DIAGNOSTIC")
    print("="*110)
    print(f"기준: ST 12/3.5 + Context 2/4 + ATR {ATR}x + position {SIZE:.0%} + no overnight + no same-bar re-entry")
    print("분석 지연: 70 / 75 / 80 / 85 / 90 / 95 / 100 / 105분")

    z = mod.build_signals(mod.prepare())
    z = ensure_time_ny(z)
    print(f"Master rows = {len(z):,}")

    results = {}
    for delay in DELAYS:
        z2 = apply_delay(z, delay)
        res = mod.run_backtest(
            z2, GATE,
            position_size=SIZE,
            stop_atr_mult=ATR,
            cost_pct=0.0,
            exit_mode=None,
            cooldown_bars=0,
        )
        tdf = normalize_trades(res["trade_log"])
        results[delay] = tdf
        tdf.to_csv(HERE / f"USA_G1_DELAY_{delay}M_TRADES.csv", index=False)

        m = metrics(tdf)
        print(f"{delay:>3}분 | final={res['final_asset']:,.0f} | ret={res['return_pct']:+.3f}% | MDD={res['mdd_pct']:+.3f}% | trades={len(tdf):>3} | win={m['winrate']:.2f}% | PF={m['pf']:.3f}")

    # Summary vs 75m
    base = results[75]
    base_keys = trade_key(base)
    summary = []
    for delay, tdf in results.items():
        m = metrics(tdf)
        eq = sequential_equity(tdf)
        final_equity = float(eq.equity_after.iloc[-1]) if not eq.empty else INITIAL
        summary.append({"delay_min":delay, "final_asset":final_equity, "return_pct":(final_equity/INITIAL-1)*100, "trades":m['trades'], "winrate":m['winrate'], "PF":m['pf'], "avg_trade_pct":m['avg'], "worst_trade_pct":m['worst'], "sum_trade_pct":m['sum_ret']})

        if delay != 75:
            keys = trade_key(tdf)
            only75 = base[~base.apply(lambda r: (r.entry_time,r.exit_time,r.entry_symbol,round(float(r.entry),6),round(float(r.exit),6)) in keys, axis=1)].copy()
            onlyd = tdf[~tdf.apply(lambda r: (r.entry_time,r.exit_time,r.entry_symbol,round(float(r.entry),6),round(float(r.exit),6)) in base_keys, axis=1)].copy()
            only75.to_csv(HERE / f"USA_G1_75M_ONLY_vs_{delay}M.csv", index=False)
            onlyd.to_csv(HERE / f"USA_G1_{delay}M_ONLY_vs_75M.csv", index=False)

    pd.DataFrame(summary).sort_values("delay_min").to_csv(HERE / "USA_G1_ENTRY_DELAY_DIAGNOSTIC_SUMMARY.csv", index=False)

    print("\n" + "="*110)
    print("75분의 핵심 수익 거래")
    print("="*110)
    b = base.sort_values("return_pct", ascending=False).head(20)
    cols = [c for c in ["entry_time","entry_hm_et","entry_symbol","entry","exit","return_pct","reason","hold_bars"] if c in b.columns]
    print(b[cols].to_string(index=False))
    b.to_csv(HERE / "USA_G1_75M_TOP20_WINNERS.csv", index=False)

    print("\n" + "="*110)
    print("75분의 주요 손실 거래")
    print("="*110)
    l = base.sort_values("return_pct", ascending=True).head(20)
    print(l[cols].to_string(index=False))
    l.to_csv(HERE / "USA_G1_75M_TOP20_LOSERS.csv", index=False)

    # Daily comparison vs 75
    d75 = daily_report(base).rename(columns={"trades":"trades_75","pnl_equity":"pnl_75","return_contrib_pct":"contrib_75_pct"})
    all_daily = d75.copy()
    for delay, tdf in results.items():
        if delay == 75: continue
        d = daily_report(tdf).rename(columns={"trades":f"trades_{delay}","pnl_equity":f"pnl_{delay}","return_contrib_pct":f"contrib_{delay}_pct"})
        all_daily = all_daily.merge(d, on="entry_date_et", how="outer")
        all_daily[f"diff_75_vs_{delay}_pnl"] = all_daily["pnl_75"].fillna(0) - all_daily[f"pnl_{delay}"].fillna(0)
    all_daily = all_daily.sort_values("entry_date_et")
    all_daily.to_csv(HERE / "USA_G1_75M_DAILY_COMPARISON.csv", index=False)

    print("\n저장 완료")
    print(HERE / "USA_G1_ENTRY_DELAY_DIAGNOSTIC_SUMMARY.csv")
    print(HERE / "USA_G1_75M_TOP20_WINNERS.csv")
    print(HERE / "USA_G1_75M_TOP20_LOSERS.csv")
    print(HERE / "USA_G1_75M_DAILY_COMPARISON.csv")

if __name__ == "__main__":
    main()
