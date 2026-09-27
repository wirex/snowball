#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AI Impact Report
================
20~30일치 WaveEngine 로그가 쌓인 뒤,
"Quant-only"와 "AI FINAL"을 동일한 가격 데이터로 재생하여
AI가 손실/낙폭을 얼마나 줄였는지 비교하는 프로그램.

기본 데이터 위치:
    ~/src/trading/kis_csv_data
기본 로그 위치:
    ~/src/trading/logs

권장 실행:
    cd ~/src/trading
    python3 ai_impact_report_v3.py

출력:
    kis_csv_data/AI_REPORT/ai_impact_report_YYYYMMDD_HHMMSS.txt
    kis_csv_data/AI_REPORT/ai_impact_events_YYYYMMDD_HHMMSS.csv

주의:
- 이 보고서는 로그에 기록된 의사결정을 1분봉으로 재생하는 "카운터팩추얼" 비교다.
- 실제 증권사 체결손익과 100% 동일하다는 뜻은 아니다.
- 기본 체결 가정은 "신호가 발생한 다음 1분봉 시가 체결"이다.
- KOR: BULLISH=069500(KODEX200), BEARISH=114800(KODEX 인버스)
- USA: BULLISH=SOXL, BEARISH=SOXS
- 하루가 끝나면 해당 전략을 평탄화하여 다음 날 독립적으로 비교한다.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, date, time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

try:
    import pandas as pd
except ImportError:
    print("❌ pandas가 필요합니다.  python3 -m pip install pandas")
    raise


KST = ZoneInfo("Asia/Seoul")
ET = ZoneInfo("America/New_York")

SIGNAL_RE = re.compile(
    r"\[(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s+"
    r".*?📌\s+\[매매신호(?:\s+\d+회)?\]\s+"
    r"(?P<prev>BULLISH|BEARISH|NEUTRAL)\s*→\s*"
    r"(?P<new>BULLISH|BEARISH|NEUTRAL)"
)

AI_SUMMARY_RE = re.compile(
    r"\[(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s+"
    r".*?🧠\s+\[AI BRAIN[^\]]*\]\s+\|\s*"
    r"•\s*시장:\s*(?P<mode>KOR|USA)"
    r".*?•\s*Quant:\s*(?P<quant>BULLISH|BEARISH|NEUTRAL)"
    r".*?•\s*AI:\s*(?P<ai>BULLISH|BEARISH|NEUTRAL)"
    r"(?:\s*\|\s*신뢰도\s*(?P<confidence>\d+)%?)?"
    r".*?•\s*Risk:\s*(?P<risk>LOW|MEDIUM|HIGH)"
    r".*?•\s*Regime:\s*(?P<regime>[A-Z_]+)"
    r".*?•\s*FINAL:\s*(?P<final>BULLISH|BEARISH|NEUTRAL)"
    r"(?:\s*\|\s*SOURCE=(?P<source>[A-Z_]+))?"
)

# 일부 로그는 AI summary를 줄바꿈 없이 쓰고,
# 일부는 긴 RAW/메시지를 별도로 쓴다. 아래의 보조 정규식으로도 복구한다.
AI_SIMPLE_RE = re.compile(
    r".*?•\s*시장:\s*(?P<mode>KOR|USA)"
    r".*?•\s*Quant:\s*(?P<quant>BULLISH|BEARISH|NEUTRAL)"
    r".*?•\s*AI:\s*(?P<ai>BULLISH|BEARISH|NEUTRAL)"
    r".*?신뢰도\s*(?P<confidence>\d+)%"
    r".*?•\s*Risk:\s*(?P<risk>LOW|MEDIUM|HIGH)"
    r".*?•\s*Regime:\s*(?P<regime>[A-Z_]+)"
    r".*?•\s*FINAL:\s*(?P<final>BULLISH|BEARISH|NEUTRAL)"
    r"(?:\s*\|\s*SOURCE=(?P<source>[A-Z_]+))?"
)

TS_PREFIX_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")


@dataclass
class SignalEvent:
    ts_kst: datetime
    ts_et: datetime
    mode: str
    prev: str
    quant: str
    signal_new: str
    ai: str = ""
    confidence: Optional[int] = None
    risk: str = ""
    regime: str = ""
    final: str = ""
    source: str = ""
    log_file: str = ""

    def key(self) -> Tuple[str, str, str, str]:
        return (
            self.ts_kst.strftime("%Y-%m-%d %H:%M:%S"),
            self.mode,
            self.prev,
            self.signal_new,
        )


@dataclass
class TradeResult:
    mode: str
    strategy: str
    day: str
    entry_ts: str
    exit_ts: str
    direction: str
    symbol: str
    entry_price: float
    exit_price: float
    return_pct: float
    net_return_pct: float
    event_source: str
    ai_confidence: str
    risk: str
    note: str = ""


