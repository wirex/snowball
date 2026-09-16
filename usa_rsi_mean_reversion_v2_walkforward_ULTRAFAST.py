#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA RSI MEAN-REVERSION V2 - TRUE WALK-FORWARD

A structurally different test after repeated trend/breakout failures:
- Individual ETF short-horizon RSI mean reversion.
- Uses completed 5-minute closes only.
- Entry when RSI is extreme and turns back.
- Select SOXL when oversold/reversing up; SOXS when overbought/reversing down.
- Next 1-minute OPEN execution.
- Exit at RSI normalization, ATR stop, or time stop.
- One position at a time.
- TRUE non-overlapping walk-forward.
"""

import argparse
import io
import itertools
import zipfile
from pathlib import Path
from collections import Counter
import numpy as np
import pandas as pd

INITIAL_CAPITAL = 10_000_000.0
FEE_SLIP = 0.00025
TZ = "America/New_York"

GRID = {
    "rsi_len": [2, 3, 5],
    "oversold": [15, 20],
    "overbought": [80, 85],
    "confirm": [1, 2],
    "exit_rsi": [45, 50],
    "atr_len": [10, 14],
    "stop_atr": [1.5, 2.0],
    "max_hold": [30, 60],
}
def read_csv_bytes(raw):
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [str(c).strip().lower() for c in df.columns]
    aliases = {"date":"datetime","time":"datetime","timestamp":"datetime","open_price":"open"}
    df = df.rename(columns={c: aliases[c] for c in df.columns if c in aliases})
    need = ["datetime","open","high","low","close"]
    miss = [c for c in need if c not in df.columns]
    if miss:
        raise ValueError(f"missing={miss}; columns={df.columns.tolist()}")
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    if getattr(df["datetime"].dt, "tz", None) is None:
        df["datetime"] = df["datetime"].dt.tz_localize(TZ)
    else:
        df["datetime"] = df["datetime"].dt.tz_convert(TZ)
    for c in ["open","high","low","close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=need).sort_values("datetime").drop_duplicates("datetime").reset_index(drop=True)
    mins = df["datetime"].dt.hour*60 + df["datetime"].dt.minute
    return df[(mins>=570)&(mins<=959)].reset_index(drop=True)

def load_days(path):
    blobs={}
    if path.is_file() and path.suffix.lower()==".zip":
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                b=Path(n).name
                if b.startswith("USA_SOXL_") or b.startswith("USA_SOXS_"):
                    blobs[b]=z.read(n)
    elif path.is_dir():
        for p in sorted(path.glob("USA_SOXL_*.csv"))+sorted(path.glob("USA_SOXS_*.csv")):
            blobs[p.name]=p.read_bytes()
    else:
        raise FileNotFoundError(path)
    by={"SOXL":{},"SOXS":{}}; rej={"SOXL":0,"SOXS":0}
    for n,raw in blobs.items():
        t="SOXL" if "USA_SOXL_" in n else "SOXS"
        df=read_csv_bytes(raw)
        if len(df)!=390:
            rej[t]+=1; continue
        d=str(df["datetime"].dt.date.iloc[0]); by[t][d]=df
    common=sorted(set(by["SOXL"])&set(by["SOXS"]))
    data={d:{"SOXL":by["SOXL"][d],"SOXS":by["SOXS"][d]} for d in common}
    return common,data,rej

def rsi(series, n):
    delta=series.diff()
    up=delta.clip(lower=0)
    dn=-delta.clip(upper=0)
    au=up.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    ad=dn.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    rs=au/ad.replace(0,np.nan)
    out=100-(100/(1+rs))
    # handle zero-loss / zero-gain cases
    out=out.where(ad!=0,100.0)
    out=out.where(~((au==0)&(ad==0)),50.0)
    return out

def make_features(df):
    x=df.set_index("datetime")[["open","high","low","close"]]
    m5=x.resample("5min",origin="start_day",offset="30min",label="right",closed="right").agg(
        open=("open","first"),high=("high","max"),low=("low","min"),close=("close","last")
    ).dropna()
    out={}
    for n in GRID["rsi_len"]:
        m5[f"rsi{n}"]=rsi(m5["close"],n)
    for n in GRID["atr_len"]:
        pc=m5["close"].shift(1)
        tr=pd.concat([(m5["high"]-m5["low"]),(m5["high"]-pc).abs(),(m5["low"]-pc).abs()],axis=1).max(axis=1)
        m5[f"atr{n}"]=tr.ewm(alpha=1/n,adjust=False,min_periods=n).mean()

    left=df[["datetime"]].copy(); left["_k"]=left.datetime
    cols=[c for c in m5.columns if c.startswith("rsi") or c.startswith("atr")]
    right=m5.reset_index().rename(columns={"datetime":"_k"})
    mp=pd.merge_asof(left.sort_values("_k"),right[["_k"]+cols].sort_values("_k"),
                     on="_k",direction="backward",allow_exact_matches=True).sort_index()
    out["open"]=df.open.to_numpy(float); out["high"]=df.high.to_numpy(float)
    out["low"]=df.low.to_numpy(float); out["close"]=df.close.to_numpy(float)
    for c in cols: out[c]=mp[c].to_numpy(float)
    return out

def build_cache(data,days):
    cache={}
    for n,day in enumerate(days,1):
        cache[day]={"SOXL":make_features(data[day]["SOXL"]),
                    "SOXS":make_features(data[day]["SOXS"])}
        if n%20==0: print(f"   cache {n}/{len(days)}")
    return cache

def simulate(cache,days,p):
    rsi_len,os,ob,confirm,exit_rsi,atr_len,stop_atr,max_hold=p
    cash=INITIAL_CAPITAL
    rets=[]

    for day in days:
        a=cache[day]["SOXL"]; b=cache[day]["SOXS"]
        ra=a[f"rsi{rsi_len}"]; rb=b[f"rsi{rsi_len}"]
        aa=a[f"atr{atr_len}"]; ab=b[f"atr{atr_len}"]

        pos=0
        entry_px=0.0
        entry_i=-1
        peak=0.0
        trough=0.0
        pending=0
        sig=0
        cnt=0

        # Candidate mask first; this avoids condition-heavy processing on most bars.
        for i in range(1,390):
            if pending:
                d=a if pending==1 else b
                px=float(d["open"][i])*(1+FEE_SLIP if pending==1 else 1-FEE_SLIP)
                pos=pending; entry_px=px; entry_i=i; peak=px; trough=px; pending=0

            if pos:
                d=a if pos==1 else b
                rr=float(ra[i] if pos==1 else rb[i])
                av=float(aa[i] if pos==1 else ab[i])
                hi=float(d["high"][i]); lo=float(d["low"][i]); close=float(d["close"][i])
                peak=max(peak,hi); trough=min(trough,lo)
                held=i-entry_i
                exit_now=False

                if np.isfinite(rr):
                    if pos==1 and rr>=exit_rsi: exit_now=True
                    elif pos==-1 and rr<=100-exit_rsi: exit_now=True

                if np.isfinite(av):
                    if pos==1 and close < peak-stop_atr*av: exit_now=True
                    elif pos==-1 and close > trough+stop_atr*av: exit_now=True

                if held>=max_hold or i==389: exit_now=True

                if exit_now:
                    px=close*(1-FEE_SLIP if pos==1 else 1+FEE_SLIP)
                    r=(px/entry_px-1.0)*pos
                    cash*=1+r
                    rets.append(r)
                    pos=0; entry_px=0.0; entry_i=-1; peak=trough=0.0
                    sig=0; cnt=0

            if pos:
                continue

            desired=0
            x=float(ra[i]); xp=float(ra[i-1])
            y=float(rb[i]); yp=float(rb[i-1])

            if np.isfinite(x) and np.isfinite(xp) and x<=os and x>xp:
                desired=1
            if np.isfinite(y) and np.isfinite(yp) and y>=ob and y<yp:
                if desired==0:
                    desired=-1

            if desired:
                if desired==sig:
                    cnt+=1
                else:
                    sig=desired; cnt=1
                if cnt>=confirm:
                    pending=desired
                    sig=0; cnt=0
            else:
                sig=0; cnt=0

    arr=np.asarray(rets,dtype=float)
    if len(arr):
        eq=INITIAL_CAPITAL*np.cumprod(1+arr)
        peaks=np.maximum.accumulate(np.r_[INITIAL_CAPITAL,eq])
        mdd=float(np.min(eq/peaks[1:]-1)*100)
        wr=float(np.mean(arr>0)*100)
        streak=maxloss=0
        for r in arr:
            if r<=0:
                streak+=1; maxloss=max(maxloss,streak)
            else:
                streak=0
    else:
        mdd=wr=0.0; maxloss=0

    return {
        "ret":(cash/INITIAL_CAPITAL-1)*100,
        "mdd":mdd,
        "trades":len(arr),
        "wr":wr,
        "maxloss":maxloss,
        "cap":cash,
    }

def grid():
    keys=list(GRID)
    for v in itertools.product(*(GRID[k] for k in keys)):
        rsi_len,os,ob,confirm,exit_rsi,atr_len,stop_atr,max_hold=v
        if exit_rsi <= 0 or exit_rsi >= 50:
            continue
        yield v

def choose(cache,days):
    rows=[]; best=None
    for n,p in enumerate(grid(),1):
        # Logical parameter constraints.
        # p = rsi_len, oversold, overbought, confirm,
        #     exit_rsi, atr_len, stop_atr, max_hold
        if p[1] >= 40 or p[2] <= 60:
            continue
        if p[4] >= 60:
            continue
        r=simulate(cache,days,p)
        keys=["rsi_len","oversold","overbought","confirm","exit_rsi","atr_len","stop_atr","max_hold"]
        row=dict(zip(keys,p)); row.update(r); rows.append(row)
        eligible=r["trades"]>=15
        score=(1 if eligible else 0,r["ret"],r["mdd"])
        if best is None or score>best[0]: best=(score,p,r)
        if n%100==0: print(f"      tested {n}")
    rank=pd.DataFrame(rows).sort_values(["ret","mdd","trades"],ascending=[False,False,False]).reset_index(drop=True)
    return best[1],best[2],rank

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data",default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--out",default="usa_rsi_mean_reversion_v2_result")
    args=ap.parse_args()
    days,data,rej=load_days(Path(args.data))
    print("="*100); print("🚀 USA RSI MEAN-REVERSION V2 - TRUE WALK-FORWARD"); print("="*100)
    print(f"✅ 공통 유효일={len(days)}"); print(f"⚠️ 제외 파일 SOXL={rej['SOXL']}, SOXS={rej['SOXS']}")
    if len(days)<76: raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")
    folds=[(days[:46],days[46:61],"WF1"),(days[:61],days[61:76],"WF2"),(days[:76],days[76:],"WF3")]
    cache=build_cache(data,days); print("✅ 캐시 완료")
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
    rows=[]; chosen=[]
    for train,oos,label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p,tr,rank=choose(cache,train); oo=simulate(cache,oos,p)
        keys=["rsi_len","oversold","overbought","confirm","exit_rsi","atr_len","stop_atr","max_hold"]
        print("🏆",dict(zip(keys,p))); print("   TRAIN",tr); print("   OOS  ",oo)
        rows.append({"window":label,"train_start":train[0],"train_end":train[-1],"oos_start":oos[0],"oos_end":oos[-1],
                     **dict(zip(keys,p)),
                     "train_ret":tr["ret"],"train_mdd":tr["mdd"],"train_trades":tr["trades"],"train_wr":tr["wr"],"train_maxloss":tr["maxloss"],
                     "oos_ret":oo["ret"],"oos_mdd":oo["mdd"],"oos_trades":oo["trades"],"oos_wr":oo["wr"],"oos_maxloss":oo["maxloss"]})
        chosen.append(tuple(p)); rank.to_csv(out/f"{label}_train_ranking.csv",index=False)
    s=pd.DataFrame(rows); s.to_csv(out/"walkforward_summary.csv",index=False)
    compound=float(np.prod(1+s.oos_ret.to_numpy()/100)-1); positive=int((s.oos_ret>0).sum()); trades=int(s.oos_trades.sum())
    print("\n"+s.to_string(index=False)); print(f"\n합성 OOS 수익률={compound*100:.2f}% / 양수={positive}/3 / 거래={trades}")
    print("\n선택 파라미터 빈도:"); print(Counter(chosen))
    print(f"\n판정(V2) = {'PASS' if compound>0 and positive>=2 else 'FAIL'}")
    print(f"✅ 결과 저장: {out.resolve()}")

if __name__=="__main__": main()
