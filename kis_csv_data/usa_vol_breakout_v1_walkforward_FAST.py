#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""USA VOLATILITY BREAKOUT V1 - TRUE WALK-FORWARD

Conceptually new engine:
- Build completed 5-minute bars for SOXL/SOXS.
- Calculate Donchian breakout and ATR-normalized breakout strength independently.
- Trade only the ETF that has the stronger confirmed breakout.
- Exit on ATR trailing stop or opposite confirmed breakout.
- No forming 5-minute bar is used; entry is next 1-minute open.
- TRUE WF: expanding train, non-overlapping OOS.
"""
from __future__ import annotations
import argparse, io, re, zipfile
from pathlib import Path
import numpy as np, pandas as pd

INITIAL=10_000_000.0
COST=2*(0.015+0.010)/100
LOOK=[6,12]
ATR_N=[10,14]
BREAK_ATR=[0.20,0.35]
CONF=[1,2]
TRAIL_ATR=[1.5,2.0]
MIN_HOLD=[10,20]


def read_csv(raw):
    df=pd.read_csv(io.BytesIO(raw)); c={str(x).strip().lower():x for x in df.columns}
    def p(*xs):
        for x in xs:
            if x.lower() in c:return c[x.lower()]
    tc,oc,hc,lc,cc=p('datetime','date','timestamp','time','local_datetime'),p('open','stck_oprc'),p('high','stck_hgpr'),p('low','stck_lwpr'),p('close','stck_prpr')
    if not all([tc,oc,hc,lc,cc]): raise ValueError('필수 OHLC 컬럼 없음')
    return pd.DataFrame({'datetime':pd.to_datetime(df[tc],errors='coerce'),'open':pd.to_numeric(df[oc],errors='coerce'),'high':pd.to_numeric(df[hc],errors='coerce'),'low':pd.to_numeric(df[lc],errors='coerce'),'close':pd.to_numeric(df[cc],errors='coerce')}).dropna().sort_values('datetime').drop_duplicates('datetime').set_index('datetime')


def load(path):
    path=Path(path); raw={'SOXL':{},'SOXS':{}}; pat=re.compile(r'USA_(SOXL|SOXS)_(\d{8})\.csv$',re.I)
    def add(name,data):
        m=pat.search(Path(name).name)
        if not m:return
        df=read_csv(data).between_time('09:30:00','15:59:59')
        for d,g in df.groupby(df.index.date):
            g=g.sort_index(); dif=g.index.to_series().diff().dropna().dt.total_seconds().to_numpy()/60
            if len(g)==390 and len(dif)==389 and np.allclose(dif,1): raw[m.group(1).upper()][pd.Timestamp(d)]=g.reset_index(drop=True)
    if path.is_file():
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if pat.search(Path(n).name): add(n,z.read(n))
    else:
        for f in path.rglob('*.csv'):
            if pat.search(f.name): add(f.name,f.read_bytes())
    days=sorted(set(raw['SOXL'])&set(raw['SOXS']))
    return days,{d:(raw['SOXL'][d],raw['SOXS'][d]) for d in days}


def bars5(df):
    x=df.copy(); x.index=pd.RangeIndex(len(x))
    n=len(x)//5
    rows=[]
    for k in range(n):
        g=x.iloc[k*5:(k+1)*5]
        rows.append((g.open.iloc[0],g.high.max(),g.low.min(),g.close.iloc[-1]))
    return np.asarray(rows,float)


def prep(a,b):
    A=bars5(a); B=bars5(b); n=len(A)
    def feats(X):
        o,h,l,c=X.T
        prev=np.r_[np.nan,c[:-1]]
        tr=np.maximum(h-l,np.maximum(np.abs(h-prev),np.abs(l-prev)))
        atr=np.full(n,np.nan)
        for i in range(n):
            if i>=14-1: atr[i]=np.mean(tr[i-14+1:i+1])
        return o,h,l,c,tr,atr
    ao,ah,al,ac,atrx,_=feats(A); bo,bh,bl,bc,atrs,_=feats(B)
    return A,B,{'ao':ao,'ah':ah,'al':al,'ac':ac,'atr':atrx},{'ao':bo,'ah':bh,'al':bl,'ac':bc,'atr':atrs}


def desired_day(p, look, atr_n, break_atr, conf, trail_atr, min_hold):
    A,B,xa,xb=p; n=len(A); assert n==78
    def atr(X,n):
        h=X[:,1];l=X[:,2];c=X[:,3]; prev=np.r_[np.nan,c[:-1]]
        tr=np.maximum(h-l,np.maximum(np.abs(h-prev),np.abs(l-prev)))
        out=pd.Series(tr).rolling(n,min_periods=n).mean().to_numpy(); return out
    ax=atr(A,atr_n); bx=atr(B,atr_n)
    # 5-min raw breakout strength. Use prior highs/lows, excluding current bar.
    pos=0; last_entry=-999; stop=np.nan; out=np.zeros(390,np.int8)
    pending=0; pcnt=0
    for k in range(atr_n,78):
        if k<look: continue
        ah=np.max(A[max(0,k-look):k,1]); al=np.min(A[max(0,k-look):k,2])
        bh=np.max(B[max(0,k-look):k,1]); bl=np.min(B[max(0,k-look):k,2])
        sa=(A[k,3]-ah)/(ax[k] if ax[k]>0 else np.nan)
        sb=(B[k,3]-bh)/(bx[k] if bx[k]>0 else np.nan)
        ba=(al-A[k,3])/(ax[k] if ax[k]>0 else np.nan)
        bb=(bl-B[k,3])/(bx[k] if bx[k]>0 else np.nan)
        sig=0
        # Up breakout wins SOXL; down breakout wins SOXS.
        if np.isfinite(sa) and sa>=break_atr: sig=1
        if np.isfinite(bb) and bb>=break_atr and (sig==0 or bb>sa): sig=-1
        if sig:
            if sig!=pending: pending=sig;pcnt=1
            else: pcnt+=1
            if pcnt>=conf: confirmed=sig
            else: confirmed=0
        else:
            pending=0;pcnt=0;confirmed=0
        # trailing stop and opposite breakout are evaluated on completed 5m close
        if pos==1 and np.isfinite(stop) and A[k,3] <= stop and (k*5-last_entry)>=min_hold:
            pos=0; stop=np.nan
        elif pos==-1 and np.isfinite(stop) and B[k,3] <= stop and (k*5-last_entry)>=min_hold:
            pos=0; stop=np.nan
        if confirmed and (confirmed!=pos) and (k*5-last_entry)>=min_hold:
            pos=confirmed; last_entry=k*5; stop=(A[k,3]-trail_atr*ax[k]) if pos==1 else (B[k,3]-trail_atr*bx[k])
        if pos==1 and np.isfinite(ax[k]):
            stop=max(stop,A[k,3]-trail_atr*ax[k]) if np.isfinite(stop) else A[k,3]-trail_atr*ax[k]
        elif pos==-1 and np.isfinite(bx[k]):
            stop=max(stop,B[k,3]-trail_atr*bx[k]) if np.isfinite(stop) else B[k,3]-trail_atr*bx[k]
        # carry current 5-minute state into its next 5 one-minute bars only
        start=(k+1)*5; end=min((k+2)*5,390)
        if start<390: out[start:end]=pos
    return out


def bt(a,b,desired):
    ao=a.close.to_numpy(float); bo=b.close.to_numpy(float); ao_open=a.open.to_numpy(float); bo_open=b.open.to_numpy(float)
    cap=INITIAL;pos=0;ep=None;tr=win=loss=mx=0;peak=cap;mdd=0
    for i,d in enumerate(desired):
        if d!=pos:
            if pos:
                xp=ao_open[i] if pos==1 else bo_open[i]
                net=((xp-ep)/ep)*pos-COST; cap*=1+net; tr+=1
                if net>0:win+=1;loss=0
                else:loss+=1;mx=max(mx,loss)
            if d and i+1<390:
                ep=ao_open[i+1] if d==1 else bo_open[i+1];pos=d
            else:pos=0;ep=None
        peak=max(peak,cap);mdd=min(mdd,(cap/peak-1)*100)
    if pos and ep:
        xp=ao[-1] if pos==1 else bo[-1];net=((xp-ep)/ep)*pos-COST;cap*=1+net;tr+=1
        if net>0:win+=1
        else:loss+=1;mx=max(mx,loss)
    return {'ret':(cap/INITIAL-1)*100,'mdd':mdd,'trades':tr,'wr':win/tr*100 if tr else 0,'maxloss':mx,'cap':cap}


def eval_days(ds, prepared, pair, params):
    cap=INITIAL;mdd=0;tr=win=mx=0
    for d in ds:
        out=desired_day(prepared[d],*params)
        r=bt(*pair[d],out);cap*=r['cap']/INITIAL;mdd=min(mdd,r['mdd']);tr+=r['trades'];win+=round(r['trades']*r['wr']/100);mx=max(mx,r['maxloss'])
    return {'ret':(cap/INITIAL-1)*100,'mdd':mdd,'trades':tr,'wr':win/tr*100 if tr else 0,'maxloss':mx,'cap':cap}


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--data',required=True);ap.add_argument('--output',default='usa_vol_breakout_v1_result');args=ap.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    print('='*88);print('🚀 USA VOLATILITY BREAKOUT V1 - TRUE WALK-FORWARD');print('='*88)
    days,pair=load(args.data); print(f'✅ 공통 유효일={len(days)}'); prepared={d:prep(*pair[d]) for d in days}
    if len(days)<76: raise RuntimeError('최소 76일 필요')
    grids=[]
    for look in LOOK:
      for atrn in ATR_N:
       for br in BREAK_ATR:
        for conf in CONF:
         for trail in TRAIL_ATR:
          for mh in MIN_HOLD:
           grids.append((look,atrn,br,conf,trail,mh))
    windows=[('WF1',days[:46],days[46:61]),('WF2',days[:61],days[61:76]),('WF3',days[:76],days[76:])]
    rows=[]
    for name,td,od in windows:
        best=None; ranking=[]
        for p in grids:
            tr=eval_days(td,prepared,pair,p)
            score=tr['ret']+0.35*tr['mdd']+0.01*min(tr['trades'],80) if tr['trades']>=12 else -9999
            ranking.append({**dict(zip(['look','atr_n','break_atr','confirm','trail_atr','min_hold'],p)),**tr,'score':score})
        rank=pd.DataFrame(ranking).sort_values(['score','ret'],ascending=False);rank.to_csv(out/f'{name}_train_ranking.csv',index=False,encoding='utf-8-sig');b=rank.iloc[0];p=(int(b.look),int(b.atr_n),float(b.break_atr),int(b.confirm),float(b.trail_atr),int(b.min_hold));tr=eval_days(td,prepared,pair,p);oo=eval_days(od,prepared,pair,p)
        print(f'\n🔬 {name}: TRAIN {td[0].date()}~{td[-1].date()} / OOS {od[0].date()}~{od[-1].date()}');print('🏆',p,'TRAIN',tr,'OOS',oo)
        rows.append({'window':name,'train_start':td[0].date(),'train_end':td[-1].date(),'oos_start':od[0].date(),'oos_end':od[-1].date(),**dict(zip(['look','atr_n','break_atr','confirm','trail_atr','min_hold'],p)),**{f'train_{k}':v for k,v in tr.items() if k!='cap'},**{f'oos_{k}':v for k,v in oo.items() if k!='cap'}})
    sdf=pd.DataFrame(rows);asset=INITIAL
    for v in sdf.oos_ret:asset*=1+v/100
    sdf.to_csv(out/'walkforward_summary.csv',index=False,encoding='utf-8-sig');print('\n'+sdf.to_string(index=False));print(f"\n합성 OOS 수익률={(asset/INITIAL-1)*100:+.2f}% / 양수={(sdf.oos_ret>0).sum()}/3 / 거래={int(sdf.oos_trades.sum())}")

if __name__=='__main__':main()