def parse_ts_kst(ts_text: str) -> datetime:
    return datetime.strptime(ts_text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def dedupe_logs(files: List[Path]) -> List[Path]:
    # 이름별 중복은 제거하되, 서로 다른 버전 로그는 모두 읽는다.
    seen = set()
    out = []
    for p in sorted(files):
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        out.append(p)
    return out


def find_log_files(data_dir: Path) -> List[Path]:
    files = []
    for p in data_dir.rglob("*.log"):
        if p.is_file():
            files.append(p)
    return dedupe_logs(files)


def parse_ai_summary_line(line: str) -> Optional[dict]:
    m = AI_SUMMARY_RE.search(line)
    if not m:
        # 일부 긴/깨진 줄은 공백이 달라져 있으므로 보조 파서 시도
        if "• 시장:" not in line or "• Quant:" not in line or "• FINAL:" not in line:
            return None
        m2 = AI_SIMPLE_RE.search(line)
        if not m2:
            return None
        d = m2.groupdict()
        ts_match = TS_PREFIX_RE.search(line)
        if not ts_match:
            return None
        d["ts"] = ts_match.group(1)
        return d

    d = m.groupdict()
    return d



def parse_ai_block(lines: List[str], center_index: int) -> dict:
    """
    현재 서버의 AI BRAIN은 보통 여러 줄로 기록된다.

        🧠 [AI BRAIN ...]
        • 시장: USA
        • Quant: BULLISH
        • AI: BEARISH | 신뢰도 85%
        • Risk: MEDIUM | Regime: TRENDING_DOWN
        • FINAL: BEARISH | SOURCE=AI_OVERRIDE

    signal 주변 ±12줄에서 이 정보를 묶어 복구한다.
    """
    start = max(0, center_index - 8)
    end = min(len(lines), center_index + 14)

    d = {
        "mode": "",
        "quant": "",
        "ai": "",
        "confidence": None,
        "risk": "",
        "regime": "",
        "final": "",
        "source": "",
    }

    for line in lines[start:end]:
        m = re.search(r"시장:\s*(KOR|USA)", line)
        if m:
            d["mode"] = m.group(1).upper()

        m = re.search(r"Quant:\s*(BULLISH|BEARISH|NEUTRAL)", line)
        if m:
            d["quant"] = m.group(1)

        m = re.search(
            r"AI:\s*(BULLISH|BEARISH|NEUTRAL)"
            r"(?:\s*\|\s*신뢰도\s*(\d+)%?)?",
            line,
        )
        if m:
            d["ai"] = m.group(1)
            if m.group(2):
                d["confidence"] = int(m.group(2))

        m = re.search(
            r"Risk:\s*(LOW|MEDIUM|HIGH)"
            r"(?:\s*\|\s*Regime:\s*([A-Z_]+))?",
            line,
        )
        if m:
            d["risk"] = m.group(1)
            if m.group(2):
                d["regime"] = m.group(2)

        m = re.search(
            r"Regime:\s*([A-Z_]+)",
            line,
        )
        if m:
            d["regime"] = m.group(1)

        m = re.search(
            r"FINAL:\s*(BULLISH|BEARISH|NEUTRAL)"
            r"(?:\s*\|\s*SOURCE=([A-Z_]+))?",
            line,
        )
        if m:
            d["final"] = m.group(1)
            if m.group(2):
                d["source"] = m.group(2)

    return d


def parse_signal_events(log_files: List[Path]) -> List[SignalEvent]:
    events: Dict[Tuple[str, str, str, str], SignalEvent] = {}
    last_ai: Dict[str, Tuple[datetime, dict]] = {}

    for log_file in log_files:
        try:
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()

            for i, raw_line in enumerate(lines):
                line = raw_line.rstrip("\n")

                ai_d = parse_ai_summary_line(line)
                if ai_d:
                    try:
                        ts = parse_ts_kst(ai_d["ts"])
                        mode = ai_d["mode"].upper()
                        ai_d["confidence"] = (
                            int(ai_d["confidence"])
                            if ai_d.get("confidence") not in (None, "")
                            else None
                        )
                        last_ai[mode] = (ts, ai_d)
                    except Exception:
                        pass

                sm = SIGNAL_RE.search(line)
                if not sm:
                    continue

                # DataThread/중복 로그는 최종 key로 합친다.
                ts_kst = parse_ts_kst(sm.group("ts"))
                mode = None

                # 1) 바로 앞/동일 시각의 AI summary와 연결
                best_delta = None
                for candidate_mode, (ai_ts, ai_d) in last_ai.items():
                    delta = abs((ts_kst - ai_ts).total_seconds())
                    if delta <= 90 and (best_delta is None or delta < best_delta):
                        mode = candidate_mode
                        best_delta = delta

                # 2) 같은 signal block의 뒤쪽 줄에서 시장을 찾는다.
                if mode is None:
                    for look_ahead in range(1, min(10, len(lines) - i)):
                        block_line = lines[i + look_ahead]
                        mode_m = re.search(r"시장:\s*(KOR|USA)", block_line)
                        if mode_m:
                            mode = mode_m.group(1).upper()
                            break

                # 3) signal 주변의 현재형 multi-line AI BRAIN block 우선 파싱
                block_ai = parse_ai_block(lines, i)

                if block_ai.get("mode"):
                    mode = block_ai["mode"]

                # 4) 마지막 보조 수단: 파일명에서 추정
                if mode is None:
                    name = log_file.name.upper()
                    if "국장" in name or "KOR" in name:
                        mode = "KOR"
                    elif "미장" in name or "USA" in name:
                        mode = "USA"
                    else:
                        mode = "UNKNOWN"

                ai = block_ai.get("ai") or ""
                conf = block_ai.get("confidence")
                risk = block_ai.get("risk") or ""
                regime = block_ai.get("regime") or ""
                final = block_ai.get("final") or ""
                source = block_ai.get("source") or ""
                quant = block_ai.get("quant") or sm.group("new")

                # multi-line block에서 정보가 부족하면 기존 single-line summary를 보완 사용
                if mode in last_ai:
                    ai_ts, ai_d = last_ai[mode]
                    if abs((ts_kst - ai_ts).total_seconds()) <= 90:
                        if not ai:
                            ai = ai_d.get("ai") or ""
                        if conf is None:
                            conf = ai_d.get("confidence")
                        if not risk:
                            risk = ai_d.get("risk") or ""
                        if not regime:
                            regime = ai_d.get("regime") or ""
                        if not final:
                            final = ai_d.get("final") or ""
                        if not source:
                            source = ai_d.get("source") or ""
                        if not block_ai.get("quant"):
                            q2 = ai_d.get("quant") or ""
                            if q2:
                                quant = q2

                event = SignalEvent(
                    ts_kst=ts_kst,
                    ts_et=ts_kst.astimezone(ET),
                    mode=mode,
                    prev=sm.group("prev"),
                    quant=quant,
                    signal_new=sm.group("new"),
                    ai=ai,
                    confidence=conf,
                    risk=risk,
                    regime=regime,
                    final=final,
                    source=source,
                    log_file=log_file.name,
                )
                events[event.key()] = event

        except OSError as e:
            print(f"⚠️ 로그 읽기 실패: {log_file}: {e}")

    result = sorted(events.values(), key=lambda e: e.ts_kst)
    return [e for e in result if e.mode in ("KOR", "USA")]


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    cols = {str(c).strip().lstrip("\ufeff").lower(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n in cols:
                return cols[n]
        return None

    dt_col = pick("datetime", "date", "time", "timestamp")
    open_col = pick("open")
    close_col = pick("close")

    if not dt_col or not open_col or not close_col:
        raise ValueError(f"OHLC 컬럼을 찾지 못했습니다: {list(df.columns)}")

    out = pd.DataFrame(
        {
            "datetime_raw": df[dt_col],
            "open": pd.to_numeric(df[open_col], errors="coerce"),
            "close": pd.to_numeric(df[close_col], errors="coerce"),
        }
    )
    return out.dropna(subset=["datetime_raw", "open", "close"])


def read_price_file(path: Path, mode: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    out = normalize_columns(df)
    ts = pd.to_datetime(out["datetime_raw"], errors="coerce")

    # KIS 파일의 timestamp는 시장 현지시간으로 저장되어 있다.
    tz = KST if mode == "KOR" else ET
    if getattr(ts.dt, "tz", None) is None:
        ts = ts.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
    else:
        ts = ts.dt.tz_convert(tz)

    out["ts"] = ts
    out = out.dropna(subset=["ts"]).sort_values("ts")
    return out[["ts", "open", "close"]]


def read_aggregate_price_file(path: Path, mode: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    out = normalize_columns(df)
    # aggregate 파일에 ticker/mode가 있으면 해당 시장만 선택
    lower_cols = {str(c).strip().lower(): c for c in df.columns}
    mode_col = lower_cols.get("mode")
    if mode_col:
        out = out[df[mode_col].astype(str).str.upper().eq(mode)].copy()

    ts = pd.to_datetime(out["datetime_raw"], errors="coerce")
    tz = KST if mode == "KOR" else ET
    if getattr(ts.dt, "tz", None) is None:
        ts = ts.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
    else:
        ts = ts.dt.tz_convert(tz)
    out["ts"] = ts
    return out.dropna(subset=["ts"])[["ts", "open", "close"]].sort_values("ts")


class PriceStore:
    def __init__(self, data_dir: Path, events: List[SignalEvent]):
        self.data_dir = data_dir
        self.events = events
        self.cache: Dict[Tuple[str, str], pd.DataFrame] = {}
        self.available_files = list(data_dir.rglob("*.csv"))

    def symbol_for(self, mode: str, direction: str) -> Optional[str]:
        if mode == "KOR":
            return "069500" if direction == "BULLISH" else "114800"
        if mode == "USA":
            return "SOXL" if direction == "BULLISH" else "SOXS"
        return None

    def filename_candidates(self, mode: str, symbol: str, day: date) -> List[Path]:
        ymd = day.strftime("%Y%m%d")
        patterns = [
            f"KOR_{symbol}_{ymd}.csv" if mode == "KOR" else f"USA_{symbol}_{ymd}.csv",
            f"{symbol}_{ymd}.csv",
        ]
        result = []
        for pat in patterns:
            result.extend([p for p in self.available_files if p.name == pat])

        return list(dict.fromkeys(result))

    def day_df(self, mode: str, symbol: str, day: date) -> pd.DataFrame:
        key = (mode, f"{symbol}_{day.isoformat()}")
        if key in self.cache:
            return self.cache[key]

        for p in self.filename_candidates(mode, symbol, day):
            try:
                df = read_price_file(p, mode)
                self.cache[key] = df
                return df
            except Exception:
                continue

        # Fallback: aggregated KIS_1MIN_ALL.csv
        agg = [p for p in self.available_files if p.name.upper() == "KIS_1MIN_ALL.CSV"]
        if agg:
            try:
                raw = pd.read_csv(agg[0])
                cols = {str(c).strip().lstrip("\ufeff").lower(): c for c in raw.columns}
                ticker_col = cols.get("ticker")
                mode_col = cols.get("mode")
                if ticker_col:
                    raw = raw[raw[ticker_col].astype(str).str.upper().eq(symbol.upper())].copy()
                if mode_col:
                    raw = raw[raw[mode_col].astype(str).str.upper().eq(mode.upper())].copy()
                n = normalize_columns(raw)
                ts = pd.to_datetime(n["datetime_raw"], errors="coerce")
                tz = KST if mode == "KOR" else ET
                if getattr(ts.dt, "tz", None) is None:
                    ts = ts.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
                else:
                    ts = ts.dt.tz_convert(tz)
                n["ts"] = ts
                n = n.dropna(subset=["ts"])
                start = pd.Timestamp(datetime.combine(day, time.min), tz=tz)
                end = start + pd.Timedelta(days=1)
                df = n[(n["ts"] >= start) & (n["ts"] < end)][["ts", "open", "close"]].sort_values("ts")
                self.cache[key] = df
                return df
            except Exception:
                pass

        self.cache[key] = pd.DataFrame(columns=["ts", "open", "close"])
        return self.cache[key]

    def next_open(self, mode: str, symbol: str, ts_local: datetime) -> Optional[Tuple[datetime, float]]:
        df = self.day_df(mode, symbol, ts_local.date())
        if df.empty:
            return None

        # 실제 서버의 신호와 같은 시각의 현재 봉을 사용하지 않고,
        # 다음 1분봉 시가를 체결가로 사용한다.
        rows = df[df["ts"] > ts_local]
        if mode == "USA":
            rows = rows[(rows["ts"].dt.time >= time(9, 30)) & (rows["ts"].dt.time <= time(16, 0))]
        else:
            rows = rows[(rows["ts"].dt.time >= time(9, 0)) & (rows["ts"].dt.time <= time(15, 30))]

        if rows.empty:
            return None
        r = rows.iloc[0]
        return r["ts"].to_pydatetime(), float(r["open"])

    def last_close(self, mode: str, symbol: str, day: date) -> Optional[Tuple[datetime, float]]:
        df = self.day_df(mode, symbol, day)
        if df.empty:
            return None

        if mode == "USA":
            rows = df[(df["ts"].dt.time >= time(9, 30)) & (df["ts"].dt.time <= time(16, 0))]
        else:
            rows = df[(df["ts"].dt.time >= time(9, 0)) & (df["ts"].dt.time <= time(15, 30))]

        if rows.empty:
            return None

        r = rows.iloc[-1]
        return r["ts"].to_pydatetime(), float(r["close"])


def net_of_cost(gross_return_pct: float, roundtrip_cost_pct: float) -> float:
    # 간단한 순수익률 근사: 롱 상품 자체 수익률에서 왕복 비용을 차감.
    return gross_return_pct - roundtrip_cost_pct


def execute_strategy(
    events: List[SignalEvent],
    prices: PriceStore,
    strategy: str,
    cost_kor: float,
    cost_usa: float,
) -> Tuple[List[TradeResult], List[SignalEvent]]:
    """
    strategy:
      QUANT_ONLY : Quant 신호만 사용
      AI_FINAL   : FINAL 방향 사용. FINAL=NEUTRAL이면 기존 포지션 유지(HOLD)
      AI_FLAT    : FINAL=NEUTRAL이면 포지션을 청산하고 FLAT 유지
    """
    grouped: Dict[Tuple[str, date], List[SignalEvent]] = defaultdict(list)
    for e in events:
        grouped[(e.mode, e.ts_kst.date())].append(e)

    trades: List[TradeResult] = []
    used_events: List[SignalEvent] = []

    for (mode, day), day_events in sorted(grouped.items()):
        position_dir = None  # BULLISH / BEARISH
        position_symbol = None
        entry_ts = None
        entry_price = None
        entry_event: Optional[SignalEvent] = None

        for e in day_events:
            if strategy == "QUANT_ONLY":
                desired = e.quant if e.quant in ("BULLISH", "BEARISH") else "NEUTRAL"
                source = "QUANT"
            else:
                desired = e.final if e.final in ("BULLISH", "BEARISH") else "NEUTRAL"
                source = e.source or "AI_FINAL"

            used_events.append(e)

            if desired == "NEUTRAL":
                if strategy == "AI_FLAT" and position_dir is not None:
                    # neutral 신호가 나오면 다음 1분 시가 기준 청산
                    close = prices.next_open(mode, position_symbol, e.ts_et if mode == "USA" else e.ts_kst)
                    if close is None:
                        continue
                    x_ts, x_price = close
                    gross = ((x_price / entry_price) - 1.0) * 100.0
                    if position_dir == "BEARISH":
                        gross = -gross
                    cost = cost_usa if mode == "USA" else cost_kor
                    trades.append(
                        TradeResult(
                            mode=mode,
                            strategy=strategy,
                            day=str(day),
                            entry_ts=entry_ts.isoformat(),
                            exit_ts=x_ts.isoformat(),
                            direction=position_dir,
                            symbol=position_symbol,
                            entry_price=entry_price,
                            exit_price=x_price,
                            return_pct=gross,
                            net_return_pct=net_of_cost(gross, cost),
                            event_source=source,
                            ai_confidence="" if entry_event is None or entry_event.confidence is None else str(entry_event.confidence),
                            risk="" if entry_event is None else entry_event.risk,
                            note="AI FINAL=NEUTRAL → FLAT",
                        )
                    )
                    position_dir = None
                    position_symbol = None
                    entry_ts = None
                    entry_price = None
                    entry_event = None
                continue

            # 이미 같은 방향이면 추가 진입하지 않는다.
            if position_dir == desired:
                continue

            # 기존 반대 포지션이 있으면 먼저 청산.
            if position_dir is not None:
                close = prices.next_open(mode, position_symbol, e.ts_et if mode == "USA" else e.ts_kst)
                if close is None:
                    continue
                x_ts, x_price = close
                gross = ((x_price / entry_price) - 1.0) * 100.0
                if position_dir == "BEARISH":
                    gross = -gross
                cost = cost_usa if mode == "USA" else cost_kor
                trades.append(
                    TradeResult(
                        mode=mode,
                        strategy=strategy,
                        day=str(day),
                        entry_ts=entry_ts.isoformat(),
                        exit_ts=x_ts.isoformat(),
                        direction=position_dir,
                        symbol=position_symbol,
                        entry_price=entry_price,
                        exit_price=x_price,
                        return_pct=gross,
                        net_return_pct=net_of_cost(gross, cost),
                        event_source=source,
                        ai_confidence="" if entry_event is None or entry_event.confidence is None else str(entry_event.confidence),
                        risk="" if entry_event is None else entry_event.risk,
                        note="FLIP → 기존 포지션 청산",
                    )
                )

                position_dir = None
                position_symbol = None
                entry_ts = None
                entry_price = None
                entry_event = None

            symbol = prices.symbol_for(mode, desired)
            if symbol is None:
                continue

            open_info = prices.next_open(mode, symbol, e.ts_et if mode == "USA" else e.ts_kst)
            if open_info is None:
                continue

            x_ts, x_price = open_info
            position_dir = desired
            position_symbol = symbol
            entry_ts = x_ts.isoformat()
            entry_price = x_price
            entry_event = e

        # 하루 마지막 가격으로 강제 청산
        if position_dir is not None:
            close = prices.last_close(mode, position_symbol, day)
            if close is not None:
                x_ts, x_price = close
                gross = ((x_price / entry_price) - 1.0) * 100.0
                if position_dir == "BEARISH":
                    gross = -gross
                cost = cost_usa if mode == "USA" else cost_kor
                trades.append(
                    TradeResult(
                        mode=mode,
                        strategy=strategy,
                        day=str(day),
                        entry_ts=entry_ts,
                        exit_ts=x_ts.isoformat(),
                        direction=position_dir,
                        symbol=position_symbol,
                        entry_price=entry_price,
                        exit_price=x_price,
                        return_pct=gross,
                        net_return_pct=net_of_cost(gross, cost),
                        event_source="EOD",
                        ai_confidence="" if entry_event is None or entry_event.confidence is None else str(entry_event.confidence),
                        risk="" if entry_event is None else entry_event.risk,
                        note="EOD 강제 청산",
                    )
                )

    return trades, used_events


def equity_stats(trades: List[TradeResult], initial: float = 1_000_000.0) -> dict:
    equity = initial
    peak = initial
    max_dd = 0.0

    wins = 0
    losses = 0
    gross_profit = 0.0
    gross_loss = 0.0

    for t in trades:
        r = t.net_return_pct / 100.0
        pnl = equity * r
        equity += pnl

        peak = max(peak, equity)
        dd = (equity / peak - 1.0) * 100.0
        max_dd = min(max_dd, dd)

        if pnl > 0:
            wins += 1
            gross_profit += pnl
        elif pnl < 0:
            losses += 1
            gross_loss += abs(pnl)

    total_return = (equity / initial - 1.0) * 100.0
    win_rate = wins / (wins + losses) * 100.0 if (wins + losses) else 0.0
    pf = gross_profit / gross_loss if gross_loss > 0 else float("inf") if gross_profit > 0 else 0.0

    return {
        "final_equity": equity,
        "return_pct": total_return,
        "mdd_pct": max_dd,
        "trades": len(trades),
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "profit_factor": pf,
    }


def calculate_decision_stats(events: List[SignalEvent]) -> dict:
    total = len(events)
    ai_present = sum(1 for e in events if e.ai in ("BULLISH", "BEARISH", "NEUTRAL"))
    final_direction = sum(1 for e in events if e.final in ("BULLISH", "BEARISH"))
    final_neutral = sum(1 for e in events if e.final == "NEUTRAL")
    agree = sum(1 for e in events if e.ai in ("BULLISH", "BEARISH") and e.ai == e.quant)
    conflict = sum(
        1 for e in events
        if e.ai in ("BULLISH", "BEARISH")
        and e.quant in ("BULLISH", "BEARISH")
        and e.ai != e.quant
    )
    override = sum(1 for e in events if e.source == "AI_OVERRIDE")
    high_risk = sum(1 for e in events if e.risk == "HIGH")
    low_conf = sum(
        1 for e in events
        if e.confidence is not None and e.confidence < 70
    )

    return {
        "events": total,
        "ai_present": ai_present,
        "final_direction": final_direction,
        "final_neutral": final_neutral,
        "ai_agree": agree,
        "ai_conflict": conflict,
        "ai_override": override,
        "high_risk": high_risk,
        "confidence_lt70": low_conf,
        "filter_rate": (final_neutral / total * 100.0) if total else 0.0,
    }


def pnl_impact(q_stats: dict, ai_stats: dict) -> dict:
    return {
        "return_delta_pct": ai_stats["return_pct"] - q_stats["return_pct"],
        "mdd_improvement_pctpt": ai_stats["mdd_pct"] - q_stats["mdd_pct"],
        "loss_reduction_pctpt": (
            max(0.0, -q_stats["return_pct"])
            - max(0.0, -ai_stats["return_pct"])
        ),
    }


def format_pf(v: float) -> str:
    return "∞" if v == float("inf") else f"{v:.3f}"


def write_event_csv(path: Path, events: List[SignalEvent]) -> None:
    fields = list(SignalEvent.__dataclass_fields__.keys())
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for e in events:
            d = asdict(e)
            d["ts_kst"] = e.ts_kst.isoformat()
            d["ts_et"] = e.ts_et.isoformat()
            w.writerow(d)


def write_report(
    path: Path,
    data_dir: Path,
    events: List[SignalEvent],
    q_trades: List[TradeResult],
    ai_trades: List[TradeResult],
    flat_trades: List[TradeResult],
    q_stats: dict,
    ai_stats: dict,
    flat_stats: dict,
    decision_stats: dict,
    missing_price_count: int,
) -> None:
    days = sorted({e.ts_kst.date() for e in events})
    modes = sorted({e.mode for e in events})

    impact = pnl_impact(q_stats, ai_stats)

    lines = []
    lines.append("=" * 76)
    lines.append("WaveEngine AI IMPACT REPORT")
    lines.append("=" * 76)
    lines.append(f"가격 데이터 : {data_dir}")
    lines.append(f"로그 위치   : {data_dir.parent / "logs"}")
    lines.append(f"결과 위치   : {data_dir.parent / "reports"}")
    lines.append(f"분석 기간   : {days[0] if days else '-'} ~ {days[-1] if days else '-'}")
    lines.append(f"분석 일수   : {len(days)}")
    lines.append(f"시장        : {', '.join(modes) if modes else '-'}")
    lines.append("")
    lines.append("[핵심 결과]")
    lines.append(f"Quant-only 수익률 : {q_stats['return_pct']:+.3f}%")
    lines.append(f"AI FINAL 수익률  : {ai_stats['return_pct']:+.3f}%")
    lines.append(f"AI가 만든 차이   : {impact['return_delta_pct']:+.3f}%p")
    lines.append(f"손실 감소폭       : {impact['loss_reduction_pctpt']:+.3f}%p")
    lines.append(f"Quant MDD         : {q_stats['mdd_pct']:+.3f}%")
    lines.append(f"AI FINAL MDD      : {ai_stats['mdd_pct']:+.3f}%")
    lines.append(f"MDD 변화          : {impact['mdd_improvement_pctpt']:+.3f}%p")
    lines.append("")
    lines.append("[AI 의사결정 통계]")
    lines.append(f"매매 신호 수      : {decision_stats['events']}")
    lines.append(f"AI 판정 확보      : {decision_stats['ai_present']}")
    lines.append(f"FINAL 방향        : {decision_stats['final_direction']}")
    lines.append(f"FINAL NEUTRAL     : {decision_stats['final_neutral']}")
    lines.append(f"AI 동의           : {decision_stats['ai_agree']}")
    lines.append(f"AI 충돌           : {decision_stats['ai_conflict']}")
    lines.append(f"AI OVERRIDE       : {decision_stats['ai_override']}")
    lines.append(f"HIGH RISK         : {decision_stats['high_risk']}")
    lines.append(f"CONF<70           : {decision_stats['confidence_lt70']}")
    lines.append(f"필터율            : {decision_stats['filter_rate']:.2f}%")
    lines.append("")
    lines.append("[전략별 성과]")
    for name, s in (
        ("QUANT-ONLY", q_stats),
        ("AI-FINAL(HOLD)", ai_stats),
        ("AI-FINAL(FLAT)", flat_stats),
    ):
        lines.append(
            f"{name:18s} | 수익 {s['return_pct']:+.3f}% | "
            f"MDD {s['mdd_pct']:+.3f}% | "
            f"거래 {s['trades']:3d} | "
            f"승률 {s['win_rate']:.2f}% | "
            f"PF {format_pf(s['profit_factor'])}"
        )
    lines.append("")
    lines.append("[해석 기준]")
    lines.append("1) 같은 로그 이벤트를 사용하여 Quant-only와 AI FINAL을 동일 조건으로 재생합니다.")
    lines.append("2) 신호 발생 직후의 '다음 1분봉 시가'를 체결가로 사용합니다.")
    lines.append("3) KOR/USA 모두 하루 마지막 정규장 가격에서 평탄화합니다.")
    lines.append("4) AI FINAL=NEUTRAL은 HOLD 버전에서는 기존 포지션 유지, FLAT 버전에서는 청산합니다.")
    lines.append("5) 실제 증권사 체결손익이 아니라 'AI가 없었다면 어땠는가'를 비교하는 카운터팩추얼 분석입니다.")
    lines.append(f"가격 데이터 미확인 이벤트/구간 : {missing_price_count}")
    lines.append("")
    lines.append("[판정]")
    if impact["return_delta_pct"] > 0:
        lines.append(f"AI FINAL이 Quant-only보다 {impact['return_delta_pct']:.3f}%p 높은 누적수익률을 기록했습니다.")
    elif impact["return_delta_pct"] < 0:
        lines.append(f"AI FINAL이 Quant-only보다 {abs(impact['return_delta_pct']):.3f}%p 낮은 누적수익률을 기록했습니다.")
    else:
        lines.append("두 전략의 누적수익률 차이가 0입니다.")
    lines.append(f"MDD는 {q_stats['mdd_pct']:.3f}% → {ai_stats['mdd_pct']:.3f}%로 변했습니다.")
    lines.append("")
    lines.append("=" * 76)

    path.write_text("\n".join(lines), encoding="utf-8")


def filter_events(events: List[SignalEvent], days: int) -> List[SignalEvent]:
    if not events:
        return []

    latest = max(e.ts_kst.date() for e in events)
    # 달력일 기준으로 최신 N일을 포함.
    start = latest.fromordinal(latest.toordinal() - max(days - 1, 0))
    return [e for e in events if start <= e.ts_kst.date() <= latest]


def main() -> int:
    parser = argparse.ArgumentParser(description="WaveEngine AI 영향 분석")
    parser.add_argument(
        "--data-dir",
        default="",
        help="kis_csv_data 경로 (기본: ~/src/trading/kis_csv_data)",
    )
    parser.add_argument(
        "--logs-dir",
        default="",
        help="server 날짜별 로그 경로 (기본: ~/src/trading/logs)",
    )
    parser.add_argument("--days", type=int, default=30, help="최신 N일 분석 (기본 30)")
    parser.add_argument("--cost-usa", type=float, default=0.50206, help="USA 왕복 비용 %% (기본 0.50206)")
    parser.add_argument("--cost-kor", type=float, default=0.20, help="KOR 왕복 비용 %% (기본 0.20, 필요시 수정)")
    args = parser.parse_args()

    if args.days <= 0:
        print("❌ --days는 1 이상이어야 합니다.")
        return 2

    if args.data_dir:
        data_dir = Path(args.data_dir).expanduser().resolve()
    else:
        candidates = [
            Path.home() / "src" / "trading" / "kis_csv_data",
            Path.cwd() / "kis_csv_data",
        ]
        data_dir = next((p for p in candidates if p.exists()), candidates[0])

    if not data_dir.exists():
        print(f"❌ 데이터 폴더를 찾을 수 없습니다: {data_dir}")
        print("예: python3 ai_impact_report.py --data-dir ~/src/trading/kis_csv_data")
        return 1

    if args.logs_dir:
        logs_dir = Path(args.logs_dir).expanduser().resolve()
    else:
        logs_dir = data_dir.parent / "logs"

    if not logs_dir.exists():
        print(f"❌ 로그 폴더를 찾을 수 없습니다: {logs_dir}")
        print("예: python3 ai_impact_report.py --logs-dir ~/src/trading/logs")
        return 1

    logs = find_log_files(logs_dir)
    if not logs:
        print(f"❌ .log 파일이 없습니다: {logs_dir}")
        return 1

    print(f"📂 DATA : {data_dir}")
    print(f"📂 LOGS : {logs_dir}")
    print(f"🧾 LOG FILES: {len(logs)}")

    all_events = parse_signal_events(logs)
    events = filter_events(all_events, args.days)

    if not events:
        print("❌ [매매신호] 이벤트를 찾지 못했습니다.")
        return 1

    print(f"📌 SIGNAL EVENTS: {len(events)}")

    prices = PriceStore(data_dir, events)

    # 실제로 가격 파일이 없으면 거래가 0건일 수 있으므로,
    # 이벤트 통계는 계속 생성한다.
    q_trades, _ = execute_strategy(
        events, prices, "QUANT_ONLY", args.cost_kor, args.cost_usa
    )
    ai_trades, _ = execute_strategy(
        events, prices, "AI_FINAL", args.cost_kor, args.cost_usa
    )
    flat_trades, _ = execute_strategy(
        events, prices, "AI_FLAT", args.cost_kor, args.cost_usa
    )

    q_stats = equity_stats(q_trades)
    ai_stats = equity_stats(ai_trades)
    flat_stats = equity_stats(flat_trades)
    decision_stats = calculate_decision_stats(events)

    # 실행 결과에서 가격 미확인을 추정
    # (전체 이벤트에서 체결에 필요한 가격이 없는 경우를 직접 카운트)
    missing_price_count = 0
    for e in events:
        d = e.final if e.final in ("BULLISH", "BEARISH") else e.quant
        if d not in ("BULLISH", "BEARISH"):
            continue
        symbol = prices.symbol_for(e.mode, d)
        if not symbol:
            continue
        local_ts = e.ts_et if e.mode == "USA" else e.ts_kst
        if prices.next_open(e.mode, symbol, local_ts) is None:
            missing_price_count += 1

    # 가격 데이터(kis_csv_data)와 분석 결과(reports)를 분리한다.
    # 기본 구조:
    #   ~/src/trading/logs/
    #   ~/src/trading/kis_csv_data/
    #   ~/src/trading/reports/
    project_root = data_dir.parent
    out_dir = project_root / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    report_path = out_dir / f"ai_impact_report_{stamp}.txt"
    events_path = out_dir / f"ai_impact_events_{stamp}.csv"

    write_report(
        report_path,
        data_dir,
        events,
        q_trades,
        ai_trades,
        flat_trades,
        q_stats,
        ai_stats,
        flat_stats,
        decision_stats,
        missing_price_count,
    )
    write_event_csv(events_path, events)

    impact = pnl_impact(q_stats, ai_stats)

    print("")
    print("=" * 76)
    print("✅ AI IMPACT RESULT")
    print("=" * 76)
    print(f"기간               : {min(e.ts_kst.date() for e in events)} ~ {max(e.ts_kst.date() for e in events)}")
    print(f"이벤트             : {len(events)}")
    print(f"Quant-only         : {q_stats['return_pct']:+.3f}% | MDD {q_stats['mdd_pct']:+.3f}% | {q_stats['trades']} trades")
    print(f"AI FINAL(HOLD)     : {ai_stats['return_pct']:+.3f}% | MDD {ai_stats['mdd_pct']:+.3f}% | {ai_stats['trades']} trades")
    print(f"AI FINAL(FLAT)     : {flat_stats['return_pct']:+.3f}% | MDD {flat_stats['mdd_pct']:+.3f}% | {flat_stats['trades']} trades")
    print(f"AI 효과(수익 차이) : {impact['return_delta_pct']:+.3f}%p")
    print(f"손실 감소폭        : {impact['loss_reduction_pctpt']:+.3f}%p")
    print(f"AI OVERRIDE        : {decision_stats['ai_override']}")
    print(f"AI NEUTRAL         : {decision_stats['final_neutral']}")
    print(f"가격 미확인        : {missing_price_count}")
    print("")
    print(f"📄 REPORT : {report_path}")
    print(f"📄 EVENTS : {events_path}")
    print("=" * 76)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
