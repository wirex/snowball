#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""USA RATIO TREND V1 - FAST TRUE WALK-FORWARD
SOXL/SOXS log-price ratio를 추세자산으로 사용.
- 완료된 5분봉만 사용
- 5분 ratio EMA fast/slow + ratio slope
- 1분봉에서는 직전 완료 5분봉의 상태를 사용
- TRUE WF: 46/15, 61/15, 76/16
"""
from __future__ import annotations
import argparse,re,zipfile
from io import BytesIO
from pathlib import Path
import numpy as np,pandas as pd

INITIAL=10_000_000.0; COST=2*(0.015+0.010)/100
FAST=[3,5,8,10]; SLOW=[12,18,24,30]; SLOPE=[2,3,4]; CONF=[2,3,5,7]; COOLDOWN=[0,5,10]

def read_csv(raw):
    df=pd.read_csv(BytesIO(raw)); c={str(x).strip().lower():x for x in df.columns}
    def p(*xs):
        for x in xs:
            if x.lower() in c:return c[x.lower()]
    tc,oc,hc,lc,cc=p('datetime','date','timestamp','time','local_datetime'),p('open','stck_oprc'),p('high','stck_hgpr'),p('low','stck_lwpr'),p('close','stck_prpr')
    return pd.DataFrame({'datetime':pd.to_datetime(df[tc],errors='coerce'),'open':pd.to_numeric(df[oc],errors='coerce'),'high':pd.to_numeric(df[hc],errors='coerce'),'low':pd.to_numeric(df[lc],errors='coerce'),'close':pd.to_numeric(df[cc],errors='coerce')}).dropna().sort_values('datetime').drop_duplicates('datetime').set_index('datetime')

def load(path):
    path=Path(path); raw={'SOXL':{},'SOXS':{}}; pat=re.compile(r'USA_(SOXL|SOXS)_(\d{8})\.csv$',re.I)
    def add(name,b):
        m=pat.search(Path(name).name)
        if not m:return
        df=read_csv(b).between_time('09:30:00','15:59:59')
        for d,g in df.groupby(df.index.date):
            g=g.sort_index(); ts=g.index.to_series().diff().dropna().dt.total_seconds().to_numpy()/60
            if len(g)==390 and len(ts)==389 and np.allclose(ts,1): raw[m.group(1).upper()][pd.Timestamp(d)]=g.reset_index(drop=True)
    if path.is_file():
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if pat.search(Path(n).name):add(n,z.read(n))
    else:
        for f in path.rglob('*.csv'):
            if pat.search(f.name):add(f.name,f.read_bytes())
    days=sorted(set(raw['SOXL'])&set(raw['SOXS']))
    return days,{d:(raw['SOXL'][d],raw['SOXS'][d]) for d in days}

def ema(a,span):
    alpha=2/(span+1); out=np.full(len(a),np.nan); s=0
    first=np.flatnonzero(~np.isnan(a))
    if len(first)<span:return out
    k=first[0]+span-1
    s=np.mean(a[first[0]:k+1]);out[k]=s
    for i in range(k+1,len(a)):
        s=alpha*a[i]+(1-alpha)*s;out[i]=s
    return out

def prepare_day(a,b):
    n=390; nb=78
    ratio=np.log(a.close.to_numpy(float)/b.close.to_numpy(float)); r5=np.array([ratio[k*5+4]*100 for k in range(nb)],float)
    rel1=np.zeros(n)
    for i in range(1,n): rel1[i]=(ratio[i]-ratio[i-1])*100
    feat={}
    for f in FAST:
        ef=ema(r5,f)
        for s in SLOW:
            if f>=s:continue
            es=ema(r5,s)
            for sl in SLOPE:
                state=np.zeros(n,np.int8); d=r5-np.roll(r5,sl); d[:sl]=np.nan
                for i in range(n):
                    c=i//5-1
                    if c>=0 and not np.isnan(ef[c]) and not np.isnan(es[c]) and not np.isnan(d[c]):
                        if ef[c]>es[c] and d[c]>0:state[i]=1
                        elif ef[c]<es[c] and d[c]<0:state[i]=-1
                feat[(f,s,sl)]=state
    return {'ao':a.open.to_numpy(float),'ac':a.close.to_numpy(float),'bo':b.open.to_numpy(float),'bc':b.close.to_numpy(float),'rel1':rel1,'feat':feat}

def confirm_raw(raw, rel1, c, cd):
    out=np.zeros(390,np.int8);cur=0;pend=0;cnt=0
    for i in range(390):
        rg=raw[i]; x=rel1[i]
        sig=rg if rg and ((rg==1 and x>=0.0) or (rg==-1 and x<=0.0)) else 0
        if sig==cur:pend=0;cnt=0;out[i]=cur;continue
        if sig==0:out[i]=cur;continue
        if sig!=pend:pend=sig;cnt=1
        else:cnt+=1
        if cnt>=c:cur=sig;pend=0;cnt=0
        out[i]=cur
    return out

def bt(x,desired,cd):
    cap=INITIAL;pos=0;last=-10**9;entry=-1;ep=0;tr=win=0;loss=mx=0;peak=cap;mdd=0
    for i,d in enumerate(desired):
        if d and d!=pos and pos and i-last<cd:d=pos
        if d!=pos:
            if pos and entry>=0:
                xp=x['ao'][i] if pos==1 else x['bo'][i];net=((xp-ep)/ep)*pos-COST;cap*=1+net;tr+=1
                if net>0:win+=1;loss=0
                else:loss+=1;mx=max(mx,loss)
            if d and i+1<390:entry=i+1;ep=x['ao'][i+1] if d==1 else x['bo'][i+1]
            else:entry=-1;ep=0;d=0
            pos=d;last=i
        if cap>peak:peak=cap
        mdd=min(mdd,(cap/peak-1)*100)
    if pos and entry>=0:
        xp=x['ac'][-1] if pos==1 else x['bc'][-1];net=((xp-ep)/ep)*pos-COST;cap*=1+net;tr+=1
        if net>0:win+=1
        else:loss+=1;mx=max(mx,loss)
    return cap,mdd,tr,win,mx

def evaluate(arrays,p):
    f,s,sl,c,cd=p;cap=INITIAL;tr=win=mx=0;mdd=0
    for x in arrays:
        raw=x['feat'][(f,s,sl)]
        desired=confirm_raw(raw,x['rel1'],c,cd)
        cap2,dd,t,w,ml=bt(x,desired,cd); # scale from fixed INITIAL to chained capital
        cap=cap*(cap2/INITIAL);tr+=t;win+=w;mx=max(mx,ml);mdd=min(mdd,dd)
    return {'ret':(cap/INITIAL-1)*100,'mdd':mdd,'trades':tr,'wr':win/tr*100 if tr else 0,'maxloss':mx,'cap':cap}

def optimize(arrays):
    rows=[]
    for f in FAST:
      for s in SLOW:
       if f>=s:continue
       for sl in SLOPE:
        for c in CONF:
         for cd in COOLDOWN:
          p=(f,s,sl,c,cd);r=evaluate(arrays,p);score=-9999
          if r['trades']>=12:score=r['ret']+0.35*r['mdd']+0.01*min(r['trades'],80)
          rows.append({**dict(zip(['fast','slow','slope','confirm','cooldown'],p)),**r,'score':score})
    return pd.DataFrame(rows).sort_values(['score','ret'],ascending=False).reset_index(drop=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--data',required=True);ap.add_argument('--output',default='usa_ratio_trend_v1_walkforward');args=ap.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    print('='*82);print('🚀 USA RATIO TREND V1 - TRUE WALK-FORWARD');print('='*82)
    days,pair=load(args.data); prep={d:prepare_day(*pair[d]) for d in days};print(f'✅ 공통 유효일={len(days)}')
    windows=[('WF1',days[:46],days[46:61]),('WF2',days[:61],days[61:76]),('WF3',days[:76],days[76:])];rows=[]
    for name,td,od in windows:
        print(f'\n🔬 {name}: TRAIN {td[0].date()}~{td[-1].date()} / OOS {od[0].date()}~{od[-1].date()}')
        rank=optimize([prep[d] for d in td]);rank.to_csv(out/f'{name}_train_ranking.csv',index=False,encoding='utf-8-sig');b=rank.iloc[0];p=(int(b.fast),int(b.slow),int(b.slope),int(b.confirm),int(b.cooldown));tr=evaluate([prep[d] for d in td],p);oo=evaluate([prep[d] for d in od],p)
        print('🏆',p,'TRAIN',tr,'OOS',oo);rows.append({'window':name,'train_start':td[0].date(),'train_end':td[-1].date(),'oos_start':od[0].date(),'oos_end':od[-1].date(),**{k:v for k,v in zip(['fast','slow','slope','confirm','cooldown'],p)},**{f'train_{k}':v for k,v in tr.items() if k!='cap'},**{f'oos_{k}':v for k,v in oo.items() if k!='cap'}})
    sdf=pd.DataFrame(rows);asset=INITIAL
    for v in sdf.oos_ret:asset*=1+v/100
    sdf.to_csv(out/'walkforward_summary.csv',index=False,encoding='utf-8-sig');print('\n'+sdf.to_string(index=False));print(f'\n합성 OOS 수익률={(asset/INITIAL-1)*100:+.2f}% / 양수={(sdf.oos_ret>0).sum()}/3 / 거래={sdf.oos_trades.sum()}')
if __name__=='__main__':main()
