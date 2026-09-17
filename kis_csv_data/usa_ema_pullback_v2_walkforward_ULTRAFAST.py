#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA EMA PULLBACK V3 - TRUE WALK-FORWARD (NUMBA-FREE / VECTORIZED)

- No external numba dependency.
- 5m indicators precomputed once per EMA pair/day.
- Hot path uses NumPy vector operations, then only scans candidate signal
  indices for trade simulation.
- TRUE non-overlapping OOS.
"""

import argparse
import io
import itertools
import zipfile
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd

INITIAL_CAPITAL=10_000_000.0
FEE_SLIP=0.00025
TZ="America/New_York"

GRID={
    "ema_fast":[6,8,10],
    "ema_slow":[18,24,30],
    "pullback_atr":[0.15,0.25,0.40],
    "resume_atr":[0.05,0.10,0.20],
    "slope_min":[0.02,0.05],
    "confirm":[1,2],
    "trail_atr":[1.5,2.0],
    "min_hold":[5,10],
    "max_hold":[60,120],
}

PARAMS=[]
for ef,es,pb,re,sl,cf,tr,mh,mx in itertools.product(
    GRID["ema_fast"],GRID["ema_slow"],GRID["pullback_atr"],GRID["resume_atr"],
    GRID["slope_min"],GRID["confirm"],GRID["trail_atr"],GRID["min_hold"],GRID["max_hold"]):
    if ef>=es or re>pb: continue
    PARAMS.append((ef,es,pb,re,sl,cf,tr,mh,mx))

def read_csv_bytes(raw):
    df=pd.read_csv(io.BytesIO(raw))
    df.columns=[str(c).strip().lower() for c in df.columns]
    aliases={"date":"datetime","time":"datetime","timestamp":"datetime","open_price":"open"}
    df=df.rename(columns={c:aliases[c] for c in df.columns if c in aliases})
    need=["datetime","open","high","low","close"]
    miss=[c for c in need if c not in df.columns]
    if miss: raise ValueError(f"missing={miss}; columns={df.columns.tolist()}")
    df["datetime"]=pd.to_datetime(df["datetime"],errors="coerce")
    if getattr(df["datetime"].dt,"tz",None) is None:
        df["datetime"]=df["datetime"].dt.tz_localize(TZ)
    else:
        df["datetime"]=df["datetime"].dt.tz_convert(TZ)
    for c in ["open","high","low","close"]: df[c]=pd.to_numeric(df[c],errors="coerce")
    df=df.dropna(subset=need).sort_values("datetime").drop_duplicates("datetime").reset_index(drop=True)
    mins=df["datetime"].dt.hour*60+df["datetime"].dt.minute
    return df[(mins>=570)&(mins<=959)].reset_index(drop=True)

def load_days(path):
    blobs={}
    if path.is_file() and path.suffix.lower()==".zip":
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                b=Path(n).name
                if b.startswith("USA_SOXL_") or b.startswith("USA_SOXS_"): blobs[b]=z.read(n)
    elif path.is_dir():
        for p in sorted(path.glob("USA_SOXL_*.csv"))+sorted(path.glob("USA_SOXS_*.csv")): blobs[p.name]=p.read_bytes()
    else: raise FileNotFoundError(path)
    by={"SOXL":{},"SOXS":{}}; rej={"SOXL":0,"SOXS":0}
    for n,raw in blobs.items():
        t="SOXL" if "USA_SOXL_" in n else "SOXS"
        df=read_csv_bytes(raw)
        if len(df)!=390: rej[t]+=1; continue
        d=str(df["datetime"].dt.date.iloc[0]); by[t][d]=df
    common=sorted(set(by["SOXL"])&set(by["SOXS"]))
    data={d:{"SOXL":by["SOXL"][d],"SOXS":by["SOXS"][d]} for d in common}
    return common,data,rej

def features(df,ef,es):
    x=df.set_index("datetime")[["open","high","low","close"]]
    m5=x.resample("5min",origin="start_day",offset="30min",label="right",closed="right").agg(
        open=("open","first"),high=("high","max"),low=("low","min"),close=("close","last")).dropna()
    m5["ef"]=m5.close.ewm(span=ef,adjust=False).mean()
    m5["es"]=m5.close.ewm(span=es,adjust=False).mean()
    pc=m5.close.shift(1)
    tr=pd.concat([(m5.high-m5.low),(m5.high-pc).abs(),(m5.low-pc).abs()],axis=1).max(axis=1)
    m5["atr"]=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    m5["slope"]=(m5.ef-m5.ef.shift(1))/m5.atr.replace(0,np.nan)
    left=df[["datetime"]].copy(); left["_k"]=left.datetime
    right=m5.reset_index().rename(columns={"datetime":"_k"})
    mp=pd.merge_asof(left.sort_values("_k"),right[["_k","ef","es","atr","slope"]].sort_values("_k"),
                     on="_k",direction="backward",allow_exact_matches=True).sort_index()
    return {
        "open":df.open.to_numpy(float),"high":df.high.to_numpy(float),
        "low":df.low.to_numpy(float),"close":df.close.to_numpy(float),
        "ef":mp.ef.to_numpy(float),"es":mp.es.to_numpy(float),
        "atr":mp.atr.to_numpy(float),"slope":mp.slope.to_numpy(float)
    }

def build_cache(data,days):
    pairs=sorted(set((p[0],p[1]) for p in PARAMS))
    cache={}
    for k,day in enumerate(days,1):
        cache[day]={}
        for t in ("SOXL","SOXS"):
            cache[day][t]={}
            for pair in pairs: cache[day][t][pair]=features(data[day][t],*pair)
        if k%20==0: print(f"   cache {k}/{len(days)}")
    return cache

def simulate(cache,days,p):
    ef,es,pb,resume,slope_min,confirm,trail,minhold,maxhold=p
    pair=(ef,es); cash=INITIAL_CAPITAL; trade_rets=[]
    for day in days:
        a=cache[day]["SOXL"][pair]; b=cache[day]["SOXS"][pair]
        # Vectorized entry candidates.
        def candidate(d,side):
            close,low,high,efv,esv,atr,sl=d["close"],d["low"],d["high"],d["ef"],d["es"],d["atr"],d["slope"]
            finite=np.isfinite(efv)&np.isfinite(esv)&np.isfinite(atr)&np.isfinite(sl)&(atr>0)
            if side==1:
                pull=(efv-low)/atr; rec=(close-efv)/atr
                return finite&(efv>esv)&(sl>=slope_min)&(pull>=-0.10)&(pull<=pb)&(rec>=resume)
            else:
                pull=(high-efv)/atr; rec=(efv-close)/atr
                return finite&(efv<esv)&(sl<=-slope_min)&(pull>=-0.10)&(pull<=pb)&(rec>=resume)
        bull=candidate(a,1); bear=candidate(b,-1)
        desired=np.where(bull,1,np.where(bear,-1,0))
        # enforce confirmation by consecutive identical desired states
        if confirm==1:
            sig_idx=np.flatnonzero(desired!=0)
        else:
            same=(desired==np.roll(desired,1))
            same[0]=False
            sig_idx=np.flatnonzero((desired!=0)&same)
        # Simulate only from candidate points.
        pos=None; entry_px=0.0; entry_i=-1; peak=trough=0.0
        j=0
        used_i=-1
        while j<len(sig_idx):
            i=int(sig_idx[j])
            if i<=used_i or i>=389: j+=1; continue
            side=1 if desired[i]==1 else -1
            d=a if side==1 else b
            # Next-minute execution; protect against another signal already consuming it.
            ei=i+1
            if ei>=390: break
            px=float(d["open"][ei])*(1+FEE_SLIP if side==1 else 1-FEE_SLIP)
            peak=trough=px
            exit_i=None
            # Manage to next signal-independent exit.
            for k in range(ei,390):
                hi=float(d["high"][k]); lo=float(d["low"][k]); close=float(d["close"][k])
                peak=max(peak,hi); trough=min(trough,lo)
                held=k-ei
                av=float(d["atr"][k])
                efv=float(d["ef"][k]); esv=float(d["es"][k])
                reason=False
                if held>=minhold and np.isfinite(av):
                    if side==1:
                        if close < peak-trail*av: reason=True
                        elif np.isfinite(esv) and close<esv: reason=True
                    else:
                        if close > trough+trail*av: reason=True
                        elif np.isfinite(esv) and close>esv: reason=True
                if held>=maxhold or k==389: reason=True
                if reason:
                    ep=close*(1-FEE_SLIP if side==1 else 1+FEE_SLIP)
                    r=(ep/px-1.0)*side
                    cash*=1+r; trade_rets.append(r)
                    exit_i=k; break
            used_i=exit_i if exit_i is not None else 389
            j+=1
    arr=np.asarray(trade_rets,float)
    if len(arr):
        eq=INITIAL_CAPITAL*np.cumprod(1+arr); peaks=np.maximum.accumulate(np.r_[INITIAL_CAPITAL,eq])
        mdd=float(np.min(eq/peaks[1:]-1)*100); wr=float(np.mean(arr>0)*100)
        streak=maxloss=0
        for r in arr:
            if r<=0: streak+=1; maxloss=max(maxloss,streak)
            else: streak=0
    else: mdd=wr=0.0; maxloss=0
    return {"ret":(cash/INITIAL_CAPITAL-1)*100,"mdd":mdd,"trades":len(arr),
            "wr":wr,"maxloss":maxloss,"cap":cash}

def choose(cache,days):
    rows=[]; best=None
    for n,p in enumerate(PARAMS,1):
        r=simulate(cache,days,p)
        rows.append({**dict(zip(["ema_fast","ema_slow","pullback_atr","resume_atr","slope_min","confirm","trail_atr","min_hold","max_hold"],p)),**r})
        eligible=r["trades"]>=15
        score=(1 if eligible else 0,r["ret"],r["mdd"])
        if best is None or score>best[0]: best=(score,p,r)
        if n%500==0: print(f"      {n}/{len(PARAMS)}")
    return best[1],best[2],pd.DataFrame(rows).sort_values(["ret","mdd","trades"],ascending=[False,False,False])

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data",default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--out",default="usa_ema_pullback_v3_result")
    args=ap.parse_args()
    days,data,rej=load_days(Path(args.data))
    print("="*100); print("🚀 USA EMA PULLBACK V3 - TRUE WALK-FORWARD (NUMBA-FREE)"); print("="*100)
    print(f"✅ 공통 유효일={len(days)}"); print(f"⚠️ 제외 파일 SOXL={rej['SOXL']}, SOXS={rej['SOXS']}")
    print(f"✅ 파라미터 조합={len(PARAMS)}")
    if len(days)<76: raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")
    folds=[(days[:46],days[46:61],"WF1"),(days[:61],days[61:76],"WF2"),(days[:76],days[76:],"WF3")]
    needed=sorted(set(sum((tr+oo for tr,oo,_ in folds),[])))
    print("⚡ 캐시 생성...")
    cache=build_cache(data,needed); print("✅ 캐시 완료")
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
    rows=[]; chosen=[]
    for train,oos,label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p,tr,rank=choose(cache,train); oo=simulate(cache,oos,p)
        print("🏆",p); print("   TRAIN",tr); print("   OOS  ",oo)
        rows.append({"window":label,"train_start":train[0],"train_end":train[-1],
                     "oos_start":oos[0],"oos_end":oos[-1],**dict(zip(
                         ["ema_fast","ema_slow","pullback_atr","resume_atr","slope_min","confirm","trail_atr","min_hold","max_hold"],p)),
                     "train_ret":tr["ret"],"train_mdd":tr["mdd"],"train_trades":tr["trades"],"train_wr":tr["wr"],"train_maxloss":tr["maxloss"],
                     "oos_ret":oo["ret"],"oos_mdd":oo["mdd"],"oos_trades":oo["trades"],"oos_wr":oo["wr"],"oos_maxloss":oo["maxloss"]})
        chosen.append(tuple(p)); rank.to_csv(out/f"{label}_train_ranking.csv",index=False)
    s=pd.DataFrame(rows); s.to_csv(out/"walkforward_summary.csv",index=False)
    compound=float(np.prod(1+s.oos_ret.to_numpy()/100)-1); positive=int((s.oos_ret>0).sum()); trades=int(s.oos_trades.sum())
    print("\n"+s.to_string(index=False)); print(f"\n합성 OOS 수익률={compound*100:.2f}% / 양수={positive}/3 / 거래={trades}")
    print("\n선택 파라미터 빈도:"); print(Counter(chosen))
    print(f"\n판정(V3) = {'PASS' if compound>0 and positive>=2 else 'FAIL'}")
    print(f"✅ 결과 저장: {out.resolve()}")

if __name__=="__main__": main()
