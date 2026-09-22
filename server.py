# -*- coding: utf-8 -*-
"""
server.py - KOR / USA Unified Trading System
# Version: 9.22.12
Full Telegram Bot + Emoji Logs + Google Sheets (SETTING / TRADING)
중복 log print 문 수정
"""

VERSION = "9.22.12"
# ============================================================
# 🧪 강제 테스트 시장
# OFF = 정상 운영
# KOR = 한국장 강제 테스트
# USA = 미국장 강제 테스트
# ============================================================
FORCE_TEST_MARKET = "OFF"
# ==============================================================================
# 1. Imports
# ==============================================================================
import os
import math
import sys
import time
import json
import re
import sqlite3
import socket
import threading
import traceback
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import pytz
import gspread
from google.oauth2.service_account import Credentials

# 표준 출력 라인 버퍼링
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting WaveEngine Control System ({VERSION})...\n")
print(f"🧪 [TEST] FORCE_TEST_MARKET={FORCE_TEST_MARKET} (기본 OFF)")


# ==============================================================================
# 2. Paths & Constants
# ==============================================================================
SYS_DIR = "/Users/wirex/src/trading"
CONFIG_PATH = os.path.join(SYS_DIR, "config.json")
STATE_PATH = os.path.join(SYS_DIR, "trading_state.json")
STATE_TTL_SEC = 600  # unused: 세션(같은 날·같은 시장) 기준으로 복원
# 로그는 데이터 폴더와 분리해 ~/src/trading/logs 에 날짜별로 보관
LOG_DIR = os.path.join(SYS_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "server.log")  # 호환용: 실제 기록은 날짜별 파일
SERVICE_ACCOUNT = os.path.join(SYS_DIR, "service_account.json")
DB_PATH = os.path.join(SYS_DIR, "trading_history.db")
TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "trade_journal.json")
TRADE_JOURNAL_MAX_TRADES = 200
AI_TRADE_REVIEW_PATH = os.path.join(SYS_DIR, "ai_trade_review.json")
AI_TRADE_REVIEW_MAX = 100
BUFFER_FILE = "usa_buffer.json"

# 관망 모드 (실제 주문 차단, 신호만 텔레그램 알림)
OBSERVATION_MODE = True
# 서버 시작 기본값: 엔진은 가동하지만 자동매매는 OFF(관망)로 시작한다.
# /auto on 으로 신규 자동매매를 명시적으로 활성화한다.

# 휴장일/장외 테스트용 강제 실행 모드
# OFF = 실거래 시간 규칙 그대로
# KOR = 휴장일에도 KOR 엔진을 강제 실행(데이터가 제공되는 경우)
# USA = 휴장일에도 USA 엔진을 강제 실행(데이터가 제공되는 경우)
# ※ 평소에는 OFF. KOR/USA 지정 시 휴장/장외 테스트를 강제합니다.
# 실제 주문 차단 여부는 기존 매매 제어 로직을 따르며, 관망모드는 사용하지 않습니다.
FORCE_TEST_MARKET = "OFF"
# FORCE_TEST_MARKET = "USA"
# FORCE_TEST_MARKET = "KOR"

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "SOXL", "SOXS"

# 컬럼 인덱스 (구글 시트)
COL_DECI, COL_SUMM = 15, 16

# KIS API 호출 간격 (초)
KIS_MIN_REQUEST_INTERVAL = 0.5

# 손절 후 기본 쿨다운 (초)
STOP_LOSS_COOLDOWN_SEC = 30


# ==============================================================================
# 3. Global State
# ==============================================================================
CURRENT_MODE = "KOR"          # "KOR" | "USA" | "NONE"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

# USA RSI2 pair-data cache: SOXS API 조회를 매 루프마다 하지 않도록 30초 캐시
USA_RSI2_PAIR_DF = None
USA_RSI2_PAIR_TS = 0.0

ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0

# 일일 통계
TODAY_TRADE_COUNT = 0
TODAY_LOSS_COUNT = 0
TODAY_TOTAL_LOSS_COUNT = 0
TODAY_NET_RETURN = 0.0
TODAY_CUMULATIVE_LOSS_PCT = 0.0
TRADING_SHUTDOWN_TODAY = False
CONSECUTIVE_LOSS_COUNT = 0

# 엔진 제어
IS_ENGINE_RUNNING = True
BUY_DISABLED = False
trading_shutdown_flag = True

# 손절 / 쿨다운
STOP_LOSS_IN_PROGRESS = False
STOP_LOSS_COOLDOWN_UNTIL = 0.0
STOP_LOSS_COOLDOWN_DICT = {}

# 수동 매수 보호 종목
MANUAL_PROTECTED_TICKERS = set()

# 기타
LAST_SHEET_LOAD_TIME = 0.0
LAST_ORDER_TIMESTAMP = 0.0
BALANCE_REFRESH_REQUESTED = True
KIS_LAST_REQUEST_TIME = 0.0
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# 락
KIS_API_LOCK = threading.Lock()
KIS_TOKEN_LOCK = threading.Lock()
KIS_TOKEN_RETRY_AFTER = 0.0
KIS_TOKEN_LAST_FAIL_LOG_TS = 0.0
KIS_TOKEN_COOLDOWN_SEC = 60.0
ORDER_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
MARKET_CLOSE_LOCK = threading.Lock()

# 미국 분봉 버퍼
USA_PRICE_BUFFER = {}
MAX_BUFFER_LEN = 60

# 라이브 설정 (구글 시트에서 동기화)
LIVE_CONFIG = {
    "HARD_STOP_PERCENT": 0.40,          # 국장 하드스탑 (%)
    "HARD_STOP_PERCENT_USA": 1.00,      # 미장 하드스탑 (%)
    "SOFT_STOP_PERCENT": 0.20,          # 국장 소프트스탑 (%)
    "SOFT_STOP_PERCENT_USA": 0.50,      # 미장 소프트스탑 (%)
    "SOFT_STOP_HOLD_SEC": 180,          # 소프트 유예 초
    "TREND_EXIT_ENABLED": True,          # ST 반전 시 별도 추세 청산
    "TREND_EXIT_CONFIRM_COUNT": 2,       # 완료봉/감시주기 2회 확인
    "MAX_DAILY_TRADES": 100,
    "RESERVE_CASH": 0.0,
    "RESERVE_CASH_USD": 10.0,
    "MAX_CONSECUTIVE_LOSS": 3,
    "STOP_LOSS_COOLDOWN_SEC": 180,
    "MAX_DAILY_LOSS_PERCENT": 1.5,
    # 실제 계좌 Equity 기준 일일 손실 감시
    "DAILY_EQUITY_BASELINE": {},
    "DAILY_EQUITY_CURRENT": {},
    "DAILY_EQUITY_LOSS_PCT": {},
    "DAILY_EQUITY_SESSION": {},
    "DAILY_EQUITY_SAMPLE_INTERVAL_SEC": 30,
    "ORDER_FILL_VERIFY_TIMEOUT_SEC": 2.5,
    "ORDER_FILL_VERIFY_INTERVAL_SEC": 0.8,
    "ORDER_VERIFY_PREFETCH_MAX_AGE_SEC": 15,
    "LAST_ORDER_RESULT": None,
    "DECISION": "",
    "SUMMARY": "",
    "CURRENT_POSITION": "NEUTRAL",
    "CURRENT_MODE": "KOR",
    "MARKET_TYPE": "AUTO",
    # 실제 현재 시장에 적용 중인 엔진 표시값 (TRADING C열/상태표시용)
    "CURRENT_RESOLVED_MARKET_TYPE": "SUPERTREND",
    "RESOLVED_ENGINE": "SUPERTREND",
    "ENGINE_TYPE": "SUPERTREND",        # KOR 기본 엔진
    "USA_ENGINE_TYPE": "SUPERTREND",     # ★ USA 주 엔진: Supertrend / RSI2는 보조엔진
    "USA_SUPER_TREND_PERIOD": 12,
    "USA_SUPER_TREND_MULTIPLIER": 3.5,
    "USA_SUPER_TREND_MULT_HIGH": 3.5,
    "USA_SUPER_TREND_MULT_LOW": 3.0,
    "USA_SUPER_TREND_ATR_LOOKBACK": 20,
    "USA_SUPER_TREND_CONFIRM": 3,          # USA ST 전환 3개 완료봉 확인
    "KOR_RSI2_FILTER_ENABLED": True,
    "KOR_RSI2_LENGTH": 2,
    "KOR_RSI2_OVERBOUGHT": 90.0,
    "KOR_RSI2_OVERSOLD": 10.0,
    "AI_ENTRY_RSI_HIGH_KOR": 90.0,
    "AI_ENTRY_RSI_LOW_KOR": 10.0,
    "USA_RSI2_FILTER_ENABLED": True,
    "USA_RSI2_FILTER_OVERSOLD": 20.0,
    "USA_RSI2_FILTER_OVERBOUGHT": 80.0,
    "USA_RSI2_LENGTH": 2,
    "USA_RSI2_OVERSOLD": 20.0,
    "USA_RSI2_OVERBOUGHT": 80.0,
    "USA_RSI2_EXIT": 45.0,
    "USA_RSI2_ATR_LENGTH": 10,
    "USA_RSI2_STOP_ATR": 2.0,
    "USA_RSI2_MAX_HOLD_MIN": 30,
    "USA_RSI2_CONFIRM": 2,              # ★ USA RSI2: 반대방향 전환은 서로 다른 완료 5분봉 2개 확인
    "USA_RSI2_BLOCK_HELD_SIDE_BOUNCE": True,  # ★ 보유방향 반대쪽 단순 RSI 반등/하락은 즉시 뒤집지 않음
    "USA_RSI2_PAIR_REFRESH_SEC": 30,
    "SUPER_TREND_PERIOD": 10,
    # ★ KOR Supertrend 주 엔진 / USA RSI2 전용 엔진
    # KOR 실데이터 검증값: KAMA15 + ADX14/20
    "KAMA_PERIOD": 15,
    "KAMA_FAST": 2,
    "KAMA_SLOW": 30,
    "ADX_PERIOD": 14,
    "ADX_THRESHOLD": 20.0,
    # USA 실데이터(2026-08-27~2026-09-15) 기반 현재 적용값
    # KAMA20 + ADX14 / threshold 22
    "KAMA_PERIOD_USA": 20,
    "ADX_PERIOD_USA": 14,
    "ADX_THRESHOLD_USA": 22.0,
    "SUPER_TREND_MULTIPLIER": 3.0,
    "SUPER_TREND_MULT_HIGH": 3.0,       # ATR 높을 때
    "SUPER_TREND_MULT_LOW": 2.5,        # ATR 낮을 때
    "SUPER_TREND_ATR_LOOKBACK": 20,
    "SIGNAL_CONFIRM_COUNT": 2,         # KOR/공통 Supertrend: 서로 다른 1분 완료봉 2회 확인
    "SUPER_TREND_COOLDOWN_SEC": 0,       # 확정 후 시간 쿨다운 없음
    "SUPER_TREND_MIN_FLIP_USA": 0.40,  # USA: 전환 방향과 같은 쪽 움직임만
    "SUPER_TREND_MIN_FLIP_KOR": 0.00,  # 국장: 1봉 최소변화율 필터 OFF (확인봉으로 검증)
    "SUPER_TREND_MIN_FLIP_KOR_OPEN": 0.00,  # 국장 시초: 1봉 최소변화율 필터 OFF
    "ST_HUG_PCT": 0.35,                # 국장 ST 밀착
    "ST_HUG_PCT_USA": 0.50,            # 미장 ST 밀착(SOXL 변동 큼)
    "SIGNAL_CONFIRM_USA": 3,           # 미장 확인 봉수
    "HUMAN_ASK_COOLDOWN_USA_SEC": 900, # 미장 참고 재알림 간격
    "HUMAN_ASK_COOLDOWN_KOR_SEC": 600, # 국장 참고 재알림 간격
    "MA20_PRICE_MARGIN_PCT_USA": 0.80, # 미장 MA20 거리
    "MA20_SLOPE_MARGIN_PCT_USA": 0.25, # 미장 MA20 기울기
    "MA20_PEAK_DROP_PCT_USA": 1.20,    # 미장 고점 대비
    "MA20_EARLY_5M_USA": 0.50,         # 미장 MA20 선행에 필요한 5분 하락
    "SIGNAL_CONFIRM_KOR_OPEN": 3,      # 국장 시초 확인 봉수 (시간 가드와 별개)
    "OPEN_QUIET_MINUTES": 10,          # 미장 장초반 자동매매 금지(분) / 국장 미사용
    # ★ 조기 하락전환: Supertrend가 아직 BULLISH여도 단기 고점 이탈을 감지
    "EARLY_BEARISH_ENABLED": True,
    "EARLY_BEARISH_DROP_1M": 0.22,      # 1분 하락폭(%)
    "EARLY_BEARISH_DROP_5M": 0.45,      # 5분 하락폭(%) — MA5 잡음 차단
    "EARLY_BEARISH_PEAK_LOOKBACK": 20,  # 최근 고점 탐색 봉수
    "EARLY_BEARISH_PEAK_DROP": 0.60,    # 최근 고점 대비 하락폭(%)
    "EARLY_BEARISH_MA_CONFIRM": True,   # 가격<MA5 + MA5 하락
    "EARLY_BEARISH_CONFIRM_COUNT": 3,   # KOR 조기 하락도 서로 다른 1분 완성봉 3회 확인
    "EARLY_BULL_HOLD_LOW_PCT": 1.20,    # 저점 대비 이 % 이상 반등 중이면 EARLY BEARISH 무시
    "MA20_FILTER_ENABLED": True,        # MA20+마진으로 ST보다 먼저 꺾기
    "MA20_PERIOD": 20,
    "MA20_PRICE_MARGIN_PCT": 0.20,      # 국장 가격이 MA20에서 이 % 이상 벌어져야
    "MA20_SLOPE_MARGIN_PCT": 0.12,      # 국장 5봉 MA20 기울기
    "MA20_PEAK_DROP_PCT": 0.80,         # 국장 당일 고점 대비 (오후 눌림 오인 방지)
    "SWITCH_UP_PERCENT": 0.30,
    "RAPID_RISE_PERCENT": 0.30,
    "RAPID_DROP_PERCENT": 0.30,
    "RAPID_DROP_PERCENT_KOR": 0.30,
    "RAPID_RISE_PERCENT_KOR": 0.30,
    "MIN_TREND_PERCENT": 0.10,         # Legacy / 현재 KOR Supertrend 미사용
    "MIN_TREND_PERCENT_USA": 0.15,
    # KAIROS식 AUTO 지지/저항 보조
    "AUTO_SR_ENABLED": True,
    "AUTO_SR_LOOKBACK": 80,
    "AUTO_SR_SWING": 2,
    "AUTO_SR_MIN_TOUCHES": 2,
    "AUTO_SR_TOLERANCE_ATR": 0.45,
    "AUTO_SR_TOLERANCE_PCT": 0.0006,
    "AUTO_SR_BREAK_PCT": 0.08,
    "AUTO_SR_BLOCK_PCT": 0.12,
    # ★ KOR CLEAR 전환 필터: 약한 4봉 반전을 줄이기 위해 KAMA 이격을 0.18%로 상향
    # STRONG(3봉)은 기존 조건을 그대로 유지한다.
    "KOR_CLEAR_FLIP_GAP_PCT": 0.18,      # Legacy / Supertrend 미사용
    "KOR_CLEAR_FLIP_MA20_PCT": 0.05,    # Legacy / Supertrend 미사용
    "KOR_CLEAR_FLIP_5M_PCT": 0.05,      # Legacy / Supertrend 미사용
    "INTEGRATED_MARGIN": True,
    "EXCHANGE_RATE": 1450.0,
    "OBSERVATION_MODE": True,          # 서버 시작 기본값: 자동매매 OFF(관망)
    # ==============================================================
    # GEOPOLITICAL SHOCK - 지정학적 충격 수동 Risk Event
    # /geo on  → 신규 자동 BUY 차단 / 기존 포지션 SELL 허용
    # /geo off → 정상 복귀
    # 수동 주문(is_manual=True)은 기존처럼 허용한다.
    # ==============================================================
    "GEOPOLITICAL_SHOCK_ENABLED": False,
    "GEOPOLITICAL_SHOCK_REASON": "",
    "GEOPOLITICAL_SHOCK_TS": 0.0,

    # ==============================================================
    # AI BRAIN V3 - QUANT+AI 공동 최종판정 / NEUTRAL 후보 처리
    # ==============================================================
    "AI_BRAIN_DYNAMIC_CONFIDENCE": True,
    "AI_BRAIN_SAME_DIR_MIN_CONF_LOW_QUALITY": 75,
    "AI_BRAIN_SAME_DIR_MIN_CONF_HIGH_QUALITY": 65,
    "AI_BRAIN_ENTRY_QUALITY_ENABLED": True,
    "AI_ENTRY_QUALITY_MIN": 45,
    "AI_ENTRY_QUALITY_STRONG": 65,
    "AI_ENTRY_ST_GAP_MIN_PCT_USA": 0.30,
    "AI_ENTRY_ST_GAP_MIN_PCT_KOR": 0.10,
    "AI_ENTRY_MA20_MIN_PCT_USA": 0.30,
    "AI_ENTRY_MA20_MIN_PCT_KOR": 0.10,
    "AI_ENTRY_RSI_HIGH_USA": 90.0,
    "AI_ENTRY_RSI_LOW_USA": 10.0,
    "AI_ENTRY_EXTERNAL_MIN_AGREE": 2,
    "AI_FINAL_SWITCH_COOLDOWN_SEC": 300,
    "CLOSE_REASSESS_WAIT_SEC": 2.0,       # 기존 포지션 매도 체결 후 재판단 대기

    # ==============================================================
    # AI BRAIN CALL COUNTER (9.18.03)
    # Quant 결과를 AI가 검증하고 신규 진입 위험을 차단한다.
    # ==============================================================
    "AI_BRAIN_ENABLED": True,

    # ==========================================================
    # AI BRAIN FINAL DECISION MODE
    # ----------------------------------------------------------
    # Quant = 기술적 방향 판단
    # AI    = 시장상황/외부지표/리스크를 반영한 독립 방향 판단
    #
    # 같은 방향:
    #   AI confidence는 진입품질에 따라 65~75 이상 요구
    #
    # 반대 방향:
    #   무조건 매매 차단
    #
    # 한쪽 NEUTRAL:
    #   반대 의견이 아니므로 Quant 방향을 CANDIDATE로 인정
    #
    # 같은 방향:
    #   기존 confidence / 진입품질 조건을 적용
    # ==========================================================
    "AI_BRAIN_MIN_CONFIDENCE": 65,
    "AI_BRAIN_OVERRIDE_MIN_CONFIDENCE": 85,
    "AI_BRAIN_BLOCK_HIGH_RISK": True,
    "AI_BRAIN_ALLOW_OVERRIDE_HIGH_RISK": False,
    "AI_BRAIN_ALLOW_AI_ONLY_ENTRY": False,

    "AI_BRAIN_RETRY_SEC": 300,
    # 퀀트는 매 루프(약 10초) 계속 계산한다.
    # Gemini는 Quant 방향 전환 시 즉시 호출하고,
    # 같은 방향이 유지되어도 마지막 호출 후 5분마다 재평가한다.
    "AI_BRAIN_LAST_TS": 0.0,
    "AI_BRAIN_LAST_RESULT": None,
    # Gemini가 실제로 판단한 원판단(BULLISH/BEARISH/NEUTRAL)을 보존한다.
    # entry_allowed / 재진입 cooldown 때문에 실행 decision이 NEUTRAL로 바뀌어도
    # Google Sheets E열에는 Gemini 원판단을 표시하기 위해 사용한다.
    "AI_ORIGINAL_DIRECTION": "NEUTRAL",
    "AI_BRAIN_BLOCKED_KEY": "",
    "AI_BRAIN_BLOCKED_UNTIL": 0.0,
    # Gemini가 최종 결정한 방향의 단일 표시값.
    # AI_TREND_DIRECTION = AI_FINAL_DIRECTION = BULLISH / BEARISH / NEUTRAL
    "AI_TREND_DIRECTION": "NEUTRAL",
    "AI_FINAL_DIRECTION": "NEUTRAL",
    "LAST_EXECUTED_SIGNAL": "NEUTRAL",
    "LAST_AI_SWITCH_TS": 0.0,
    "AI_BRAIN_VERSION": "9.22.11-SHEET-ACTION",
    # Google Sheets TRADING E열: Gemini 방향이 아니라 실제 현재 매매 행동을 표시
    # 예: BEARISH + entry_allowed=False → "인버스 매수 대기"
    "AI_SHEET_ACTION": "관망",
    "PREFLIGHT_ENABLED": True,
    "RISK_GATE_ENABLED": True,
    "TRADE_INTENT_TRACE": True,
    # 자동매수는 총 목표수량을 70%/30%로 단계 분할한다. 각 단계 내부에서는 기존 보충주문을 유지한다.
    "AUTO_BUY_SPLIT_ENABLED": True,
    "AUTO_BUY_SPLIT_FIRST_RATIO": 0.70,
    "AUTO_BUY_SPLIT_CONFIRM_SEC": 20,
    "AUTO_BUY_SPLIT_ATTEMPTS_PER_STAGE": 3,
    "GEMINI_CALL_TOTAL": 0,
    "GEMINI_CALL_AI_BRAIN": 0,
    "GEMINI_CALL_PREMARKET": 0,
    "GEMINI_CALL_POST_REVIEW": 0,
    "GEMINI_CALL_KOR": 0,
    "GEMINI_CALL_USA": 0,
    # 장전 1회 진입 전략
    # KOR: 장 시작 60분 전부터 5분 간격 관찰 → 장 시작 30분 전부터 10분 간격 Telegram 리포트
    # USA: 장 시작 120분 전부터 10분 간격 관찰/리포트 → 장 시작 10분 전 Gemini 1회
    "PREMARKET_OBSERVE_MINUTES": 60,
    # KOR 장전 데이터는 1시간 누적 유지. Telegram 리포트는 개장 30분 전부터 10분 간격.
    "PREMARKET_SNAPSHOT_INTERVAL_SEC": 300,
    "KOR_PREMARKET_REPORT_MINUTES_BEFORE": 30,
    "KOR_PREMARKET_REPORT_INTERVAL_SEC": 600,
    "USA_PREMARKET_OBSERVE_MINUTES": 120,
    "USA_PREMARKET_SNAPSHOT_INTERVAL_SEC": 600,
    "USA_PREMARKET_REPORT_INTERVAL_SEC": 600,
    "PREMARKET_AI_MINUTES_BEFORE": 10,
    "PREMARKET_HISTORY_MAX": 20,
    "USA_PREMARKET_HISTORY_MAX": 20,

    # ==============================================================
    # TELEGRAM 장전 뉴스 리포트 (KST)
    # 19:00부터 10분 간격으로 신규 중요 뉴스만 검색/전송.
    # 22:20에는 당일 누적 장전 뉴스 최종 요약을 1회 전송.
    # 가격/엔진 신호용 장전 리포트와 완전히 독립적으로 동작한다.
    # ==============================================================
    "NEWS_REPORT_ENABLED": True,
    "NEWS_REPORT_START_KST": "1900",
    "NEWS_REPORT_END_KST": "2230",
    "NEWS_REPORT_INTERVAL_SEC": 600,
    "NEWS_REPORT_FINAL_KST": "2220",
    "NEWS_REPORT_MAX_ITEMS": 5,
    "NEWS_REPORT_FINAL_MAX_ITEMS": 8,
    "NEWS_REPORT_MIN_IMPORTANCE": 3,

    "PREMARKET_FINAL_SIGNAL": "NEUTRAL",
    "PREMARKET_SIGNAL_STRENGTH": "NEUTRAL",
    "PREMARKET_AI_COMMENT": "",
    "PREMARKET_DECISION_TS": 0.0,
    "PREMARKET_ENTRY_ATTEMPTED": False,
    "PREMARKET_HOLD_ACTIVE": False,
    "PREMARKET_SESSION_DATE": "",

    # 국장 개장 후 K200 선물 ↔ KODEX 방향 괴리 감시
    # 개장 직후 90분(09:00~10:30)을 5분 간격으로 감시하고,
    # 최근 10분 변화율이 유의미하게 반대 방향이면 Telegram 1회 알림
    "KOR_DIVERGENCE_MONITOR_ENABLED": True,
    "KOR_DIVERGENCE_MONITOR_END_KST": "1030",
    "KOR_DIVERGENCE_SNAPSHOT_INTERVAL_SEC": 300,
    "KOR_DIVERGENCE_WINDOW_MINUTES": 10,
    "KOR_DIVERGENCE_FUTURES_MIN_PCT": 0.25,
    "KOR_DIVERGENCE_ETF_MIN_PCT": 0.05,
    "KOR_DIVERGENCE_ALERT_COOLDOWN_SEC": 1200,
    "KOR_DIVERGENCE_RESET_SEC": 600,
    # 1차 괴리 후 K200 선물 방향반전 + ETF 확인 시 🔴 위험 경고
    "KOR_DIVERGENCE_RISK_ESCALATE_ENABLED": True,
    "KOR_DIVERGENCE_RISK_PERSIST_MINUTES": 10,
    "KOR_DIVERGENCE_RISK_FUTURES_REVERSAL_MIN_PCT": 0.20,
    "KOR_DIVERGENCE_RISK_ETF_CONFIRM_MIN_PCT": 0.15,
    "KOR_DIVERGENCE_RISK_ALERT_COOLDOWN_SEC": 1200,
    "KOR_DIVERGENCE_RISK_LAST_ALERT_TS": 0.0,
    "KOR_DIVERGENCE_RISK_ACTIVE": False,
    "KOR_DIVERGENCE_LAST_ALERT_TS": 0.0,
    "KOR_DIVERGENCE_ACTIVE": "",
    "KOR_DIVERGENCE_HISTORY": [],
}

# 잔고 캐시
BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
}

# 장전 알림 플래그
KOR_NOTIFY_DONE = False
USA_EARLY_NOTIFY_DONE = False
USA_OPEN_NOTIFY_DONE = False

# 장전 1시간 관찰 이력 (Gemini 최종판단 시 추세로 전달)
PREMARKET_HISTORY = {"KOR": [], "USA": []}
PREMARKET_LAST_SNAPSHOT_TS = {"KOR": 0.0, "USA": 0.0}
KOR_PREMARKET_LAST_REPORT_TS = 0.0

# 텔레그램 장전 뉴스 리포트 상태
PREMARKET_NEWS_STATE = {
    "date": "",
    "last_check_ts": 0.0,
    "final_sent": False,
    "seen_keys": set(),
    "collected": [],
}

# 국장 개장 직후 K200 선물 ↔ KODEX 방향 괴리 감시 이력
KOR_DIVERGENCE_HISTORY = []
KOR_DIVERGENCE_LAST_SNAPSHOT_TS = 0.0
KOR_DIVERGENCE_LAST_ALERT_TS = 0.0
KOR_DIVERGENCE_ACTIVE = ""
KOR_DIVERGENCE_RISK_LAST_ALERT_TS = 0.0
KOR_DIVERGENCE_RISK_ACTIVE = False


spreadsheet = None
MODE_KEEPALIVE_LOG_INTERVAL_SEC = 300
EVENT_KEEPALIVE_LOG_INTERVAL_SEC = 300
_LAST_MODE_KEEPALIVE_LOG = {}
_LAST_EVENT_KEEPALIVE_LOG = {}

# TRADING SUMMARY(P열) 중복 기록 방지
# 같은 컬럼 + 완전히 동일한 메시지가 짧은 시간 안에 여러 스레드에서 들어오면
# 최초 1회만 시트에 기록합니다. (파일 로그/텔레그램/실제 매매 로직에는 영향 없음)
SHEET_LOG_DEDUP = {}
SHEET_LOG_DEDUP_TTL_SEC = 60.0
SHEET_LOG_DEDUP_LOCK = threading.Lock()
SHEET_LOG_INSERT_LOCK = threading.Lock()

# Google Sheets API 429 보호
SHEET_QUOTA_COOLDOWN_SEC = 65.0
SHEET_QUOTA_BLOCK_UNTIL = 0.0
SHEET_QUOTA_LAST_LOG_TS = 0.0
SHEET_QUOTA_LOCK = threading.Lock()

def _sheet_quota_is_blocked():
    return time.time() < float(SHEET_QUOTA_BLOCK_UNTIL or 0.0)

def _sheet_quota_mark_blocked(reason="429"):
    global SHEET_QUOTA_BLOCK_UNTIL, SHEET_QUOTA_LAST_LOG_TS
    now = time.time()
    with SHEET_QUOTA_LOCK:
        SHEET_QUOTA_BLOCK_UNTIL = now + SHEET_QUOTA_COOLDOWN_SEC
        if now - SHEET_QUOTA_LAST_LOG_TS >= 10:
            log_to_file(f"⏸️ [SHEETS QUOTA] {reason} → Google Sheets 요청 {int(SHEET_QUOTA_COOLDOWN_SEC)}초 보호대기")
            SHEET_QUOTA_LAST_LOG_TS = now


# ==============================================================================
# 4. Holidays & Trading Day Check
# ==============================================================================
KOR_HOLIDAYS = [
    "2026-01-01",  # 신정
    "2026-02-16", "2026-02-17", "2026-02-18",  # 설날
    "2026-03-02",  # 삼일절 대체
    "2026-05-05",  # 어린이날
    "2026-05-25",  # 부처님오신날 대체
    "2026-08-17",  # 광복절 대체
    "2026-09-24", "2026-09-25", "2026-09-28",  # 추석
    "2026-10-05",  # 개천절 대체
    "2026-10-09",  # 한글날
    "2026-12-25",  # 성탄절
    "2026-12-31",  # 연말 휴장
]

USA_HOLIDAYS = [
    "2026-01-01",  # New Year's Day
    "2026-01-19",  # MLK Day
    "2026-02-16",  # Presidents' Day
    "2026-04-03",  # Good Friday
    "2026-05-25",  # Memorial Day
    "2026-06-19",  # Juneteenth
    "2026-07-03",  # Independence Day Observed
    "2026-09-07",  # Labor Day
    "2026-11-26",  # Thanksgiving
    "2026-12-25",  # Christmas
]


def is_trading_day(mode="KOR"):
    """현재 모드의 타임존 기준 주말/공휴일 여부 반환"""
    try:
        if mode == "USA":
            tz = pytz.timezone("America/New_York")
            holidays = USA_HOLIDAYS
        else:
            tz = pytz.timezone("Asia/Seoul")
            holidays = KOR_HOLIDAYS
        now = datetime.now(tz)
    except Exception:
        now = datetime.now()
        holidays = USA_HOLIDAYS if mode == "USA" else KOR_HOLIDAYS

    today_str = now.strftime("%Y-%m-%d")
    weekday = now.weekday()  # 0=월 ~ 6=일

    if weekday >= 5:
        return False, f"주말 ({now.strftime('%A')})"
    if today_str in holidays:
        return False, f"지정 공휴일 ({today_str})"
    return True, "정상 개장일"


def is_usa_regular_hours(now_ny=None) -> bool:
    """뉴욕 정규장 09:30~16:00 ET. DST면 KST 22:30~05:00, 표준시면 23:30~06:00."""
    now_ny = now_ny or datetime.now(ZoneInfo("America/New_York"))
    if now_ny.weekday() >= 5:
        return False
    hm = now_ny.strftime("%H%M")
    return "0930" <= hm < "1600"


def is_session_open_quiet(mode=None) -> bool:
    """장 시작 후 N분(기본 10분)은 자동 매매·신호 확정 없음. 수동 /sw 는 허용."""
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR").upper()
    minutes = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
    minutes = max(0, min(minutes, 30))
    if minutes <= 0:
        return False
    # KOR: 시초 시간 가드를 사용하지 않는다.
    #       KOR Supertrend는 시간 가드 없이 완료봉 확인만 사용한다.
    if mode == "KOR":
        return False
    if mode == "USA":
        now = datetime.now(ZoneInfo("America/New_York"))
        start = now.replace(hour=9, minute=30, second=0, microsecond=0)
        return start <= now < start + timedelta(minutes=minutes)
    return False


# ==============================================================================
# 5. Config & Logging Utilities
# ==============================================================================
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    print("❌ [CONFIG] config.json 파일이 존재하지 않습니다.")
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")


CONFIG = load_config()

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_OK = True
except Exception:
    genai = None
    genai_types = None
    _GENAI_OK = False

GEMINI_ENABLED = bool(CONFIG.get("GEMINI_ENABLED", True))
GEMINI_API_KEY = str(CONFIG.get("GEMINI_API_KEY") or "").strip()
GEMINI_API_KEY2 = str(CONFIG.get("GEMINI_API_KEY2") or "").strip()
GEMINI_API_KEY_PAYED = str(CONFIG.get("GEMINI_API_KEY_PAYED") or "").strip()
GEMINI_MODEL = str(CONFIG.get("GEMINI_MODEL") or "gemini-3.7-flash").strip()
GEMINI_MODEL = GEMINI_MODEL.replace("models/", "").strip()
if GEMINI_MODEL.lower() in {
    "gemini-2.0-flash", "gemini-2.0-flash-001",
    "gemini-2.5-flash", "gemini-2.5-flash-preview-05-20",
    "gemini-2.5-flash-preview-09-2025",
}:
    GEMINI_MODEL = "gemini-3.7-flash"

GEMINI_MODEL_FALLBACKS = [
    GEMINI_MODEL,
    "gemini-3.5-flash",
]
GEMINI_MODEL_FALLBACKS = list(dict.fromkeys(GEMINI_MODEL_FALLBACKS))

# Gemini 호출 우선순위:
# 1) 시장별 무료키 + 지정모델
# 2) 시장별 무료키 + 3.5 fallback
# 3) 유료키 + 지정모델
# 4) 유료키 + 3.5 fallback
# 즉, 무료키에서 503/429 등이 발생했다고 바로 유료키로 가지 않고
# 무료 3.5 fallback을 먼저 시도한다. 다음 호출에서는 다시 지정모델부터 시작한다.
# 시장별 무료 프로젝트 분리
# - KOR: GEMINI_API_KEY  (무료 프로젝트 A)
# - USA: GEMINI_API_KEY2 (무료 프로젝트 B)
# - 무료 키 호출 실패 시에만 GEMINI_API_KEY_PAYED 로 fallback
# 중요: 서로 다른 무료 키를 서로의 시장에 섞어 쓰지 않는다.
GEMINI_API_KEY_CANDIDATES = []  # 하위 호환/상태 표시용

def _gemini_key_candidates_for_market(market_type):
    """시장별 무료 키 1개 + 유료 fallback 1개만 반환한다."""
    market_type = str(market_type or "").strip().upper()

    if market_type == "KOR":
        free_label, free_key = "FREE-KOR", GEMINI_API_KEY
    elif market_type == "USA":
        free_label, free_key = "FREE-USA", GEMINI_API_KEY2
    else:
        # 시장을 모르는 호출은 기존 기본 키만 사용하고,
        # 실패 시 유료 키로 이어간다.
        free_label, free_key = "FREE", GEMINI_API_KEY

    candidates = []
    if free_key:
        candidates.append((free_label, free_key))
    if GEMINI_API_KEY_PAYED and GEMINI_API_KEY_PAYED not in [k for _, k in candidates]:
        candidates.append(("PAYED", GEMINI_API_KEY_PAYED))
    return candidates

# 로드 로그용: 두 무료 키와 유료 fallback의 존재 여부만 표시
for _label, _key in (
    ("FREE-KOR", GEMINI_API_KEY),
    ("FREE-USA", GEMINI_API_KEY2),
    ("PAYED", GEMINI_API_KEY_PAYED),
):
    if _key and _key not in [k for _, k in GEMINI_API_KEY_CANDIDATES]:
        GEMINI_API_KEY_CANDIDATES.append((_label, _key))


# 터미널 실시간 모니터: 파일에는 전체 로그를 남기고, 화면에는 상태 전환/매매 전환 중심만 출력
TERMINAL_TRANSITION_KEYWORDS = (
    "[MODE]", "[SIGNAL]", "[CLOSE]", "[RE-ENTRY]", "[SWITCH]", "[TRANSITION]",
    "[ENTRY]", "[EXIT]", "[BUY]", "[SELL]", "[ORDER]",
    "[HARD_STOP]", "[SOFT_STOP]", "[COOLDOWN]",
    "[SHUTDOWN]", "[MARKET_CLOSE]", "[MARKET START]",
    "[SETTING]", "[GEMINI]", "[AI SWITCH]", "[REVERSE]",
    "[EARLY BULLISH]", "[EARLY BEARISH]",
    "전환", "진입", "청산", "손절", "재매수 금지",
)

TERMINAL_ALWAYS_KEYWORDS = (
    "[SYSTEM]", "[ERROR]", "❌", "⚠️", "🚨",
)

def _should_print_terminal_log(msg):
    """터미널에는 전환/주문/리스크/오류 중심 로그만 출력한다.

    파일 로그(server_YYYYMMDD.log)는 기존처럼 전체 로그를 보존한다.
    터미널은 장시간 실행 시 반복적인 데이터/하트비트 로그를 줄여
    KOR↔USA, BULLISH↔BEARISH, 진입/청산, 손절 등의 변화가 잘 보이도록 한다.
    """
    text = str(msg or "")
    if not text:
        return False

    # Supertrend는 매 루프 파일에 기록되므로, 화면에는 실제 상태 변화만 표시한다.
    if "[SUPERTREND]" in text:
        m = re.search(r"이전=\s*([A-Z_]+)→\s*([A-Z_]+)", text)
        if m:
            return m.group(1) != m.group(2)
        return False

    return (
        any(k in text for k in TERMINAL_ALWAYS_KEYWORDS)
        or any(k in text for k in TERMINAL_TRANSITION_KEYWORDS)
    )


def log_to_file(msg):
    """로그를 ~/src/trading/logs/server_YYYYMMDD.log 에 기록한다.

    - 날짜가 바뀌면 자동으로 새 로그 파일 생성
    - 기존 호출부는 모두 log_to_file() 그대로 사용 가능
    - kis_csv_data 는 가격/수집 데이터 전용으로 유지
    - 터미널 실행일 때만 print
    """
    now = datetime.now()
    ts = now.strftime("%Y-%m-%d %H:%M:%S")
    formatted_msg = f"[{ts}] {msg}"
    daily_log_file = os.path.join(
        LOG_DIR,
        f"server_{now.strftime('%Y%m%d')}.log",
    )

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(daily_log_file, "a", encoding="utf-8") as f:
            f.write(f"{formatted_msg}\n")
    except Exception:
        pass

    try:
        if sys.stdout.isatty() and _should_print_terminal_log(msg):
            print(formatted_msg, flush=True)
    except Exception:
        pass


if GEMINI_ENABLED and GEMINI_API_KEY_CANDIDATES and _GENAI_OK:
    key_labels = ",".join(label for label, _ in GEMINI_API_KEY_CANDIDATES)
    log_to_file(f"🧠 [GEMINI] 로드 MODEL={GEMINI_MODEL} KEYS={key_labels} | KOR=FREE-KOR USA=FREE-USA FALLBACK=PAYED")
else:
    log_to_file("⚠️ [GEMINI] 키/모듈 없음 → 장전 AI 생략")


def _is_neutral_ai_telegram_message(msg):
    """
    Gemini가 NEUTRAL/WAIT로 판단한 AI 판단 메시지는 Telegram으로 보내지 않는다.
    실제 주문/손절/오류 알림은 기존대로 별도 메시지이므로 이 필터의 대상이 아니다.
    """
    text = str(msg or "")
    neutral_markers = (
        "AI 최종 방향] NEUTRAL",
        "AI FINAL: WAIT / NEUTRAL",
        "AI FINAL=NEUTRAL",
        "의견: ⚪ 중립",
    )
    return any(marker in text for marker in neutral_markers)


def send_telegram_message(msg):
    """3) 텔레그램: 실제 체결/청산/명령 응답 + 유효한 AI 판단만 전송."""
    if _is_neutral_ai_telegram_message(msg):
        log_to_file("⏭️ [TELEGRAM] AI NEUTRAL/WAIT 판단 → Telegram 전송 생략")
        return False

    token = CONFIG.get("TELEGRAM_TOKEN")
    chat_id = CONFIG.get("CHAT_ID")
    if not token or not chat_id:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    # 기본은 HTML 유지. 단, HTML 문법 오류(400)가 나면 parse_mode 없이 1회 재전송한다.
    # 이렇게 하면 특수문자/가격/로그 문자열 때문에 Telegram이 전체 메시지를 거부해도
    # 알림 자체는 놓치지 않는다.
    payload = {"chat_id": chat_id, "text": str(msg), "parse_mode": "HTML"}

    try:
        response = requests.post(url, json=payload, timeout=4)
        if response.ok:
            return True

        # Telegram 400은 대개 HTML parse 오류이므로 원문 오류를 먼저 기록한다.
        if response.status_code == 400:
            detail = response.text[:500]
            log_to_file(f"⚠️ [TELEGRAM] HTML 발송 실패 400 | {detail}")

            # parse_mode 제거 후 재전송: 메시지 자체는 그대로 전달
            fallback_payload = {"chat_id": chat_id, "text": str(msg)}
            fallback = requests.post(url, json=fallback_payload, timeout=4)
            if fallback.ok:
                log_to_file("✅ [TELEGRAM] HTML 실패 → 일반 텍스트 재전송 성공")
                return True
            log_to_file(
                f"❌ [TELEGRAM] 일반 텍스트 재전송도 실패 "
                f"status={fallback.status_code} | {fallback.text[:500]}"
            )
            return False

        response.raise_for_status()
        return True

    except requests.exceptions.Timeout:
        log_to_file("⏰ [TELEGRAM] 발송 시간 초과 (Timeout 4s) - 메시지 스킵")
    except requests.exceptions.RequestException as e:
        log_to_file(f"❌ [TELEGRAM] 발송 실패: {e}")
    except Exception as e:
        log_to_file(f"❌ [TELEGRAM] 알 수 없는 예외: {e}")
    return False


def log_to_all(column, log_msgs):
    """2) 중요 로그 → 파일 + 구글시트 TRADING. 텔레그램 없음.
    신호전환, 체결, 손절, 셧다운, 장마감, 모드변경만.
    """
    combined_msg = (
        "\n".join(str(m) for m in log_msgs if m)
        if isinstance(log_msgs, (list, tuple))
        else str(log_msgs)
    )
    if not combined_msg:
        return
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)

def is_observation_mode() -> bool:
    """
    현재 자동매매 관망 상태를 반환한다.
    서버 시작 시에는 True(자동매매 OFF)이며 /auto on|off 로 전환한다.
    """
    return bool(OBSERVATION_MODE)


# ==============================================================================
# 3-1. AI Trade Journal — 실제 체결 기반 거래 기억
# ==============================================================================
def _trade_journal_default():
    return {
        "version": 1,
        "updated_at": "",
        "trades": [],
        "open_positions": {},
    }


def _trade_journal_load():
    """거래 저널을 읽는다. 파일이 없거나 깨졌으면 빈 구조로 시작한다."""
    try:
        if not os.path.exists(TRADE_JOURNAL_PATH):
            return _trade_journal_default()
        with open(TRADE_JOURNAL_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _trade_journal_default()
        data.setdefault("version", 1)
        data.setdefault("updated_at", "")
        data.setdefault("trades", [])
        data.setdefault("open_positions", {})
        if not isinstance(data["trades"], list):
            data["trades"] = []
        if not isinstance(data["open_positions"], dict):
            data["open_positions"] = {}
        return data
    except Exception as e:
        log_to_file(f"⚠️ [TRADE JOURNAL] 읽기 실패 → 빈 저널 사용: {e}")
        return _trade_journal_default()


def _trade_journal_save(data):
    """저널을 임시 파일에 저장한 뒤 원자적으로 교체한다."""
    try:
        os.makedirs(os.path.dirname(TRADE_JOURNAL_PATH), exist_ok=True)
        data["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        temp_path = TRADE_JOURNAL_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, TRADE_JOURNAL_PATH)
        return True
    except Exception as e:
        log_to_file(f"⚠️ [TRADE JOURNAL] 저장 실패: {e}")
        return False


def _trade_journal_context_from_live():
    """진입 당시의 Quant/AI 판단을 보존한다. 수동 주문이면 참고 정보로만 저장한다."""
    pipeline = LIVE_CONFIG.get("AI_BRAIN_LAST_RESULT")
    q = pipeline.get("quant", {}) if isinstance(pipeline, dict) else {}
    a = pipeline.get("ai", {}) if isinstance(pipeline, dict) else {}
    f = pipeline.get("final", {}) if isinstance(pipeline, dict) else {}

    return {
        "quant_direction": _ai_norm_direction(q.get("TREND_DIRECTION", "NEUTRAL")),
        "quant_state": str(q.get("MARKET_STATE", ""))[:80],
        "ai_direction": _ai_norm_direction(a.get("direction", "NEUTRAL")),
        "ai_action": _ai_norm_action(a.get("action", "WAIT")),
        "ai_confidence": int(_ai_num(a.get("confidence", 0), 0)),
        "ai_risk": _ai_norm_risk(a.get("risk", "MEDIUM")),
        "final_direction": _ai_norm_direction(f.get("direction", "NEUTRAL")),
        "final_source": str(f.get("source", ""))[:60],
        "final_reason": str(f.get("reason", "") or a.get("reason", ""))[:180],
        "premarket_signal": str(LIVE_CONFIG.get("PREMARKET_FINAL_SIGNAL", ""))[:20],
        "premarket_strength": str(LIVE_CONFIG.get("PREMARKET_SIGNAL_STRENGTH", ""))[:20],
        "premarket_comment": str(LIVE_CONFIG.get("PREMARKET_AI_COMMENT", ""))[:180],
    }


def record_trade_journal_fill(
    mode,
    ticker,
    side,
    filled_qty,
    fill_price,
    is_manual=False,
    order_no="",
    order_price=0.0,
):
    """
    실제 체결된 BUY/SELL만 저널에 반영한다.

    BUY:
      - 같은 종목의 분할체결을 가중평균으로 하나의 open position으로 합친다.

    SELL:
      - 부분매도는 open position의 누적 청산수량/대금에 반영한다.
      - 전량 청산되면 하나의 completed trade로 확정한다.
      - 손익은 실제 체결 평균가와 실제 진입 평균가로만 계산한다.
    """
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    try:
        qty = float(filled_qty or 0)
        price = float(fill_price or 0)
    except Exception:
        return False

    if mode not in ("KOR", "USA") or not ticker or side not in ("BUY", "SELL"):
        return False
    if qty <= 0 or price <= 0:
        return False

    data = _trade_journal_load()
    key = f"{mode}:{ticker}"
    positions = data.setdefault("open_positions", {})
    trades = data.setdefault("trades", [])
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    now_iso = now.isoformat()

    if side == "BUY":
        p = positions.get(key)
        if not isinstance(p, dict) or float(p.get("open_qty", 0) or 0) <= 0:
            ctx = _trade_journal_context_from_live()
            positions[key] = {
                "mode": mode,
                "ticker": ticker,
                "entry_ts": time.time(),
                "entry_time": now_iso,
                "entry_qty": qty,
                "open_qty": qty,
                "entry_cost": qty * price,
                "entry_avg_price": price,
                "entry_source": "MANUAL" if is_manual else "AUTO",
                "entry_order_no": str(order_no or ""),
                "entry_order_price": float(order_price or 0),
                "entry_context": ctx,
                "exit_qty_accum": 0.0,
                "exit_proceeds_accum": 0.0,
                "last_update_time": now_iso,
            }
        else:
            old_qty = float(p.get("open_qty", 0) or 0)
            old_cost = float(p.get("entry_cost", 0) or 0)
            new_qty = old_qty + qty
            new_cost = old_cost + qty * price
            p["entry_qty"] = float(p.get("entry_qty", old_qty) or old_qty) + qty
            p["open_qty"] = new_qty
            p["entry_cost"] = new_cost
            p["entry_avg_price"] = new_cost / new_qty if new_qty > 0 else 0.0
            p["entry_source"] = "MIXED" if str(p.get("entry_source", "")) != ("MANUAL" if is_manual else "AUTO") else p.get("entry_source")
            p["last_update_time"] = now_iso

        _trade_journal_save(data)
        log_to_file(
            f"🧠 [TRADE JOURNAL] BUY 반영 {mode}/{ticker} "
            f"{qty:g}주 @ {price:.4f} | open={float(positions[key].get('open_qty', 0) or 0):g}"
        )
        return True

    p = positions.get(key)
    if not isinstance(p, dict) or float(p.get("open_qty", 0) or 0) <= 0:
        # 9.20.3 이전에 이미 보유하던 종목은 진입정보가 저널에 없을 수 있다.
        # 이 경우 허위 P&L을 만들지 않고 unmatched exit만 남긴다.
        unmatched = {
            "id": f"UNMATCHED-{int(time.time()*1000)}",
            "mode": mode,
            "ticker": ticker,
            "entry_missing": True,
            "exit_time": now_iso,
            "exit_qty": qty,
            "exit_avg_price": price,
            "exit_source": "MANUAL" if is_manual else "AUTO",
            "order_no": str(order_no or ""),
            "result": "EXIT_ONLY",
            "realized_pnl_pct": None,
        }
        trades.append(unmatched)
        if len(trades) > TRADE_JOURNAL_MAX_TRADES:
            del trades[:-TRADE_JOURNAL_MAX_TRADES]
        _trade_journal_save(data)
        log_to_file(
            f"⚠️ [TRADE JOURNAL] {mode}/{ticker} 기존 보유 진입정보 없음 → "
            f"손익 없이 EXIT_ONLY 기록"
        )
        return True

    open_qty = float(p.get("open_qty", 0) or 0)
    sell_qty = min(qty, open_qty)
    if sell_qty <= 0:
        return False

    p["exit_qty_accum"] = float(p.get("exit_qty_accum", 0) or 0) + sell_qty
    p["exit_proceeds_accum"] = (
        float(p.get("exit_proceeds_accum", 0) or 0) + sell_qty * price
    )
    p["open_qty"] = max(0.0, open_qty - sell_qty)
    p["last_exit_time"] = now_iso
    p["last_exit_source"] = "MANUAL" if is_manual else "AUTO"
    p["last_exit_order_no"] = str(order_no or "")
    p["last_update_time"] = now_iso

    if p["open_qty"] > 1e-8:
        positions[key] = p
        _trade_journal_save(data)
        log_to_file(
            f"🧠 [TRADE JOURNAL] SELL 부분청산 반영 {mode}/{ticker} "
            f"{sell_qty:g}주 @ {price:.4f} | 잔여={p['open_qty']:g}"
        )
        return True

    entry_avg = float(p.get("entry_avg_price", 0) or 0)
    exit_qty = float(p.get("exit_qty_accum", 0) or 0)
    exit_proceeds = float(p.get("exit_proceeds_accum", 0) or 0)
    exit_avg = exit_proceeds / exit_qty if exit_qty > 0 else 0.0

    realized_pnl_pct = (
        ((exit_avg - entry_avg) / entry_avg) * 100.0
        if entry_avg > 0 and exit_avg > 0
        else None
    )

    trade = {
        "id": f"{mode}-{ticker}-{int(float(p.get('entry_ts', time.time())))}",
        "mode": mode,
        "ticker": ticker,
        "entry_time": p.get("entry_time", ""),
        "entry_qty": float(p.get("entry_qty", 0) or 0),
        "entry_avg_price": entry_avg,
        "entry_source": p.get("entry_source", ""),
        "entry_order_no": p.get("entry_order_no", ""),
        "entry_context": p.get("entry_context", {}),
        "exit_time": now_iso,
        "exit_qty": exit_qty,
        "exit_avg_price": exit_avg,
        "exit_source": p.get("last_exit_source", ""),
        "exit_order_no": p.get("last_exit_order_no", ""),
        "realized_pnl_pct": realized_pnl_pct,
        "result": (
            "WIN" if realized_pnl_pct is not None and realized_pnl_pct > 0
            else "LOSS" if realized_pnl_pct is not None and realized_pnl_pct < 0
            else "FLAT" if realized_pnl_pct is not None
            else "PNL_UNAVAILABLE"
        ),
    }

    trades.append(trade)
    if len(trades) > TRADE_JOURNAL_MAX_TRADES:
        del trades[:-TRADE_JOURNAL_MAX_TRADES]
    positions.pop(key, None)
    _trade_journal_save(data)

    pnl_text = (
        f"{realized_pnl_pct:+.2f}%"
        if realized_pnl_pct is not None
        else "N/A"
    )
    log_to_file(
        f"✅ [TRADE JOURNAL] {mode}/{ticker} 거래완료 "
        f"진입={entry_avg:.4f} → 청산={exit_avg:.4f} | PNL={pnl_text}"
    )
    return True


def get_trade_journal_context(market_type, limit=8):
    """최근 실제 완료거래만 요약해 AI 입력에 제공한다."""
    market_type = str(market_type or "").upper().strip()
    data = _trade_journal_load()
    trades = [
        t for t in (data.get("trades") or [])
        if isinstance(t, dict)
        and str(t.get("mode", "")).upper() == market_type
        and not bool(t.get("entry_missing", False))
    ]
    recent = trades[-max(1, int(limit or 8)):]
    pnl_values = [
        float(t.get("realized_pnl_pct"))
        for t in trades
        if t.get("realized_pnl_pct") is not None
    ]
    wins = sum(1 for t in recent if t.get("result") == "WIN")
    losses = sum(1 for t in recent if t.get("result") == "LOSS")

    compact = []
    for t in recent:
        ctx = t.get("entry_context") or {}
        compact.append({
            "entry_time": t.get("entry_time", ""),
            "ticker": t.get("ticker", ""),
            "entry_avg": t.get("entry_avg_price", 0),
            "exit_avg": t.get("exit_avg_price", 0),
            "pnl_pct": t.get("realized_pnl_pct"),
            "result": t.get("result", ""),
            "entry_source": t.get("entry_source", ""),
            "quant": ctx.get("quant_direction", "NEUTRAL"),
            "ai": ctx.get("ai_direction", "NEUTRAL"),
            "confidence": ctx.get("ai_confidence", 0),
            "final": ctx.get("final_direction", "NEUTRAL"),
            "reason": ctx.get("final_reason", "")[:120],
        })

    return {
        "market": market_type,
        "completed_trade_count": len(trades),
        "recent_count": len(recent),
        "recent_win_count": wins,
        "recent_loss_count": losses,
        "recent_win_rate_pct": (
            (wins / (wins + losses)) * 100.0
            if (wins + losses) > 0 else None
        ),
        "all_recorded_avg_pnl_pct": (
            sum(pnl_values) / len(pnl_values) if pnl_values else None
        ),
        "recent_trades": compact,
    }




# ==============================================================================
# 3-2. AI Trade Review — 장마감 자동 복기
# ==============================================================================
def _ai_trade_review_default():
    return {
        "version": 1,
        "updated_at": "",
        "last_review": {},
        "reviews": [],
    }


def _ai_trade_review_load():
    """장마감 AI 복기 결과를 읽는다."""
    try:
        if not os.path.exists(AI_TRADE_REVIEW_PATH):
            return _ai_trade_review_default()
        with open(AI_TRADE_REVIEW_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _ai_trade_review_default()
        data.setdefault("version", 1)
        data.setdefault("updated_at", "")
        data.setdefault("last_review", {})
        data.setdefault("reviews", [])
        if not isinstance(data["last_review"], dict):
            data["last_review"] = {}
        if not isinstance(data["reviews"], list):
            data["reviews"] = []
        return data
    except Exception as e:
        log_to_file(f"⚠️ [AI REVIEW] 복기 파일 읽기 실패 → 빈 구조 사용: {e}")
        return _ai_trade_review_default()


def _ai_trade_review_save(data):
    """복기 결과를 임시 파일에 저장한 후 원자적으로 교체한다."""
    try:
        os.makedirs(os.path.dirname(AI_TRADE_REVIEW_PATH), exist_ok=True)
        data["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        temp_path = AI_TRADE_REVIEW_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, AI_TRADE_REVIEW_PATH)
        return True
    except Exception as e:
        log_to_file(f"⚠️ [AI REVIEW] 복기 파일 저장 실패: {e}")
        return False


def _ai_trade_review_parse_iso(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("Asia/Seoul"))
        return dt
    except Exception:
        return None


def get_ai_trade_review_context(market_type, limit=2):
    """최근 장마감 복기를 AI 입력용으로 압축한다."""
    market_type = str(market_type or "").upper().strip()
    data = _ai_trade_review_load()
    reviews = [
        r for r in (data.get("reviews") or [])
        if isinstance(r, dict)
        and str(r.get("market", "")).upper() == market_type
    ]
    recent = reviews[-max(1, int(limit or 2)):]
    compact = []

    for r in recent:
        compact.append({
            "review_time": r.get("review_time", ""),
            "trade_count": int(r.get("trade_count", 0) or 0),
            "win_rate_pct": r.get("win_rate_pct"),
            "avg_pnl_pct": r.get("avg_pnl_pct"),
            "key_lesson": str(r.get("key_lesson", ""))[:220],
            "successful_patterns": [
                str(x)[:160] for x in (r.get("successful_patterns") or [])[:3]
            ],
            "failure_patterns": [
                str(x)[:160] for x in (r.get("failure_patterns") or [])[:3]
            ],
            "timing_issues": [
                str(x)[:160] for x in (r.get("timing_issues") or [])[:3]
            ],
            "recommendations": [
                str(x)[:160] for x in (r.get("recommendations") or [])[:3]
            ],
        })

    return {
        "market": market_type,
        "review_count": len(reviews),
        "recent_reviews": compact,
    }


def _ai_review_trace_summary(market_type):
    """최근 AI 장마감 복기 상태를 한 줄 진단용으로 압축한다."""
    market_type = str(market_type or "").upper().strip()
    try:
        ctx = get_ai_trade_review_context(market_type, limit=2)
        recent = ctx.get("recent_reviews") or []
        last = recent[-1] if recent else {}
        return {
            "market": market_type,
            "review_count": int(ctx.get("review_count", 0) or 0),
            "recent_count": len(recent),
            "last_review_time": str(last.get("review_time", "") or ""),
            "last_trade_count": int(last.get("trade_count", 0) or 0),
            "last_win_rate_pct": last.get("win_rate_pct"),
            "last_avg_pnl_pct": last.get("avg_pnl_pct"),
            "last_key_lesson": str(last.get("key_lesson", "") or "")[:180],
        }
    except Exception as e:
        log_to_file(f"⚠️ [AI REVIEW TRACE] {market_type} 상태 조회 실패: {type(e).__name__}: {e}")
        return {"market": market_type, "review_count": 0, "recent_count": 0,
                "last_review_time": "", "last_trade_count": 0,
                "last_win_rate_pct": None, "last_avg_pnl_pct": None,
                "last_key_lesson": ""}


def log_ai_review_input_trace(market_type, snapshot):
    """AI BRAIN에 실제로 전달된 Trade Review 연결 상태를 로그로 남긴다."""
    market_type = str(market_type or "").upper().strip()
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    review = snapshot.get("trade_review") or {}
    recent = review.get("recent_reviews") or []
    trace = _ai_review_trace_summary(market_type)
    log_to_file(
        f"🔎 [AI REVIEW→BRAIN] {market_type} "
        f"review_count={review.get('review_count', 0)} "
        f"recent_in_input={len(recent)} "
        f"last_time={trace.get('last_review_time') or '-'} "
        f"last_trades={trace.get('last_trade_count', 0)} "
        f"last_winrate={trace.get('last_win_rate_pct') if trace.get('last_win_rate_pct') is not None else '-'} "
        f"last_avg_pnl={trace.get('last_avg_pnl_pct') if trace.get('last_avg_pnl_pct') is not None else '-'}"
    )
    if recent:
        last = recent[-1]
        log_to_file(f"🧠 [AI REVIEW INPUT] {market_type} lesson={str(last.get('key_lesson', '') or '없음')[:180]}")
    else:
        log_to_file(f"ℹ️ [AI REVIEW INPUT] {market_type} 전달할 최근 복기 없음")
    return trace


def log_ai_final_trace(market_type, pipeline):
    """AI BRAIN의 최종 판단을 Quant/AI/Final 한 줄로 추적한다."""
    market_type = str(market_type or "").upper().strip()
    pipeline = pipeline if isinstance(pipeline, dict) else {}
    quant = pipeline.get("quant") or {}
    ai = pipeline.get("ai") or {}
    final = pipeline.get("final") or {}
    log_to_file(
        f"🎯 [AI FINAL TRACE] {market_type} "
        f"Q={_ai_norm_direction(quant.get('direction', quant.get('TREND_DIRECTION', 'NEUTRAL')))} "
        f"AI={_ai_norm_direction(ai.get('direction', ai.get('AI_DIRECTION', 'NEUTRAL')))} "
        f"CONF={_ai_num(ai.get('confidence', ai.get('AI_CONFIDENCE', 0)), 0):.0f} "
        f"FINAL={_ai_norm_direction(final.get('direction', final.get('final_direction', 'NEUTRAL')))} "
        f"SOURCE={str(final.get('source', final.get('final_source', '')) or '-')} "
        f"ALLOWED={bool(final.get('entry_allowed', False))} "
        f"REASON={str(final.get('reason', final.get('final_reason', '')) or '-')[:220]}"
    )
    return final


def _schedule_post_close_ai_review(mode, delay_sec=5.0):
    """시장별 장마감 AI 복기를 1회 예약한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False

    scheduled = LIVE_CONFIG.get("_POST_CLOSE_REVIEW_SCHEDULED") or {}
    if bool(scheduled.get(mode)):
        return False

    scheduled[mode] = True
    LIVE_CONFIG["_POST_CLOSE_REVIEW_SCHEDULED"] = scheduled

    def _runner():
        try:
            wait_sec = max(0.0, float(delay_sec or 0.0))
            if wait_sec > 0:
                time.sleep(wait_sec)
            run_post_close_ai_review(mode)
        except Exception as e:
            log_to_file(
                f"⚠️ [AI REVIEW] {mode} 예약 복기 실행 예외: "
                f"{type(e).__name__}: {e}"
            )
        finally:
            current = LIVE_CONFIG.get("_POST_CLOSE_REVIEW_SCHEDULED") or {}
            current[mode] = False
            LIVE_CONFIG["_POST_CLOSE_REVIEW_SCHEDULED"] = current

    threading.Thread(
        target=_runner,
        name=f"AIReview-{mode}",
        daemon=True,
    ).start()

    log_to_file(
        f"🧠 [AI REVIEW] {mode} 장마감 후 자동 복기 예약 "
        f"(delay={float(delay_sec or 0):.1f}s)"
    )
    return True


def run_post_close_ai_review(mode):
    """
    장마감 후 실제 완료거래를 Gemini가 복기한다.
    복기 결과는 다음 장전 판단의 참고자료로만 사용한다.
    """
    market_type = str(mode or "").upper().strip()
    if market_type not in ("KOR", "USA"):
        return False

    try:
        journal = _trade_journal_load()
        trades = [
            t for t in (journal.get("trades") or [])
            if isinstance(t, dict)
            and str(t.get("mode", "")).upper() == market_type
            and not bool(t.get("entry_missing", False))
            and t.get("result") in ("WIN", "LOSS", "FLAT")
            and t.get("realized_pnl_pct") is not None
        ]

        state = _ai_trade_review_load()
        last_review = (state.get("last_review") or {}).get(market_type) or {}
        last_review_time = _ai_trade_review_parse_iso(
            last_review.get("last_exit_time", "")
        )

        if last_review_time is None:
            pending = trades[-20:]
        else:
            pending = []
            for trade in trades:
                exit_dt = _ai_trade_review_parse_iso(trade.get("exit_time", ""))
                if exit_dt is not None and exit_dt > last_review_time:
                    pending.append(trade)

        if not pending:
            log_to_file(
                f"ℹ️ [AI REVIEW] {market_type} 신규 완료거래 없음 → Gemini 복기 생략"
            )
            return False

        pending = pending[-20:]
        pnl_values = [float(t["realized_pnl_pct"]) for t in pending]
        wins = sum(1 for t in pending if t.get("result") == "WIN")
        losses = sum(1 for t in pending if t.get("result") == "LOSS")
        flats = sum(1 for t in pending if t.get("result") == "FLAT")

        trade_rows = []
        for trade in pending:
            ctx = trade.get("entry_context") or {}
            trade_rows.append({
                "entry_time": trade.get("entry_time", ""),
                "exit_time": trade.get("exit_time", ""),
                "ticker": trade.get("ticker", ""),
                "entry_source": trade.get("entry_source", ""),
                "entry_avg": trade.get("entry_avg_price"),
                "exit_avg": trade.get("exit_avg_price"),
                "pnl_pct": trade.get("realized_pnl_pct"),
                "result": trade.get("result", ""),
                "quant": ctx.get("quant_direction", "NEUTRAL"),
                "ai": ctx.get("ai_direction", "NEUTRAL"),
                "confidence": ctx.get("ai_confidence", 0),
                "final": ctx.get("final_direction", "NEUTRAL"),
                "reason": ctx.get("final_reason", ""),
                "premarket": ctx.get("premarket_signal", ""),
                "premarket_strength": ctx.get("premarket_strength", ""),
            })

        previous = get_ai_trade_review_context(market_type, limit=2)
        avg_pnl = sum(pnl_values) / len(pnl_values) if pnl_values else None

        prompt = f"""당신은 WaveEngine의 장마감 사후평가 AI다.

목적:
- 실제 완료거래를 냉정하게 복기한다.
- 성공 패턴, 실패 패턴, 진입 타이밍 문제를 찾는다.
- 다음 거래 판단에 참고할 교훈을 만든다.
- 주문을 실행하거나 기존 안전장치를 우회하지 않는다.
- 매매 파라미터를 자동으로 변경하라고 지시하지 않는다.

규칙:
1. 제공된 실제 거래 기록만 사용한다.
2. 표본이 적으면 일반화하지 않는다.
3. 과거 승패로 미래 수익을 보장하지 않는다.
4. Quant 방향과 AI 방향, 진입 타이밍을 구분한다.
5. 단순히 수익이면 좋은 전략, 손실이면 나쁜 전략이라고 단정하지 않는다.
6. JSON 하나만 출력한다.

시장={market_type}
거래수={len(pending)}
WIN={wins}, LOSS={losses}, FLAT={flats}
평균손익={avg_pnl}

최근 완료거래:
{json.dumps(trade_rows, ensure_ascii=False, indent=2, default=str)}

이전 복기:
{json.dumps(previous, ensure_ascii=False, indent=2, default=str)}

JSON:
{{
  "market": "{market_type}",
  "trade_count": {len(pending)},
  "win_rate_pct": null,
  "avg_pnl_pct": null,
  "successful_patterns": [],
  "failure_patterns": [],
  "timing_issues": [],
  "recommendations": [],
  "key_lesson": "한 줄 요약",
  "confidence": 0
}}
"""

        key_candidates = _gemini_key_candidates_for_market(market_type)
        if not (GEMINI_ENABLED and key_candidates and _GENAI_OK and genai):
            log_to_file(
                f"⚠️ [AI REVIEW] {market_type} Gemini 사용 불가 → 복기 저장 생략"
            )
            return False

        system_instruction = (
            "당신은 자동매매 시스템의 사후검증 AI다. "
            "실제 체결 기록만 분석하고 없는 사실은 추측하지 않는다. "
            "과거 성과로 미래 수익을 보장하지 않는다. "
            "반드시 JSON만 출력한다."
        )

        parsed = None
        last_error = None

        for model_name in GEMINI_MODEL_FALLBACKS:
            for key_label, api_key in key_candidates:
                try:
                    gemini_call_no = _gemini_call_counter(
                        "POST_REVIEW", market_type
                    )
                    log_to_file(
                        f"🧠 [AI REVIEW] {market_type} 호출 "
                        f"CALL=#{gemini_call_no} KEY={key_label} MODEL={model_name}"
                    )
                    client = genai.Client(api_key=api_key)
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=genai_types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            max_output_tokens=1600,
                            response_mime_type="application/json",
                        ),
                    )
                    raw = getattr(response, "text", "") or ""
                    parsed = _ai_extract_json(raw)
                    if isinstance(parsed, dict):
                        break
                except Exception as e:
                    last_error = e
                    log_to_file(
                        f"⚠️ [AI REVIEW] {market_type} 실패 "
                        f"KEY={key_label} MODEL={model_name}: "
                        f"{type(e).__name__}: {e}"
                    )

            if isinstance(parsed, dict):
                break

        if not isinstance(parsed, dict):
            log_to_file(
                f"❌ [AI REVIEW] {market_type} 전체 호출 실패: {last_error}"
            )
            return False

        review = {
            "review_time": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
            "market": market_type,
            "trade_count": len(pending),
            "win_rate_pct": (
                (wins / (wins + losses)) * 100.0
                if (wins + losses) > 0 else None
            ),
            "avg_pnl_pct": avg_pnl,
            "successful_patterns": [
                str(x)[:220] for x in (parsed.get("successful_patterns") or [])[:5]
            ],
            "failure_patterns": [
                str(x)[:220] for x in (parsed.get("failure_patterns") or [])[:5]
            ],
            "timing_issues": [
                str(x)[:220] for x in (parsed.get("timing_issues") or [])[:5]
            ],
            "recommendations": [
                str(x)[:220] for x in (parsed.get("recommendations") or [])[:5]
            ],
            "key_lesson": str(parsed.get("key_lesson", "") or "")[:300],
            "confidence": max(
                0,
                min(100, int(_ai_num(parsed.get("confidence", 0), 0))),
            ),
            "source_trade_ids": [
                str(t.get("id", "")) for t in pending if t.get("id")
            ],
            "last_exit_time": pending[-1].get("exit_time", ""),
        }

        reviews = state.setdefault("reviews", [])
        reviews.append(review)
        if len(reviews) > AI_TRADE_REVIEW_MAX:
            del reviews[:-AI_TRADE_REVIEW_MAX]

        state.setdefault("last_review", {})[market_type] = {
            "review_time": review["review_time"],
            "last_exit_time": review["last_exit_time"],
            "trade_count": review["trade_count"],
        }

        _ai_trade_review_save(state)

        try:
            success_call_no = _gemini_call_counter("POST_REVIEW_SUCCESS", market_type)
        except Exception:
            success_call_no = None

        log_to_file(
            f"💾 [AI REVIEW STORED] {market_type} "
            f"review_time={review['review_time']} "
            f"trades={review['trade_count']} "
            f"source_ids={len(review['source_trade_ids'])} "
            f"success_call=#{success_call_no if success_call_no is not None else '-'}"
        )
        log_ai_review_input_trace(
            market_type,
            {"trade_review": get_ai_trade_review_context(market_type, limit=2)}
        )

        winrate_text = (
            f"{review['win_rate_pct']:.1f}%"
            if review["win_rate_pct"] is not None
            else "N/A"
        )
        avg_text = (
            f"{review['avg_pnl_pct']:+.2f}%"
            if review["avg_pnl_pct"] is not None
            else "N/A"
        )

        log_to_file(
            f"✅ [AI REVIEW] {market_type} 복기 완료 "
            f"trades={review['trade_count']} "
            f"winrate={winrate_text} avg_pnl={avg_text}"
        )

        send_telegram_message(
            f"🧠 [장마감 AI 복기] {market_type}\n"
            f"• 거래 {review['trade_count']}건 | 승률 {winrate_text} | 평균손익 {avg_text}\n"
            f"• 핵심교훈: {review['key_lesson'] or '없음'}\n"
            f"• 성공패턴: {' / '.join(review['successful_patterns'][:2]) or '없음'}\n"
            f"• 실패패턴: {' / '.join(review['failure_patterns'][:2]) or '없음'}"
        )
        return True

    except Exception as e:
        log_to_file(
            f"❌ [AI REVIEW] {market_type} 복기 예외: "
            f"{type(e).__name__}: {e}"
        )
        return False


def reset_daily_variables():
    """일일 매매 누적 데이터 및 리스크 제어 변수 초기화"""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TRADING_SHUTDOWN_TODAY, CONSECUTIVE_LOSS_COUNT
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT, TODAY_CUMULATIVE_LOSS_PCT

    with STATE_LOCK:
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TODAY_NET_RETURN = 0.0
        TRADING_SHUTDOWN_TODAY = False
        CONSECUTIVE_LOSS_COUNT = 0
        STOP_LOSS_IN_PROGRESS = False
        STOP_LOSS_COOLDOWN_DICT = {}
        TODAY_CUMULATIVE_LOSS_PCT = 0.0

    log_to_all(COL_SUMM, "🔄 [SYSTEM] 일일 매매 누적 데이터 및 리스크 제어 변수가 초기화되었습니다.")


def record_full_sell_pnl(ticker, avg_p=0.0, cur_p=0.0, ret_pct=None, source="SELL") -> bool:
    """실제 체결가격/평균매입가만으로 전량 매도 손익을 기록하고 Equity 손실한도를 갱신한다."""
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global TODAY_CUMULATIVE_LOSS_PCT, TODAY_NET_RETURN, TODAY_LOSS_COUNT
    ticker=str(ticker or "").upper().strip()
    avg_p=float(avg_p or 0)
    r=LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
    actual_ticker=str(r.get("ticker") or "").upper().strip()
    actual_side=str(r.get("side") or "").upper().strip()
    fill=float(r.get("avg_fill_price",0) or 0) if actual_ticker==ticker and actual_side=="SELL" else 0.0
    full=bool(r.get("fully_filled",False)) if actual_ticker==ticker and actual_side=="SELL" else False
    if fill<=0 or avg_p<=0:
        log_to_file(f"⚠️ [PNL_UNAVAILABLE] {ticker} {source} 실제 체결가격/평균매입가 확인 불가 → 추정손익 계산 안 함")
        try: update_daily_equity_risk(mode=("USA" if ticker in (USA_LEV,USA_INV) else "KOR"),force=True,reason="TRADE")
        except Exception: pass
        return TRADING_SHUTDOWN_TODAY
    ret=((fill-avg_p)/avg_p)*100.0
    if full:
        with STATE_LOCK:
            TODAY_NET_RETURN += ret
            if ret>=0: CONSECUTIVE_LOSS_COUNT=0
            else: CONSECUTIVE_LOSS_COUNT+=1; TODAY_LOSS_COUNT+=1
            log_to_file(f"📊 [{source}] {ticker} 실제 체결손익 {ret:+.2f}% | 체결가={fill:.4f} 평단={avg_p:.4f} | 연속손실={CONSECUTIVE_LOSS_COUNT}")
    mode="USA" if ticker in (USA_LEV,USA_INV) else "KOR"
    equity=update_daily_equity_risk(mode=mode,force=True,reason="TRADE")
    return bool(equity.get("shutdown",TRADING_SHUTDOWN_TODAY))

def reset_engine_session(mode: str, reason: str):
    """해당 시장만 새 거래일 NEUTRAL로 리셋하고 다른 시장 저장상태는 유지한다."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["AI_TREND_DIRECTION"] = "NEUTRAL"
    _set_ai_final_direction("NEUTRAL")
    LIVE_CONFIG["PENDING_SIGNAL"] = None
    LIVE_CONFIG["PENDING_COUNT"] = 0
    LIVE_CONFIG["PENDING_BAR_KEY"] = None
    LIVE_CONFIG["ST_FLIP_TS"] = 0.0
    LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = None
    LIVE_CONFIG["_LAST_FLAT_FILL"] = None
    LIVE_CONFIG["_STATE_RESTORED"] = False
    LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"

    # USA Supertrend 후보도 새 세션에서 초기화
    if mode == "USA":
        LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0

    # 장마감 상태는 시장별 세션마다 새로 시작
    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{_session_date(mode)}"

    try:
        save_engine_state()
    except Exception:
        pass

    log_to_all(
        COL_SUMM,
        f"🔄 [SESSION] {mode} 장 초기화 ({reason}) → NEUTRAL | {_session_date(mode)}",
    )

def maybe_rollover_engine_session(mode: str):
    """해당 시장의 거래일만 판정한다. 다른 시장의 상태/세션은 절대 사용하지 않는다."""
    mode = str(mode or "").upper().strip()

    if mode not in ("KOR", "USA"):
        return

    if mode == "KOR":
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        if now.hour < 8 or (now.hour == 8 and now.minute < 30):
            return
    else:
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        if now_ny.hour < 9 or (now_ny.hour == 9 and now_ny.minute < 20):
            return

    today = _session_date(mode)
    key = f"{mode}:{today}"

    if LIVE_CONFIG.get("_ENGINE_SESSION") == key:
        return

    try:
        state = _load_engine_state_document()
        saved = (state.get("sessions") or {}).get(mode) or {}
    except Exception:
        saved = {}

    saved_date = str(saved.get("session_date") or "").strip()
    saved_sess = str(saved.get("ENGINE_SESSION") or "").strip()

    # 같은 시장/같은 거래일이면 현재 메모리 세션만 연결한다.
    if saved_date == today or saved_sess == key:
        LIVE_CONFIG["_ENGINE_SESSION"] = key
        log_to_file(
            f"ℹ️ [SESSION] {mode} 장중 재시작 — "
            f"해당 시장 신호 유지 예정 ({key})"
        )
        return

    # 다른 시장 상태는 건드리지 않고, 현재 시장만 새 세션으로 초기화한다.
    baseline_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}
    current_map = LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
    loss_map = LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
    session_map = LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}
    last_sample_map = LIVE_CONFIG.get("DAILY_EQUITY_LAST_SAMPLE_TS") or {}

    baseline_map.pop(mode, None)
    current_map.pop(mode, None)
    loss_map.pop(mode, None)
    session_map.pop(mode, None)
    last_sample_map.pop(mode, None)

    LIVE_CONFIG["DAILY_EQUITY_BASELINE"] = baseline_map
    LIVE_CONFIG["DAILY_EQUITY_CURRENT"] = current_map
    LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"] = loss_map
    LIVE_CONFIG["DAILY_EQUITY_SESSION"] = session_map
    LIVE_CONFIG["DAILY_EQUITY_LAST_SAMPLE_TS"] = last_sample_map

    reset_engine_session(mode, "거래일 변경")
    reset_daily_variables()


def ensure_session_equity_baseline():
    """
    정규장 시작 기준 Equity를 시장별로 1회만 캡처한다.

    KOR:
      - 정규장 09:00 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:02 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.
    USA:
      - 뉴욕시간 09:30 정규장 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:32 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.

    ★ 절대 장중 재시작 때 기존 기준값을 다시 캡처하지 않는다.
    """
    try:
        kor_now = datetime.now()
        kor_session = f"KOR:{_session_date('KOR')}"
        kor_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("KOR", 0) or 0
        )
        kor_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("KOR", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "KOR"
                and kor_baseline <= 0 and kor_saved_session != kor_session):
            kor_sec = (
                kor_now.hour * 3600
                + kor_now.minute * 60
                + kor_now.second
            )
            open_sec = 9 * 3600
            capture_start = 8 * 3600 + 59 * 60 + 30
            late_cutoff = 9 * 3600 + 2 * 60

            if capture_start <= kor_sec <= late_cutoff:
                reason = (
                    "KOR_OPEN_SESSION"
                    if kor_sec <= open_sec + 120
                    else "KOR_LATE_START"
                )
                capture_daily_equity_baseline(
                    "KOR",
                    force=True,
                    reason=reason,
                )

        ny_now = datetime.now(ZoneInfo("America/New_York"))
        usa_session = f"USA:{_session_date('USA')}"
        usa_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("USA", 0) or 0
        )
        usa_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("USA", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "USA"
                and usa_baseline <= 0 and usa_saved_session != usa_session):
            usa_sec = (
                ny_now.hour * 3600
                + ny_now.minute * 60
                + ny_now.second
            )
            open_sec = 9 * 3600 + 30 * 60
            capture_start = 9 * 3600 + 29 * 60 + 30
            late_cutoff = 9 * 3600 + 32 * 60

            if capture_start <= usa_sec <= late_cutoff:
                reason = (
                    "USA_OPEN_SESSION"
                    if usa_sec <= open_sec + 120
                    else "USA_LATE_START"
                )
                capture_daily_equity_baseline(
                    "USA",
                    force=True,
                    reason=reason,
                )

    except Exception as e:
        log_to_file(f"⚠️ [EQUITY BASELINE] 세션 시작 기준 캡처 예외: {e}")


# ==============================================================================
# 6. Google Sheets
# ==============================================================================
def get_gspread_client():
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        return gspread.authorize(creds)
    except Exception as e:
        log_to_file(f"❌ [GSPREAD] 서비스 계정 인증 실패: {e}")
        return None


def sheet_get_records(ws):
    """헤더 빈칸/중복이 있어도 get_all_records 예외 없이 읽는다."""
    if _sheet_quota_is_blocked():
        return []
    try:
        values = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    except TypeError:
        values = ws.get_all_values()
    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("READ 429")
        else:
            log_to_file(f"⚠️ [SHEET] 시트 읽기 실패: {e}")
        return []
    if not values:
        return []
    seen = {}
    headers = []
    blank_dup = 0
    for i, h in enumerate(values[0]):
        name = str(h or "").strip()
        if not name:
            blank_dup += 1
            name = f"_col{i}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        headers.append(name)
    if blank_dup and not LIVE_CONFIG.get("_SHEET_DUP_HEADER_LOGGED"):
        LIVE_CONFIG["_SHEET_DUP_HEADER_LOGGED"] = True
        log_to_file(
            f"⚠️ [SHEET] SETTING 헤더에 빈 열 {blank_dup}개 중복. "
            "동작은 계속. 시트 맨 오른쪽 빈 컬럼 제목을 지우거나 이름을 넣으면 됨"
        )
    records = []
    for row in values[1:]:
        rec = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        records.append(rec)
    return records


def sync_sheet_settings():
    """구글 시트 SETTING 탭에서 실시간 파라미터 동기화"""
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG

    default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(3.0)

    try:
        if _sheet_quota_is_blocked():
            return

        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        setting_ws = doc.worksheet("SETTING")
        records = sheet_get_records(setting_ws)
        if not records:
            return

        row = records[0]

        def parse_num(v, default=0.0):
            if v is None or str(v).strip() == "":
                return default
            try:
                clean_v = str(v).replace("%", "").replace("₩", "").replace("$", "").replace(",", "").strip()
                return float(clean_v)
            except ValueError:
                return default

        def parse_bool(v, default=False):
            if v is None:
                return default
            return str(v).strip().upper() in ["TRUE", "1", "Y", "YES"]

        updated_keys = []

        # HARD_STOP_PERCENT (국장)
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 0.40))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStopKOR={val}%")

        # HARD_STOP_PERCENT_USA (미장)
        if "HARD_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT_USA"], 1.00))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT_USA"] = val
                updated_keys.append(f"HardStopUSA={val}%")

        # SOFT_STOP_PERCENT (국장)
        if "SOFT_STOP_PERCENT" in row:
            val = abs(parse_num(row["SOFT_STOP_PERCENT"], 0.20))
            if LIVE_CONFIG.get("SOFT_STOP_PERCENT") != val:
                LIVE_CONFIG["SOFT_STOP_PERCENT"] = val
                updated_keys.append(f"SoftStopKOR={val}%")

        # SOFT_STOP_PERCENT_USA (미장)
        if "SOFT_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["SOFT_STOP_PERCENT_USA"], 0.50))
            if LIVE_CONFIG.get("SOFT_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["SOFT_STOP_PERCENT_USA"] = val
                updated_keys.append(f"SoftStopUSA={val}%")

        # SOFT_STOP_HOLD_SEC (유예)
        if "SOFT_STOP_HOLD_SEC" in row:
            val = max(0.0, parse_num(row["SOFT_STOP_HOLD_SEC"], 180))
            if LIVE_CONFIG.get("SOFT_STOP_HOLD_SEC") != val:
                LIVE_CONFIG["SOFT_STOP_HOLD_SEC"] = val
                updated_keys.append(f"SoftHold={val}s")

        # RAPID_DROP_PERCENT        if "RAPID_DROP_PERCENT" in row:
            val = abs(parse_num(row["RAPID_DROP_PERCENT"], 0.15))
            if LIVE_CONFIG.get("RAPID_DROP_PERCENT") != val:
                LIVE_CONFIG["RAPID_DROP_PERCENT"] = val
                updated_keys.append(f"RapidDrop={val}%")

        # MIN_TREND_PERCENT
        if "MIN_TREND_PERCENT" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT"], 0.15))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT"] = val
                updated_keys.append(f"MinTrend={val}%")

        # MIN_TREND_PERCENT_USA
        if "MIN_TREND_PERCENT_USA" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT_USA"], 0.2))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT_USA") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT_USA"] = val
                updated_keys.append(f"MinTrendUSA={val}%")

        # MAX_DAILY_TRADES
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 20))
            if LIVE_CONFIG.get("MAX_DAILY_TRADES") != val:
                LIVE_CONFIG["MAX_DAILY_TRADES"] = val
                updated_keys.append(f"MaxTrades={val}")

        # RESERVE_CASH
        if "RESERVE_CASH" in row:
            val = parse_num(row["RESERVE_CASH"], 200000.0)
            if LIVE_CONFIG.get("RESERVE_CASH") != val:
                LIVE_CONFIG["RESERVE_CASH"] = val
                updated_keys.append(f"ReserveKRW=₩{val:,.0f}")

        # RESERVE_CASH_USD
        if "RESERVE_CASH_USD" in row:
            val = parse_num(row["RESERVE_CASH_USD"], 10.0)
            if LIVE_CONFIG.get("RESERVE_CASH_USD") != val:
                LIVE_CONFIG["RESERVE_CASH_USD"] = val
                updated_keys.append(f"ReserveUSD=${val}")

        # INTEGRATED_MARGIN
        if "INTEGRATED_MARGIN" in row:
            val = parse_bool(row["INTEGRATED_MARGIN"], default=True)
            if LIVE_CONFIG.get("INTEGRATED_MARGIN") != val:
                LIVE_CONFIG["INTEGRATED_MARGIN"] = val
                updated_keys.append(f"IntegratedMargin={val}")

        # EXCHANGE_RATE
        if "EXCHANGE_RATE" in row:
            val = parse_num(row["EXCHANGE_RATE"], 1450.0)
            if LIVE_CONFIG.get("EXCHANGE_RATE") != val:
                LIVE_CONFIG["EXCHANGE_RATE"] = val
                updated_keys.append(f"ExchangeRate={val}")

        # MAX_CONSECUTIVE_LOSS
        if "MAX_CONSECUTIVE_LOSS" in row:
            val = int(parse_num(row["MAX_CONSECUTIVE_LOSS"], 3))
            if LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS") != val:
                LIVE_CONFIG["MAX_CONSECUTIVE_LOSS"] = val
                updated_keys.append(f"MaxConsLoss={val}")

        # STOP_LOSS_COOLDOWN_SEC
        if "STOP_LOSS_COOLDOWN_SEC" in row:
            val = float(parse_num(row["STOP_LOSS_COOLDOWN_SEC"], 180))
            if LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC") != val:
                LIVE_CONFIG["STOP_LOSS_COOLDOWN_SEC"] = val
                updated_keys.append(f"SL_Cooldown={val}s")

        # MAX_DAILY_LOSS_PERCENT
        if "MAX_DAILY_LOSS_PERCENT" in row:
            val = abs(parse_num(row["MAX_DAILY_LOSS_PERCENT"], 1.5))
            if LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT") != val:
                LIVE_CONFIG["MAX_DAILY_LOSS_PERCENT"] = val
                updated_keys.append(f"MaxDailyLoss={val}%")

        # CURRENT_MODE: AUTO면 국장→NONE→미장정규. 시트 KOR/USA/NONE은 고정
        if "CURRENT_MODE" in row:
            m = str(row["CURRENT_MODE"]).strip().upper()
            if m in ("KOR", "USA"):
                LIVE_CONFIG["RAW_CURRENT_MODE"] = m
                LIVE_CONFIG["MarketType"] = m
            elif m in ("NONE", "WAIT"):
                # NONE이 표준 표기. WAIT는 구버전 입력 호환용으로만 허용하고 NONE으로 정규화
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "NONE"
                LIVE_CONFIG["MarketType"] = "NONE"
            else:
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                LIVE_CONFIG["MarketType"] = "AUTO"

            active_mode = LIVE_CONFIG.get("CURRENT_MODE")
            if active_mode == "USA":
                LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                LIVE_CONFIG["CURRENT_INV"] = "SOXS"
            elif active_mode == "KOR":
                LIVE_CONFIG["CURRENT_LEV"] = "069500"
                LIVE_CONFIG["CURRENT_INV"] = "114800"

        # MARKET_TYPE
        if "MARKET_TYPE" in row:
            val = str(row["MARKET_TYPE"]).strip().upper()
            if val not in ["AUTO", "TREND", "SIDEWAYS"]:
                val = "AUTO"
            if LIVE_CONFIG.get("MARKET_TYPE") != val:
                LIVE_CONFIG["MARKET_TYPE"] = val
                updated_keys.append(f"MarketType={val}")

        # SIGNAL_CONFIRM_COUNT
        if "SIGNAL_CONFIRM_COUNT" in row:
            val = max(1, int(parse_num(row["SIGNAL_CONFIRM_COUNT"], 2)))
            if LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT") != val:
                LIVE_CONFIG["SIGNAL_CONFIRM_COUNT"] = val
                updated_keys.append(f"SignalConfirm={val}")

        if "SUPER_TREND_MULT_HIGH" in row:
            val = abs(parse_num(row["SUPER_TREND_MULT_HIGH"], 3.0))
            if LIVE_CONFIG.get("SUPER_TREND_MULT_HIGH") != val:
                LIVE_CONFIG["SUPER_TREND_MULT_HIGH"] = val
                updated_keys.append(f"STMultHigh={val}")
        if "SUPER_TREND_MULT_LOW" in row:
            val = abs(parse_num(row["SUPER_TREND_MULT_LOW"], 2.5))
            if LIVE_CONFIG.get("SUPER_TREND_MULT_LOW") != val:
                LIVE_CONFIG["SUPER_TREND_MULT_LOW"] = val
                updated_keys.append(f"STMultLow={val}")

        # SWITCH_UP_PERCENT
        if "SWITCH_UP_PERCENT" in row:
            val = abs(parse_num(row["SWITCH_UP_PERCENT"], 0.30))
            if LIVE_CONFIG.get("SWITCH_UP_PERCENT") != val:
                LIVE_CONFIG["SWITCH_UP_PERCENT"] = val
                updated_keys.append(f"SwitchUp={val}%")

        # RAPID_RISE_PERCENT
        if "RAPID_RISE_PERCENT" in row:
            val = abs(parse_num(row["RAPID_RISE_PERCENT"], 0.30))
            if LIVE_CONFIG.get("RAPID_RISE_PERCENT") != val:
                LIVE_CONFIG["RAPID_RISE_PERCENT"] = val
                updated_keys.append(f"RapidRise={val}%")

        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("SETTING 429")
        else:
            log_to_file(f"⚠️ [SETTING] 시트 설정 동기화 실패: {e}")
    finally:
        socket.setdefaulttimeout(default_timeout)


def log_to_sheet_col(col, trade_log_text, dedup_sec=None):
    """
    구글 시트 TRADING 탭 비동기 로그 기록.

    [중요]
    동일한 SUMMARY(P열) 내용이 짧은 시간 안에 여러 번 호출되어도
    실제 시트에는 최초 1건만 기록합니다.

    - 중복 기준: 같은 대상 컬럼 + 완전히 동일한 메시지
    - 기본 중복 억제 시간: 60초
    - 파일 로그/텔레그램/주문 로직에는 영향을 주지 않음
    - Google Sheet 쓰기는 직렬화하여 동시 insert 충돌도 방지
    """
    now_ts = time.time()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = sum(
                (ord(char.upper()) - ord("A") + 1) * (26 ** i)
                for i, char in enumerate(reversed(col.strip()))
            )
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    log_msg = str(trade_log_text or "")
    if not log_msg.strip():
        return False

    try:
        ttl = float(
            SHEET_LOG_DEDUP_TTL_SEC if dedup_sec is None else dedup_sec
        )
    except (TypeError, ValueError):
        ttl = 60.0
    ttl = max(0.0, ttl)

    # --------------------------------------------------------------
    # 중복 제거는 스레드를 만들기 전에 예약해야 합니다.
    # 그래야 거의 동시에 2~3회 호출되어도 모두 insert되지 않습니다.
    # --------------------------------------------------------------
    dedup_key = (c_idx, log_msg)
    if ttl > 0:
        with SHEET_LOG_DEDUP_LOCK:
            # 오래된 키 정리
            stale_keys = [
                key for key, ts in SHEET_LOG_DEDUP.items()
                if (now_ts - ts) >= ttl
            ]
            for key in stale_keys:
                SHEET_LOG_DEDUP.pop(key, None)

            last_ts = SHEET_LOG_DEDUP.get(dedup_key)
            if last_ts is not None and (now_ts - last_ts) < ttl:
                log_to_file(
                    f"ℹ️ [TRADING_SHEET] 동일 로그 중복 스킵 "
                    f"({c_idx}열, {now_ts - last_ts:.1f}s)"
                )
                return False

            # 실제 worker가 실행되기 전에 먼저 점유
            SHEET_LOG_DEDUP[dedup_key] = now_ts

    def _worker(time_stamp, target_col_idx, log_msg, reserved_key, dedup_ttl):
        inserted = False
        try:
            if _sheet_quota_is_blocked():
                return

            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # 여러 비동기 로그가 동시에 들어와도 insert 순서를 보호
            with SHEET_LOG_INSERT_LOCK:
                existing_row_2 = sheet.row_values(2) or []
                max_len = max(target_col_idx, len(existing_row_2), 16)
                new_row_data = [""] * max_len

                for idx, val in enumerate(existing_row_2):
                    new_row_data[idx] = val

                new_row_data[0] = str(time_stamp)
                # B열 = Gemini 최종 방향
                new_row_data[1] = LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
                # C열 = Quant 추세 방향
                new_row_data[2] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
                # D열 = 실제 적용 엔진/시장 타입
                new_row_data[3] = LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE", "")

                # E열 = 현재 Gemini 판단의 실제 매매 행동
                # 방향만 보고 "매수/매도"라고 표시하지 않는다.
                # BULLISH + 진입 허용 → 레버리지 매수
                # BULLISH + 진입 차단 → 레버리지 매수 대기
                # BEARISH + 진입 허용 → 인버스 매수
                # BEARISH + 진입 차단 → 인버스 매수 대기
                # NEUTRAL → 관망
                new_row_data[4] = str(
                    LIVE_CONFIG.get("AI_SHEET_ACTION", "관망")
                    or "관망"
                )

                # SETTING의 CURRENT_MODE는 Auto일 수 있으므로
                # 실제 현재 거래시장(CURRENT_MODE)을 기준으로 표시한다.
                actual_market_mode = str(
                    CURRENT_MODE or LIVE_CONFIG.get("CURRENT_MODE") or "NONE"
                ).upper().strip()
                if actual_market_mode == "USA":
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 1.00)
                else:
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.40)

                # TRADING 시트의 기존 컬럼 구조는 변경하지 않는다.
                new_row_data[7] = actual_hard_stop
                new_row_data[8] = LIVE_CONFIG.get("MIN_TREND_PERCENT", 1.0)
                new_row_data[9] = LIVE_CONFIG.get("MIN_TREND_PERCENT_USA", 2.0)
                new_row_data[10] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 100)
                new_row_data[11] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3)
                new_row_data[12] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[13] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                new_row_data[14] = ""
                new_row_data[target_col_idx - 1] = str(log_msg)

                sheet.insert_row(
                    new_row_data,
                    2,
                    value_input_option="USER_ENTERED",
                )
                inserted = True

        except Exception as err:
            if "429" in str(err) or "Quota exceeded" in str(err):
                _sheet_quota_mark_blocked("WRITE 429")
            else:
                log_to_file(f"❌ [TRADING_SHEET] TRADING 탭 저장 에러: {err}")
        finally:
            # Google Sheet 기록 자체가 실패했다면 dedup 예약을 해제하여
            # 다음 호출에서 정상적으로 재시도할 수 있게 합니다.
            if (not inserted) and dedup_ttl > 0:
                with SHEET_LOG_DEDUP_LOCK:
                    if SHEET_LOG_DEDUP.get(reserved_key) == now_ts:
                        SHEET_LOG_DEDUP.pop(reserved_key, None)

    threading.Thread(
        target=_worker,
        args=(now_str, c_idx, log_msg, dedup_key, ttl),
        daemon=True,
    ).start()
    return True


def log_boot_to_sheet():
    """TRADING 2행에 빈 줄 넣은 뒤 BOOT를 그 위에 기록 (이전 세션과 한 칸 띄움)."""
    def _worker():
        try:
            # 부팅 시 현재 세션의 실제 엔진을 먼저 확정하여 C열에 기록한다.
            try:
                _, detected_mode = resolve_session_mode()
                sync_resolved_engine_display(detected_mode)
            except Exception:
                sync_resolved_engine_display(LIVE_CONFIG.get("CURRENT_MODE", "KOR"))

            client = get_gspread_client()
            if not client:
                return
            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")
            width = max(len(sheet.row_values(2) or []), 16)
            sheet.insert_row([""] * width, 2, value_input_option="USER_ENTERED")
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            boot_row = [""] * width
            # TRADING 시트 B/C/D 헤더 순서를 고정
            # B = AI_FINAL_DIRECTION / C = TREND_DIRECTION / D = MARKET_TYPE
            try:
                sheet.update_cell(1, 2, "AI_FINAL_DIRECTION")
                sheet.update_cell(1, 3, "TREND_DIRECTION")
                sheet.update_cell(1, 4, "MARKET_TYPE")
            except Exception as header_err:
                log_to_file(f"⚠️ [TRADING_SHEET] B/C/D 헤더 갱신 실패: {header_err}")

            boot_row[0] = now_str
            boot_row[1] = LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
            boot_row[2] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            boot_row[3] = LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE", "")
            boot_row[15] = f"🚀 [BOOT] {VERSION}"
            sheet.insert_row(boot_row, 2, value_input_option="USER_ENTERED")
        except Exception as err:
            log_to_file(f"❌ [TRADING_SHEET] BOOT 저장 에러: {err}")

    log_to_file(f"🚀 [BOOT] {VERSION}")
    threading.Thread(target=_worker, daemon=True).start()


# ==============================================================================
# 7. KIS API Core
# ==============================================================================
def kis_request(method, url, **kwargs):
    """한국투자증권 REST API 공통 호출 (타임아웃 + 유량 제어)"""
    global KIS_LAST_REQUEST_TIME, KIS_REQUEST_COUNT, KIS_LAST_REQUEST_TS

    method = method.upper()
    if "timeout" not in kwargs:
        kwargs["timeout"] = 5

    with KIS_API_LOCK:
        now = time.monotonic()
        elapsed = now - KIS_LAST_REQUEST_TIME
        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            time.sleep(KIS_MIN_REQUEST_INTERVAL - elapsed)

        try:
            response = requests.request(method, url, **kwargs)
            KIS_LAST_REQUEST_TIME = time.monotonic()
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            if response.status_code == 403:
                log_to_file("🚨 [KIS API] HTTP 403 발생 - 유량 제한 또는 접근 거부 확인 필요")

            return response

        except requests.exceptions.Timeout:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_file(f"⏰ [KIS API] {method} {url} 요청 시간 초과 (Timeout)")
            raise
        except Exception as e:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_file(f"❌ [KIS API] {method} 요청 실패: {url} / {e}")
            raise


def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    global KIS_TOKEN_RETRY_AFTER, KIS_TOKEN_LAST_FAIL_LOG_TS

    now = time.time()
    if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
        return ACCESS_TOKEN
    if now < KIS_TOKEN_RETRY_AFTER:
        return None

    with KIS_TOKEN_LOCK:
        now = time.time()
        if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
            return ACCESS_TOKEN
        if now < KIS_TOKEN_RETRY_AFTER:
            return None

        url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": CONFIG.get("APP_KEY"),
            "appsecret": CONFIG.get("APP_SECRET"),
        }

        try:
            res = kis_request("POST", url, json=body, timeout=5)
            if res.status_code == 200 and res.text.strip():
                res_json = res.json()
                ACCESS_TOKEN = res_json["access_token"]
                TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
                KIS_TOKEN_RETRY_AFTER = 0.0
                log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
                return ACCESS_TOKEN

            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"⚠️ [AUTH] 토큰 발급 실패 status={res.status_code} "
                    f"→ {int(KIS_TOKEN_COOLDOWN_SEC)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        except Exception as e:
            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"❌ [AUTH] 토큰 발급 예외: {type(e).__name__}: {e} "
                    f"→ {int(KIS_TOKEN_COOLDOWN_SEC)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        return None

def build_headers(tr_id):
    tok = get_access_token()
    if not tok:
        return None
    return {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": tr_id,
        "custtype": "P",
    }


# ==============================================================================
# 8. Price & Balance
# ==============================================================================
def _safe_float(v, default=0.0):
    if v is None:
        return default
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s else default
    except (ValueError, TypeError):
        return default


def _safe_int(v, default=0):
    try:
        return int(_safe_float(v, default))
    except (ValueError, TypeError):
        return default


def fetch_kor_bid_ask(ticker):
    """국내주식 매수1·매도1 호가. (bid, ask). 실패 시 (0, 0)."""
    ticker = str(ticker or "").strip()
    if not ticker:
        return 0.0, 0.0
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
    headers = build_headers("FHKST01010200")
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
    }
    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ [BIDASK][KOR] 호가 조회 실패 {ticker}: {res.get('msg1')}")
            return 0.0, 0.0
        o = res.get("output1") or res.get("output") or {}
        bid = float(o.get("bidp1", 0) or 0)
        ask = float(o.get("askp1", 0) or 0)
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK][KOR] {ticker} 호가 조회 예외: {e}")
        return 0.0, 0.0


def fetch_usa_bid_ask(ticker):
    """미국주식 매수1·매도1 호가. (bid, ask). 실패 시 (0, 0)."""
    ticker = str(ticker).upper().strip()
    if not ticker:
        return 0.0, 0.0

    excd = "AMS" if ticker in ("SOXL", "SOXS") else "NAS"
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/inquire-asking-price"
    headers = build_headers("HHDFS00000300")
    params = {"AUTH": "", "EXCD": excd, "SYMB": ticker}

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ [BIDASK] 호가 조회 실패 {ticker}: {res.get('msg1')}")
            return 0.0, 0.0
        o = res.get("output1") or {}
        bid = float(o.get("bidp1", 0) or 0)
        ask = float(o.get("askp1", 0) or 0)
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK] {ticker} 호가 조회 예외: {e}")
        return 0.0, 0.0


def fetch_usa_ask_price(ticker):
    """미국주식 매도 1호가 조회"""
    _, ask = fetch_usa_bid_ask(ticker)
    if ask <= 0:
        log_to_file(f"⚠️ [ASK] {ticker} 매도 1호가 없음")
    return ask


def account_balance(mode=None, force=False):
    """
    국내/미국 잔고 조회
    반환: (total_eval, cash, holdings) 또는 ALL일 때 6개 값
    """
    global BALANCE_CACHE

    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    mode = str(mode).upper().strip()

    if mode in ("ALL", "INTEGRATED"):
        k_tot, k_cash, k_hold = account_balance(mode="KOR", force=force)
        u_tot, u_cash, u_hold = account_balance(mode="USA", force=force)
        return k_tot, k_cash, k_hold, u_tot, u_cash, u_hold

    if mode not in ("KOR", "USA"):
        log_to_file(f"⚠️ [BALANCE] 지원하지 않는 mode: {mode}")
        return 0.0, 0.0, {}

    now = time.time()
    # 잔고 캐시 TTL (초) — 원장 초당 한도(EGW00215) 방지
    BALANCE_CACHE_TTL = 45.0
    backoff_until = float(LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL", 0) or 0)

    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0.0, "cash": 0.0, "holdings": {}})

    def _get_cached():
        return cache.get("total_eval", 0.0), cache.get("cash", 0.0), cache.get("holdings", {})

    if backoff_until and now < backoff_until and not force:
        return _get_cached()
    if not force and (now - cache.get("timestamp", 0) < BALANCE_CACHE_TTL):
        return _get_cached()

    tok = get_access_token()
    if not tok:
        log_to_file(f"⚠️ [{mode}] 접근토큰을 확보하지 못했습니다.")
        return _get_cached()

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")

    try:
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-balance"
            tr_id = "VTTS3012R" if is_mock else "TTTS3012R"
            headers = build_headers(tr_id)
            holdings = {}
            total_eval = 0.0
            cash = 0.0
            ok_any = False
            last_error = None

            for exchange in ("NASD", "AMEX"):
                params = {
                    "CANO": CONFIG["CANO"],
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "OVRS_EXCG_CD": exchange,
                    "TR_CRCY_CD": "USD",
                    "CTX_AREA_FK200": "",
                    "CTX_AREA_NK200": "",
                }

                res = kis_request("GET", url, headers=headers, params=params, timeout=10).json()
                if res.get("rt_cd") != "0":
                    msg_cd = str(res.get("msg_cd") or "")
                    last_error = f"{msg_cd} / {res.get('msg1')}"
                    if "EGW00215" in msg_cd or "초당" in str(res.get("msg1") or ""):
                        LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = time.time() + 30
                        return _get_cached()
                    continue

                ok_any = True
                output2 = res.get("output2", {})
                out2 = output2[0] if isinstance(output2, list) and output2 else (output2 if isinstance(output2, dict) else {})

                total_eval = max(
                    total_eval,
                    _safe_float(out2.get("frcr_evlu_amt_smtl") or out2.get("tot_evlu_amt") or out2.get("evlu_amt_smtl_amt")),
                )
                cash = max(cash, _safe_float(out2.get("frcr_dnca_amt_smtl") or out2.get("ovrs_dncl_amt")))

                for item in (res.get("output1") or []):
                    if not isinstance(item, dict):
                        continue
                    qty = _safe_int(item.get("ovrs_cblc_qty") or item.get("ovrs_ccls_qty") or item.get("hldg_qty"))
                    if qty <= 0:
                        continue
                    ticker = str(item.get("ovrs_pdno") or item.get("pdno") or "").strip().upper()
                    if not ticker:
                        continue
                    holdings[ticker] = {
                        "ticker": ticker,
                        "qty": qty,
                        "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                        "current_price": _safe_float(item.get("now_pric2") or item.get("ovrs_now_pric1")),
                    }

            if not ok_any:
                log_to_file(f"⚠️ [USA] 잔고조회 실패: {last_error}")
                return _get_cached()

            # ★ 9.21.09: 해외잔고 output2의 평가금액 필드가 0/누락되는 경우가 있다.
            # 보유종목이 없으면 USD 현금 자체가 계좌 총 평가금액이다.
            # 보유종목이 있으면 현금 + 보유종목 현재가×수량으로 최소 평가금액을 복원한다.
            if total_eval <= 0:
                holdings_market_value = 0.0
                for _ticker, _item in holdings.items():
                    try:
                        _qty = float(_item.get("qty", 0) or 0)
                        _px = float(_item.get("current_price", 0) or 0)
                        if _qty > 0 and _px > 0:
                            holdings_market_value += _qty * _px
                    except Exception:
                        continue

                if cash > 0 or holdings_market_value > 0:
                    total_eval = round(float(cash) + holdings_market_value, 2)
                    log_to_file(
                        f"🔧 [EQUITY] USA KIS 평가금액 필드 보정: "
                        f"cash={cash:,.2f} + holdings={holdings_market_value:,.2f}"
                        f" → total={total_eval:,.2f}"
                    )

            # 통합증거금: 달러 예수금 부족 시 원화 환산
            if cash <= 0 and LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
                try:
                    kor_cache = BALANCE_CACHE.get("KOR", {})
                    kor_cash = kor_cache.get("cash", 0.0)
                    # KOR 캐시가 유효하면 재조회하지 않음
                    if kor_cash <= 0 or (now - kor_cache.get("timestamp", 0) >= BALANCE_CACHE_TTL):
                        _, kor_cash, _ = account_balance(mode="KOR", force=False)

                    exchange_rate = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1350.0) or 1350.0)
                    if exchange_rate <= 0:
                        exchange_rate = 1350.0

                    if kor_cash > 0:
                        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
                        usable_krw = max(0.0, float(kor_cash) - reserve_krw)
                        cash = round(usable_krw / exchange_rate, 2)
                        last_key = f"{kor_cash:.0f}_{reserve_krw:.0f}_{cash:.2f}_{exchange_rate}"
                        if LIVE_CONFIG.get("_LAST_INTEGRATED_MARGIN_LOG") != last_key:
                            LIVE_CONFIG["_LAST_INTEGRATED_MARGIN_LOG"] = last_key
                            log_to_file(
                                f"💡 [USA] 통합증거금: ₩{kor_cash:,.0f} - 예비 ₩{reserve_krw:,.0f}"
                                f" → ${cash:,.2f} (환율 {exchange_rate})"
                            )
                except Exception as ex:
                    log_to_file(f"⚠️ [USA] 통합증거금 환산 예외: {ex}")

            hold_keys = list(holdings.keys())
            log_key = f"USA_{total_eval:.2f}_{cash:.2f}_{hold_keys}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_USA") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_USA"] = log_key
                log_to_file(f"📊 [USA] 잔고 조회 완료: total=${total_eval:,.2f}, cash=${cash:,.2f}, holdings={hold_keys}")

        else:  # KOR
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
            tr_id = "VTTC8434R" if is_mock else "TTTC8434R"
            headers = build_headers(tr_id)
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "AFHR_FLPR_YN": "N",
                "OFL_YN": "",
                "INQR_DVSN": "02",
                "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N",
                "FNCG_AMT_AUTO_RDPT_YN": "N",
                "PRCS_DVSN": "00",
                "CTX_AREA_FK100": "",
                "CTX_AREA_NK100": "",
            }

            res = kis_request("GET", url, headers=headers, params=params, timeout=10).json()
            if res.get("rt_cd") != "0":
                msg_cd = str(res.get("msg_cd") or "")
                log_to_file(f"⚠️ [KOR] 잔고조회 실패: {msg_cd} / {res.get('msg1')}")
                if "EGW00215" in msg_cd or "초당" in str(res.get("msg1") or ""):
                    LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = time.time() + 30
                return _get_cached()

            output2 = res.get("output2", {})
            out2 = output2[0] if isinstance(output2, list) and output2 else (output2 if isinstance(output2, dict) else {})

            total_eval = _safe_float(out2.get("tot_evlu_amt"))
            cash = _safe_float(out2.get("dnca_tot_amt") or out2.get("prvs_rcdl_exn_amt") or out2.get("nxdy_excc_amt"))

            holdings = {}
            for item in (res.get("output1") or []):
                if not isinstance(item, dict):
                    continue
                qty = _safe_int(item.get("hldg_qty"))
                if qty <= 0:
                    continue
                ticker = str(item.get("pdno") or "").strip()
                if not ticker:
                    continue
                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                    "current_price": _safe_float(item.get("prpr")),
                }

            hold_keys = list(holdings.keys())
            log_key = f"KOR_{total_eval:.0f}_{cash:.0f}_{hold_keys}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_KOR") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_KOR"] = log_key
                log_to_file(f"📊 [KOR] 잔고 조회 완료: total={total_eval:,.0f}원, cash={cash:,.0f}원, holdings={hold_keys}")

        BALANCE_CACHE[mode] = {
            "timestamp": time.time(),
            "total_eval": total_eval,
            "cash": cash,
            "holdings": holdings,
        }
        return total_eval, cash, holdings

    except Exception as e:
        log_to_file(f"❌ [{mode}] 계좌 잔고 조회 예외: {e}")
        return _get_cached()


def _get_position_snapshot(mode, ticker):
    """주문 전 캐시된 KIS 잔고에서 보유수량/평단/예수금을 읽는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    cache = BALANCE_CACHE.get(mode, {}) or {}
    holdings = cache.get("holdings", {}) or {}
    info = holdings.get(ticker) or holdings.get(str(ticker).upper()) or {}
    return {
        "qty": float(info.get("qty", 0) or 0),
        "avg_price": float(info.get("avg_price", 0) or 0),
        "current_price": float(info.get("current_price", 0) or 0),
        "cash": float(cache.get("cash", 0) or 0),
        "total_eval": float(cache.get("total_eval", 0) or 0),
        "timestamp": float(cache.get("timestamp", 0) or 0),
    }


def capture_daily_equity_baseline(mode, force=True, reason="SESSION"):
    """시장별 거래일 시작시 KIS 실제 계좌 평가금액을 손실한도 기준값으로 고정한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return 0.0
    session = f"{mode}:{_session_date(mode)}"
    baseline_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}
    session_map = LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}
    existing = float(baseline_map.get(mode, 0) or 0)
    if existing > 0 and session_map.get(mode) == session:
        return existing
    try:
        total_eval, _, _ = account_balance(mode=mode, force=force)
        total_eval = float(total_eval or 0)
        if total_eval <= 0:
            log_to_file(f"⚠️ [EQUITY] {mode} 기준 평가금액을 가져오지 못함 → 기준값 미설정")
            return 0.0
        baseline_map[mode] = total_eval
        session_map[mode] = session
        reason_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_REASON") or {}
        reason_map[mode] = str(reason or "SESSION")
        LIVE_CONFIG["DAILY_EQUITY_BASELINE"] = baseline_map
        LIVE_CONFIG["DAILY_EQUITY_BASELINE_REASON"] = reason_map
        LIVE_CONFIG["DAILY_EQUITY_SESSION"] = session_map
        current_map = LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
        loss_map = LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
        current_map[mode] = total_eval
        loss_map[mode] = 0.0
        LIVE_CONFIG["DAILY_EQUITY_CURRENT"] = current_map
        LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"] = loss_map
        money = ("₩" + format(total_eval, ",.0f")) if mode == "KOR" else ("$" + format(total_eval, ",.2f"))
        log_to_all(COL_SUMM, f"📌 [EQUITY BASELINE] {mode} 거래일 기준 평가금액 = {money} | {reason}")
        return total_eval
    except Exception as e:
        log_to_file(f"⚠️ [EQUITY] {mode} 기준값 설정 실패: {e}")
        return 0.0


def update_daily_equity_risk(mode=None, force=False, reason="MONITOR"):
    """KIS 실제 계좌 평가금액 기준 일일 손실률을 계산하고 한도 초과시 당일 셧다운한다."""
    global TRADING_SHUTDOWN_TODAY, TODAY_CUMULATIVE_LOSS_PCT
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"mode":mode,"baseline":0.0,"current":0.0,"loss_pct":0.0,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    # ★ 9.20.10: Equity risk는 각 시장의 정규장 시간에만 감시한다.
    # USA는 KST 오전(뉴욕 전일 저녁/장마감 후)에 계좌 조회를 반복하지 않는다.
    # 정규장 시작 전에는 baseline도 만들지 않고, monitor 로그도 남기지 않는다.
    if not force:
        if mode == "KOR":
            now_kor = datetime.now(ZoneInfo("Asia/Seoul"))
            kor_sec = (
                now_kor.hour * 3600
                + now_kor.minute * 60
                + now_kor.second
            )
            if not (9 * 3600 <= kor_sec <= 15 * 3600 + 30 * 60):
                return {
                    "mode": mode,
                    "baseline": float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode, 0) or 0),
                    "current": float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode, 0) or 0),
                    "loss_pct": float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode, 0) or 0),
                    "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)),
                    "shutdown": TRADING_SHUTDOWN_TODAY,
                    "monitor_closed": True,
                }
        elif mode == "USA":
            now_ny = datetime.now(ZoneInfo("America/New_York"))
            usa_sec = (
                now_ny.hour * 3600
                + now_ny.minute * 60
                + now_ny.second
            )
            if not (9 * 3600 + 30 * 60 <= usa_sec <= 16 * 3600):
                return {
                    "mode": mode,
                    "baseline": float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode, 0) or 0),
                    "current": float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode, 0) or 0),
                    "loss_pct": float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode, 0) or 0),
                    "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)),
                    "shutdown": TRADING_SHUTDOWN_TODAY,
                    "monitor_closed": True,
                }

    now_ts = time.time()
    last_map = LIVE_CONFIG.get("DAILY_EQUITY_LAST_SAMPLE_TS") or {}
    interval = max(10.0, float(LIVE_CONFIG.get("DAILY_EQUITY_SAMPLE_INTERVAL_SEC",30) or 30))
    if not force and now_ts - float(last_map.get(mode,0) or 0) < interval:
        baseline=float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode,0) or 0)
        current=float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode,baseline) or baseline)
        loss=float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode,0) or 0)
        return {"mode":mode,"baseline":baseline,"current":current,"loss_pct":loss,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    baseline=float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode,0) or 0)
    # ★ 9.20.9: 거래일/정규장 시작 전에는 AUTO_INIT으로 기준값을 만들지 않는다.
    # 이전에는 00:31 또는 장중 재시작 직후의 현재 Equity가 기준값으로 잡혀
    # 실제 장 시작 Equity보다 낮은 기준값으로 손실률을 계산하는 문제가 있었다.
    # 기준값은 main loop의 세션 시작 캡처에서 1회만 생성한다.
    if baseline <= 0:
        return {
            "mode": mode,
            "baseline": 0.0,
            "current": 0.0,
            "loss_pct": 0.0,
            "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),
            "shutdown": TRADING_SHUTDOWN_TODAY,
            "baseline_pending": True,
        }
    try:
        total_eval, _, _ = account_balance(mode=mode, force=force)
        current=float(total_eval or 0)
    except Exception:
        current=0.0
    if current <= 0:
        return {"mode":mode,"baseline":baseline,"current":0.0,"loss_pct":0.0,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    loss=max(0.0,(baseline-current)/baseline*100.0)
    current_map=LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
    loss_map=LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
    current_map[mode]=current
    loss_map[mode]=loss
    last_map[mode]=now_ts
    LIVE_CONFIG["DAILY_EQUITY_CURRENT"]=current_map
    LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"]=loss_map
    LIVE_CONFIG["DAILY_EQUITY_LAST_SAMPLE_TS"]=last_map
    TODAY_CUMULATIVE_LOSS_PCT=loss
    limit_pct=abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5))
    was_shutdown=bool(TRADING_SHUTDOWN_TODAY)
    if loss >= limit_pct:
        TRADING_SHUTDOWN_TODAY=True
        if not was_shutdown:
            base_text=("₩" + format(baseline,",.0f")) if mode=="KOR" else ("$" + format(baseline,",.2f"))
            cur_text=("₩" + format(current,",.0f")) if mode=="KOR" else ("$" + format(current,",.2f"))
            baseline_session = str(
                (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get(mode, "") or ""
            )
            baseline_reason = str(
                (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_REASON") or {}).get(mode, "")
                or ""
            )
            baseline_label = (
                "장 시작 기준 Equity"
                if baseline_reason in ("KOR_OPEN_SESSION", "USA_OPEN_SESSION")
                else "자동매매 시작 기준 Equity"
            )
            msg=("🚫 [EQUITY SHUTDOWN] 당일 자동매매 중단\n"
                 f"• 시장: {mode}\n"
                 f"• {baseline_label}: {base_text}\n"
                 f"• 현재 Equity: {cur_text}\n"
                 f"• 실제 계좌 손실률: {loss:.2f}% ≥ {limit_pct:.2f}%\n"
                 "• 기준: KIS 실제 계좌 평가금액\n• 해제: /reset")
            log_to_all(COL_SUMM,msg)
            try: send_telegram_message(msg)
            except Exception: pass
    if loss > 0:
        last_log=LIVE_CONFIG.get("_LAST_EQUITY_LOG_PCT") or {}
        if force or last_log.get(mode) is None or abs(loss-float(last_log.get(mode,0) or 0)) >= 0.10:
            last_log[mode]=loss
            LIVE_CONFIG["_LAST_EQUITY_LOG_PCT"]=last_log
            cur_text=("₩" + format(current,",.0f")) if mode=="KOR" else ("$" + format(current,",.2f"))
            base_log_text = ("₩" + format(baseline,",.0f")) if mode == "KOR" else ("$" + format(baseline,",.2f"))
            log_to_file(f"📉 [EQUITY] {mode} 기준={base_log_text} 현재={cur_text} 손실률={loss:.2f}%/{limit_pct:.2f}% | {reason}")
    return {"mode":mode,"baseline":baseline,"current":current,"loss_pct":loss,"limit_pct":limit_pct,"shutdown":TRADING_SHUTDOWN_TODAY}


def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()
    if mode == "USA" and ticker_clean.isdigit():
        return 0.0

    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker_clean}
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"
        excd = "AMS" if ticker_clean in ("SOXL", "SOXS") else "NAS"
        params = {"AUTH": "", "EXCD": excd, "SYMB": ticker_clean}

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") == "0":
            out = res.get("output", {})
            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")
            if raw_val is not None:
                clean_val = str(raw_val).replace(",", "").strip()
                if clean_val:
                    return float(clean_val)
    except Exception as e:
        log_to_file(f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")
    return 0.0


def load_usa_buffer():
    if os.path.exists(BUFFER_FILE):
        try:
            with open(BUFFER_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_usa_buffer():
    try:
        with open(BUFFER_FILE, "w", encoding="utf-8") as f:
            json.dump(USA_PRICE_BUFFER, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log_to_file(f"⚠️ [USA_BUFFER] 저장 실패: {e}")


USA_PRICE_BUFFER = load_usa_buffer()


def _session_date(mode: str) -> str:
    mode = str(mode or "").upper()
    if mode == "USA":
        return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    return datetime.now().strftime("%Y-%m-%d")


def _load_engine_state_document():
    """trading_state.json을 읽어 시장별 상태 구조로 정규화한다."""
    default_state = {
        "version": 2,
        "updated_at": "",
        "sessions": {},
    }

    if not os.path.exists(STATE_PATH):
        return default_state

    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return default_state

        sessions = data.get("sessions")
        if isinstance(sessions, dict):
            data.setdefault("version", 2)
            data.setdefault("updated_at", "")
            return data

        # 구버전(단일 시장 저장) 상태를 해당 시장 bucket으로 마이그레이션한다.
        legacy_mode = str(data.get("CURRENT_MODE") or "").upper().strip()
        if legacy_mode in ("KOR", "USA"):
            data = {
                "version": 2,
                "updated_at": data.get("updated_at", ""),
                "sessions": {
                    legacy_mode: {
                        "ts": data.get("ts", 0),
                        "session_date": data.get("session_date", ""),
                        "TREND_DIRECTION": data.get("TREND_DIRECTION", "NEUTRAL"),
                        "AI_TREND_DIRECTION": data.get("AI_TREND_DIRECTION", data.get("AI_FINAL_DIRECTION", "NEUTRAL")),
                        "AI_FINAL_DIRECTION": data.get("AI_FINAL_DIRECTION", data.get("AI_TREND_DIRECTION", "NEUTRAL")),
                        "PENDING_SIGNAL": data.get("PENDING_SIGNAL"),
                        "PENDING_COUNT": data.get("PENDING_COUNT", 0),
                        "PENDING_BAR_KEY": data.get("PENDING_BAR_KEY"),
                        "ST_FLIP_TS": data.get("ST_FLIP_TS", 0),
                        "LAST_CONFIRMED_SIGNAL": data.get("LAST_CONFIRMED_SIGNAL"),
                        "CURRENT_MODE": legacy_mode,
                        "ENGINE_SESSION": data.get("ENGINE_SESSION"),
                    }
                },
            }
            return data

        return default_state

    except Exception as e:
        log_to_file(f"⚠️ [STATE] 읽기 실패 → 빈 상태 사용: {e}")
        return default_state


def save_engine_state():
    """KOR/USA 확정 신호를 각각 저장해 재시작 시 다른 시장 상태를 덮어쓰지 않는다."""
    try:
        mode = str(
            LIVE_CONFIG.get("CURRENT_MODE", "KOR") or "KOR"
        ).upper().strip()

        if mode not in ("KOR", "USA"):
            return

        state = _load_engine_state_document()
        sessions = state.get("sessions")
        if not isinstance(sessions, dict):
            sessions = {}

        now = time.time()
        session_date = _session_date(mode)

        # 현재 시장의 상태만 갱신한다.
        sessions[mode] = {
            "ts": now,
            "session_date": session_date,
            "TREND_DIRECTION": _ai_norm_direction(
                LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            ),
            "AI_TREND_DIRECTION": _ai_norm_direction(
                LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
            ),
            "AI_FINAL_DIRECTION": _ai_norm_direction(
                LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
            ),
            "PENDING_SIGNAL": LIVE_CONFIG.get("PENDING_SIGNAL"),
            "PENDING_COUNT": int(
                LIVE_CONFIG.get("PENDING_COUNT", 0) or 0
            ),
            "PENDING_BAR_KEY": LIVE_CONFIG.get("PENDING_BAR_KEY"),
            "ST_FLIP_TS": float(
                LIVE_CONFIG.get("ST_FLIP_TS", 0) or 0
            ),
            "LAST_CONFIRMED_SIGNAL": LIVE_CONFIG.get(
                "LAST_CONFIRMED_SIGNAL"
            ),
            "CURRENT_MODE": mode,
            "ENGINE_SESSION": LIVE_CONFIG.get(
                "_ENGINE_SESSION",
                f"{mode}:{session_date}",
            ),
            "_USA_ST_CANDIDATE": LIVE_CONFIG.get("_USA_ST_CANDIDATE"),
            "_USA_ST_CANDIDATE_BAR": LIVE_CONFIG.get("_USA_ST_CANDIDATE_BAR"),
            "_USA_ST_CANDIDATE_COUNT": int(
                LIVE_CONFIG.get("_USA_ST_CANDIDATE_COUNT", 0) or 0
            ),
        }

        state["version"] = 2
        state["updated_at"] = datetime.now(
            ZoneInfo("Asia/Seoul")
        ).isoformat()
        state["sessions"] = sessions

        tmp = STATE_PATH + ".tmp"
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(
                state,
                f,
                ensure_ascii=False,
                indent=2,
            )
        os.replace(tmp, STATE_PATH)

    except Exception as e:
        log_to_file(f"⚠️ [STATE] 저장 실패: {e}")


def _load_last_ai_direction_from_sheet(mode: str) -> str:
    """상태 파일에 AI 방향이 없을 때 TRADING 시트의 최근 유효 Gemini 방향을 복구한다."""
    try:
        mode = str(mode or "").upper().strip()
        if mode not in ("KOR", "USA"):
            return "NEUTRAL"
        client = get_gspread_client()
        if not client:
            return "NEUTRAL"
        sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")
        rows = sheet.get_all_values()
        if not rows or len(rows) < 2:
            return "NEUTRAL"
        today = _session_date(mode)
        # 최신 행부터 확인. D열의 BULLISH/BEARISH만 AI의 실제 판단으로 인정한다.
        for row in rows[1:80]:
            if len(row) < 4:
                continue
            direction = _ai_norm_direction(row[3])
            if direction not in ("BULLISH", "BEARISH"):
                continue
            stamp = str(row[0] or "").strip()
            if stamp:
                try:
                    dt = datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S").replace(
                        tzinfo=ZoneInfo("Asia/Seoul")
                    )
                    row_session = (
                        dt.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
                        if mode == "USA" else dt.strftime("%Y-%m-%d")
                    )
                    if row_session != today:
                        continue
                except Exception:
                    continue
            log_to_file(
                f"🔄 [AI STATE] {mode} Sheet D열에서 마지막 Gemini 방향 복구 → {direction}"
            )
            return direction
    except Exception as e:
        log_to_file(f"⚠️ [AI STATE] Sheet 복구 실패: {e}")
    return "NEUTRAL"


def apply_saved_engine_state(current_mode: str) -> str:
    """같은 거래일의 해당 시장 상태만 복원하고, 다른 시장 상태는 절대 건드리지 않는다."""
    mode = str(current_mode or "").upper().strip()

    if mode not in ("KOR", "USA"):
        return "invalid_mode"

    if not os.path.exists(STATE_PATH):
        log_to_file(
            f"ℹ️ [STATE] 저장 파일 없음 → {mode} NEUTRAL에서 시작"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "none"

    try:
        state = _load_engine_state_document()
        sessions = state.get("sessions") or {}
        saved = sessions.get(mode)

        if not isinstance(saved, dict):
            log_to_file(
                f"ℹ️ [STATE] {mode} 저장 상태 없음 → 기존 방향 유지/초기값 사용"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            return "none"

        saved_date = str(saved.get("session_date") or "").strip()
        today = _session_date(mode)

        saved_trend = _ai_norm_direction(
            saved.get("TREND_DIRECTION", "NEUTRAL")
        )

        # 현재 TREND가 이미 NEUTRAL로 저장됐더라도 같은 날짜에
        # 마지막 확정신호가 남아 있으면 그것을 복구용으로 우선 사용한다.
        last_confirmed = _ai_norm_direction(
            saved.get("LAST_CONFIRMED_SIGNAL", "NEUTRAL")
        )
        if (
            saved_trend == "NEUTRAL"
            and last_confirmed in ("BULLISH", "BEARISH")
            and saved_date == today
        ):
            saved_trend = last_confirmed
            recovered_from = "LAST_CONFIRMED_SIGNAL"
        else:
            recovered_from = "TREND_DIRECTION"

        if saved_date and saved_date != today:
            log_to_file(
                f"ℹ️ [STATE] {mode} 전일 상태 폐기 "
                f"{saved_date}→{today} | saved={saved_trend}"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            return "stale"

        age = max(
            0,
            int(
                time.time()
                - float(saved.get("ts", 0) or 0)
            ),
        )

        LIVE_CONFIG["TREND_DIRECTION"] = saved_trend

        # Gemini 최종 방향은 상태 파일을 1순위로 복원한다.
        # 구버전 상태 파일처럼 AI 방향이 없거나 NEUTRAL이면
        # 같은 거래일의 TRADING D열에서 마지막 유효 Gemini 방향을 보조 복구한다.
        saved_ai_direction = _ai_norm_direction(
            saved.get(
                "AI_TREND_DIRECTION",
                saved.get("AI_FINAL_DIRECTION", "NEUTRAL"),
            )
        )
        ai_recovered_from = "STATE"
        if saved_ai_direction not in ("BULLISH", "BEARISH"):
            sheet_ai_direction = _load_last_ai_direction_from_sheet(mode)
            if sheet_ai_direction in ("BULLISH", "BEARISH"):
                saved_ai_direction = sheet_ai_direction
                ai_recovered_from = "SHEET_D"
        LIVE_CONFIG["AI_TREND_DIRECTION"] = saved_ai_direction
        LIVE_CONFIG["AI_FINAL_DIRECTION"] = saved_ai_direction

        LIVE_CONFIG["PENDING_SIGNAL"] = saved.get("PENDING_SIGNAL")
        LIVE_CONFIG["PENDING_COUNT"] = int(
            saved.get("PENDING_COUNT", 0) or 0
        )
        LIVE_CONFIG["PENDING_BAR_KEY"] = saved.get(
            "PENDING_BAR_KEY"
        )
        LIVE_CONFIG["ST_FLIP_TS"] = float(
            saved.get("ST_FLIP_TS", 0) or 0
        )
        LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = saved.get(
            "LAST_CONFIRMED_SIGNAL"
        )
        LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{today}"

        # USA Supertrend 후보도 같은 세션에서는 유지한다.
        if mode == "USA":
            LIVE_CONFIG["_USA_ST_CANDIDATE"] = saved.get(
                "_USA_ST_CANDIDATE"
            )
            LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = saved.get(
                "_USA_ST_CANDIDATE_BAR"
            )
            LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = int(
                saved.get("_USA_ST_CANDIDATE_COUNT", 0) or 0
            )

        LIVE_CONFIG["_STATE_RESTORED"] = (
            saved_trend in ("BULLISH", "BEARISH")
        )
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = saved_trend

        log_to_all(
            COL_SUMM,
            f"✅ [STATE] {age}초 전 상태 복원 | "
            f"{mode} {saved_trend} | {today} | from={recovered_from}",
        )
        return "restored"

    except Exception as e:
        log_to_file(
            f"⚠️ [STATE] {mode} 상태 복원 실패: {e}"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "error"




# def fetch_market_dataframe(ticker, mode="KOR"):
#     """분봉 데이터프레임 반환 (KOR: API, USA: 버퍼 기반)"""
#     global USA_PRICE_BUFFER

#     if mode == "KOR":
#         headers = build_headers("FHKST03010230")
#         if not headers:
#             return pd.DataFrame()

#         now = datetime.now()
#         params = {
#             "FID_COND_MRKT_DIV_CODE": "J",
#             "FID_INPUT_ISCD": ticker,
#             "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
#             "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
#             "FID_PW_DATA_INCU_YN": "Y",
#             "FID_FAKE_TICK_INCU_YN": "N",
#         }

#         try:
#             url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
#             res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
#             if res.get("rt_cd") == "0" and res.get("output2"):
#                 df = pd.DataFrame(res["output2"])
#                 for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"]:
#                     if col in df.columns:
#                         df[col] = pd.to_numeric(df[col], errors="coerce")
#                 return df.iloc[::-1].reset_index(drop=True)
#         except Exception as e:
#             log_to_file(f"⚠️ [KOR] 분봉 데이터 수집 에러 ({ticker}): {e}")
#         return pd.DataFrame()

#     elif mode == "USA":
#         ticker = str(ticker).strip().upper()
#         if not ticker or ticker.isdigit():
#             return pd.DataFrame()

#         price = fetch_current_price(ticker, mode="USA")
#         if price <= 0:
#             return pd.DataFrame()

#         if ticker not in USA_PRICE_BUFFER:
#             USA_PRICE_BUFFER[ticker] = []

#         now = datetime.now()
#         current_min_key = now.strftime("%Y%m%d%H%M")
#         buf = USA_PRICE_BUFFER[ticker]

#         if buf:
#             last = buf[-1]
#             last_min_key = last.get("minute_key", "")
#             if last_min_key == current_min_key:
#                 last["stck_prpr"] = price
#                 prev_h = float(last.get("stck_hgpr", price) or price)
#                 prev_l = float(last.get("stck_lwpr", price) or price)
#                 last["stck_hgpr"] = max(prev_h, price)
#                 last["stck_lwpr"] = min(prev_l, price)
#                 if not last.get("stck_oprc"):
#                     last["stck_oprc"] = price
#             else:
#                 buf.append({
#                     "minute_key": current_min_key,
#                     "stck_bsop_date": now.strftime("%Y%m%d"),
#                     "stck_cntg_hour": now.strftime("%H%M00"),
#                     "stck_oprc": price,
#                     "stck_hgpr": price,
#                     "stck_lwpr": price,
#                     "stck_prpr": price,
#                 })
#                 save_usa_buffer()
#         else:
#             buf.append({
#                 "minute_key": current_min_key,
#                 "stck_bsop_date": now.strftime("%Y%m%d"),
#                 "stck_cntg_hour": now.strftime("%H%M00"),
#                 "stck_oprc": price,
#                 "stck_hgpr": price,
#                 "stck_lwpr": price,
#                 "stck_prpr": price,
#             })
#             save_usa_buffer()

#         max_len = LIVE_CONFIG.get("MAX_BUFFER_LEN", 60)
#         if len(buf) > max_len:
#             buf = buf[-max_len:]
#             USA_PRICE_BUFFER[ticker] = buf

#         df = pd.DataFrame(buf)
#         for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr"]:
#             if col in df.columns:
#                 df[col] = pd.to_numeric(df[col], errors="coerce")
#             elif col != "stck_prpr" and "stck_prpr" in df.columns:
#                 df[col] = df["stck_prpr"]
#         if "stck_oprc" in df.columns:
#             df["stck_oprc"] = df["stck_oprc"].fillna(df["stck_prpr"])
#         if "stck_hgpr" in df.columns:
#             df["stck_hgpr"] = df["stck_hgpr"].fillna(df["stck_prpr"])
#         if "stck_lwpr" in df.columns:
#             df["stck_lwpr"] = df["stck_lwpr"].fillna(df["stck_prpr"])

#         # 데이터가 1개일 때만 더미 추가 (bars 증가 유지)
#         if len(df) == 1:
#             dummy_row = df.iloc[0].copy()
#             dummy_row["minute_key"] = "000000000000"
#             dummy_row["stck_cntg_hour"] = "000000"
#             df = pd.concat([pd.DataFrame([dummy_row]), df], ignore_index=True)

#         return df

#     log_to_file("⚠️ [DATAFRAME] 지원하지 않는 mode")
#     return pd.DataFrame()

def fetch_market_dataframe(ticker, mode="KOR"):
    """분봉 데이터프레임 반환
    KOR : KIS API 기반
    USA : 현재가 기반 1분봉 버퍼

    USA 버퍼는 세션/날짜가 바뀌면 이전 세션 데이터를 제거하여
    전일 애프터마켓 → 당일 프리마켓 데이터가 섞이지 않도록 한다.
    """
    global USA_PRICE_BUFFER

    mode = str(mode or "KOR").upper().strip()

    # =========================================================
    # KOR
    # =========================================================
    if mode == "KOR":
        headers = build_headers("FHKST03010230")

        if not headers:
            return pd.DataFrame()

        # 한국 시간 명시
        now = datetime.now(ZoneInfo("Asia/Seoul"))

        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
            "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
        }

        try:
            url = (
                f"{CONFIG['URL_BASE']}"
                "/uapi/domestic-stock/v1/quotations/"
                "inquire-time-dailychartprice"
            )

            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5,
            ).json()

            if res.get("rt_cd") == "0" and res.get("output2"):
                df = pd.DataFrame(res["output2"])

                for col in [
                    "stck_prpr",
                    "stck_oprc",
                    "stck_hgpr",
                    "stck_lwpr",
                    "cntg_vol",
                ]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(
                            df[col],
                            errors="coerce",
                        )

                return df.iloc[::-1].reset_index(drop=True)

        except Exception as e:
            log_to_file(
                f"⚠️ [KOR] 분봉 데이터 수집 에러 "
                f"({ticker}): {e}"
            )

        return pd.DataFrame()

    # =========================================================
    # USA
    # =========================================================
    elif mode == "USA":
        ticker = str(ticker).strip().upper()

        if not ticker or ticker.isdigit():
            return pd.DataFrame()

        price = fetch_current_price(
            ticker,
            mode="USA",
        )

        if price <= 0:
            return pd.DataFrame()

        if ticker not in USA_PRICE_BUFFER:
            USA_PRICE_BUFFER[ticker] = []
        # -----------------------------------------------------
        # 미국 현지시간 사용
        # -----------------------------------------------------
        now = datetime.now(
            ZoneInfo("America/New_York")
        )

        current_date = now.strftime("%Y%m%d")
        current_min_key = now.strftime("%Y%m%d%H%M")

        # -----------------------------------------------------
        # 세션 구분
        #
        # PRE   : 04:00 ~ 09:30 NY
        # REG   : 09:30 ~ 16:00 NY
        # AFTER : 16:00 ~ 20:00 NY
        # DAY   : 그 외 시간
        #
        # 핵심은 날짜가 바뀌거나 세션이 바뀌면
        # 이전 세션의 분봉을 새 세션에 이어 붙이지 않는 것.
        # -----------------------------------------------------
        current_minutes = (
            now.hour * 60
            + now.minute
        )

        if 4 * 60 <= current_minutes < 9 * 60 + 30:
            current_session = "PRE"

        elif 9 * 60 + 30 <= current_minutes < 16 * 60:
            current_session = "REG"

        elif 16 * 60 <= current_minutes < 20 * 60:
            current_session = "AFTER"

        else:
            current_session = "DAY"

        buf = USA_PRICE_BUFFER[ticker]

        # -----------------------------------------------------
        # ★ 핵심 수정
        #
        # 이전 버퍼의 session_date / session과
        # 현재 세션이 다르면 기존 버퍼 제거.
        #
        # 이렇게 하면:
        #
        # 전일 AFTER
        #       ↓
        # 다음날 PRE
        #
        # 데이터가 하나의 연속 분봉으로 계산되지 않는다.
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_date = str(
                last.get("session_date", "")
            ).strip()

            last_session = str(
                last.get("session", "")
            ).strip().upper()

            # 기존에 저장된 버퍼가 예전 형식이라
            # session 정보가 없는 경우도 새 세션으로 취급
            if (
                last_date != current_date
                or last_session != current_session
            ):
                log_to_file(
                    f"🔄 [USA BUFFER] 새 세션 시작 → "
                    f"{ticker} 기존 버퍼 초기화 | "
                    f"이전={last_date}/{last_session} "
                    f"현재={current_date}/{current_session}"
                )

                buf = []
                USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # 현재 분봉 업데이트 / 신규 분봉 생성
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_min_key = str(
                last.get("minute_key", "")
            )

            # 같은 1분봉이면 OHLC 갱신
            if last_min_key == current_min_key:

                last["stck_prpr"] = price

                try:
                    prev_h = float(
                        last.get(
                            "stck_hgpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_h = price

                try:
                    prev_l = float(
                        last.get(
                            "stck_lwpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_l = price

                last["stck_hgpr"] = max(
                    prev_h,
                    price,
                )

                last["stck_lwpr"] = min(
                    prev_l,
                    price,
                )

                if not last.get("stck_oprc"):
                    last["stck_oprc"] = price

            # 새로운 1분봉
            else:
                buf.append(
                    {
                        "minute_key": current_min_key,
                        "session_date": current_date,
                        "session": current_session,
                        "stck_bsop_date": current_date,
                        "stck_cntg_hour": now.strftime(
                            "%H%M00"
                        ),
                        "stck_oprc": price,
                        "stck_hgpr": price,
                        "stck_lwpr": price,
                        "stck_prpr": price,
                    }
                )

                save_usa_buffer()

        # -----------------------------------------------------
        # 최초 데이터
        # -----------------------------------------------------
        else:
            buf.append(
                {
                    "minute_key": current_min_key,
                    "session_date": current_date,
                    "session": current_session,
                    "stck_bsop_date": current_date,
                    "stck_cntg_hour": now.strftime(
                        "%H%M00"
                    ),
                    "stck_oprc": price,
                    "stck_hgpr": price,
                    "stck_lwpr": price,
                    "stck_prpr": price,
                }
            )

            save_usa_buffer()

        # -----------------------------------------------------
        # 최대 버퍼 길이
        # -----------------------------------------------------
        max_len = int(
            LIVE_CONFIG.get(
                "MAX_BUFFER_LEN",
                60,
            )
            or 60
        )

        if len(buf) > max_len:
            buf = buf[-max_len:]
            USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # DataFrame 생성
        # -----------------------------------------------------
        df = pd.DataFrame(buf)

        # -----------------------------------------------------
        # 숫자형 변환
        # -----------------------------------------------------
        for col in [
            "stck_prpr",
            "stck_oprc",
            "stck_hgpr",
            "stck_lwpr",
        ]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col],
                    errors="coerce",
                )

            elif (
                col != "stck_prpr"
                and "stck_prpr" in df.columns
            ):
                df[col] = df["stck_prpr"]

        # -----------------------------------------------------
        # 결측 OHLC 보정
        # -----------------------------------------------------
        if "stck_prpr" in df.columns:

            if "stck_oprc" in df.columns:
                df["stck_oprc"] = (
                    df["stck_oprc"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_hgpr" in df.columns:
                df["stck_hgpr"] = (
                    df["stck_hgpr"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_lwpr" in df.columns:
                df["stck_lwpr"] = (
                    df["stck_lwpr"]
                    .fillna(df["stck_prpr"])
                )

        # -----------------------------------------------------
        # 데이터가 1개뿐이면 더미 1개 추가
        # -----------------------------------------------------
        if len(df) == 1:
            dummy_row = df.iloc[0].copy()

            dummy_row["minute_key"] = (
                "000000000000"
            )

            dummy_row["session_date"] = (
                "00000000"
            )

            dummy_row["session"] = "DUMMY"

            dummy_row["stck_bsop_date"] = (
                "00000000"
            )

            dummy_row["stck_cntg_hour"] = (
                "000000"
            )

            df = pd.concat(
                [
                    pd.DataFrame([dummy_row]),
                    df,
                ],
                ignore_index=True,
            )

        return df

    # =========================================================
    # 지원하지 않는 mode
    # =========================================================
    log_to_file(
        f"⚠️ [DATAFRAME] 지원하지 않는 mode: {mode}"
    )

    return pd.DataFrame()

# ==============================================================================
# 9. Order Execution
# ==============================================================================
def get_buy_possible_qty(ticker, current_price, mode="KOR", reserve_cash=0):
    """종목별 매수가능수량 조회"""
    if current_price is None or current_price <= 0:
        return 0

    ticker = str(ticker).upper().strip()
    mode = str(mode).upper().strip()

    if mode == "KOR":
        tr_id = "VTTC8908R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTC8908R"
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker,
            "ORD_UNPR": "0",
            "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "Y",
            "OVRS_ICLD_YN": "Y",
        }
    elif mode == "USA":
        tr_id = "VTTS3007R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTS3007R"
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-psamount"
        exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "OVRS_ORD_UNPR": f"{current_price:.4f}",
            "ITEM_CD": ticker,
        }
    else:
        log_to_file(f"⚠️ [ORDER_QTY] 지원하지 않는 mode: {mode}")
        return 0

    headers = build_headers(tr_id)
    if not headers:
        return 0

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"⚠️ [ORDER_QTY] {ticker} 매수가능조회 실패: {res.get('msg_cd')} / {res.get('msg1')}")
            return 0

        out = res.get("output", {}) or {}

        if mode == "KOR":
            nrcvb = int(float(out.get("nrcvb_buy_qty") or 0))
            max_buy = int(float(out.get("max_buy_qty") or 0))
            original_qty = max(nrcvb, 0)
            if original_qty <= 0 and max_buy > 0:
                original_qty = max_buy
            reserve_amt = max(0.0, float(reserve_cash or 0))
            usable = max(0.0, original_qty * float(current_price) - reserve_amt)
            final_qty = int(usable // current_price) if current_price > 0 else 0
            log_to_file(
                f"📊 [ORDER_QTY][KOR] {ticker} nrcvb={nrcvb} max_buy={max_buy} "
                f"reserve=₩{reserve_amt:,.0f} final={final_qty}"
            )
            return max(0, final_qty)

        # USA
        if LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
            original_qty = int(float(out.get("ovrs_max_ord_psbl_qty") or 0))
            qty_field = "ovrs_max_ord_psbl_qty"
        else:
            original_qty = int(float(out.get("max_ord_psbl_qty") or 0))
            qty_field = "max_ord_psbl_qty"

        reserve_usd = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH_USD", 0) or 0))
        fx = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1420) or 1420)
        if fx <= 0:
            fx = 1420.0
        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
        reserve_usd += reserve_krw / fx
        usable = max(0.0, original_qty * float(current_price) - reserve_usd)
        final_qty = int(usable // current_price) if current_price > 0 else 0

        log_to_file(
            f"🔎 [ORDER_QTY][USA] {ticker} | {qty_field}={original_qty} | "
            f"reserve_usd=${reserve_usd:,.2f} | final={final_qty}"
        )
        return max(0, final_qty)

    except Exception as e:
        log_to_file(f"❌ [ORDER_QTY] 매수가능수량 계산 예외 ({ticker}): {e}")
        return 0


def get_buy_qty_with_retry(ticker, price, mode, reserve_cash, retries=3, gap=0.4):
    """매수가능수량이 0이면 짧게 재시도"""
    for _ in range(retries):
        qty = get_buy_possible_qty(ticker, price, mode=mode, reserve_cash=reserve_cash)
        if qty and qty > 0:
            return int(qty)
        time.sleep(gap)
    return 0



def execute_buy(target_symbol, mode=None, reserve_cash=None, is_manual=False, fast=False, expected_signal=None):
    """매수 실행.

    자동매수는 총 목표수량을 먼저 계산한 후 1차 70% → 방향 유지 확인 → 2차 30%로 나눈다.
    각 단계 안에서는 KIS의 실제 체결/매수가능수량 변화에 맞춰 최대 3회까지 보충 주문한다.

    수동 /buy, /sw(fast=True)는 기존 잔여 예수금 분할 방식을 유지한다.
    """
    global BALANCE_REFRESH_REQUESTED

    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    if reserve_cash is None:
        reserve_cash = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if mode == "USA"
            else LIVE_CONFIG.get("RESERVE_CASH", 0)
        )

    target_symbol = str(target_symbol).strip().upper()
    if (not is_manual) and is_session_open_quiet(mode):
        qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
        log_to_file(f"⏳ [BUY] 시초 {qmin}분 관망 — 자동 매수 생략 {target_symbol}")
        return False

    bought_any = False
    accumulated_bought_qty = 0

    # 수동 주문은 기존 경로를 그대로 유지한다.
    split_enabled = (
        (not is_manual)
        and (not fast)
        and bool(LIVE_CONFIG.get("AUTO_BUY_SPLIT_ENABLED", True))
    )

    if not split_enabled:
        max_attempts = 4 if fast else 6
        qty_retries = 3 if fast else 4
        qty_gap = 0.35 if fast else 0.5
        pause = 0.8 if fast else 1.5

        for attempt in range(1, max_attempts + 1):
            try:
                price = float(fetch_current_price(target_symbol, mode=mode) or 0)
            except Exception:
                price = 0.0

            if price <= 0:
                log_to_all(COL_SUMM, f"❌ [BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단")
                break

            order_price = price
            try:
                if mode == "USA":
                    _, ask = fetch_usa_bid_ask(target_symbol)
                else:
                    _, ask = fetch_kor_bid_ask(target_symbol)
                if ask and ask > 0:
                    order_price = float(ask)
            except Exception as e:
                log_to_file(f"⚠️ [BUY] {target_symbol} 호가 조회 실패, 현재가 기준 사용: {e}")

            try:
                buy_qty = int(get_buy_qty_with_retry(
                    target_symbol, order_price, mode=mode, reserve_cash=reserve_cash,
                    retries=qty_retries, gap=qty_gap,
                ) or 0)
            except Exception as e:
                log_to_file(f"❌ [BUY] 수량 계산 중 오류: {e}")
                break

            if buy_qty <= 0:
                if attempt == 1:
                    log_to_all(COL_DECI, f"⚠️ [BUY] {target_symbol} 매수 가능 수량이 0주 → 매수 불가")
                else:
                    log_to_all(
                        COL_DECI,
                        f"ℹ️ [BUY] {target_symbol} 잔여 소진 ({attempt-1}차, 누적 {accumulated_bought_qty}주)",
                    )
                break

            log_to_all(
                COL_DECI,
                f"📈 [BUY {attempt}/{max_attempts}차] {target_symbol} {buy_qty}주 매수 실행 ({mode}) "
                f"(누적 {accumulated_bought_qty}주)",
            )

            if execute_order(target_symbol, "BUY", buy_qty, order_price=order_price, is_manual=is_manual, mode=mode):
                order_result=LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
                filled_now=float(order_result.get("filled_qty",0) or 0)
                if filled_now<=0:
                    log_to_all(COL_SUMM,f"⚠️ [BUY {attempt}차] {target_symbol} 실제 체결수량 확인 안 됨 → 추가주문 중단")
                    break
                bought_any=True
                accumulated_bought_qty += filled_now
                BALANCE_REFRESH_REQUESTED = True
                try:
                    account_balance(mode=mode, force=True)
                except Exception:
                    pass
                time.sleep(pause)
            else:
                if not is_observation_mode():
                    log_to_all(COL_SUMM, f"❌ [BUY {attempt}차] {target_symbol} 매수 주문 실패 → 추가 분할 매수 중단")
                break

        return bought_any

    # ------------------------------------------------------------------
    # 자동매수: 총 목표량 70% → 방향 확인 → 30%
    # ------------------------------------------------------------------
    first_ratio = float(LIVE_CONFIG.get("AUTO_BUY_SPLIT_FIRST_RATIO", 0.70) or 0.70)
    first_ratio = max(0.10, min(0.90, first_ratio))
    second_ratio = 1.0 - first_ratio
    confirm_sec = max(0.0, float(LIVE_CONFIG.get("AUTO_BUY_SPLIT_CONFIRM_SEC", 20) or 20))
    stage_max_attempts = int(LIVE_CONFIG.get("AUTO_BUY_SPLIT_ATTEMPTS_PER_STAGE", 3) or 3)
    stage_max_attempts = max(1, min(stage_max_attempts, 5))

    expected_signal = str(expected_signal or "").upper().strip()
    if expected_signal not in ("BULLISH", "BEARISH"):
        if target_symbol in (KOR_LEV, USA_LEV):
            expected_signal = "BULLISH"
        elif target_symbol in (KOR_INV, USA_INV):
            expected_signal = "BEARISH"
        else:
            expected_signal = ""

    def _direction_still_valid():
        if not expected_signal:
            return True

        final_dir = str(LIVE_CONFIG.get("AI_FINAL_DIRECTION", "") or "").upper().strip()
        try:
            final_dir = _ai_norm_direction(final_dir)
        except Exception:
            pass
        if final_dir in ("BULLISH", "BEARISH"):
            return final_dir == expected_signal

        trend_dir = str(LIVE_CONFIG.get("TREND_DIRECTION", "") or "").upper().strip()
        if trend_dir in ("BULLISH", "BEARISH"):
            return trend_dir == expected_signal

        return False

    # 전체 목표수량을 최초 1회 계산한다.
    try:
        price = float(fetch_current_price(target_symbol, mode=mode) or 0)
    except Exception:
        price = 0.0
    if price <= 0:
        log_to_all(COL_SUMM, f"❌ [BUY] {target_symbol} 현재가 조회 실패 → 분할매수 중단")
        return False

    order_price = price
    try:
        if mode == "USA":
            _, ask = fetch_usa_bid_ask(target_symbol)
        else:
            _, ask = fetch_kor_bid_ask(target_symbol)
        if ask and ask > 0:
            order_price = float(ask)
    except Exception as e:
        log_to_file(f"⚠️ [BUY] {target_symbol} 초기 호가 조회 실패, 현재가 기준 사용: {e}")

    try:
        total_target_qty = int(get_buy_qty_with_retry(
            target_symbol, order_price, mode=mode, reserve_cash=reserve_cash,
            retries=3, gap=0.5,
        ) or 0)
    except Exception as e:
        log_to_file(f"❌ [BUY] {target_symbol} 전체 목표수량 계산 오류: {e}")
        return False

    if total_target_qty <= 0:
        log_to_all(COL_DECI, f"⚠️ [BUY] {target_symbol} 전체 매수 목표수량이 0주")
        return False

    first_target_qty = max(1, int(round(total_target_qty * first_ratio)))
    first_target_qty = min(total_target_qty, first_target_qty)
    second_target_qty = max(0, total_target_qty - first_target_qty)

    log_to_all(
        COL_DECI,
        f"🧩 [AUTO BUY SPLIT] {target_symbol} 목표 {total_target_qty}주 "
        f"→ 1차 {first_target_qty}주 ({first_ratio:.0%}) / "
        f"2차 {second_target_qty}주 ({second_ratio:.0%})"
    )

    def _run_stage(stage_no, stage_target_qty):
        nonlocal bought_any, accumulated_bought_qty
        if stage_target_qty <= 0:
            return 0

        stage_submitted = 0
        for local_attempt in range(1, stage_max_attempts + 1):
            remaining_stage = stage_target_qty - stage_submitted
            if remaining_stage <= 0:
                break

            try:
                px = float(fetch_current_price(target_symbol, mode=mode) or 0)
            except Exception:
                px = 0.0
            if px <= 0:
                log_to_all(COL_SUMM, f"❌ [AUTO BUY {stage_no}/2] {target_symbol} 현재가 조회 실패")
                break

            opx = px
            try:
                if mode == "USA":
                    _, a = fetch_usa_bid_ask(target_symbol)
                else:
                    _, a = fetch_kor_bid_ask(target_symbol)
                if a and a > 0:
                    opx = float(a)
            except Exception as e:
                log_to_file(f"⚠️ [AUTO BUY {stage_no}/2] {target_symbol} 호가 조회 실패: {e}")

            try:
                possible_now = int(get_buy_qty_with_retry(
                    target_symbol, opx, mode=mode, reserve_cash=reserve_cash,
                    retries=3, gap=0.5,
                ) or 0)
            except Exception as e:
                log_to_file(f"❌ [AUTO BUY {stage_no}/2] {target_symbol} 가능수량 조회 오류: {e}")
                possible_now = 0

            buy_qty = min(remaining_stage, possible_now)
            if buy_qty <= 0:
                break

            log_to_all(
                COL_DECI,
                f"📈 [AUTO BUY {stage_no}/2 | {local_attempt}/{stage_max_attempts}] "
                f"{target_symbol} {buy_qty}주 주문 "
                f"(단계 {stage_submitted + buy_qty}/{stage_target_qty}주, 전체 누적 {accumulated_bought_qty + buy_qty}주)"
            )

            if execute_order(target_symbol, "BUY", buy_qty, order_price=opx, is_manual=False, mode=mode):
                order_result=LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
                filled_now=float(order_result.get("filled_qty",0) or 0)
                if filled_now<=0:
                    log_to_all(COL_SUMM,f"⚠️ [AUTO BUY {stage_no}/2] {target_symbol} 실제 체결수량 확인 안 됨 → 단계 중단")
                    break
                bought_any=True
                stage_submitted += filled_now
                accumulated_bought_qty += filled_now
                BALANCE_REFRESH_REQUESTED = True
                try:
                    account_balance(mode=mode, force=True)
                except Exception:
                    pass
                time.sleep(1.5)
            else:
                log_to_all(COL_SUMM, f"❌ [AUTO BUY {stage_no}/2] {target_symbol} 주문 실패 → 해당 단계 중단")
                break

        return stage_submitted

    # 1차 70%: 기존 보충주문 구조를 단계 안에 그대로 유지
    first_submitted = _run_stage(1, first_target_qty)
    if first_submitted <= 0:
        log_to_all(COL_SUMM, f"🛑 [AUTO BUY SPLIT] {target_symbol} 1차 매수 실패 → 2차 30%도 진행하지 않음")
        return False

    if second_target_qty <= 0:
        return bought_any

    # 1차 주문 후 짧은 확인구간
    if confirm_sec > 0:
        log_to_file(
            f"⏳ [AUTO BUY SPLIT] {target_symbol} 1차 주문 완료/접수 "
            f"→ {confirm_sec:.0f}초 방향 확인 후 2차 판단"
        )
        time.sleep(confirm_sec)

    if _direction_still_valid():
        log_to_all(
            COL_DECI,
            f"✅ [AUTO BUY SPLIT] {target_symbol} 방향 유지 확인 "
            f"→ 2차 {second_target_qty}주 ({second_ratio:.0%}) 추가매수"
        )
        _run_stage(2, second_target_qty)
    else:
        log_to_all(
            COL_DECI,
            f"🛑 [AUTO BUY SPLIT] {target_symbol} 2차 매수 보류 "
            f"→ {confirm_sec:.0f}초 후 방향 재확인 불일치"
        )

    return bought_any

def wait_until_sold(ticker, mode, timeout=5.0, interval=0.4):
    """해당 종목 보유수량이 0이 될 때까지 잔고 폴링"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, _, holdings = account_balance(mode=mode, force=True)
        qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)
        if qty <= 0:
            return True
        time.sleep(interval)
    return False


# ==============================================================================
# 10. Quant Engine
# ==============================================================================
def drop_forming_bar(df: pd.DataFrame) -> pd.DataFrame:
    """현재 진행 중인 1분봉(미완성) 제거 → 직전 완성봉 기준으로 계산"""
    if df is None or len(df) < 3:
        return df
    now_hm = datetime.now().strftime("%H%M")
    last = df.iloc[-1]
    last_hm = ""
    if "stck_cntg_hour" in df.columns:
        last_hm = str(last.get("stck_cntg_hour", "")).replace(":", "")[:4]
    elif "minute_key" in df.columns:
        last_hm = str(last.get("minute_key", ""))[-4:]
    if last_hm == now_hm or last_hm == "":
        return df.iloc[:-1].copy()
    return df


def resolve_engine_type(market_mode: str) -> str:
    """시장별 주 엔진 선택: KOR=SUPERTREND, USA=SUPERTREND.
    RSI2는 USA의 보조 확인 엔진으로만 사용한다.
    """
    mode = str(market_mode or LIVE_CONFIG.get("CURRENT_MODE", "KOR")).upper().strip()
    if mode in ("KOR", "USA"):
        return "SUPERTREND"
    return "NONE"


def sync_resolved_engine_display(market_mode: str = None) -> str:
    """현재 시장에서 실제 사용하는 엔진을 TRADING 표시값과 동기화한다."""
    mode = str(market_mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper().strip()
    if mode == "KOR":
        engine = "SUPERTREND"
    elif mode == "USA":
        engine = "SUPERTREND"
    else:
        engine = "NONE"
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine
    return engine




# ==============================================================================
# AUTO SUPPORT / RESISTANCE ENGINE
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
# ==============================================================================
def detect_auto_support_resistance(df: pd.DataFrame, price_col: str = None) -> dict:
    """
    자동 지지/저항 탐색.

    반환값:
      support          : 현재가 아래 가장 가까운 유효 지지 가격
      resistance       : 현재가 위 가장 가까운 유효 저항 가격
      support_score    : 지지 강도 0~100
      resistance_score : 저항 강도 0~100
      support_type     : HORIZONTAL / TRENDLINE / NONE
      resistance_type  : HORIZONTAL / TRENDLINE / NONE
      support_break    : 현재 종가가 지지를 명확히 이탈했는지
      resistance_break : 현재 종가가 저항을 명확히 돌파했는지
      support_rebound  : 최근 지지선에서 반등했는지
      resistance_reject: 최근 저항선에서 눌렸는지
    """
    result = {
        "support": None,
        "resistance": None,
        "support_score": 0.0,
        "resistance_score": 0.0,
        "support_type": "NONE",
        "resistance_type": "NONE",
        "support_touches": 0,
        "resistance_touches": 0,
        "support_break": False,
        "resistance_break": False,
        "support_rebound": False,
        "resistance_reject": False,
        "support_distance_pct": None,
        "resistance_distance_pct": None,
        "auto_sr_state": "NONE",
    }

    try:
        if df is None or len(df) < 20:
            return result

        if price_col is None:
            price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
        if not price_col:
            return result

        c = pd.to_numeric(df[price_col], errors="coerce")
        h_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
        l_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
        h = pd.to_numeric(df[h_col], errors="coerce") if h_col else c
        l = pd.to_numeric(df[l_col], errors="coerce") if l_col else c
        work = pd.DataFrame({"c": c, "h": h, "l": l}).dropna()
        lookback = max(30, int(LIVE_CONFIG.get("AUTO_SR_LOOKBACK", 80) or 80))
        work = work.tail(lookback).reset_index(drop=True)
        if len(work) < 20:
            return result

        cur = float(work["c"].iloc[-1])
        if cur <= 0:
            return result

        # ATR 기반 허용오차. ATR을 못 구하면 가격의 0.06%를 사용.
        prev_c = work["c"].shift(1)
        tr = pd.concat([
            (work["h"] - work["l"]).abs(),
            (work["h"] - prev_c).abs(),
            (work["l"] - prev_c).abs(),
        ], axis=1).max(axis=1)
        atr = float(tr.ewm(span=14, adjust=False).mean().iloc[-1])
        tolerance = max(atr * float(LIVE_CONFIG.get("AUTO_SR_TOLERANCE_ATR", 0.45) or 0.45),
                        cur * float(LIVE_CONFIG.get("AUTO_SR_TOLERANCE_PCT", 0.0006) or 0.0006))
        tolerance = max(tolerance, 5.0)

        swing_n = max(2, int(LIVE_CONFIG.get("AUTO_SR_SWING", 2) or 2))
        highs = []
        lows = []
        for i in range(swing_n, len(work) - swing_n):
            hi = float(work["h"].iloc[i])
            lo = float(work["l"].iloc[i])
            if hi >= float(work["h"].iloc[i-swing_n:i+swing_n+1].max()):
                highs.append((i, hi))
            if lo <= float(work["l"].iloc[i-swing_n:i+swing_n+1].min()):
                lows.append((i, lo))

        min_touches = max(2, int(LIVE_CONFIG.get("AUTO_SR_MIN_TOUCHES", 2) or 2))
        candidates = {"support": [], "resistance": []}

        # 수평선 후보: 최근 swing 가격을 중심으로 같은 가격대가 반복되는지 확인.
        for kind, pivots in (("support", lows), ("resistance", highs)):
            for idx, level in pivots:
                if kind == "support" and level > cur + tolerance:
                    continue
                if kind == "resistance" and level < cur - tolerance:
                    continue
                touches = 0
                violations = 0
                recency = 0.0
                for j, px in pivots:
                    if abs(px - level) <= tolerance * 1.25:
                        touches += 1
                        recency = max(recency, (j + 1) / len(work))
                if kind == "support":
                    for px in work["c"].iloc[idx+1:].tolist():
                        if px < level - tolerance:
                            violations += 1
                else:
                    for px in work["c"].iloc[idx+1:].tolist():
                        if px > level + tolerance:
                            violations += 1
                if touches >= min_touches:
                    score = touches * 18.0 + recency * 20.0 - min(violations * 5.0, 30.0)
                    candidates[kind].append({"level": level, "score": score, "touches": touches, "type": "HORIZONTAL"})

        # 대각 추세선 후보: 두 swing point를 연결하고 다른 swing들이 선 근처에 닿는지 평가.
        max_pairs = 120
        for kind, pivots in (("support", lows), ("resistance", highs)):
            pairs = []
            for a in range(len(pivots)):
                for b in range(a + 1, len(pivots)):
                    i1, p1 = pivots[a]
                    i2, p2 = pivots[b]
                    if i2 <= i1:
                        continue
                    slope = (p2 - p1) / (i2 - i1)
                    # 너무 수직에 가까운 비정상 선 제거
                    if abs(slope) > cur * 0.015:
                        continue
                    level_now = p2 + slope * (len(work) - 1 - i2)
                    if kind == "support" and level_now > cur + tolerance:
                        continue
                    if kind == "resistance" and level_now < cur - tolerance:
                        continue

                    touches = 0
                    violations = 0
                    for j, px in enumerate((work["l"] if kind == "support" else work["h"]).tolist()):
                        if j < i1:
                            continue
                        line = p1 + slope * (j - i1)
                        if abs(px - line) <= tolerance * 1.35:
                            touches += 1
                        if kind == "support" and px < line - tolerance * 1.5:
                            violations += 1
                        if kind == "resistance" and px > line + tolerance * 1.5:
                            violations += 1

                    if touches >= min_touches:
                        recency = i2 / len(work)
                        slope_pct = (slope / cur) * 100.0
                        score = touches * 20.0 + recency * 18.0 - min(violations * 6.0, 36.0)
                        score += min(abs(slope_pct) * 8.0, 12.0)
                        pairs.append({
                            "level": level_now,
                            "score": score,
                            "touches": touches,
                            "type": "TRENDLINE",
                        })
            if pairs:
                candidates[kind].extend(sorted(pairs, key=lambda x: x["score"], reverse=True)[:max_pairs])

        for kind in ("support", "resistance"):
            valid = []
            for x in candidates[kind]:
                level = float(x["level"])
                if kind == "support" and level <= cur + tolerance * 2.0:
                    valid.append(x)
                elif kind == "resistance" and level >= cur - tolerance * 2.0:
                    valid.append(x)
            if not valid:
                continue
            # 가까운 선을 우선하되, 강도 차이가 큰 경우 강한 선을 선택
            valid.sort(key=lambda x: (abs(x["level"] - cur), -x["score"]))
            nearest = valid[0]
            strong = max(valid, key=lambda x: x["score"])
            if strong["score"] >= nearest["score"] * 1.25 and abs(strong["level"] - cur) <= abs(nearest["level"] - cur) * 2.0 + tolerance:
                chosen = strong
            else:
                chosen = nearest
            result[kind] = float(chosen["level"])
            result[kind + "_score"] = min(100.0, float(chosen["score"]))
            result[kind + "_touches"] = int(chosen["touches"])
            result[kind + "_type"] = chosen["type"]

        if result["support"] is not None:
            result["support_distance_pct"] = ((cur - result["support"]) / cur) * 100.0
        if result["resistance"] is not None:
            result["resistance_distance_pct"] = ((result["resistance"] - cur) / cur) * 100.0

        break_pct = float(LIVE_CONFIG.get("AUTO_SR_BREAK_PCT", 0.08) or 0.08)
        if result["support"] is not None:
            result["support_break"] = cur < result["support"] * (1.0 - break_pct / 100.0)
        if result["resistance"] is not None:
            result["resistance_break"] = cur > result["resistance"] * (1.0 + break_pct / 100.0)

        # 최근 3봉이 지지/저항에 닿은 뒤 방향을 돌렸는지 확인
        recent = work.tail(3)
        if result["support"] is not None:
            touched = bool((recent["l"] <= result["support"] + tolerance).any())
            result["support_rebound"] = touched and float(recent["c"].iloc[-1]) > float(recent["c"].iloc[0])
        if result["resistance"] is not None:
            touched = bool((recent["h"] >= result["resistance"] - tolerance).any())
            result["resistance_reject"] = touched and float(recent["c"].iloc[-1]) < float(recent["c"].iloc[0])

        if result["resistance_break"]:
            result["auto_sr_state"] = "RESISTANCE_BREAK"
        elif result["support_break"]:
            result["auto_sr_state"] = "SUPPORT_BREAK"
        elif result["support_rebound"]:
            result["auto_sr_state"] = "SUPPORT_REBOUND"
        elif result["resistance_reject"]:
            result["auto_sr_state"] = "RESISTANCE_REJECT"
        elif result["support"] is not None or result["resistance"] is not None:
            result["auto_sr_state"] = "LEVEL_FOUND"

        return result
    except Exception:
        return result


def check_trendline_and_break(df: pd.DataFrame, price_col: str) -> str:
    """추세선 지지 / 돌파 판정"""
    try:
        closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
        if len(closes) < 10:
            return "UNKNOWN"

        c_now = float(closes.iloc[-1])
        prev_low = float(closes.iloc[-10:-5].min())
        prev_high = float(closes.iloc[-10:-5].max())
        recent_low = float(closes.iloc[-5:-1].min())

        if c_now > prev_high:
            return "BREAK_ABOVE"
        if c_now < prev_low:
            return "BREAK_BELOW"
        if recent_low >= prev_low:
            return "ABOVE_TREND"
        return "NEUTRAL"
    except Exception:
        return "UNKNOWN"


def detect_market_type(df: pd.DataFrame, price_col: str) -> str:
    """장세 자동 감지 (SIDEWAYS / TREND)"""
    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 10:
        return "SIDEWAYS"

    c_now = float(closes.iloc[-1])
    recent_10 = closes.tail(10)
    price_range_pct = ((recent_10.max() - recent_10.min()) / c_now) * 100.0

    ma5 = closes.tail(5).mean()
    ma20 = closes.tail(20).mean() if len(closes) >= 20 else ma5
    ma_gap_pct = abs((ma5 - ma20) / ma20) * 100.0

    if price_range_pct < 0.30 or ma_gap_pct < 0.10:
        return "SIDEWAYS"
    return "TREND"


def _true_range_atr(df: pd.DataFrame, period: int = 10):
    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not close_col:
        return None
    c = pd.to_numeric(df[close_col], errors="coerce")
    high_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
    low_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
    h = pd.to_numeric(df[high_col], errors="coerce") if high_col else c
    l = pd.to_numeric(df[low_col], errors="coerce") if low_col else c
    aligned = pd.concat([c, h, l], axis=1).dropna()
    aligned.columns = ["c", "h", "l"]
    if len(aligned) < period + 2:
        return None
    prev_c = aligned["c"].shift(1)
    tr = pd.concat([
        (aligned["h"] - aligned["l"]).abs(),
        (aligned["h"] - prev_c).abs(),
        (aligned["l"] - prev_c).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def resolve_supertrend_multiplier(df: pd.DataFrame, period: int = 10) -> tuple:
    """ATR/평균ATR. 1.10 이상=3.0, 0.90 이하=2.5, 중간은 직전 배수 유지."""
    high = float(LIVE_CONFIG.get("SUPER_TREND_MULT_HIGH", 3.0) or 3.0)
    low = float(LIVE_CONFIG.get("SUPER_TREND_MULT_LOW", 2.5) or 2.5)
    lookback = max(10, int(LIVE_CONFIG.get("SUPER_TREND_ATR_LOOKBACK", 20) or 20))
    prev = float(LIVE_CONFIG.get("SUPER_TREND_MULT_NOW", high) or high)
    atr = _true_range_atr(df, period)
    if atr is None or len(atr.dropna()) < lookback:
        LIVE_CONFIG["SUPER_TREND_MULT_NOW"] = prev
        LIVE_CONFIG["SUPER_TREND_ATR_RATIO"] = 0.0
        return prev, 0.0
    atr_now = float(atr.iloc[-1])
    atr_avg = float(atr.dropna().iloc[-lookback:].mean())
    ratio = (atr_now / atr_avg) if atr_avg > 0 else 1.0
    if ratio >= 1.10:
        chosen = high
    elif ratio <= 0.90:
        chosen = low
    else:
        chosen = prev
    LIVE_CONFIG["SUPER_TREND_MULT_NOW"] = chosen
    LIVE_CONFIG["SUPER_TREND_ATR_RATIO"] = ratio
    return chosen, ratio


def calculate_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0):
    """
    OHLC Supertrend
    True Range = max(H-L, |H-prevC|, |L-prevC|)
    hl2 = (H+L)/2
    반환: (supertrend_series, trend_series)
      trend: 1 = BULLISH, -1 = BEARISH
    """
    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not close_col:
        return None, None

    c = pd.to_numeric(df[close_col], errors="coerce")
    high_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
    low_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
    h = pd.to_numeric(df[high_col], errors="coerce") if high_col else c
    l = pd.to_numeric(df[low_col], errors="coerce") if low_col else c

    aligned = pd.concat([c, h, l], axis=1)
    aligned.columns = ["c", "h", "l"]
    aligned = aligned.dropna()
    n = len(aligned)
    if n < period + 2:
        return None, None

    c = aligned["c"]
    h = aligned["h"]
    l = aligned["l"]
    prev_c = c.shift(1)

    tr = pd.concat([
        (h - l).abs(),
        (h - prev_c).abs(),
        (l - prev_c).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    hl2 = (h + l) / 2.0
    basic_ub = hl2 + multiplier * atr
    basic_lb = hl2 - multiplier * atr

    final_ub = basic_ub.copy()
    final_lb = basic_lb.copy()
    st = pd.Series(index=c.index, dtype=float)
    trend = pd.Series(index=c.index, dtype=float)

    start = period
    while start < n and (pd.isna(atr.iloc[start]) or pd.isna(basic_ub.iloc[start])):
        start += 1
    if start >= n:
        return None, None

    trend.iloc[start] = 1 if c.iloc[start] >= hl2.iloc[start] else -1
    st.iloc[start] = basic_lb.iloc[start] if trend.iloc[start] == 1 else basic_ub.iloc[start]
    final_ub.iloc[start] = basic_ub.iloc[start]
    final_lb.iloc[start] = basic_lb.iloc[start]

    for i in range(start + 1, n):
        if basic_ub.iloc[i] < final_ub.iloc[i - 1] or c.iloc[i - 1] > final_ub.iloc[i - 1]:
            final_ub.iloc[i] = basic_ub.iloc[i]
        else:
            final_ub.iloc[i] = final_ub.iloc[i - 1]

        if basic_lb.iloc[i] > final_lb.iloc[i - 1] or c.iloc[i - 1] < final_lb.iloc[i - 1]:
            final_lb.iloc[i] = basic_lb.iloc[i]
        else:
            final_lb.iloc[i] = final_lb.iloc[i - 1]

        if trend.iloc[i - 1] == 1:
            if c.iloc[i] < final_lb.iloc[i]:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]
            else:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
        else:
            if c.iloc[i] > final_ub.iloc[i]:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
            else:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]

    return st, trend



def calculate_kama_adx(df: pd.DataFrame, kama_period: int = 15,
                       fast: int = 2, slow: int = 30,
                       adx_period: int = 14, adx_threshold: float = 20.0):
    """
    KAMA + ADX/DI 방향 엔진.
    - KAMA 계산식은 실제 백테스트 비교 엔진과 동일
    - BULLISH: close > KAMA, +DI > -DI, ADX >= threshold
    - BEARISH: close < KAMA, -DI > +DI, ADX >= threshold
    - 조건 미충족 구간은 직전 방향을 유지해 횡보 잡음을 줄인다.

    반환: (kama, direction, adx, plus_di, minus_di)
    direction: 1 / -1 / 0
    """
    if df is None or len(df) < max(kama_period + 2, adx_period + 2):
        return None, None, None, None, None

    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    high_col = next((c for c in ["stck_hgpr", "high"] if c in df.columns), None)
    low_col = next((c for c in ["stck_lwpr", "low"] if c in df.columns), None)
    if not close_col or not high_col or not low_col:
        return None, None, None, None, None

    close = pd.to_numeric(df[close_col], errors="coerce")
    high = pd.to_numeric(df[high_col], errors="coerce")
    low = pd.to_numeric(df[low_col], errors="coerce")

    change = close.diff(kama_period).abs()
    volatility = close.diff().abs().rolling(kama_period).sum()
    er = (change / volatility.replace(0, np.nan)).fillna(0.0)

    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2

    kama = pd.Series(np.nan, index=close.index, dtype=float)
    first = min(kama_period, len(close) - 1)
    kama.iloc[first] = close.iloc[first]
    for i in range(first + 1, len(close)):
        prev = kama.iloc[i - 1]
        if pd.isna(prev):
            prev = close.iloc[i - 1]
        coeff = sc.iloc[i]
        if pd.isna(coeff):
            coeff = slow_sc ** 2
        kama.iloc[i] = prev + float(coeff) * (close.iloc[i] - prev)

    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)

    prev_high = high.shift(1)
    prev_low = low.shift(1)
    up_move = high - prev_high
    down_move = prev_low - low
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    atr = tr.ewm(alpha=1.0 / adx_period, adjust=False,
                 min_periods=adx_period).mean()
    plus = plus_dm.ewm(alpha=1.0 / adx_period, adjust=False,
                       min_periods=adx_period).mean()
    minus = minus_dm.ewm(alpha=1.0 / adx_period, adjust=False,
                         min_periods=adx_period).mean()
    plus_di = 100.0 * plus / atr.replace(0, np.nan)
    minus_di = 100.0 * minus / atr.replace(0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1.0 / adx_period, adjust=False,
                 min_periods=adx_period).mean()

    direction = pd.Series(0, index=close.index, dtype=int)
    state = 0
    for i in range(len(close)):
        if pd.isna(kama.iloc[i]) or pd.isna(adx.iloc[i]) or pd.isna(plus_di.iloc[i]) or pd.isna(minus_di.iloc[i]):
            direction.iloc[i] = state
            continue
        bull = (close.iloc[i] > kama.iloc[i]) and (plus_di.iloc[i] > minus_di.iloc[i]) and (adx.iloc[i] >= adx_threshold)
        bear = (close.iloc[i] < kama.iloc[i]) and (minus_di.iloc[i] > plus_di.iloc[i]) and (adx.iloc[i] >= adx_threshold)

        if bull:
            state = 1
        elif bear:
            state = -1
        else:
            # ★ 핵심 수정: 기존 방향을 무조건 고정하지 않는다.
            # 이전에는 한 번 BULLISH가 되면 현재 가격이 KAMA 아래로 내려가도
            # -DI가 +DI를 넘을 때까지 BULLISH가 계속 유지되는 문제가 있었다.
            # 그 결과 차트상 가격은 하락인데 엔진은 BULLISH로 남는 역방향 신호가 발생했다.
            #
            # 현재는 가격이 KAMA의 반대편으로 넘어간 경우 기존 방향을 해제한다.
            # 같은 쪽에 머무는 동안에는 기존 방향을 유지한다.
            if state == 1 and close.iloc[i] >= kama.iloc[i]:
                state = 1
            elif state == -1 and close.iloc[i] <= kama.iloc[i]:
                state = -1
            else:
                state = 0

        direction.iloc[i] = state

    return kama, direction, adx, plus_di, minus_di

def _rsi_wilder(series: pd.Series, period: int = 2) -> pd.Series:
    """Wilder-style RSI. Backtest와 동일하게 EWM(alpha=1/period) 사용."""
    delta = pd.to_numeric(series, errors="coerce").diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    rsi = rsi.where(~((avg_gain == 0.0) & (avg_loss == 0.0)), 50.0)
    return rsi


def calculate_usa_rsi2_signal(df_lev: pd.DataFrame,
                              df_inv: pd.DataFrame = None) -> dict:
    """
    USA 전용 RSI(2) 평균회귀 엔진.

    백테스트 구조:
      - 완료된 5분봉 RSI(2)
      - SOXL: RSI <= oversold 후 상승 전환 -> BULLISH
      - SOXS: RSI >= overbought 후 하락 전환 -> BEARISH
      - 이미 BEARISH일 때 SOXL 단순 과매도반등, 이미 BULLISH일 때 SOXS 단순 과매수하락은
        반대 포지션 스위칭에 사용하지 않음(왕복 스위칭 방지)
      - signal은 현재 완료봉에서 판단
      - 실제 주문은 기존 main loop의 신호 전환 처리로 다음 주문 사이클에서 수행
      - RSI가 exit 구간으로 복귀하면 NEUTRAL을 반환하여 포지션 방향 전환 후보를 해제
    """
    # USA 전용 엔진: RSI2
    LIVE_CONFIG["RESOLVED_ENGINE"] = "RSI2"
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = "RSI2"

    if df_lev is None or len(df_lev) < 20:
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ RSI2 데이터 부족",
            "RSI2": None,
        }

    def get_col(df, names):
        for c in names:
            if c in df.columns:
                return c
        return None

    lev_close_col = get_col(df_lev, ["stck_prpr", "close"])
    lev_time_col = get_col(df_lev, ["stck_cntg_hour", "minute_key", "datetime", "timestamp"])
    if not lev_close_col:
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ USA RSI2 종가 컬럼 없음",
            "RSI2": None,
        }

    inv_close_col = get_col(df_inv, ["stck_prpr", "close"]) if df_inv is not None else None

    length = int(LIVE_CONFIG.get("USA_RSI2_LENGTH", 2) or 2)
    oversold = float(LIVE_CONFIG.get("USA_RSI2_OVERSOLD", 20.0) or 20.0)
    overbought = float(LIVE_CONFIG.get("USA_RSI2_OVERBOUGHT", 80.0) or 80.0)
    exit_rsi = float(LIVE_CONFIG.get("USA_RSI2_EXIT", 45.0) or 45.0)
    atr_len = int(LIVE_CONFIG.get("USA_RSI2_ATR_LENGTH", 10) or 10)
    stop_atr = float(LIVE_CONFIG.get("USA_RSI2_STOP_ATR", 2.0) or 2.0)
    max_hold = int(LIVE_CONFIG.get("USA_RSI2_MAX_HOLD_MIN", 30) or 30)
    confirm = int(LIVE_CONFIG.get("USA_RSI2_CONFIRM", 1) or 1)

    work = df_lev.copy()
    work = drop_forming_bar(work)
    if work is None or len(work) < max(length + 3, atr_len + 3):
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": f"⚠️ RSI2 완료봉 부족 ({len(work) if work is not None else 0})",
            "RSI2": None,
        }

    close = pd.to_numeric(work[lev_close_col], errors="coerce")
    rsi_series = _rsi_wilder(close, length)

    # 5분봉 집계용 시간축. 시간 컬럼이 있으면 사용하고, 없으면 인덱스로 진행.
    if lev_time_col:
        t = work[lev_time_col].astype(str).copy().str.strip()
        # KIS stck_cntg_hour는 HHMMSS 형태가 많고, timestamp/datetime은
        # 일반 datetime 문자열일 수 있으므로 형식을 먼저 판별한다.
        if t.str.fullmatch(r"\d{6}").mean() >= 0.8:
            parsed = pd.to_datetime(t, format="%H%M%S", errors="coerce")
            # 날짜가 없는 HHMMSS는 오늘 날짜를 붙인다.
            if parsed.notna().any():
                today = pd.Timestamp.now().normalize()
                parsed = pd.Series(
                    [
                        (today + pd.Timedelta(hours=x.hour, minutes=x.minute, seconds=x.second))
                        if pd.notna(x) else pd.NaT
                        for x in parsed
                    ],
                    index=t.index,
                )
        else:
            parsed = pd.to_datetime(t, format="mixed", errors="coerce")
        if parsed.notna().sum() >= len(work) * 0.8:
            work2 = pd.DataFrame({"close": close.values, "rsi": rsi_series.values}, index=parsed)
            work2 = work2[~work2.index.isna()].sort_index()
            close5 = work2["close"].resample("5min", origin="start_day", offset="30min", label="right", closed="right").last().dropna()
            # 중요: resample()의 마지막 버킷은 장중 현재 진행 중인 5분봉일 수 있다.
            # RSI2는 반드시 완료된 5분봉만 사용한다. 현재 시각보다 미래에
            # 끝나는(right label) 버킷은 제거한다.
            now_naive = pd.Timestamp.now().replace(second=0, microsecond=0)
            if len(close5) and pd.Timestamp(close5.index[-1]) > now_naive:
                close5 = close5.iloc[:-1]
            rsi5 = _rsi_wilder(close5, length)
        else:
            # 시간 파싱이 안 되는 KIS 분봉은 5개 단위로 묶음
            close5 = close.iloc[: len(close) // 5 * 5].groupby(np.arange(len(close) // 5 * 5) // 5).last()
            rsi5 = _rsi_wilder(close5, length)
    else:
        n = (len(close) // 5) * 5
        close5 = close.iloc[:n].groupby(np.arange(n) // 5).last()
        rsi5 = _rsi_wilder(close5, length)

    if len(rsi5) < max(length + 2, 3):
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ RSI2 5분봉 부족",
            "RSI2": None,
        }

    curr = float(rsi5.iloc[-1]) if pd.notna(rsi5.iloc[-1]) else np.nan
    prev = float(rsi5.iloc[-2]) if pd.notna(rsi5.iloc[-2]) else np.nan
    state = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()

    # 기본: SOXL RSI2로 방향 판단. SOXS가 있으면 SOXS RSI2도 확인하되
    # SOXS의 초기 데이터/시간축 문제로 신호가 막히지 않도록 fallback 허용.
    inv_curr = inv_prev = np.nan
    if df_inv is not None and inv_close_col:
        iw = drop_forming_bar(df_inv.copy())
        if iw is not None and len(iw) >= max(length + 3, 12):
            ic = pd.to_numeric(iw[inv_close_col], errors="coerce")
            if lev_time_col and lev_time_col in iw.columns:
                it = iw[lev_time_col].astype(str).str.strip()
                if it.str.fullmatch(r"\d{6}").mean() >= 0.8:
                    ip = pd.to_datetime(it, format="%H%M%S", errors="coerce")
                    if ip.notna().any():
                        today = pd.Timestamp.now().normalize()
                        ip = pd.Series(
                            [
                                (today + pd.Timedelta(hours=x.hour, minutes=x.minute, seconds=x.second))
                                if pd.notna(x) else pd.NaT
                                for x in ip
                            ],
                            index=it.index,
                        )
                else:
                    ip = pd.to_datetime(it, format="mixed", errors="coerce")
                if ip.notna().sum() >= len(iw) * 0.8:
                    ic5 = pd.DataFrame({"close": ic.values}, index=ip)
                    ic5 = ic5[~ic5.index.isna()].sort_index()["close"].resample("5min", origin="start_day", offset="30min", label="right", closed="right").last().dropna()
                    now_naive = pd.Timestamp.now().replace(second=0, microsecond=0)
                    if len(ic5) and pd.Timestamp(ic5.index[-1]) > now_naive:
                        ic5 = ic5.iloc[:-1]
                else:
                    ic5 = ic.iloc[: len(ic) // 5 * 5].groupby(np.arange(len(ic) // 5 * 5) // 5).last()
            else:
                n = (len(ic) // 5) * 5
                ic5 = ic.iloc[:n].groupby(np.arange(n) // 5).last()
            ir = _rsi_wilder(ic5, length)
            if len(ir) >= 2 and pd.notna(ir.iloc[-1]) and pd.notna(ir.iloc[-2]):
                inv_curr, inv_prev = float(ir.iloc[-1]), float(ir.iloc[-2])

    reason = f"RSI2={curr:.1f}/{prev:.1f}" if np.isfinite(curr) and np.isfinite(prev) else "RSI2 미확정"

    # ------------------------------------------------------------------
    # RAW SIGNAL: 현재 완료 5분봉의 극단 + 반전
    # ------------------------------------------------------------------
    raw_direction = "NEUTRAL"
    raw_reason = reason
    raw_source = None

    if np.isfinite(curr) and np.isfinite(prev):
        if curr <= oversold and curr > prev:
            raw_direction = "BULLISH"
            raw_source = "SOXL_BOUNCE"
            raw_reason += f" | SOXL 과매도반등 <= {oversold:g}"
        elif curr >= overbought and curr < prev:
            raw_direction = "BEARISH"
            raw_source = "SOXL_DROP"
            raw_reason += f" | SOXL 과매수하락 >= {overbought:g}"
        elif np.isfinite(inv_curr) and np.isfinite(inv_prev):
            if inv_curr >= overbought and inv_curr < inv_prev:
                raw_direction = "BEARISH"
                raw_source = "SOXS_DROP"
                raw_reason += f" | SOXS RSI2 과매수하락 >= {overbought:g}"
            elif inv_curr <= oversold and inv_curr > inv_prev:
                raw_direction = "BULLISH"
                raw_source = "SOXS_BOUNCE"
                raw_reason += f" | SOXS RSI2 과매도반등 <= {oversold:g}"

    # ------------------------------------------------------------------
    # ★ USA RSI2 보유방향 반대쪽 '단순 반등'은 스위칭 후보에서 제외
    #   - BEARISH 보유 중 SOXL 과매도반등은 '하락 추세 반등'으로 취급
    #   - BULLISH 보유 중 SOXS 과매수하락은 '상승 추세 되돌림'으로 취급
    #   - 따라서 이런 신호만으로 BULLISH <-> BEARISH를 왕복하지 않음
    #   - 반대 방향을 실제로 뒤집을 때는 반대쪽 자산의 극단 신호
    #     (SOXS 과매도반등 / SOXL 과매수하락)에 대해서만 기존 2봉 확인 적용
    # ------------------------------------------------------------------
    block_held_side_bounce = bool(
        LIVE_CONFIG.get("USA_RSI2_BLOCK_HELD_SIDE_BOUNCE", True)
    )
    blocked_bounce = (
        block_held_side_bounce
        and ((state == "BEARISH" and raw_source == "SOXL_BOUNCE")
             or (state == "BULLISH" and raw_source == "SOXS_DROP"))
    )

    if blocked_bounce:
        hold_source = "SOXL 과매도반등" if raw_source == "SOXL_BOUNCE" else "SOXS 과매수하락"
        raw_direction = "NEUTRAL"
        raw_reason += f" | 보유방향 반대 단순신호 차단({hold_source})"
        raw_source = "BLOCKED_HELD_SIDE_BOUNCE"

    # ------------------------------------------------------------------
    # ★ USA RSI2 과민반응 방지
    #   - 같은 5분봉 반복 호출은 1회로만 인정
    #   - 서로 다른 완료 5분봉 2개에서 후보가 유지될 때 확정
    #   - 보유방향 반대 단순신호는 위에서 차단
    #   - 별도의 시간 쿨다운은 사용하지 않음
    # ------------------------------------------------------------------
    confirm_bars = max(2, int(LIVE_CONFIG.get("USA_RSI2_CONFIRM", 2) or 2))

    try:
        current_bar_key = str(rsi5.index[-1])
    except Exception:
        current_bar_key = str(len(rsi5))

    state = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()
    candidate = LIVE_CONFIG.get("_USA_RSI2_CANDIDATE")
    candidate_bar = LIVE_CONFIG.get("_USA_RSI2_CANDIDATE_BAR")
    candidate_count = int(LIVE_CONFIG.get("_USA_RSI2_CANDIDATE_COUNT", 0) or 0)
    now_ts = time.time()

    direction = state if state in ("BULLISH", "BEARISH") else "NEUTRAL"

    if raw_direction in ("BULLISH", "BEARISH"):
        # ------------------------------------------------------------------
        # 같은 방향 신호는 즉시 유지/반영.
        # 실제 포지션을 뒤집는 "반대방향 전환"만 2개의 서로 다른
        # 완료 5분봉에서 연속 확인되어야 확정한다.
        # ------------------------------------------------------------------
        if state in ("BULLISH", "BEARISH") and raw_direction == state:
            direction = state
            candidate = None
            candidate_bar = None
            candidate_count = 0
            LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = None
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = None
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = 0
            reason = f"{raw_reason} | 현재방향 유지"

        else:
            # NEUTRAL에서 새 방향을 잡는 경우와 기존 방향의 반대 전환은
            # 모두 2개의 서로 다른 완료 5분봉으로 확인한다.
            if candidate != raw_direction:
                candidate = raw_direction
                candidate_bar = current_bar_key
                candidate_count = 1
            elif candidate_bar != current_bar_key:
                candidate_bar = current_bar_key
                candidate_count += 1

            LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = candidate
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = candidate_bar
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = candidate_count

            if candidate_count >= confirm_bars:
                direction = raw_direction
                if state in ("BULLISH", "BEARISH") and raw_direction != state:
                    reason = f"{raw_reason} | 반대전환 {confirm_bars}개 완료 5분봉 확인"
                else:
                    reason = f"{raw_reason} | RSI2 {confirm_bars}개 완료 5분봉 확인"
            else:
                direction = state if state in ("BULLISH", "BEARISH") else "NEUTRAL"
                reason = f"{raw_reason} | 반대전환 후보 {candidate_count}/{confirm_bars}봉" if state in ("BULLISH", "BEARISH") and raw_direction != state else f"{raw_reason} | RSI2 후보 {candidate_count}/{confirm_bars}봉"
    else:
        # RAW 신호가 없어도 기존 방향은 유지한다.
        # 단, 명확한 평균회귀 완료에서만 NEUTRAL.
        if state == "BULLISH" and np.isfinite(curr) and curr >= exit_rsi:
            direction = "NEUTRAL"
            reason += f" | 평균회귀 완료 RSI>={exit_rsi:g}"
            candidate = None
            candidate_bar = None
            candidate_count = 0
        elif state == "BEARISH" and np.isfinite(curr) and curr <= (100.0 - exit_rsi):
            direction = "NEUTRAL"
            reason += f" | 평균회귀 완료 RSI<={100.0-exit_rsi:g}"
            candidate = None
            candidate_bar = None
            candidate_count = 0

    # 확정 전환 시각 기록 + 후보 초기화
    if direction in ("BULLISH", "BEARISH") and direction != state:
        LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = None
        LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = 0

    LIVE_CONFIG["RSI2_VALUE_USA"] = curr if np.isfinite(curr) else None
    LIVE_CONFIG["RSI2_PREV_USA"] = prev if np.isfinite(prev) else None
    LIVE_CONFIG["RSI2_INV_VALUE_USA"] = inv_curr if np.isfinite(inv_curr) else None
    LIVE_CONFIG["RSI2_INV_PREV_USA"] = inv_prev if np.isfinite(inv_prev) else None
    LIVE_CONFIG["RSI2_EXIT_VALUE_USA"] = exit_rsi
    LIVE_CONFIG["RSI2_MAX_HOLD_USA"] = max_hold
    LIVE_CONFIG["RSI2_STOP_ATR_USA"] = stop_atr
    LIVE_CONFIG["RSI2_CONFIRM_USA"] = confirm

    # ★ 핵심 상태 수정: NEUTRAL(평균회귀 완료)도 전역 상태에 즉시 반영한다.
    # 기존에는 메인 루프가 BULLISH/BEARISH 전환만 전역에 저장하여
    # BEARISH → NEUTRAL 이후에도 내부 state가 BEARISH로 남았고,
    # 다음 SOXL 과매도반등을 "보유방향 반대 단순신호"로 계속 차단했다.
    # 이제 확정된 RSI2 상태(BULLISH/BEARISH/NEUTRAL)를 그대로 유지한다.
    LIVE_CONFIG["TREND_DIRECTION"] = direction

    return {
        "MARKET_STATE": "RSI2",
        "TREND_DIRECTION": direction,
        "RSI2": curr if np.isfinite(curr) else None,
        "RSI2_PREV": prev if np.isfinite(prev) else None,
        "RSI2_SOXS": inv_curr if np.isfinite(inv_curr) else None,
        "RSI2_SOXS_PREV": inv_prev if np.isfinite(inv_prev) else None,
        "REASON": reason,
    }


def calculate_usa_supertrend_signal(df: pd.DataFrame) -> dict:
    """
    USA 주 엔진: Supertrend

    설계 원칙
      1) SOXL의 완료된 분봉을 기준으로 Supertrend가 최종 방향을 결정한다.
      2) 미국 3배 ETF의 큰 변동성을 고려해 KOR과 별도의 period/multiplier를 사용한다.
      3) 데이터에 현재 진행 중인 봉이 있으면 drop_forming_bar()로 제거한 뒤
         마지막 완료봉을 사용한다. 즉 원본 데이터 기준으로는 [-2] 봉을 사용한다.
      4) Supertrend 방향 전환은 서로 다른 완료봉 2개에서 확인한다.
      5) RSI(2)는 보조엔진이다. 방향을 뒤집지 않고, 현재 ST 방향에 대한
         단기 과매도/과매수 반전의 지지 여부를 표시한다.
    """
    LIVE_CONFIG["RESOLVED_ENGINE"] = "SUPERTREND"
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = "SUPERTREND"

    if df is None or len(df) < 5:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ USA Supertrend 데이터 부족",
        }

    work = drop_forming_bar(df.copy())
    if work is None or work.empty or len(work) < 5:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ USA Supertrend 완료봉 부족",
        }

    price_col = next((c for c in ["stck_prpr", "close"] if c in work.columns), None)
    if not price_col:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ USA Supertrend 종가 컬럼 없음",
        }

    close = pd.to_numeric(work[price_col], errors="coerce")
    valid = close.dropna()
    period = max(5, int(LIVE_CONFIG.get("USA_SUPER_TREND_PERIOD", 12) or 12))
    multiplier = float(LIVE_CONFIG.get("USA_SUPER_TREND_MULTIPLIER", 3.5) or 3.5)

    if len(valid) < period + 2:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper(),
            "REASON": f"⚠️ USA Supertrend 완료봉 부족 ({len(valid)}/{period + 2})",
        }

    st_line, trend = calculate_supertrend(work, period=period, multiplier=multiplier)
    if st_line is None or trend is None:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper(),
            "REASON": "⚠️ USA Supertrend 계산 실패",
        }

    # 계산 결과의 마지막 행 = 마지막 완료봉. 원본에 진행봉이 있었다면 사실상 [-2].
    c_now = float(valid.iloc[-1])
    c_prev = float(valid.iloc[-2])
    curr_trend = int(trend.iloc[-1]) if pd.notna(trend.iloc[-1]) else 0
    prev_trend = int(trend.iloc[-2]) if pd.notna(trend.iloc[-2]) else curr_trend
    st_val = float(st_line.iloc[-1]) if pd.notna(st_line.iloc[-1]) else c_now
    st_gap = c_now - st_val
    change_1bar = ((c_now - c_prev) / c_prev) * 100.0 if c_prev else 0.0

    # RSI2 보조엔진: 같은 완료봉 데이터로 계산한다.
    rsi2 = _rsi_wilder(valid.reset_index(drop=True), 2)
    rsi_now = float(rsi2.iloc[-1]) if len(rsi2) and pd.notna(rsi2.iloc[-1]) else np.nan
    rsi_prev = float(rsi2.iloc[-2]) if len(rsi2) >= 2 and pd.notna(rsi2.iloc[-2]) else np.nan
    rsi_os = float(LIVE_CONFIG.get("USA_RSI2_FILTER_OVERSOLD", 20.0) or 20.0)
    rsi_ob = float(LIVE_CONFIG.get("USA_RSI2_FILTER_OVERBOUGHT", 80.0) or 80.0)
    rsi_support = "NONE"
    if bool(LIVE_CONFIG.get("USA_RSI2_FILTER_ENABLED", True)) and np.isfinite(rsi_now) and np.isfinite(rsi_prev):
        if curr_trend == 1 and rsi_now <= rsi_os and rsi_now > rsi_prev:
            rsi_support = "BULLISH"
        elif curr_trend == -1 and rsi_now >= rsi_ob and rsi_now < rsi_prev:
            rsi_support = "BEARISH"
        elif curr_trend == 1 and rsi_now >= rsi_ob:
            rsi_support = "BULLISH_OVERBOUGHT"
        elif curr_trend == -1 and rsi_now <= rsi_os:
            rsi_support = "BEARISH_OVERSOLD"

    state = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()
    if state not in ("BULLISH", "BEARISH", "NEUTRAL"):
        state = "NEUTRAL"

    raw_direction = "BULLISH" if curr_trend == 1 else "BEARISH" if curr_trend == -1 else state
    confirm_bars = max(2, int(LIVE_CONFIG.get("USA_SUPER_TREND_CONFIRM", 2) or 2))

    # 완료봉 단위 후보 확정. 같은 완료봉을 여러 번 호출해도 count 증가 금지.
    current_bar_key = None
    for col in ("stck_cntg_hour", "minute_key", "datetime", "timestamp"):
        if col in work.columns:
            try:
                current_bar_key = str(work[col].iloc[-1])
                break
            except Exception:
                pass
    if not current_bar_key:
        current_bar_key = f"{len(work)}"

    candidate = LIVE_CONFIG.get("_USA_ST_CANDIDATE")
    candidate_bar = LIVE_CONFIG.get("_USA_ST_CANDIDATE_BAR")
    candidate_count = int(LIVE_CONFIG.get("_USA_ST_CANDIDATE_COUNT", 0) or 0)

    direction = state
    if raw_direction in ("BULLISH", "BEARISH"):
        if raw_direction == state:
            direction = state
            candidate = None
            candidate_bar = None
            candidate_count = 0
        else:
            if candidate != raw_direction:
                candidate = raw_direction
                candidate_bar = current_bar_key
                candidate_count = 1
            elif candidate_bar != current_bar_key:
                candidate_bar = current_bar_key
                candidate_count += 1

            if candidate_count >= confirm_bars:
                direction = raw_direction
                candidate = None
                candidate_bar = None
                candidate_count = 0
            else:
                direction = state if state in ("BULLISH", "BEARISH") else "NEUTRAL"

    LIVE_CONFIG["_USA_ST_CANDIDATE"] = candidate
    LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = candidate_bar
    LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = candidate_count
    LIVE_CONFIG["TREND_DIRECTION"] = direction
    LIVE_CONFIG["SUPER_TREND_VALUE"] = st_val
    LIVE_CONFIG["SUPER_TREND_DIR"] = curr_trend
    LIVE_CONFIG["SUPER_TREND_MULT_NOW"] = multiplier
    LIVE_CONFIG["USA_RSI2_VALUE"] = rsi_now if np.isfinite(rsi_now) else None
    LIVE_CONFIG["USA_RSI2_PREV"] = rsi_prev if np.isfinite(rsi_prev) else None

    if raw_direction != state and raw_direction in ("BULLISH", "BEARISH") and direction != raw_direction:
        reason = (
            f"USA ST 전환 후보 {candidate_count}/{confirm_bars}봉 "
            f"| ST={st_val:.2f} gap={st_gap:+.2f} "
            f"| RSI2={rsi_now:.1f}/{rsi_prev:.1f} "
            f"| RSI보조={rsi_support}"
            if np.isfinite(rsi_now) and np.isfinite(rsi_prev)
            else f"USA ST 전환 후보 {candidate_count}/{confirm_bars}봉 | ST={st_val:.2f} gap={st_gap:+.2f}"
        )
    else:
        rsi_text = f"RSI2={rsi_now:.1f}/{rsi_prev:.1f} 보조={rsi_support}" if np.isfinite(rsi_now) and np.isfinite(rsi_prev) else "RSI2=NA"
        reason = (
            f"🚀 [USA ST {'상승유지' if raw_direction == 'BULLISH' else '하락유지'}] "
            f"ST={st_val:.2f} gap={st_gap:+.2f} 1봉={change_1bar:+.3f}% "
            f"| 완료봉[-2] 기준 | {rsi_text}"
        )

    return {
        "MARKET_STATE": "SUPERTREND",
        "TREND_DIRECTION": direction,
        "SUPER_TREND": st_val,
        "SUPER_TREND_DIR": curr_trend,
        "SUPER_TREND_PREV_DIR": prev_trend,
        "USA_RSI2": rsi_now if np.isfinite(rsi_now) else None,
        "USA_RSI2_PREV": rsi_prev if np.isfinite(rsi_prev) else None,
        "USA_RSI2_SUPPORT": rsi_support,
        "REASON": reason,
    }


def master_quant_engine(df: pd.DataFrame) -> dict:
    """
    [MAIN] 시장 공통 Supertrend 주 엔진
    BULLISH = 레버리지 / BEARISH = 인버스 / NEUTRAL = 유지

    ENGINE_TYPE:
      - KOR: "SUPERTREND"
      - USA: "SUPERTREND"
      - USA RSI2: 보조 확인 엔진
    """
    market_mode = str(LIVE_CONFIG.get("CURRENT_MODE", "KOR")).upper().strip()
    engine_type = resolve_engine_type(market_mode)
    sync_resolved_engine_display(market_mode)

    # USA도 Supertrend를 주 엔진으로 사용한다. RSI2는 보조 확인만 수행한다.
    if market_mode == "USA":
        return calculate_usa_supertrend_signal(df)

    # 아래부터는 KOR Supertrend 전용 처리
    if df is None or len(df) < 2:
        LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = "SUPERTREND"
        return {"MARKET_STATE": "SUPERTREND", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 데이터 부족"}

    df = drop_forming_bar(df)

    price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not price_col:
        LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = "SUPERTREND"
        return {"MARKET_STATE": "SUPERTREND", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 종가 컬럼 없음"}

    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    period = int(LIVE_CONFIG.get("SUPER_TREND_PERIOD", 10))
    multiplier, atr_ratio = resolve_supertrend_multiplier(df, period=period)

    if len(closes) < period + 2:
        LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = "SUPERTREND"
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL"),
            "REASON": f"⚠️ Supertrend 데이터 부족 (필요: {period + 2}봉, 현재: {len(closes)}봉)",
        }

    # KOR은 시초 시간 가드 없이 기존 저장 방향을 기준으로 Supertrend 확인을 시작한다.
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    prev_signal = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
    if prev_signal not in ["BULLISH", "BEARISH", "NEUTRAL"]:
        prev_signal = "NEUTRAL"

    st_line, trend = calculate_supertrend(df, period=period, multiplier=multiplier)
    if st_line is None or trend is None:
        return {
            "MARKET_STATE": "SUPERTREND",
            "TREND_DIRECTION": prev_signal,
            "REASON": "⚠️ Supertrend 계산 실패",
        }

    c_now = float(closes.iloc[-1])
    c_prev = float(closes.iloc[-2])
    change_1m = ((c_now - c_prev) / c_prev) * 100.0 if c_prev != 0 else 0.0

    curr_trend = int(trend.iloc[-1]) if pd.notna(trend.iloc[-1]) else 0
    prev_trend = int(trend.iloc[-2]) if len(trend) >= 2 and pd.notna(trend.iloc[-2]) else curr_trend
    st_val = float(st_line.iloc[-1]) if pd.notna(st_line.iloc[-1]) else c_now
    st_gap = c_now - st_val

    # ★ KOR RSI2: Supertrend 방향은 유지하고, 진입 타이밍/과열 여부를 보조한다.
    kor_rsi2 = _rsi_wilder(closes.reset_index(drop=True), int(LIVE_CONFIG.get("KOR_RSI2_LENGTH", 2) or 2))
    kor_rsi_now = float(kor_rsi2.iloc[-1]) if len(kor_rsi2) and pd.notna(kor_rsi2.iloc[-1]) else np.nan
    kor_rsi_prev = float(kor_rsi2.iloc[-2]) if len(kor_rsi2) >= 2 and pd.notna(kor_rsi2.iloc[-2]) else np.nan
    kor_rsi_support = "NONE"
    if bool(LIVE_CONFIG.get("KOR_RSI2_FILTER_ENABLED", True)) and np.isfinite(kor_rsi_now) and np.isfinite(kor_rsi_prev):
        kor_os = float(LIVE_CONFIG.get("KOR_RSI2_OVERSOLD", 10.0) or 10.0)
        kor_ob = float(LIVE_CONFIG.get("KOR_RSI2_OVERBOUGHT", 90.0) or 90.0)
        if curr_trend == 1 and kor_rsi_now <= kor_os and kor_rsi_now > kor_rsi_prev:
            kor_rsi_support = "BULLISH_OVERSOLD"
        elif curr_trend == -1 and kor_rsi_now >= kor_ob and kor_rsi_now < kor_rsi_prev:
            kor_rsi_support = "BEARISH_OVERBOUGHT"
        elif curr_trend == 1 and kor_rsi_now >= kor_ob:
            kor_rsi_support = "BULLISH_OVERBOUGHT"
        elif curr_trend == -1 and kor_rsi_now <= kor_os:
            kor_rsi_support = "BEARISH_OVERSOLD"

    LIVE_CONFIG["RSI2_VALUE_KOR"] = kor_rsi_now if np.isfinite(kor_rsi_now) else None
    LIVE_CONFIG["RSI2_PREV_KOR"] = kor_rsi_prev if np.isfinite(kor_rsi_prev) else None

    # ★ EARLY BEARISH: Supertrend가 아직 BULLISH여도 단기 하락이 명확하면
    # 먼저 BEARISH 후보로 잡는다. 최종 확정은 2개의 완성봉 확인을 거친다.
    early_bearish = False
    early_bearish_reason = ""
    if (
        bool(LIVE_CONFIG.get("EARLY_BEARISH_ENABLED", True))
        and market_mode == "KOR"
        and prev_signal == "BULLISH"
        and curr_trend == 1
        and len(closes) >= 6
    ):
        drop_1m_th = abs(float(LIVE_CONFIG.get("EARLY_BEARISH_DROP_1M", 0.18) or 0.18))
        drop_5m_th = abs(float(LIVE_CONFIG.get("EARLY_BEARISH_DROP_5M", 0.30) or 0.30))
        peak_lb = max(3, int(LIVE_CONFIG.get("EARLY_BEARISH_PEAK_LOOKBACK", 10) or 10))
        peak_drop_th = abs(float(LIVE_CONFIG.get("EARLY_BEARISH_PEAK_DROP", 0.35) or 0.35))

        c5 = float(closes.iloc[-6])
        change_5m = ((c_now - c5) / c5) * 100.0 if c5 != 0 else 0.0
        if "stck_hgpr" in df.columns:
            highs = pd.to_numeric(df["stck_hgpr"], errors="coerce").dropna()
        elif "high" in df.columns:
            highs = pd.to_numeric(df["high"], errors="coerce").dropna()
        else:
            highs = closes
        recent_peak = float(highs.tail(min(len(highs), peak_lb)).max()) if len(highs) else c_now
        peak_drop = ((c_now - recent_peak) / recent_peak) * 100.0 if recent_peak != 0 else 0.0

        ma5_now = float(closes.tail(5).mean())
        ma5_prev = float(closes.iloc[-6:-1].mean())
        ma5_down = ma5_now < ma5_prev
        below_ma5 = c_now < ma5_now

        cond_fast = change_1m <= -drop_1m_th and change_5m <= -drop_5m_th
        cond_peak = peak_drop <= -peak_drop_th and ma5_down
        cond_ma = (
            bool(LIVE_CONFIG.get("EARLY_BEARISH_MA_CONFIRM", True))
            and change_1m <= -drop_1m_th
            and below_ma5
            and ma5_down
        )
        if cond_fast or cond_peak or cond_ma:
            early_bearish = True
            reasons = []
            if cond_fast:
                reasons.append(f"1분 {change_1m:+.3f}%/5분 {change_5m:+.3f}%")
            if cond_peak:
                reasons.append(f"고점대비 {peak_drop:+.3f}%")
            if cond_ma:
                reasons.append("MA5 하향/가격<MA5")
            early_bearish_reason = " | ".join(reasons)

    if curr_trend == 1:
        raw_signal = "BULLISH"
    elif curr_trend == -1:
        raw_signal = "BEARISH"
    else:
        raw_signal = prev_signal

    if early_bearish:
        raw_signal = "BEARISH"

    if curr_trend != prev_trend:
        if curr_trend == 1:
            raw_reason = f"🚀 [ST 상승전환] ST={st_val:.2f} gap={st_gap:+.2f} 1봉={change_1m:+.3f}%"
        else:
            raw_reason = f"💧 [ST 하락전환] ST={st_val:.2f} gap={st_gap:+.2f} 1봉={change_1m:+.3f}%"
    else:
        if curr_trend == 1:
            raw_reason = f"🚀 [ST 상승유지] ST={st_val:.2f} gap={st_gap:+.2f} 1봉={change_1m:+.3f}%"
        else:
            raw_reason = f"🛡️ [ST 하락유지] ST={st_val:.2f} gap={st_gap:+.2f} 1봉={change_1m:+.3f}%"

    if early_bearish:
        raw_reason = (
            f"⚠️ [EARLY BEARISH] {early_bearish_reason} "
            f"→ Supertrend보다 선행 하락감지"
        )

    # ★ AUTO-SR 계산
    # 필터에서 사용하기 전에 반드시 계산한다. 계산 실패 시 빈 dict로 두어
    # 기존 Supertrend / EARLY-BEARISH 로직에는 영향을 주지 않는다.
    auto_sr = {}
    if LIVE_CONFIG.get("AUTO_SR_ENABLED", True):
        try:
            auto_sr = detect_auto_support_resistance(df, price_col=price_col) or {}
            if not isinstance(auto_sr, dict):
                auto_sr = {}
        except Exception as e:
            auto_sr = {}
            log_to_file(f"⚠️ [AUTO-SR] 계산 실패 → 기본 추세 로직 유지: {e}")

    # ★ AUTO-SR 전환 필터
    # 매수 신호가 바로 위 저항선에 막히거나, 매도 신호가 바로 아래 지지선에
    # 막히는 경우에는 Supertrend 단독 전환을 한 봉 더 기다린다.
    # 단, 실제 저항 돌파/지지 이탈이면 필터를 통과시킨다.
    auto_sr_block = float(LIVE_CONFIG.get("AUTO_SR_BLOCK_PCT", 0.12) or 0.12)
    if LIVE_CONFIG.get("AUTO_SR_ENABLED", True):
        if (
            raw_signal == "BULLISH"
            and prev_signal == "BEARISH"
            and auto_sr.get("resistance") is not None
            and auto_sr.get("resistance_distance_pct") is not None
            and float(auto_sr["resistance_distance_pct"]) <= auto_sr_block
            and not auto_sr.get("resistance_break", False)
        ):
            raw_signal = prev_signal
            raw_reason = (
                f"⛔ AUTO 저항선 {float(auto_sr['resistance']):.2f} "
                f"(거리 {float(auto_sr['resistance_distance_pct']):.3f}%) 앞 "
                f"→ 상승전환 대기 | {raw_reason}"
            )
        elif (
            raw_signal == "BEARISH"
            and prev_signal == "BULLISH"
            and not early_bearish
            and auto_sr.get("support") is not None
            and auto_sr.get("support_distance_pct") is not None
            and float(auto_sr["support_distance_pct"]) <= auto_sr_block
            and not auto_sr.get("support_break", False)
        ):
            raw_signal = prev_signal
            raw_reason = (
                f"⛔ AUTO 지지선 {float(auto_sr['support']):.2f} "
                f"(거리 {float(auto_sr['support_distance_pct']):.3f}%) 위 "
                f"→ 하락전환 대기 | {raw_reason}"
            )

    if "stck_cntg_hour" in df.columns:
        bar_key = str(df["stck_cntg_hour"].iloc[-1])
    elif "minute_key" in df.columns:
        bar_key = str(df["minute_key"].iloc[-1])
    else:
        bar_key = now.strftime("%Y%m%d%H%M")

    kor_open = market_mode == "KOR" and now.hour == 9 and now.minute < 20
    if market_mode == "USA":
        min_flip = float(LIVE_CONFIG.get("SUPER_TREND_MIN_FLIP_USA", 0.25) or 0.25)
    elif kor_open:
        min_flip = float(LIVE_CONFIG.get("SUPER_TREND_MIN_FLIP_KOR_OPEN", 0.25) or 0.25)
    else:
        min_flip = float(LIVE_CONFIG.get("SUPER_TREND_MIN_FLIP_KOR", 0.20) or 0.20)
    # ★ KOR 전환은 시간 쿨다운을 사용하지 않는다.
    #    1봉 최소변화율 필터도 KOR에서는 0으로 두고, 서로 다른 완료봉 확인만으로 검증한다.
    #    (설정값이 남아 있더라도 KOR에서는 강제로 시간 쿨다운을 비활성화한다.)
    cooldown_sec = 0
    in_cooldown = False

    if prev_signal != "NEUTRAL" and raw_signal != prev_signal and not early_bearish and abs(change_1m) < min_flip:
        raw_signal = prev_signal
        raw_reason = f"⛔ 1봉={change_1m:+.3f}% < {min_flip:.2f}% 전환 무시 | {raw_reason}"

    # KOR: 시초 포함 항상 서로 다른 완료 1분봉 2개 확인.
    # 별도의 5/10분 시간 가드는 사용하지 않는다.
    base_required_count = max(2, int(LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT", 2) or 2))

    # 조기 하락은 기본 확인 횟수보다 완화하지 않는다.
    # 설정값을 2로 두어 13:10~13:12 같은 급락을 잡되 1봉 오판은 방지한다.
    if early_bearish:
        base_required_count = max(2, int(LIVE_CONFIG.get("EARLY_BEARISH_CONFIRM_COUNT", 2) or 2))
    pending_signal = LIVE_CONFIG.get("PENDING_SIGNAL", None)
    pending_count = int(LIVE_CONFIG.get("PENDING_COUNT", 0))
    pending_bar = LIVE_CONFIG.get("PENDING_BAR_KEY")

    if raw_signal == prev_signal:
        LIVE_CONFIG["PENDING_SIGNAL"] = None
        LIVE_CONFIG["PENDING_COUNT"] = 0
        LIVE_CONFIG["PENDING_BAR_KEY"] = None
        final_signal = prev_signal
        final_reason = raw_reason
    elif raw_signal != pending_signal:
        LIVE_CONFIG["PENDING_SIGNAL"] = raw_signal
        LIVE_CONFIG["PENDING_COUNT"] = 1
        LIVE_CONFIG["PENDING_BAR_KEY"] = bar_key
        final_signal = prev_signal
        final_reason = f"⏳ {prev_signal} → {raw_signal} (1/{base_required_count}봉) | {raw_reason}"
    elif pending_bar == bar_key:
        final_signal = prev_signal
        final_reason = f"⏳ {prev_signal} → {raw_signal} ({pending_count}/{base_required_count}봉, 같은 봉)"
    else:
        pending_count += 1
        LIVE_CONFIG["PENDING_COUNT"] = pending_count
        LIVE_CONFIG["PENDING_BAR_KEY"] = bar_key
        if pending_count >= base_required_count:
            LIVE_CONFIG["PENDING_SIGNAL"] = None
            LIVE_CONFIG["PENDING_COUNT"] = 0
            LIVE_CONFIG["PENDING_BAR_KEY"] = None
            LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = raw_signal
            LIVE_CONFIG["ST_FLIP_TS"] = time.time()
            final_signal = raw_signal
            final_reason = f"{raw_reason} → {pending_count}봉 확정"
        else:
            final_signal = prev_signal
            final_reason = f"⏳ {prev_signal} → {raw_signal} ({pending_count}/{base_required_count}봉)"

    LIVE_CONFIG["TREND_DIRECTION"] = final_signal
    sync_resolved_engine_display("KOR")
    LIVE_CONFIG["SUPER_TREND_VALUE"] = st_val
    LIVE_CONFIG["SUPER_TREND_DIR"] = curr_trend
    LIVE_CONFIG["LAST_PRICE"] = c_now
    LIVE_CONFIG["AUTO_SR_SUPPORT"] = auto_sr.get("support")
    LIVE_CONFIG["AUTO_SR_RESISTANCE"] = auto_sr.get("resistance")
    LIVE_CONFIG["AUTO_SR_SUPPORT_SCORE"] = auto_sr.get("support_score", 0.0)
    LIVE_CONFIG["AUTO_SR_RESISTANCE_SCORE"] = auto_sr.get("resistance_score", 0.0)
    LIVE_CONFIG["AUTO_SR_STATE"] = auto_sr.get("auto_sr_state", "NONE")

    # 시스템 로그: Supertrend는 매 루프 파일에 기록 (시트/텔레그램 없음)
    log_to_file(
        f"🔍 [SUPERTREND] 이전={prev_signal}→{final_signal} | 현재={c_now:.2f} "
        f"| ST={st_val:.2f} gap={st_gap:+.2f} trend={curr_trend} | 1봉={change_1m:+.3f}% "
        f"| period={period} mult={multiplier:.1f} atr={atr_ratio:.2f}"
        f" | EARLY_BEARISH={early_bearish}"
        f" | AUTO-SR S={auto_sr.get('support')}({auto_sr.get('support_score', 0):.0f})"
        f" R={auto_sr.get('resistance')}({auto_sr.get('resistance_score', 0):.0f})"
        f" state={auto_sr.get('auto_sr_state', 'NONE')}"
        f" | RSI2={kor_rsi_now:.1f}/{kor_rsi_prev:.1f} 보조={kor_rsi_support}"
        f" | {final_reason}"
    )

    return {
        "MARKET_STATE": f"SUPERTREND_{market_mode}",
        "TREND_DIRECTION": final_signal,
        "REASON": final_reason,
        "AUTO_SR_SUPPORT": auto_sr.get("support"),
        "AUTO_SR_RESISTANCE": auto_sr.get("resistance"),
        "AUTO_SR_SUPPORT_SCORE": auto_sr.get("support_score", 0.0),
        "AUTO_SR_RESISTANCE_SCORE": auto_sr.get("resistance_score", 0.0),
        "AUTO_SR_SUPPORT_TOUCHES": auto_sr.get("support_touches", 0),
        "AUTO_SR_RESISTANCE_TOUCHES": auto_sr.get("resistance_touches", 0),
        "AUTO_SR_STATE": auto_sr.get("auto_sr_state", "NONE"),
        "RSI2": kor_rsi_now if np.isfinite(kor_rsi_now) else None,
        "RSI2_PREV": kor_rsi_prev if np.isfinite(kor_rsi_prev) else None,
        "RSI2_SUPPORT": kor_rsi_support,
    }




# ==============================================================================
# 11. Decision & Re-entry
# ==============================================================================
def is_geopolitical_shock_active():
    """지정학적 충격 Risk Event 활성 여부."""
    return bool(LIVE_CONFIG.get("GEOPOLITICAL_SHOCK_ENABLED", False))


def geopolitical_shock_status_text():
    """현재 지정학적 충격 상태를 사람이 읽기 쉬운 문자열로 반환한다."""
    if not is_geopolitical_shock_active():
        return "🟢 OFF (정상)"
    reason = str(LIVE_CONFIG.get("GEOPOLITICAL_SHOCK_REASON", "") or "").strip()
    ts = float(LIVE_CONFIG.get("GEOPOLITICAL_SHOCK_TS", 0.0) or 0.0)
    if ts > 0:
        when = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Seoul")).strftime("%m/%d %H:%M")
    else:
        when = "-"
    return f"🔴 ON | 신규 자동매수 차단 | {when}" + (f" | {reason}" if reason else "")


def set_geopolitical_shock(enabled, reason=""):
    """지정학적 충격 Risk Event를 수동으로 ON/OFF 한다."""
    enabled = bool(enabled)
    LIVE_CONFIG["GEOPOLITICAL_SHOCK_ENABLED"] = enabled
    LIVE_CONFIG["GEOPOLITICAL_SHOCK_REASON"] = str(reason or "").strip()[:180] if enabled else ""
    LIVE_CONFIG["GEOPOLITICAL_SHOCK_TS"] = time.time() if enabled else 0.0
    status = geopolitical_shock_status_text()
    log_to_file(f"🚨 [GEOPOLITICAL SHOCK] {status}")
    return status


def signal_action_text(signal: str, mode: str = "KOR") -> str:
    """
    BULLISH/BEARISH 신호를 사람이 바로 이해할 수 있는 '신규 진입 후보' 의미로 변환한다.
    자동매매는 반전 시 기존 포지션을 먼저 청산한 뒤, 별도의 재평가를 거쳐
    같은 방향 / 반대 방향 / WAIT 중 하나를 다시 결정한다.
    """
    signal = str(signal or "").strip().upper()
    mode = str(mode or "KOR").strip().upper()

    if signal == "BULLISH":
        if mode == "USA":
            return "상승 후보 → 레버리지(SOXL) 재진입 검토"
        return "상승 후보 → 레버리지 재진입 검토"

    if signal == "BEARISH":
        if mode == "USA":
            return "하락 후보 → 인버스(SOXS) 재진입 검토"
        return "하락 후보 → 인버스 재진입 검토"

    return "신규 매매 보류 → WAIT"

# ==============================================================================
def notify_switch(sold_ticker: str, buy_ticker: str, signal: str):
    """수동 스위칭 명령용 텔레그램 알림 (자동 경로에서는 사용하지 않음)"""
    try:
        message = (
            f"🔄 [SWITCH]\n"
            f"신호: {signal}\n"
            f"매도: {sold_ticker}\n"
            f"매수: {buy_ticker}"
        )
        send_telegram_message(message)
    except Exception as e:
        log_to_file(f"⚠️ [SWITCH TELEGRAM] 전송 실패: {e}")


def _post_close_reassess_and_entry(mode: str, fallback_df=None, fallback_quant=None) -> bool:
    """
    자동매매 전용 최종 재진입 판단기.

    핵심 원칙:
        1) 기존 포지션 A를 먼저 완전히 청산한다.
        2) 현금화가 확인된 뒤 짧게 기다린다.
        3) 최신 분봉으로 Quant를 다시 계산한다.
        4) AI를 다시 호출해 신규 진입을 독립적으로 판단한다.
        5) 결과는 A 재매수 / B 매수 / WAIT 중 하나다.

    이 함수에서는 execute_decision()을 다시 호출하지 않는다.
    따라서 재귀적인 스위칭이 발생하지 않는다.
    """
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        mode = "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    # ----------------------------------------------------------
    # 0) 아주 짧은 '현금화 안정화' 시간
    # ----------------------------------------------------------
    wait_sec = float(LIVE_CONFIG.get("CLOSE_REASSESS_WAIT_SEC", 2.0) or 2.0)
    wait_sec = max(0.5, min(wait_sec, 10.0))
    log_to_file(
        f"⏸️ [CLOSE→CASH] {mode} 현금화 완료 → {wait_sec:.1f}초 후 재판단"
    )
    time.sleep(wait_sec)

    # ----------------------------------------------------------
    # 1) 최신 데이터 재수집
    # ----------------------------------------------------------
    fresh_df = pd.DataFrame()
    try:
        fresh_df = fetch_market_dataframe(target_lev, mode=mode)
    except Exception as e:
        log_to_file(f"⚠️ [RE-ENTRY] 최신 분봉 재수집 실패: {e}")

    if fresh_df is None or fresh_df.empty:
        fresh_df = fallback_df if fallback_df is not None else pd.DataFrame()

    # ----------------------------------------------------------
    # 2) 최신 Quant 재판단
    # ----------------------------------------------------------
    fresh_quant = None
    if fresh_df is not None and not fresh_df.empty:
        try:
            fresh_quant = master_quant_engine(fresh_df)
        except Exception as e:
            log_to_file(f"⚠️ [RE-ENTRY] Quant 재계산 실패: {e}")

    if not isinstance(fresh_quant, dict):
        fresh_quant = fallback_quant if isinstance(fallback_quant, dict) else {
            "TREND_DIRECTION": "NEUTRAL",
            "MARKET_STATE": "REASSESS",
            "REASON": "청산 후 재평가용 Quant 데이터 없음",
        }

    quant_direction = _ai_norm_direction(
        fresh_quant.get("TREND_DIRECTION", "NEUTRAL")
    )

    log_to_file(
        f"🔁 [RE-ENTRY QUANT] {mode} → {quant_direction} | "
        f"{fresh_quant.get('REASON', '')}"
    )

    # ----------------------------------------------------------
    # 3) 현금 상태에서 AI 재평가
    # ----------------------------------------------------------
    try:
        if fresh_df is None or fresh_df.empty:
            raise RuntimeError("재진입용 최신 분봉 데이터 없음")

        ai_pipeline, ai_final = evaluate_ai_for_signal(
            df=fresh_df,
            mode=mode,
            quant_result=fresh_quant,
        )

        ai_msg = format_ai_decision_message(
            market_type=mode,
            pipeline=ai_pipeline,
        )

        log_to_file(
            "🔁 [RE-ENTRY AI] " + ai_msg.replace("\n", " | ")
        )

    except Exception as e:
        _set_ai_final_direction("NEUTRAL")
        LIVE_CONFIG["LAST_REENTRY_DECISION"] = {
            "direction": "NEUTRAL",
            "entry_allowed": False,
            "source": "REENTRY_ERROR",
            "reason": str(e),        }
        log_to_file(
            f"⚠️ [RE-ENTRY AI] 실패 → WAIT / 현금 유지 | "
            f"{type(e).__name__}: {e}"
        )
        send_telegram_message(
            f"⏸️ [RE-ENTRY] {mode} 청산 완료 → 재평가 실패\n"
            f"→ 신규 매수 없이 현금 유지"
        )
        LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
        LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0
        return True

    reentry_signal = _ai_norm_direction(
        ai_final.get("direction", "NEUTRAL")
    )
    reentry_allowed = bool(ai_final.get("entry_allowed", False))

    LIVE_CONFIG["AI_FINAL_DIRECTION"] = (
        reentry_signal if reentry_allowed else "NEUTRAL"
    )
    LIVE_CONFIG["LAST_REENTRY_DECISION"] = ai_final

    # ----------------------------------------------------------
    # 4) WAIT
    # ----------------------------------------------------------
    if (
        not reentry_allowed
        or reentry_signal not in ("BULLISH", "BEARISH")
    ):
        reason = str(
            ai_final.get("reason", "재진입 조건 부족") or "재진입 조건 부족"
        )[:180]
        msg = (
            f"⏸️ [RE-ENTRY WAIT] {mode}\n"
            f"• 기존 포지션: 청산 완료\n"
            f"• Quant 재평가: {quant_direction}\n"
            f"• AI FINAL: WAIT / NEUTRAL\n"
            f"• 판단: {reason}\n"
            f"• 결과: 현금 유지"
        )
        log_to_all(COL_SUMM, msg)
        send_telegram_message(msg)
        LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
        LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0
        return True

    # ----------------------------------------------------------
    # 5) 재진입 대상 결정: 같은 종목일 수도, 반대 종목일 수도 있다.
    # ----------------------------------------------------------
    buy_ticker = target_lev if reentry_signal == "BULLISH" else target_inv

    # ----------------------------------------------------------
    # 6) 대표 포지션이 모두 사라졌는지 다시 확인한다.
    #    하나라도 남아 있으면 안전을 위해 신규 매수하지 않는다.
    # ----------------------------------------------------------
    try:
        _, _, verify_holdings = account_balance(mode=mode, force=True)
        verify_holdings = verify_holdings or {}

        lev_q = float(
            (verify_holdings.get(target_lev) or {}).get("qty", 0) or 0
        )
        inv_q = float(
            (verify_holdings.get(target_inv) or {}).get("qty", 0) or 0
        )

        if lev_q > 0 or inv_q > 0:
            msg = (
                f"🛑 [RE-ENTRY BLOCK] {mode}\n"
                f"• 청산 후 대표 포지션 잔량: LEV={lev_q:g} / INV={inv_q:g}\n"
                f"→ 신규 매수 중단"
            )
            log_to_all(COL_SUMM, msg)
            send_telegram_message(msg)
            return False
    except Exception as e:
        log_to_file(f"⚠️ [RE-ENTRY] 현금화 검증 실패 → 신규 매수 중단: {e}")
        send_telegram_message(
            f"🛑 [RE-ENTRY BLOCK] {mode} 현금화 검증 실패\n"
            f"→ 신규 매수 중단"
        )
        return False

    # ----------------------------------------------------------
    # 7) 최종 결과 로그: SAME / OPPOSITE / ENTRY
    # ----------------------------------------------------------
    buy_kind = "레버리지" if reentry_signal == "BULLISH" else "인버스"
    msg = (
        f"🎯 [RE-ENTRY FINAL] {mode}\n"
        f"• Quant: {quant_direction}\n"
        f"• AI FINAL: {reentry_signal}\n"
        f"• SOURCE: {ai_final.get('source', '')}\n"
        f"• ACTION: {ai_final.get('action', 'ENTRY')}\n"
        f"• CONF: {ai_final.get('ai_confidence', 0)}%\n"
        f"• 신규 대상: {buy_ticker} ({buy_kind})\n"
        f"• 의미: 기존 A 청산 후 새로 판단한 결과"
    )
    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)

    buy_ok = execute_buy(buy_ticker, mode=mode)
    if buy_ok:
        LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
        LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = reentry_signal
        log_to_file(
            f"✅ [RE-ENTRY DONE] {mode} {buy_ticker} 매수 완료 | "
            f"FINAL={reentry_signal}"
        )
        LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
        LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0
        return True

    log_to_all(
        COL_SUMM,
        f"❌ [RE-ENTRY FAIL] {mode} {buy_ticker} 매수 실패 → 현금 유지"
    )
    send_telegram_message(
        f"⚠️ [RE-ENTRY FAIL] {mode} {buy_ticker} 매수 실패\n"
        f"→ 현금 유지"
    )
    LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
    LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0
    return False



# ==============================================================================
# 11-1. Trade Intent / Pre-flight / Risk Gate
# 9.20.7
# ==============================================================================

def build_trade_intent(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False
):
    """실제 주문 전에 기록할 표준 Trade Intent를 생성한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    signal = _ai_norm_direction(signal)

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    try:
        confidence_value = float(confidence or 0)
    except Exception:
        confidence_value = 0.0

    intent = {
        "intent_id": f"{mode}-{ticker}-{side}-{int(time.time() * 1000)}",
        "created_ts": time.time(),
        "created_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "signal": signal,
        "confidence": confidence_value,
        "source": str(source or "AUTO")[:40],
        "reason": str(reason or "")[:240],
        "is_manual": bool(is_manual),
        "ai_final_direction": _ai_norm_direction(
            LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
        ),
        "trend_direction": _ai_norm_direction(
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
        ),
        "engine": str(
            LIVE_CONFIG.get("RESOLVED_ENGINE")
            or LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE")
            or ""
        ),
    }

    if bool(LIVE_CONFIG.get("TRADE_INTENT_TRACE", True)):
        LIVE_CONFIG["LAST_TRADE_INTENT"] = intent
        log_to_file(
            f"🧾 [TRADE INTENT] {mode} {ticker} {side} "
            f"qty={qty_value:g} signal={signal} conf={confidence_value:.0f} "
            f"source={intent['source']}"
        )
    return intent


def risk_gate(mode, ticker, side, qty=0, is_manual=False, intent=None, is_market_close=False):
    """주문 직전 중앙 Risk Gate. 상세 차단 사유를 반환한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    if side == "BUY":
        check(
            "BUY_DISABLED",
            not bool(BUY_DISABLED) or bool(is_manual),
            f"BUY_DISABLED={BUY_DISABLED}",
        )
        check(
            "TRADING_SHUTDOWN",
            not bool(TRADING_SHUTDOWN_TODAY) or bool(is_manual),
            f"shutdown={TRADING_SHUTDOWN_TODAY}",
        )
        check(
            "GEOPOLITICAL_SHOCK",
            not is_geopolitical_shock_active() or bool(is_manual),
            "지정학적 충격 Risk Event 활성 → 신규 자동매수 차단"
            if is_geopolitical_shock_active() and not is_manual
            else "clear",
        )

        if not is_manual:
            now = time.time()
            check(
                "STOP_LOSS_IN_PROGRESS",
                not bool(STOP_LOSS_IN_PROGRESS),
                "손절 진행 중" if STOP_LOSS_IN_PROGRESS else "clear",
            )
            global_cd = float(STOP_LOSS_COOLDOWN_UNTIL or 0.0)
            check(
                "STOP_LOSS_GLOBAL_COOLDOWN",
                now >= global_cd,
                f"remaining={max(0, int(global_cd - now))}s"
                if now < global_cd else "clear",
            )
            ticker_cd = float(STOP_LOSS_COOLDOWN_DICT.get(ticker, 0.0) or 0.0)
            check(
                "STOP_LOSS_TICKER_COOLDOWN",
                now >= ticker_cd,
                f"remaining={max(0, int(ticker_cd - now))}s"
                if now < ticker_cd else "clear",
            )
            max_day_trades = int(
                LIVE_CONFIG.get("MAX_DAILY_TRADES", 100) or 100
            )
            check(
                "MAX_DAILY_TRADES",
                TODAY_TRADE_COUNT < max_day_trades,
                f"{TODAY_TRADE_COUNT}/{max_day_trades}",
            )

    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)),
            "장마감 청산 진행 중"
            if LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)
            else "clear",
        )

    # execute_order()가 이미 ORDER_LOCK을 보유한 경우에는 재검사하지 않는다.
    if not is_manual and not bool(LIVE_CONFIG.get("_EXECUTE_ORDER_LOCK_HELD", False)):
        acquired = ORDER_LOCK.acquire(timeout=0.05)
        if acquired:
            ORDER_LOCK.release()
        check(
            "ORDER_LOCK_AVAILABLE",
            acquired,
            "다른 주문 실행 중" if not acquired else "clear",
        )

    if side == "BUY" and not is_manual and intent:
        intent_signal = _ai_norm_direction(intent.get("signal", "NEUTRAL"))
        ai_final = _ai_norm_direction(
            LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
        )
        if intent_signal in ("BULLISH", "BEARISH") and ai_final in ("BULLISH", "BEARISH"):
            check(
                "AI_FINAL_DIRECTION",
                intent_signal == ai_final,
                f"intent={intent_signal}, final={ai_final}",
            )

    allowed = not blocks
    result = {
        "allowed": allowed,
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks,
        "blocks": blocks,
        "intent_id": (intent or {}).get("intent_id", ""),
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_RISK_GATE"] = result

    if allowed:
        log_to_file(
            f"🛡️ [RISK GATE] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [RISK GATE] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result


def preflight_trade(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False, df=None,
    is_market_close=False
):
    """주문 전 기본검사 + Risk Gate. 주문 API는 호출하지 않는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()

    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif ticker in (KOR_LEV, KOR_INV):
        mode = "KOR"

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)),
            "장마감 청산 진행 중"
            if LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)
            else "clear",
        )

    if not is_manual and df is not None:
        try:
            rows = len(df)
        except Exception:
            rows = 0
        check("MARKET_DATA", rows >= 3, f"bars={rows}")

    intent = build_trade_intent(
        mode=mode,
        ticker=ticker,
        side=side,
        qty=qty_value,
        signal=signal,
        confidence=confidence,
        source=source,
        reason=reason,
        is_manual=is_manual,
    )

    if blocks:
        result = {
            "allowed": False,
            "stage": "PREFLIGHT",
            "mode": mode,
            "ticker": ticker,
            "side": side,
            "qty": qty_value,
            "checks": checks,
            "blocks": blocks,
            "intent": intent,
            "timestamp": time.time(),
        }
        LIVE_CONFIG["LAST_PREFLIGHT"] = result
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
        return result

    if bool(LIVE_CONFIG.get("RISK_GATE_ENABLED", True)):
        gate = risk_gate(
            mode=mode,
            ticker=ticker,
            side=side,
            qty=qty_value,
            is_manual=is_manual,
            intent=intent,
            is_market_close=is_market_close,
        )
    else:
        gate = {
            "allowed": True,
            "checks": [
                {
                    "name": "RISK_GATE_ENABLED",
                    "passed": True,
                    "detail": "disabled",
                }
            ],
            "blocks": [],
            "intent_id": intent.get("intent_id", ""),
        }
    result = {
        "allowed": bool(gate.get("allowed")),
        "stage": "RISK_GATE",
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks + (gate.get("checks") or []),
        "blocks": gate.get("blocks") or [],
        "intent": intent,
        "risk_gate": gate,
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_PREFLIGHT"] = result

    if result["allowed"]:
        log_to_file(
            f"✅ [PRE-FLIGHT] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in result["blocks"]
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result


def execute_decision(
    signal: str,
    df=None,
    quant_result=None,
    initial_entry_signal=None,
    initial_entry_allowed=True,
    ignore_open_quiet=False,
) -> bool:
    """
    자동매매용 '청산 → 현금 → 재평가 → 신규진입' 실행기.

    핵심 원칙:
        1) 기존 대표 포지션이 현재 최종/후보 방향과 맞지 않으면 먼저 청산한다.
        2) 절대로 기존 A를 매도한 직후 B를 즉시 매수하지 않는다.
        3) A 청산 후 현금화가 확인되면 최신 분봉으로 Quant + AI를 다시 판단한다.
        4) 재판단 결과에 따라 A 재매수 / B 매수 / WAIT 중 하나를 실행한다.
        5) AI가 최초 판단에서 WAIT라고 해도, '보유 포지션 청산' 자체는 막지 않는다.
           청산 후 현금 상태에서 다시 독립적으로 판단한다.
        6) 현재 무포지션이면 최초 AI FINAL이 허용한 경우에만 1회 신규진입한다.

    수동 /sw 계열 명령은 기존 run_switch()를 그대로 사용한다.
    """
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL, STOP_LOSS_COOLDOWN_DICT
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    trigger_signal = _ai_norm_direction(signal)
    if trigger_signal not in ("BULLISH", "BEARISH", "NEUTRAL"):
        trigger_signal = "NEUTRAL"

    entry_signal = _ai_norm_direction(
        initial_entry_signal if initial_entry_signal is not None else trigger_signal
    )
    entry_allowed = bool(initial_entry_allowed)

    # 9.20.7: 중앙 PRE-FLIGHT / RISK GATE
    if bool(LIVE_CONFIG.get("PREFLIGHT_ENABLED", True)):
        preflight_ticker = (
            USA_LEV if mode == "USA" and entry_signal == "BULLISH" else
            USA_INV if mode == "USA" and entry_signal == "BEARISH" else
            KOR_LEV if mode == "KOR" and entry_signal == "BULLISH" else
            KOR_INV if mode == "KOR" and entry_signal == "BEARISH" else
            (USA_LEV if mode == "USA" else KOR_LEV)
        )
        pf = preflight_trade(
            mode=mode,
            ticker=preflight_ticker,
            side="BUY",
            qty=1,
            signal=entry_signal,
            confidence=0,
            source="EXECUTE_DECISION",
            reason=str((quant_result or {}).get("REASON", ""))[:240]
            if isinstance(quant_result, dict) else "",
            is_manual=False,
            df=df,
        )
        # 무포지션 신규진입의 사전검사만 여기서 차단한다.
        # 기존 포지션 청산은 아래 execute_decision의 상세 안전경로를 그대로 사용한다.
        if not pf.get("allowed", False) and entry_allowed:
            return False

    if is_session_open_quiet(mode) and not ignore_open_quiet:
        qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
        log_to_file(
            f"⏳ [DECISION] 시초 {qmin}분 관망 — 자동 진입 생략 ({mode})"
        )
        return False

    if TRADING_SHUTDOWN_TODAY:
        log_to_file(
            "🚫 [DECISION] 당일 셧다운 — 자동 진입 생략 (/reset 으로 해제)"
        )
        return False

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    # 손절 진행 / 쿨다운 검사
    if STOP_LOSS_IN_PROGRESS:
        log_to_file(
            "🛑 [DECISION] 손절 진행 중 — 신규 진입 신호 무시"
        )
        return False

    now_time = time.time()
    if now_time < STOP_LOSS_COOLDOWN_UNTIL:
        log_to_file(
            "🛑 [DECISION] 손절 쿨다운 진행 중 — 신규 진입 신호 무시"
        )
        return False

    # 무포지션에서 최초 신규진입을 허용할 방향의 종목 쿨다운 검사.
    if entry_signal in ("BULLISH", "BEARISH"):
        target_entry_ticker = (
            target_lev if entry_signal == "BULLISH" else target_inv
        )
        ticker_cooldown = STOP_LOSS_COOLDOWN_DICT.get(
            target_entry_ticker,
            0,
        )
        if now_time < ticker_cooldown:
            log_to_file(
                f"🛑 [DECISION] {target_entry_ticker} 종목 쿨다운 진행 중 "
                f"({int(ticker_cooldown - now_time)}초 남음)"
            )
            return False

    base_wait = 0.5 if mode == "KOR" else 1.0

    # 현재 보유량을 강제로 읽는다.
    _, _, holdings = account_balance(mode=mode, force=True)
    holdings = holdings or {}

    lev_info = (
        holdings.get(target_lev, {})
        if isinstance(holdings, dict)
        else {}
    )
    inv_info = (
        holdings.get(target_inv, {})
        if isinstance(holdings, dict)
        else {}
    )

    raw_lev_qty = float(lev_info.get("qty", 0) or 0)
    raw_inv_qty = float(inv_info.get("qty", 0) or 0)
    lev_qty = int(raw_lev_qty) if mode == "KOR" else raw_lev_qty
    inv_qty = int(raw_inv_qty) if mode == "KOR" else raw_inv_qty

    # ----------------------------------------------------------
    # 1) 관망 모드(레거시): 실제 자동 주문 금지.
    # ----------------------------------------------------------
    if is_observation_mode():
        snap = (
            f"{trigger_signal}|{entry_signal}|"
            f"{target_lev}|{target_inv}|{lev_qty}|{inv_qty}"
        )
        if LIVE_CONFIG.get("_LAST_OBS_DECISION") != snap:
            LIVE_CONFIG["_LAST_OBS_DECISION"] = snap
            log_to_all(
                COL_SUMM,
                f"👁️ [관망 모드] {trigger_signal} 진입 후보\n"
                f"• 최초 FINAL={entry_signal if entry_signal in ('BULLISH','BEARISH') else 'WAIT'}\n"
                f"• LEV={lev_qty:g} / INV={inv_qty:g}\n"
                f"• 자동 매도/매수는 실행되지 않습니다."
            )
        return True

    # ----------------------------------------------------------
    # 2) 현재 방향과 같은 대표 포지션만 보유 → 유지.
    #    단, 양쪽 동시 보유는 아래 청산 안전경로로 보낸다.
    # ----------------------------------------------------------
    if (
        trigger_signal == "BULLISH"
        and lev_qty > 0
        and inv_qty <= 0
    ):
        log_to_file(
            f"ℹ️ [DECISION] BULLISH → 이미 {target_lev} "
            f"{lev_qty}주 보유, 유지"
        )
        return True

    if (
        trigger_signal == "BEARISH"
        and inv_qty > 0
        and lev_qty <= 0
    ):
        log_to_file(
            f"ℹ️ [DECISION] BEARISH → 이미 {target_inv} "
            f"{inv_qty}주 보유, 유지"
        )
        return True

    # ----------------------------------------------------------
    # 3) 무포지션: 최초 AI FINAL이 허용한 경우에만 1회 진입.
    #    여기서는 이미 상위 AI 판단을 거쳤으므로 즉시 매수한다.
    # ----------------------------------------------------------
    if lev_qty <= 0 and inv_qty <= 0:
        if (
            entry_allowed
            and entry_signal in ("BULLISH", "BEARISH")
        ):
            buy_ticker = (
                target_lev
                if entry_signal == "BULLISH"
                else target_inv
            )

            log_to_file(
                f"🎯 [ENTRY] {mode} 무포지션 → "
                f"{buy_ticker} 신규 진입 | FINAL={entry_signal}"
            )

            buy_ok = execute_buy(
                buy_ticker,
                mode=mode,
            )

            if buy_ok:
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = entry_signal
                _set_ai_final_direction(entry_signal)
                return True

            log_to_all(
                COL_SUMM,
                f"❌ [ENTRY FAIL] {mode} {buy_ticker} 매수 실패"
            )
            return False

        log_to_file(
            f"⏸️ [ENTRY WAIT] {mode} 무포지션 → "
            f"FINAL={entry_signal if entry_signal in ('BULLISH','BEARISH') else 'WAIT'} "
            f"→ 현금 유지"
        )
        LIVE_CONFIG["AI_FINAL_DIRECTION"] = (
            entry_signal
            if entry_allowed and entry_signal in ("BULLISH", "BEARISH")
            else "NEUTRAL"
        )
        return True

    # ----------------------------------------------------------
    # 4) 스위칭 매매:
    #    Gemini가 최종 방향을 결정하면 반대 포지션을 먼저 매도하고,
    #    매도 체결 확인 직후 목표 방향을 매수한다.
    #
    #    예:
    #      Gemini=BULLISH
    #      SOXS 보유 → SOXS 전량 매도 → 체결 확인 → SOXL 매수
    #
    #    기존 9.21.13의 '매도 후 별도 재판단' 방식은 사용하지 않는다.
    #    최초 Gemini FINAL의 entry_allowed가 true인 경우에만 신규매수한다.
    # ----------------------------------------------------------
    positions = []
    if lev_qty > 0:
        positions.append((target_lev, lev_info, lev_qty))
    if inv_qty > 0:
        positions.append((target_inv, inv_info, inv_qty))

    # 현재 최종 방향과 반대인 포지션을 먼저 청산한다.
    # 양쪽 동시 보유 등 비정상 상태에서는 두 포지션 모두 청산한다.
    if trigger_signal in ("BULLISH", "BEARISH"):
        desired_ticker = (
            target_lev if trigger_signal == "BULLISH" else target_inv
        )
        sell_positions = [
            p for p in positions
            if p[0] != desired_ticker
        ]
        if len(sell_positions) < len(positions):
            # 정상적인 단일 보유라면 목표 포지션은 유지한다.
            log_to_file(
                f"ℹ️ [SWITCH] {mode} FINAL={trigger_signal} "
                f"→ 목표 {desired_ticker} 유지 / 반대 포지션만 청산"
            )
        else:
            sell_positions = positions
    else:
        sell_positions = positions

    for sell_ticker, sell_info, sell_qty in sell_positions:
        avg_p = float(sell_info.get("avg_price", 0) or 0)
        cur_p = float(sell_info.get("current_price", 0) or 0)
        order_qty = int(sell_qty) if mode == "KOR" else sell_qty

        log_to_file(
            f"🔄 [SWITCH SELL] {mode} {sell_ticker} {order_qty}주 "
            f"→ FINAL={trigger_signal}"
        )

        if not execute_order(
            sell_ticker,
            "SELL",
            order_qty,
            mode=mode,
        ):
            log_to_all(
                COL_DECI,
                f"❌ [SWITCH SELL FAIL] {mode} {sell_ticker} 매도 실패\n"
                f"→ 신규 매수 중단"
            )
            send_telegram_message(
                f"❌ [SWITCH SELL FAIL] {mode} {sell_ticker} 매도 실패\n"
                f"→ 신규 매수 중단"
            )
            return False

        record_full_sell_pnl(
            sell_ticker,
            avg_p=avg_p,
            cur_p=cur_p,
            source="AI_SWITCH",
        )
        time.sleep(base_wait)

        if not wait_until_sold(
            sell_ticker,
            mode,
            timeout=5.0,
            interval=0.4,
        ):
            log_to_file(
                f"⚠️ [SWITCH SELL] {sell_ticker} 매도 확인 실패 "
                f"→ 신규 매수 중단"
            )
            send_telegram_message(
                f"🛑 [SWITCH BLOCK] {mode} {sell_ticker} "
                f"청산 확인 실패\n→ 신규 매수 중단"
            )
            return False

        send_telegram_message(
            f"🔄 [SWITCH SELL] {mode} {sell_ticker} 매도 완료\n"
            f"→ {trigger_signal} 방향 매수 진행"
        )

        if TRADING_SHUTDOWN_TODAY:
            log_to_file(
                "🚫 [SWITCH] 청산으로 당일 셧다운 발동 → 신규매수 중단"
            )
            _set_ai_final_direction("NEUTRAL")
            return True

    # ----------------------------------------------------------
    # 5) 청산 체결 확인 후 즉시 Gemini FINAL 방향으로 신규매수.
    #    여기서는 다시 Quant/Gemini를 호출하지 않는다.
    # ----------------------------------------------------------
    if (
        entry_allowed
        and trigger_signal in ("BULLISH", "BEARISH")
    ):
        # 실제 잔고를 한 번 더 확인해 반대 포지션이 남아 있지 않은지 검증한다.
        _, _, post_holdings = account_balance(mode=mode, force=True)
        post_holdings = post_holdings or {}

        post_lev_qty = float(
            (post_holdings.get(target_lev) or {}).get("qty", 0) or 0
        )
        post_inv_qty = float(
            (post_holdings.get(target_inv) or {}).get("qty", 0) or 0
        )

        # 목표 포지션이 이미 있으면 중복매수하지 않는다.
        target_qty = (
            post_lev_qty
            if trigger_signal == "BULLISH"
            else post_inv_qty
        )
        opposite_qty = (
            post_inv_qty
            if trigger_signal == "BULLISH"
            else post_lev_qty
        )

        if opposite_qty > 0:
            log_to_file(
                f"🛑 [SWITCH BLOCK] {mode} 반대 포지션이 아직 "
                f"남아 있음 → 신규매수 중단"
            )
            return False

        if target_qty > 0:
            log_to_file(
                f"ℹ️ [SWITCH] {mode} 목표 포지션 {trigger_signal} "
                f"이미 보유 → 추가매수하지 않음"
            )
            LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = trigger_signal
            _set_ai_final_direction(trigger_signal)
            LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
            return True

        buy_ticker = (
            target_lev if trigger_signal == "BULLISH" else target_inv
        )

        log_to_file(
            f"🎯 [SWITCH BUY] {mode} {buy_ticker} 신규진입 "
            f"| Gemini FINAL={trigger_signal}"
        )

        buy_ok = execute_buy(
            buy_ticker,
            mode=mode,
        )

        if buy_ok:
            LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
            LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = trigger_signal
            _set_ai_final_direction(trigger_signal)

            send_telegram_message(
                f"✅ [SWITCH COMPLETE] {mode}\n"
                f"🎯 Gemini FINAL={trigger_signal}\n"
                f"→ {buy_ticker} 매수 완료"
            )
            return True

        log_to_all(
            COL_SUMM,
            f"❌ [SWITCH BUY FAIL] {mode} {buy_ticker} 매수 실패"
        )
        return False

    # Gemini가 WAIT/NEUTRAL 또는 Risk Gate가 신규매수를 막은 경우:
    # 기존 포지션은 이미 필요한 경우 청산했지만, 신규매수는 하지 않는다.
    log_to_file(
        f"⏸️ [SWITCH WAIT] {mode} FINAL={trigger_signal} "
        f"entry_allowed={entry_allowed} → 신규매수 없음"
    )
    LIVE_CONFIG["AI_FINAL_DIRECTION"] = (
        trigger_signal if trigger_signal in ("BULLISH", "BEARISH") else "NEUTRAL"
    )
    return True


def _extract_order_number(response_json):
    output=response_json.get("output") or response_json.get("output1") or {}
    if isinstance(output,list): output=output[0] if output else {}
    if not isinstance(output,dict): return "", ""
    order_no=str(output.get("ODNO") or output.get("odno") or output.get("order_no") or output.get("ORD_NO") or "").strip()
    order_org=str(output.get("KRX_FWDG_ORD_ORGNO") or output.get("ord_orgno") or output.get("ORD_ORGNO") or "").strip()
    return order_no, order_org


def _num_from_row(row, exact=(), tokens=()):
    if not isinstance(row,dict): return None
    data={str(k).lower():v for k,v in row.items()}
    for k in exact:
        if k.lower() in data:
            try:
                v=float(str(data[k.lower()]).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    for k,v0 in data.items():
        if all(t.lower() in k for t in tokens):
            try:
                v=float(str(v0).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    return None


def _query_order_fill(ticker, side, mode, order_no, requested_qty):
    """KIS 주문체결조회에서 실제 체결수량/가격을 조회한다."""
    ticker=str(ticker or "").upper().strip(); side=str(side or "").upper().strip(); mode=str(mode or "").upper().strip()
    order_no=str(order_no or "").strip(); requested_qty=float(requested_qty or 0)
    if not order_no or mode not in ("KOR","USA"): return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0}
    if mode=="KOR":
        url=f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTC0081R","VTTC8001R"] if is_mock else ["TTTC0081R","TTTC8001R"]
        today=datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    else:
        url=f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-ccnl"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTS3035R"] if is_mock else ["TTTS3035R"]
        today=datetime.now(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    for tr_id in tr_ids:
        try:
            if mode=="KOR":
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"INQR_STRT_DT":today,"INQR_END_DT":today,"SLL_BUY_DVSN_CD":"01" if side=="SELL" else "02","INQR_DVSN":"00","PDNO":ticker,"CCLD_DVSN":"00","ORD_GNO_BRNO":"","ODNO":order_no,"INQR_DVSN_3":"00","INQR_DVSN_1":"","INQR_DVSN_2":"","CTX_AREA_FK100":"","CTX_AREA_NK100":""}
            else:
                exchange="AMEX" if ticker in ("SOXL","SOXS") else "NASD"
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"PDNO":ticker,"ORD_STRT_DT":today,"ORD_END_DT":today,"SLL_BUY_DVSN":"01" if side=="SELL" else "02","CCLD_NCCS_DVSN":"00","OVRS_EXCG_CD":exchange,"SORT_SQN":"DS","ORD_DT":"","ORD_GNO_BRNO":"","ODNO":"","CTX_AREA_NK200":"","CTX_AREA_FK200":""}
            res=kis_request("GET",url,headers=build_headers(tr_id),params=params,timeout=7).json()
            if res.get("rt_cd")!="0": continue
            output=res.get("output1") if res.get("output1") is not None else res.get("output")
            rows=output if isinstance(output,list) else ([output] if isinstance(output,dict) else [])
            matched=[]
            for row in rows:
                if not isinstance(row,dict): continue
                ro=str(row.get("odno") or row.get("ODNO") or row.get("order_no") or "").strip()
                rt=str(row.get("pdno") or row.get("PDNO") or row.get("ovrs_pdno") or "").strip().upper()
                if ro and ro!=order_no: continue
                if rt and rt!=ticker: continue
                matched.append(row)
            if not matched: continue
            filled=0.0; value=0.0; price_found=False
            for row in matched:
                if mode=="KOR":
                    fq=_num_from_row(row,("tot_ccld_qty","tot_ccld_qty1","ccld_qty","cntg_qty","exec_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("avg_prvs","avg_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                else:
                    fq=_num_from_row(row,("ft_ccld_qty","ovrs_ccld_qty","ccld_qty","exec_qty","filled_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("ft_ccld_unpr3","ft_ccld_unpr","ovrs_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                if fq is None: continue
                fq=max(0.0,float(fq)); filled+=fq
                if fp is not None and fp>0: value+=fq*float(fp); price_found=True
            avg=(value/filled) if price_found and filled>0 else 0.0
            status="FILLED" if filled>=requested_qty and requested_qty>0 else ("PARTIAL" if filled>0 else "NO_FILL")
            return {"status":status,"filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":f"KIS_CCLD:{tr_id}"}
        except Exception as e:
            log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 체결조회 실패 ({tr_id}): {e}")
    return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no,"source":"UNVERIFIED"}


def verify_order_fill(ticker, side, mode, requested_qty, order_no="", pre_snapshot=None):
    """주문 후 실제 체결 확인. 주문체결조회 실패 시 잔고 변화로 재확인한다."""
    ticker=str(ticker or "").upper().strip(); side=str(side or "").upper().strip(); mode=str(mode or "").upper().strip()
    requested_qty=float(requested_qty or 0); pre_snapshot=pre_snapshot or _get_position_snapshot(mode,ticker)
    timeout=max(1.0,float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_TIMEOUT_SEC",2.5) or 2.5))
    interval=max(0.3,float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_INTERVAL_SEC",0.8) or 0.8))
    deadline=time.time()+timeout; last={"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no}
    while True:
        if order_no:
            q=_query_order_fill(ticker,side,mode,order_no,requested_qty)
            if q.get("status") in ("FILLED","PARTIAL"): return q
            if q.get("status")=="NO_FILL": last=q
        try:
            _,post_cash,post_holdings=account_balance(mode=mode,force=True)
            post_info=(post_holdings or {}).get(ticker) or {}
            post_qty=float(post_info.get("qty",0) or 0); post_avg=float(post_info.get("avg_price",0) or 0)
            pre_qty=float(pre_snapshot.get("qty",0) or 0); pre_avg=float(pre_snapshot.get("avg_price",0) or 0); pre_cash=float(pre_snapshot.get("cash",0) or 0)
            if side=="BUY":
                filled=max(0.0,post_qty-pre_qty); avg=0.0
                if filled>0 and post_avg>0: avg=((post_avg*post_qty-pre_avg*pre_qty)/filled) if pre_qty>0 and pre_avg>0 else post_avg
            else:
                filled=max(0.0,pre_qty-post_qty); avg=0.0
                cash_delta=float(post_cash or 0)-pre_cash
                if filled>0 and cash_delta>0: avg=cash_delta/filled
            if filled>=requested_qty and requested_qty>0: return {"status":"FILLED","filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":"BALANCE_DELTA"}
            if filled>0: last={"status":"PARTIAL","filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":"BALANCE_DELTA"}
        except Exception as e: log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 잔고 변화 확인 실패: {e}")
        if time.time()>=deadline: break
        time.sleep(interval)
    if last.get("status")=="PARTIAL": return last
    return {"status":"PENDING","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no,"source":last.get("source","UNVERIFIED")}


def execute_order(ticker, side, qty, order_price=None, is_manual=False, mode=None, is_market_close=False):
    """국내/미국 매수/매도 통합 주문 실행"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT
    global BALANCE_REFRESH_REQUESTED, BUY_DISABLED

    ticker = str(ticker).upper().strip()
    side = str(side).upper().strip()
    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)

    mode = str(mode or "").upper().strip()

    # ★ USA 핵심 보호
    # SOXL/SOXS는 CURRENT_MODE가 일시적으로 잘못되어도
    # 종목 자체로 USA 주문임을 확정한다.
    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif mode not in ("KOR", "USA"):
        mode = "KOR"

    try:
        qty = int(qty)
    except (ValueError, TypeError):
        qty = 0

    if qty <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
        return False

    # GEOPOLITICAL SHOCK는 KIS 전송 전에 한 번 더 직접 차단한다.
    # /geo on 상태에서도 SELL/청산은 허용하고 신규 자동 BUY만 차단한다.
    # 수동 주문(is_manual=True)은 사용자의 명시적 override로 허용한다.
    if side == "BUY" and is_geopolitical_shock_active() and not is_manual:
        log_to_file(
            f"🚨 [GEOPOLITICAL SHOCK] 자동 BUY 차단 → {mode} {ticker} {qty}주"
        )
        return False

    # 주문 전 잔고 스냅샷. 오래된 캐시이면 1회 강제 동기화한다.
    pre_snapshot=_get_position_snapshot(mode,ticker)
    if (pre_snapshot.get("timestamp",0)<=0 or
        time.time()-float(pre_snapshot.get("timestamp",0) or 0) > max(0.0,float(LIVE_CONFIG.get("ORDER_VERIFY_PREFETCH_MAX_AGE_SEC",15) or 15))):
        try:
            account_balance(mode=mode,force=True)
            pre_snapshot=_get_position_snapshot(mode,ticker)
        except Exception as e:
            log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 주문 전 잔고 동기화 실패: {e}")
    LIVE_CONFIG["LAST_ORDER_RESULT"]={"ticker":ticker,"side":side,"requested_qty":float(qty),"filled_qty":0.0,"avg_fill_price":0.0,"order_no":"","status":"NOT_SENT","fully_filled":False}

    # ★ 장마감 강제청산 진행 중 일반 자동 주문 차단
    # 장마감 청산 주문(is_market_close=True)은 이 함수 자체가 강제청산 호출임을 명시하므로 예외 허용.
    # 수동 Telegram 주문(is_manual=True)도 기존대로 허용한다.
    if (
        bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
        and not is_manual
        and not is_market_close
    ):
        log_to_file(
            f"🛑 [EXECUTE] 장마감 청산 진행 중 — 자동 {side} 차단: {ticker}"
        )
        return False

    # 관망 모드 최우선 차단: 자동/손절/장마감은 절대 실주문 금지
    # 텔레그램 /buy /sell /sw 만 is_manual=True 로 통과
    if is_observation_mode() and not is_manual:
        if ticker in (KOR_LEV, USA_LEV):
            _atype = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            _atype = "인버스"
        else:
            _atype = "일반"
        log_to_file(f"👁️ [관망 모드] 자동 {side} 차단 ({ticker} [{_atype}])")
        return False

    # 손절 진행 중 / 쿨다운 중 신규 매수 차단 (수동 주문 제외)
    if side == "BUY" and not is_manual:
        if STOP_LOSS_IN_PROGRESS:
            log_to_file(f"🛑 [EXECUTE] 손절 진행 중 — 매수 차단: {ticker}")
            return False
        if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
            remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
            log_to_file(f"🛑 [EXECUTE] {ticker} 손절 쿨다운 {remain}s 남음 — 매수 차단")
            return False

    is_usa = mode == "USA"
    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 100))

    if side == "BUY":
        if BUY_DISABLED and not is_manual:
            log_to_file(f"🛑 [EXECUTE] /stop2 매수 차단 상태 — 자동 매수 취소: {ticker}")
            return False
        if TRADING_SHUTDOWN_TODAY:
            log_to_file(f"🛑 [EXECUTE] 당일 셧다운 상태로 매수 불가: {ticker}")
            return False
        if not is_usa and datetime.now().time() >= dtime(15, 20) and not is_manual:
            log_to_file("⏳ [EXECUTE] 장 마감 직전(15:20 이후) 매수 제한")
            return False
        if TODAY_TRADE_COUNT >= max_day_tr:
            log_to_file(f"🛑 [EXECUTE] 당일 최대 거래 횟수 초과 ({TODAY_TRADE_COUNT}/{max_day_tr})")
            return False

    if not ORDER_LOCK.acquire(timeout=10):
        log_to_file(f"⚠️ [EXECUTE] 주문 락 획득 실패(timeout): {ticker} {side}")
        return False

    try:
        LIVE_CONFIG["_EXECUTE_ORDER_LOCK_HELD"] = True
        # ★ Lock 획득 후 장마감 상태 재검사
        # 장마감 강제청산 주문(is_market_close=True)은 예외.
        if (
            bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
            and not is_manual
            and not is_market_close
        ):
            log_to_file(
                f"🛑 [EXECUTE] 락 획득 후 장마감 청산 중 자동 주문 차단: {ticker} {side}"
            )
            return False

        # 락 획득 후 재검사
        if side == "BUY" and not is_manual:
            if STOP_LOSS_IN_PROGRESS:
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — 손절 진행 중 매수 차단: {ticker}")
                return False
            if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
                remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — {ticker} 손절 쿨다운 {remain}s 남음")
                return False

        if ticker in (KOR_LEV, USA_LEV):
            asset_type = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            asset_type = "인버스"
        else:
            asset_type = "일반"

        # 관망 모드 + 텔레그램 수동만 여기까지 도달
        if is_observation_mode() and is_manual:
            log_to_file(f"👁️ [관망 모드] 텔레그램 수동 주문이므로 실주문 허용: {ticker} {side} {qty}주")

        # 실시간 주문 파라미터
        if not is_usa:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
            tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"

            if side == "SELL":
                # 국내 매도:
                # - order_price가 없으면 기존 시장가
                # - order_price가 있으면 사용자가 지정한 가격의 지정가
                explicit_price = 0.0
                if order_price is not None and float(order_price) > 0:
                    explicit_price = float(order_price)

                if explicit_price > 0:
                    price = int(round(explicit_price))
                    log_to_file(f"🎯 [EXECUTE] 국내 SELL {ticker} 지정가 ₩{price:,} {qty}주")
                    data = {
                        "CANO": CONFIG.get("CANO"),
                        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                        "PDNO": ticker,
                        "ORD_DVSN": "00",
                        "ORD_QTY": str(qty),
                        "ORD_UNPR": str(price),
                    }
                else:
                    log_to_file(f"🎯 [EXECUTE] 국내 SELL {ticker} 시장가 {qty}주")
                    data = {
                        "CANO": CONFIG.get("CANO"),
                        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                        "PDNO": ticker,
                        "ORD_DVSN": "01",
                        "ORD_QTY": str(qty),
                        "ORD_UNPR": "0",
                    }
            else:
                bid, ask = fetch_kor_bid_ask(ticker)
                explicit_price = 0.0
                if order_price is not None and float(order_price) > 0:
                    explicit_price = float(order_price)
                if explicit_price > 0:
                    price = explicit_price
                    src = "지정가"
                else:
                    last = float(fetch_current_price(ticker, mode="KOR") or 0)
                    price = ask if ask > 0 else last
                    src = "Ask1" if ask > 0 else "last"
                if price <= 0:
                    log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 국내주식 매수 취소: {ticker}")
                    return False
                price = int(round(price))
                log_to_file(
                    f"🎯 [EXECUTE] 국내 BUY {ticker} 지정가 ₩{price:,} ({src}"
                    f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.0f} ask={ask:.0f}'})"
                )
                data = {
                    "CANO": CONFIG.get("CANO"),
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "PDNO": ticker,
                    "ORD_DVSN": "00",
                    "ORD_QTY": str(qty),
                    "ORD_UNPR": str(price),
                }
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
            tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
            exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

            log_to_file(
                f"🇺🇸 [USA_ORDER_ROUTE] ticker={ticker} "
                f"| side={side} | exchange={exchange} | tr_id={tr_id}"
            )

            bid, ask = fetch_usa_bid_ask(ticker)
            explicit_price = 0.0
            if order_price is not None and float(order_price) > 0:
                explicit_price = float(order_price)

            if explicit_price > 0:
                # Telegram 수동 지정가 주문은 사용자가 입력한 가격을 절대 변경하지 않는다.
                price = explicit_price
                src = "지정가"
            elif side == "BUY":
                # 자동 주문 등 가격 미지정 시 Ask1 지정가
                price = ask if ask > 0 else 0.0
                src = "Ask1" if ask > 0 else "last"
            else:
                # 자동 주문 등 가격 미지정 시 Bid1 지정가
                price = bid if bid > 0 else 0.0
                src = "Bid1" if bid > 0 else "last"

            if price <= 0:
                price = fetch_current_price(ticker, mode="USA")
                src = "last"

            if price <= 0:
                log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 미국주식 주문 취소: {ticker}")
                return False

            log_to_file(
                f"🎯 [EXECUTE] 미국 {side} {ticker} 지정가 ${price:.2f} ({src}"
                f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.2f} ask={ask:.2f}'})"
            )

            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": exchange,
                "PDNO": ticker,
                "ORD_QTY": str(qty),
                "OVRS_ORD_UNPR": f"{price:.2f}",
                "ORD_SVR_DVSN_CD": "0",
                "ORD_DVSN": "00",
            }

        headers = build_headers(tr_id)

        # 9.20.7: KIS 전송 직전 마지막 PRE-FLIGHT / RISK GATE
        if bool(LIVE_CONFIG.get("PREFLIGHT_ENABLED", True)):
            pf = preflight_trade(
                mode=mode,
                ticker=ticker,
                side=side,
                qty=qty,
                signal=LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL"),
                confidence=0,
                source="EXECUTE_ORDER",
                reason="KIS 주문 직전 최종 안전검사",
                is_manual=is_manual,
                df=None,
                is_market_close=is_market_close,
            )
            if not pf.get("allowed", False):
                log_to_file(
                    f"🛑 [EXECUTE] PRE-FLIGHT 차단 → KIS 주문 전송하지 않음: "
                    f"{mode} {ticker} {side} {qty}주"
                )
                return False

        max_retries = 3

        for attempt in range(1, max_retries + 1):
            try:
                res = kis_request("POST", url, headers=headers, json=data, timeout=10).json()
                if res.get("rt_cd") == "0":
                    order_no, order_orgno = _extract_order_number(res)
                    verify = verify_order_fill(ticker,side,mode,qty,order_no=order_no,pre_snapshot=pre_snapshot)
                    filled_qty=float(verify.get("filled_qty",0) or 0)
                    avg_fill_price=float(verify.get("avg_fill_price",0) or 0)
                    status=str(verify.get("status") or "PENDING").upper()
                    fully_filled=(status=="FILLED" and filled_qty>=float(qty))
                    LIVE_CONFIG["LAST_ORDER_RESULT"]={"ticker":ticker,"side":side,"requested_qty":float(qty),"filled_qty":filled_qty,"avg_fill_price":avg_fill_price,"order_no":order_no,"order_orgno":order_orgno,"status":status,"fully_filled":fully_filled,"verify_source":verify.get("source",""),"order_price":float(order_price or 0) if order_price else 0.0}
                    BALANCE_REFRESH_REQUESTED=True

                    # 실제 체결이 확인된 경우에만 AI Trade Journal에 반영한다.
                    if status in ("FILLED", "PARTIAL") and filled_qty > 0 and avg_fill_price > 0:
                        try:
                            record_trade_journal_fill(
                                mode=mode,
                                ticker=ticker,
                                side=side,
                                filled_qty=filled_qty,
                                fill_price=avg_fill_price,
                                is_manual=is_manual,
                                order_no=order_no,
                                order_price=order_price or 0.0,
                            )
                        except Exception as journal_e:
                            log_to_file(
                                f"⚠️ [TRADE JOURNAL] {mode}/{ticker} {side} 반영 실패: {journal_e}"
                            )

                    if status=="PENDING":
                        pending_odno = order_no or "-"
                        log_to_all(
                            COL_SUMM,
                            f"⚠️ [ORDER_PENDING] {ticker} {side} {qty}주 주문 접수됨 but 실제 체결 미확인 | ODNO={pending_odno} → 추가주문 중단"
                        )
                        return False
                    TODAY_TRADE_COUNT += 1
                    LAST_ORDER_TIMESTAMP=time.time()
                    LIVE_CONFIG["LAST_ORDER_TIME"]=LAST_ORDER_TIMESTAMP
                    if side=="BUY":
                        LIVE_CONFIG["CURRENT_POSITION"]="BULLISH" if asset_type=="레버리지" else ("BEARISH" if asset_type=="인버스" else "LONG")
                    elif fully_filled:
                        LIVE_CONFIG["CURRENT_POSITION"]="NEUTRAL"
                    side_kor=("🟢▶️ [수동] 매수" if side=="BUY" else "🔴◀️ [수동] 매도") if is_manual else ("🟢▶️ 매수" if side=="BUY" else "🔴◀️ 매도")
                    status_text="전량체결" if fully_filled else "부분체결"
                    currency_symbol = "₩" if not is_usa else "$"
                    fill_price_text = f" @ {currency_symbol}{avg_fill_price:,.2f}" if avg_fill_price > 0 else ""
                    fill_msg=f"{side_kor} {status_text}: {ticker} [{asset_type}] 요청 {qty}주 / 실제 {filled_qty:g}주{fill_price_text}"
                    log_to_all(COL_DECI,fill_msg)
                    send_telegram_message(fill_msg)
                    if side=="SELL":
                        try: BALANCE_CACHE["USA" if is_usa else "KOR"]["timestamp"]=0
                        except Exception: pass
                    return True
                else:
                    msg = res.get("msg1", "")
                    qty_over = side == "SELL" and any(
                        k in str(msg) for k in ("가능수량", "수량을 초과", "주문수량")
                    )
                    if qty_over:
                        try:
                            bal_mode = "USA" if is_usa else "KOR"
                            BALANCE_CACHE[bal_mode]["timestamp"] = 0
                            _, _, hol = account_balance(mode=bal_mode, force=True)
                            left = float(
                                ((hol or {}).get(ticker) or (hol or {}).get(str(ticker).upper()) or {}).get("qty", 0)
                                or 0
                            )
                            if bal_mode == "KOR":
                                left = int(left)
                            if left <= 0:
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도 수량초과 → 잔고 0, 이미 청산된 것으로 처리"
                                )
                                return True
                            if left < qty and attempt < max_retries:
                                qty = left
                                data["ORD_QTY"] = str(int(left) if bal_mode == "KOR" else left)
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도수량 {left}주로 재시도"
                                )
                                time.sleep(0.3)
                                continue
                            # 잔고가 남아 있으면 실제 청산 성공이 아니므로 성공 처리하지 않는다.
                            log_to_file(
                                f"⚠️ [EXECUTE] {ticker} 매도 수량초과·잔고 {left}주 남음 → 성공 처리 보류"
                            )
                            return False
                        except Exception as qe:
                            log_to_file(f"⚠️ [EXECUTE] 수량초과 잔고재조회 실패: {qe}")
                            return False
                    log_to_all(COL_SUMM, f"❌ [ORDER_FAIL] 주문 전송 실패 ({ticker}) ({attempt}/{max_retries}차): {msg}")
                    if any(k in msg for k in ("초당", "유량", "건수")) and attempt < max_retries:
                        time.sleep(0.5)
                        continue
                    break
            except Exception as e:
                log_to_file(f"❌ [ORDER_EXCEPT] 주문 실행 예외 ({ticker}) ({attempt}/{max_retries}차): {e}")
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                break
        return False

    finally:
        LIVE_CONFIG["_EXECUTE_ORDER_LOCK_HELD"] = False
        ORDER_LOCK.release()

def close_all_positions_at_market_close():
    """장마감 강제 청산

    핵심 보호:
    1) 국내/미국 모두 실제 주문 전송 성공을 1차 성공으로 인정한다.
    2) 주문 직후 잔고가 아직 반영되지 않았다고 같은 수량을 재매도하지 않는다.
    3) 잔고 확인은 주문 후 충분히 기다린 뒤, 제한된 횟수로만 수행한다.
    4) 이미 매도 성공한 종목은 당일 장마감 청산 완료 후보로 기록한다.
    """
    global BALANCE_REFRESH_REQUESTED

    with STATE_LOCK:
        if not IS_ENGINE_RUNNING:
            log_to_file(
                "🛑 [MARKET_CLOSE_CANCEL] 엔진이 중지 상태이므로 장마감 강제 청산을 취소합니다."
            )
            return False

    # ★ 동일 장마감 루틴의 중복 실행 방지
    # check_market_time()은 짧은 주기로 반복 호출되므로, 장마감 함수 자체가
    # 완료 상태를 기억하지 않으면 /auto off(관망) 모드에서 동일 메시지/처리가 반복된다.
    if bool(LIVE_CONFIG.get("MARKET_CLOSE_DONE", False)):
        return True

    # 다른 스레드가 이미 장마감 처리를 수행 중이면 재진입하지 않는다.
    if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
        log_to_file("ℹ️ [MARKET_CLOSE] 장마감 처리 이미 진행 중 → 중복 호출 무시")
        return True

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    # 장마감 처리 중임을 다른 스레드에 명시한다.
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = True
    LIVE_CONFIG["MARKET_CLOSE_TS"] = time.time()

    if is_observation_mode():
        obs_close_msg = (
            f"👁️ [OBSERVATION_MODE] 관망 모드 — 장마감 강제 청산({mode}) 가상 완료 처리"
        )
        log_to_all(COL_SUMM, obs_close_msg)
        # /auto off(관망) 상태와 관계없이 장마감 알림은 반드시 Telegram으로 전송
        send_telegram_message(obs_close_msg)
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
        # ★ 핵심: /auto off(관망)에서도 장마감 처리를 1회만 수행
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        return True

    target_lev = str(USA_LEV if mode == "USA" else KOR_LEV).strip().upper()
    target_inv = str(USA_INV if mode == "USA" else KOR_INV).strip().upper()

    log_to_all(
        COL_SUMM,
        f"🚨 [MARKET_CLOSE] 장마감 강제 청산 프로세스 개시 ({mode})",
    )

    targets = (target_lev, target_inv)
    order_success = set()

    try:
        # -------------------------------------------------------------
        # 1. 최초 잔고를 한 번만 읽는다.
        # -------------------------------------------------------------
        _, _, holdings = account_balance(mode=mode, force=True)
        norm_holdings = {
            str(k).strip().upper(): v
            for k, v in (holdings or {}).items()
        }

        for ticker in targets:
            info = norm_holdings.get(ticker, {}) or {}
            qty = float(info.get("qty", 0) or 0)
            if mode == "KOR":
                qty = int(qty)
            if qty <= 0:
                continue

            log_to_file(
                f"⏳ [MARKET_CLOSE] {ticker} {qty}주 청산 주문 전송"
            )

            order_price = (
                float(info.get("current_price", 0) or 0)
                if mode == "USA"
                else None
            )

            # ★ 주문 자체의 성공 여부를 우선 기록한다.
            ok = execute_order(
                ticker,
                "SELL",
                qty,
                order_price=order_price,
                is_manual=False,
                mode=mode,
                is_market_close=True,
            )

            if ok:
                order_success.add(ticker)
                log_to_file(
                    f"✅ [MARKET_CLOSE_ORDER_OK] {ticker} {qty}주 매도 주문 성공"
                    " → 잔고 반영 대기, 중복 매도 금지"
                )
            else:
                log_to_file(
                    f"❌ [MARKET_CLOSE_ORDER_FAIL] {ticker} {qty}주 매도 주문 자체 실패"
                )

        BALANCE_REFRESH_REQUESTED = True

        # -------------------------------------------------------------
        # 2. 국내장은 15:20~15:30 동시호가 구간이다.
        #    이 구간에는 체결/잔고가 즉시 확정되지 않을 수 있으므로
        #    ★ 잔고 재조회도 하지 않고 ★ 재매도도 하지 않는다.
        # -------------------------------------------------------------
        if mode == "KOR":
            from datetime import datetime
            from zoneinfo import ZoneInfo

            close_deadline = datetime.now(ZoneInfo("Asia/Seoul")).replace(
                hour=15, minute=30, second=0, microsecond=0
            )

            while True:
                now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
                remain = (close_deadline - now_kst).total_seconds()
                if remain <= 0:
                    break

                wait_sec = min(10.0, max(1.0, remain))
                log_to_file(
                    f"⏳ [MARKET_CLOSE_WAIT] 국내 동시호가 대기 "
                    f"→ 15:30까지 {remain:.0f}초 | 재매도 금지"
                )
                time.sleep(wait_sec)

            # 15:30 이후에 실제 체결 결과/잔고를 처음 확인한다.
            time.sleep(2.0)

        # -------------------------------------------------------------
        # 3. 15:30 이후 잔고 확인.
        #    확인만 하고 자동 재매도하지 않는다.
        # -------------------------------------------------------------
        _, _, verify_holdings = account_balance(mode=mode, force=True)
        verify_norm = {
            str(k).strip().upper(): v
            for k, v in (verify_holdings or {}).items()
        }

        remaining = {}
        for ticker in targets:
            info = verify_norm.get(ticker, {}) or {}
            qty = float(info.get("qty", 0) or 0)
            if mode == "KOR":
                qty = int(qty)
            if qty > 0:
                remaining[ticker] = qty

        # 주문 성공 종목이 잔고에 남아 있으면 '미체결/잔고 반영 확인 필요'로 기록.
        # ★ 절대로 여기서 같은 수량을 재매도하지 않는다.
        pending_after_close = {
            t: q for t, q in remaining.items() if t in order_success
        }
        order_failed_remaining = {
            t: q for t, q in remaining.items() if t not in order_success
        }

        # -------------------------------------------------------------
        # 4. 최종 판정
        # -------------------------------------------------------------
        if order_success and not order_failed_remaining:
            if pending_after_close:
                log_to_all(
                    COL_SUMM,
                    "⚠️ [MARKET_CLOSE_PENDING] 15:30 이후에도 잔고가 남아 있습니다: "
                    f"{list(pending_after_close.items())} → 자동 재매도하지 않음",
                )
            else:
                result_msg = "✅ [MARKET_CLOSE] 장마감 전량 청산 결과 확인 완료!"
                log_to_all(COL_SUMM, result_msg)
                send_telegram_message(result_msg)

            if not pending_after_close:
                LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
                return True

            LIVE_CONFIG["CURRENT_POSITION"] = (
                "BULLISH"
                if any((t in (USA_LEV,KOR_LEV)) and q>0 for t,q in pending_after_close.items())
                else "BEARISH"
            )
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            return False

        if order_failed_remaining:
            result_msg = (
                "❌ [MARKET_CLOSE_FAIL] 주문 자체가 실패한 종목이 남아 있습니다: "
                f"{list(order_failed_remaining.items())}"
            )
            log_to_all(COL_SUMM, result_msg)
            send_telegram_message(result_msg)
        else:
            result_msg = "❌ [MARKET_CLOSE_FAIL] 장마감 청산 주문 자체가 실패했습니다."
            log_to_all(COL_SUMM, result_msg)
            send_telegram_message(result_msg)
        # ★ 이번 장마감 사이클은 종료. 같은 세션에서 자동 재호출하지 않는다.
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
        return False

    finally:
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        BALANCE_REFRESH_REQUESTED = True
        # 장마감 후 시장별 1회 AI 복기.
        # USA는 정규장 종료 직후, KOR는 동시호가 체결 확정 이후 실행한다.
        try:
            if mode == "KOR":
                review_delay = 5.0
            else:
                now_ny = datetime.now(ZoneInfo("America/New_York"))
                close_review_at = now_ny.replace(
                    hour=16, minute=1, second=0, microsecond=0
                )
                review_delay = max(
                    5.0,
                    (close_review_at - now_ny).total_seconds(),
                )
            _schedule_post_close_ai_review(mode, delay_sec=review_delay)
        except Exception as review_e:
            log_to_file(
                f"⚠️ [AI REVIEW] {mode} 장마감 복기 예약 실패: {review_e}"
            )
def stop_loss_thread():
    """손절(Hard/Soft Stop) 및 쿨다운 관리 전담 스레드

    ★ 장마감 보호:
      - KOR 15:20 이후에는 손절 감시/잔고 조회를 하지 않는다.
      - 장마감 청산 중(MARKET_CLOSE_IN_PROGRESS)에도 즉시 대기한다.
      - 장마감 청산 후에는 stale balance 때문에 STOP_SKIP가 반복되지 않는다.
    """
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_COOLDOWN_DICT

    log_to_file("🛡️ [MONITOR] 손절 전용 리스크 감시 스레드 가동 시작 (15초 주기)")
    hold_timers = {}

    while True:
        try:
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if not is_running or is_shutdown:
                time.sleep(5)
                continue

            active_mode=LIVE_CONFIG.get("CURRENT_MODE",CURRENT_MODE)
            if active_mode in ("KOR","USA"):
                try:
                    update_daily_equity_risk(mode=active_mode,force=False,reason="MONITOR")
                except Exception as e:
                    log_to_file(f"⚠️ [EQUITY] 주기적 계좌손실 감시 실패: {e}")

            if is_observation_mode():
                time.sleep(5)
                continue
            # ★ 장마감 강제 청산이 진행 중이면 손절/잔고 조회를 완전히 멈춘다.
            if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                hold_timers.clear()
                time.sleep(5)
                continue

            arm_ts = float(LIVE_CONFIG.get("STOP_ARM_TS", 0) or 0)
            if arm_ts and time.time() < arm_ts:
                remain = int(arm_ts - time.time())
                last_arm_log = float(LIVE_CONFIG.get("_STOP_ARM_LOG_TS", 0) or 0)
                if time.time() - last_arm_log > 30:
                    LIVE_CONFIG["_STOP_ARM_LOG_TS"] = time.time()
                    log_to_file(f"🛡️ [STOP_ARM] 관망 해제 후 손절 유예 {remain}s")
                time.sleep(5)
                continue

            mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
            now = datetime.now(ZoneInfo("Asia/Seoul"))

            # ★ 한국장 15:20 이후에는 손절 스레드 자체를 정지.
            # 장마감 청산 함수가 담당한다. stale balance 재조회도 금지.
            if mode in ("KOR", "AUTO"):
                kst_hm = now.hour * 100 + now.minute
                if 1520 <= kst_hm < 1530:
                    hold_timers.clear()
                    time.sleep(10)
                    continue

            if mode == "AUTO":
                ny = datetime.now(ZoneInfo("America/New_York"))
                kst_hm = now.strftime("%H%M")
                if "0900" <= kst_hm < "1520":
                    bal_mode = "KOR"
                elif is_usa_regular_hours(ny):
                    bal_mode = "USA"
                else:
                    time.sleep(10)
                    continue
            else:
                bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            if bal_mode == "USA" and not is_usa_regular_hours():
                time.sleep(10)
                continue

            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                hold_timers.clear()
                time.sleep(5)
                continue

            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}

            if bal_mode == "USA":
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 1.00) or 1.00))
                soft_stop_pct = -abs(float(LIVE_CONFIG.get("SOFT_STOP_PERCENT_USA", 0.50) or 0.50))
            else:
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.40) or 0.40))
                soft_stop_pct = -abs(float(LIVE_CONFIG.get("SOFT_STOP_PERCENT", 0.20) or 0.20))
            # MAX_DAILY_LOSS_COUNT는 폐기된 설정입니다.
            # 일일 손실 제한은 MAX_DAILY_LOSS_PERCENT로 처리합니다.
            max_daily_loss = 0
            hold_time_limit = float(
                LIVE_CONFIG.get(
                    "SOFT_STOP_HOLD_SEC",
                    LIVE_CONFIG.get("HOLD_TIME_LIMIT_SEC", 180.0),
                ) or 180.0
            )
            cooldown_sec = float(LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 150.0))

            for ticker in target_tickers:
                if ticker not in norm_holdings:
                    hold_timers.pop(ticker, None)
                    continue

                # ★ 장마감 청산이 다른 스레드에서 시작된 순간 즉시 탈출.
                if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                    hold_timers.clear()
                    break

                fail_until = float(
                    (LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}).get(ticker, 0) or 0
                )
                if fail_until and time.time() < fail_until:
                    continue

                info = norm_holdings[ticker]
                qty = float(info.get("qty", 0))
                pprice = float(info.get("avg_price", 0))
                cprice = float(info.get("current_price", 0))

                if qty <= 0 or pprice <= 0:
                    continue

                if cprice <= 0:
                    try:
                        cprice = float(fetch_current_price(ticker, mode=bal_mode))
                    except Exception:
                        continue

                if cprice <= 0 or cprice < (pprice * 0.1) or cprice > (pprice * 3.0):
                    log_to_file(f"⚠️ [MONITOR] {ticker} 비정상 시세 감지 ({cprice}) → 스킵")
                    continue

                current_ret = ((cprice - pprice) / pprice) * 100.0

                def _stop_and_cool(why: str):
                    ok = _execute_stop_loss_order(
                        ticker,
                        qty,
                        bal_mode,
                        max_daily_loss,
                        current_ret=current_ret,
                    )
                    if ok:
                        with STATE_LOCK:
                            STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                        log_to_all(
                            COL_SUMM,
                            f"⏱️ [COOLDOWN] {ticker} 손절 후 {cooldown_sec:.0f}초간 재매수 금지",
                        )
                        hold_timers.pop(ticker, None)
                    return ok

                # Hard Stop은 추세/ST/수동보호보다 우선한다.
                if current_ret <= hard_stop_pct:
                    log_to_all(
                        COL_SUMM,
                        f"🚨 [HARD_STOP] {ticker} 하드스탑 도달 ({current_ret:.2f}% <= {hard_stop_pct}%) → 즉시 긴급 매도!",
                    )
                    _stop_and_cool("hard")
                    continue

                protected_until = float(
                    (LIVE_CONFIG.get("MANUAL_PROTECTED_UNTIL") or {}).get(ticker, 0) or 0
                )
                if ticker in MANUAL_PROTECTED_TICKERS and time.time() < protected_until:
                    continue
                if ticker in MANUAL_PROTECTED_TICKERS:
                    MANUAL_PROTECTED_TICKERS.discard(ticker)

                # ==========================================================
                # ★ 9.18.11 TREND EXIT
                # 기존 STOP_SKIP은 "손실 중인 포지션의 소프트스탑" 보호용이다.
                # 그러나 QUANT가 BULLISH에 머무는 동안 Supertrend가 확실히
                # 반전하면 수익 포지션도 계속 들고 가는 문제가 생긴다.
                #
                # 따라서:
                #   LEV  : ST=-1 + 가격<ST  → 하락전환 후보
                #   INV  : ST=+1 + 가격>ST  → 상승전환 후보
                # 를 별도로 확인하고, 완료봉 기준 N회 연속 확인되면 청산한다.
                # Hard/Soft Stop보다 우선순위가 낮으며, 기존 손절 로직은 그대로 둔다.
                # ==========================================================
                trend_exit_enabled = bool(
                    LIVE_CONFIG.get("TREND_EXIT_ENABLED", True)
                )
                trend_exit_confirm = max(
                    1,
                    int(LIVE_CONFIG.get("TREND_EXIT_CONFIRM_COUNT", 2) or 2),
                )

                st_dir_raw = LIVE_CONFIG.get("SUPER_TREND_DIR")
                try:
                    st_dir_num = int(float(st_dir_raw))
                except (TypeError, ValueError):
                    st_dir_num = 0

                try:
                    last_px = float(LIVE_CONFIG.get("LAST_PRICE") or 0)
                    st_value = float(LIVE_CONFIG.get("SUPER_TREND_VALUE") or 0)
                except (TypeError, ValueError):
                    last_px, st_value = 0.0, 0.0

                lev_set, inv_set = _lev_inv_sets()

                if trend_exit_enabled and last_px > 0 and st_value > 0:
                    trend_exit_candidate = (
                        (ticker in lev_set and st_dir_num == -1 and last_px < st_value)
                        or
                        (ticker in inv_set and st_dir_num == 1 and last_px > st_value)
                    )

                    key = f"{bal_mode}:{ticker}"
                    if trend_exit_candidate:
                        count_key = "_TREND_EXIT_COUNTS"
                        counts = LIVE_CONFIG.setdefault(count_key, {})
                        counts[key] = int(counts.get(key, 0) or 0) + 1

                        if counts[key] >= trend_exit_confirm:
                            log_to_all(
                                COL_SUMM,
                                f"📉 [TREND_EXIT] {ticker} ST 반전 확정 "
                                f"(ST_DIR={st_dir_num}, PRICE={last_px:.2f}, ST={st_value:.2f}, "
                                f"확인={counts[key]}/{trend_exit_confirm}) → 전량 매도",
                            )
                            if _stop_and_cool("trend_exit"):
                                counts.pop(key, None)
                            continue
                    else:
                        counts = LIVE_CONFIG.setdefault("_TREND_EXIT_COUNTS", {})
                        counts.pop(key, None)

                # Soft Stop
                if current_ret <= soft_stop_pct:
                    trend_ok = check_market_trend_reversal(ticker, mode=bal_mode)
                    if trend_ok:
                        if ticker not in hold_timers:
                            hold_timers[ticker] = time.time()
                            log_to_file(
                                f"⏳ [SOFT_STOP_HOLD] {ticker} 소프트스탑 범위({current_ret:.2f}%) 진입 → 매도 유예"
                            )
                        elapsed = time.time() - hold_timers[ticker]
                        if elapsed >= hold_time_limit:
                            log_to_all(
                                COL_SUMM,
                                f"⏰ [SOFT_STOP_TIMEOUT] {ticker} 유예시간 초과 → 소프트스탑 매도",
                            )
                            _stop_and_cool("soft_timeout")
                    else:
                        log_to_all(
                            COL_SUMM,
                            f"📉 [SOFT_STOP] {ticker} 소프트스탑 도달({current_ret:.2f}%) 및 추세 악화 → 매도",
                        )
                        _stop_and_cool("soft")
                    continue
                else:
                    hold_timers.pop(ticker, None)

        except Exception as e:
            log_to_file(
                f"❌ [MONITOR] 리스크 감시 스레드 예외: {e}\n{traceback.format_exc()}"
            )

        time.sleep(15)


# ==============================================================================
# 12. Market Time & Mode Control
# ==============================================================================
def fetch_daily_closes_yahoo(yahoo_symbol, count=30):
    """야후 일봉 종가 (최근 count개)."""
    try:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + str(yahoo_symbol).replace("^", "%5E")
            + "?interval=1d&range=3mo"
        )
        res = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if res.status_code != 200:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} HTTP {res.status_code}")
            return []
        result = (res.json().get("chart") or {}).get("result") or []
        if not result:
            return []
        closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        out = [float(x) for x in closes if x is not None]
        return out[-count:]
    except Exception as e:
        log_to_file(f"⚠️ [DAILY] {yahoo_symbol} {e}")
        return []


def fetch_yahoo_intraday_window_changes(
    yahoo_symbol,
    minutes=(5, 15, 30),
):
    """장전 판단용 최근 N분 변화율을 반환한다.

    Yahoo 1분봉(프리/애프터 포함)의 가장 최근 체결가를 기준으로
    5/15/30분 전 가격 대비 변화율을 계산한다.
    반환 예: {"current": ..., "change_5m_pct": ..., ...}
    """
    try:
        symbol = str(yahoo_symbol or "").strip()
        if not symbol:
            return {}

        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(symbol, safe="")
        )
        params = {
            "interval": "1m",
            "range": "1d",
            "includePrePost": "true",
            "events": "div,splits",
        }
        res = requests.get(
            url, params=params, timeout=8,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        if res.status_code != 200:
            log_to_file(f"⚠️ [INTRADAY WINDOW] {symbol} HTTP {res.status_code}")
            return {}

        result_list = (res.json().get("chart") or {}).get("result") or []
        if not result_list:
            return {}
        data = result_list[0] or {}
        timestamps = data.get("timestamp") or []
        quote_list = (data.get("indicators") or {}).get("quote") or []
        if not quote_list:
            return {}
        closes = (quote_list[0] or {}).get("close") or []

        points = []
        for ts, px in zip(timestamps, closes):
            if px is None:
                continue
            try:
                px = float(px)
            except Exception:
                continue
            if px <= 0:
                continue
            points.append((int(ts), px))

        if len(points) < 2:
            return {}

        latest_ts, current = points[-1]
        out = {
            "current": current,
            "timestamp": latest_ts,
        }

        for mins in minutes:
            target_ts = latest_ts - int(mins) * 60
            before = None
            for ts, px in reversed(points[:-1]):
                if ts <= target_ts:
                    before = px
                    break
            if before is None:
                continue
            out[f"change_{int(mins)}m_pct"] = (current / before - 1.0) * 100.0

        return out
    except Exception as e:
        log_to_file(f"⚠️ [INTRADAY WINDOW] {yahoo_symbol} 실패: {e}")
        return {}


def fetch_yahoo_last_change(
    yahoo_symbol,
    interval="1m",
    range_="5d",
    include_prepost=True,
    reference_mode="auto",
):
    """
    Yahoo 1분봉(프리/애프터 포함).
    최신가 = 가장 최근 프리·애프터·정규 체결.
    기준가 = 가장 최근 정규장(09:30~16:00 ET) 종가.
    regularMarketPreviousClose 가 비어 전일로 비교되던 SOXX 오류를 막는다.
    반환: (latest_price, reference_price, pct, timestamp)
    """
    try:
        symbol = str(yahoo_symbol or "").strip()
        if not symbol:
            return None, None, None, None

        prepost = "true" if include_prepost else "false"
        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(symbol, safe="")
        )
        params = {
            "interval": interval or "1m",
            "range": range_ or "5d",
            "includePrePost": prepost,
            "events": "div,splits",
        }
        res = requests.get(
            url, params=params, timeout=8, headers={"User-Agent": "Mozilla/5.0"}
        )
        if res.status_code != 200:
            log_to_file(f"⚠️ [INTRADAY] {symbol} HTTP {res.status_code}")
            return None, None, None, None

        result_list = (res.json().get("chart") or {}).get("result") or []
        if not result_list:
            return None, None, None, None
        data = result_list[0] or {}
        meta = data.get("meta") or {}
        timestamps = data.get("timestamp") or []
        quote_list = (data.get("indicators") or {}).get("quote") or []
        if not quote_list:
            return None, None, None, None
        closes = (quote_list[0] or {}).get("close") or []

        ny_tz = ZoneInfo("America/New_York")
        valid = []
        rth = []
        for ts, px in zip(timestamps, closes):
            if px is None:
                continue
            try:
                px = float(px)
            except Exception:
                continue
            if px <= 0:
                continue
            ts = int(ts)
            valid.append((ts, px))
            hhmm = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(ny_tz).strftime("%H%M")
            if "0930" <= hhmm <= "1600":
                rth.append((ts, px))

        if not valid:
            return None, None, None, None

        latest_ts, latest_price = valid[-1]
        rth_by_day = {}
        for ts, px in rth:
            day = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(ny_tz).strftime("%Y%m%d")
            rth_by_day[day] = px
        rth_days = sorted(rth_by_day)
        last_rth = float(rth_by_day[rth_days[-1]]) if rth_days else None
        prev_rth = float(rth_by_day[rth_days[-2]]) if len(rth_days) >= 2 else None
        if last_rth is None:
            for key in ("regularMarketPrice", "chartPreviousClose", "previousClose"):
                value = meta.get(key)
                try:
                    value = float(value)
                except Exception:
                    continue
                if value > 0:
                    last_rth = value
                    break
        if prev_rth is None:
            for key in ("chartPreviousClose", "previousClose"):
                value = meta.get(key)
                try:
                    value = float(value)
                except Exception:
                    continue
                if value > 0 and (last_rth is None or abs(value - last_rth) / last_rth > 0.0005):
                    prev_rth = value
                    break

        hhmm = datetime.fromtimestamp(latest_ts, tz=timezone.utc).astimezone(ny_tz).strftime("%H%M")
        if "0400" <= hhmm < "0930":
            sess = "장전"
        elif "0930" <= hhmm <= "1600":
            sess = "정규"
        else:
            sess = "애프터"

        pct_ah = None
        pct_rth = None
        pct_combo = None
        if last_rth and last_rth > 0:
            pct_ah = (latest_price / last_rth - 1.0) * 100.0
        if last_rth and prev_rth and prev_rth > 0:
            pct_rth = (last_rth / prev_rth - 1.0) * 100.0
            pct_combo = (latest_price / prev_rth - 1.0) * 100.0
        elif last_rth and last_rth > 0:
            pct_combo = pct_ah

        LIVE_CONFIG[f"_PREMARKET_SESS_{symbol}"] = sess
        LIVE_CONFIG[f"_PREMARKET_AH_{symbol}"] = pct_ah
        LIVE_CONFIG[f"_PREMARKET_RTH_{symbol}"] = pct_rth
        LIVE_CONFIG[f"_PREMARKET_COMBO_{symbol}"] = pct_combo

        # ★ 9.21.06: 상품 종류별 기준가격을 분리한다.
        #
        # 주식/ETF:
        #   현재 장전·애프터 가격 vs 가장 최근 미국 정규장 종가
        #
        # 선물/지수(NQ=F, CL=F, GC=F, ^VIX, ^TNX 등):
        #   현재값 vs Yahoo의 이전 세션 기준값(chartPreviousClose/previousClose)
        #   → 09:30~16:00 주식 RTH를 억지로 기준으로 삼지 않는다.
        #
        # 명시적으로 "combo"를 요청한 기존 호출은 호환성을 유지한다.
        mode = str(reference_mode or LIVE_CONFIG.get("_PREMARKET_REF") or "auto").strip().lower()
        futures_or_index = (
            symbol.endswith("=F")
            or symbol in {"^VIX", "^TNX", "^GSPC", "^NDX", "^DJI", "^RUT"}
        )

        reference_price = last_rth
        pct = pct_ah

        if mode == "combo":
            reference_price = prev_rth or last_rth
            pct = pct_combo if pct_combo is not None else pct_ah

        elif mode in ("futures", "index") or (mode == "auto" and futures_or_index):
            # Yahoo의 이전 세션 기준값을 우선 사용.
            # futures/index는 주식 RTH(09:30~16:00 ET)가 기준이 아니므로
            # last_rth를 사용하면 장전 등락률이 왜곡될 수 있다.
            ref_candidates = (
                "chartPreviousClose",
                "previousClose",
            )
            futures_ref = None
            for key in ref_candidates:
                value = meta.get(key)
                try:
                    value = float(value)
                except Exception:
                    continue
                if value > 0:
                    futures_ref = value
                    break

            if futures_ref is not None:
                reference_price = futures_ref
                pct = (latest_price / futures_ref - 1.0) * 100.0
            else:
                # 메타 기준값이 없으면 기존 정규장 기준으로 안전하게 fallback.
                reference_price = last_rth
                pct = pct_ah

        elif mode in ("last_rth", "latest_session", "stock", "etf"):
            reference_price = last_rth
            pct = pct_ah

        if reference_price is None or reference_price <= 0 or pct is None:
            return latest_price, None, None, latest_ts

        try:
            dt_kst = datetime.fromtimestamp(latest_ts, tz=timezone.utc).astimezone(
                ZoneInfo("Asia/Seoul")
            )
            log_key = f"_PREMARKET_LAST_{symbol}"
            current_key = (
                f"{latest_price:.4f}_{last_rth or 0:.4f}_{pct_ah or 0:.4f}_"
                f"{pct_combo or 0:.4f}_{dt_kst.strftime('%Y%m%d%H%M')}_{sess}"
            )
            if LIVE_CONFIG.get(log_key) != current_key:
                LIVE_CONFIG[log_key] = current_key
                bits = [
                    f"📡 [USA DATA] {symbol} {sess} 현재={latest_price:.4f}",
                    f"정규종가={last_rth or 0:.4f}",
                ]
                if pct_rth is not None:
                    bits.append(f"정규={pct_rth:+.3f}%")
                if pct_ah is not None:
                    bits.append(f"애프터/장전={pct_ah:+.3f}%")
                if pct_combo is not None:
                    bits.append(f"합계={pct_combo:+.3f}%")
                bits.append(f"시각={dt_kst.strftime('%Y-%m-%d %H:%M:%S KST')}")
                log_to_file(" ".join(bits))
        except Exception:
            pass

        return latest_price, reference_price, pct, latest_ts

    except Exception as e:
        log_to_file(
            f"⚠️ [INTRADAY] {yahoo_symbol} 조회 예외: {type(e).__name__}: {e}"
        )
        return None, None, None, None

def fetch_yahoo_daily_change(yahoo_symbol):
    """최근 정규장 일봉의 전일 대비 등락률. 구멍 난 일봉은 쓰지 않는다."""
    try:
        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(str(yahoo_symbol), safe="")
            + "?interval=1d&range=1mo"
        )
        res = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if res.status_code != 200:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} HTTP {res.status_code}")
            return None
        result = (res.json().get("chart") or {}).get("result") or []
        if not result:
            return None
        timestamps = result[0].get("timestamp") or []
        closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        valid = []
        for ts, x in zip(timestamps, closes):
            if x is None:
                continue
            try:
                px = float(x)
            except Exception:
                continue
            if px > 0:
                valid.append((int(ts), px))
        if len(valid) < 2:
            return None
        t1, c1 = valid[-2]
        t2, c2 = valid[-1]
        gap_days = abs(t2 - t1) / 86400.0
        if gap_days > 5.5:
            log_to_file(
                f"⚠️ [DAILY] {yahoo_symbol} 일봉 간격 {gap_days:.1f}일 → 전일대비 생략"
            )
            return None
        pct = (c2 / c1 - 1.0) * 100.0
        if abs(pct) > 8.0:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} 전일대비 {pct:+.2f}% 비정상 → 생략")
            return None
        return pct
    except Exception as e:
        log_to_file(f"⚠️ [DAILY] {yahoo_symbol} {e}")
        return None


def _second_thursday(year, month):
    d = datetime(year, month, 1)
    offset = (3 - d.weekday()) % 7
    return d + timedelta(days=offset + 7)

def kospi200_front_fut_codes():
    """
    KOSPI200 선물 근월/차근월/차차근월 코드.

    신형 코드 체계:
        A01 + 연도 끝자리 + 월 2자리

    예:
        2026년 09월물 -> A01609
        2026년 12월물 -> A01612
        2027년 03월물 -> A01603

    구형 코드:
        2024 -> 101Vxx
        2025 -> 101Wxx

    만기일: 해당 결제월의 두 번째 목요일
    """

    try:
        now = datetime.now(ZoneInfo("Asia/Seoul"))
    except Exception:
        now = datetime.now()

    codes = []

    for add in range(0, 25):

        total_month = now.month + add

        yy = now.year + (total_month - 1) // 12
        mo = (total_month - 1) % 12 + 1

        # KOSPI200 분기월물
        if mo not in (3, 6, 9, 12):
            continue

        exp = _second_thursday(yy, mo)

        # 이미 만기된 계약 제외
        if exp.date() < now.date():
            continue

        # ==========================================================
        # ★ 코드 체계
        #
        # 2025년 이하 -> 구형 101V09 / 101W09
        # 2026년 이후 -> 신형 A01609 / A01612
        #
        # 신형:
        # A01 + 연도끝자리 + 월2자리
        # ==========================================================
        if yy <= 2025:

            old_letters = {
                2024: "V",
                2025: "W",
            }

            letter = old_letters.get(yy)

            if not letter:
                continue

            code = f"101{letter}{mo:02d}"

        else:

            # ★ 정확한 신형 KOSPI200 코드
            code = f"A01{yy % 10}{mo:02d}"

        codes.append(code)

        if len(codes) >= 3:
            break

    if codes:
        log_to_file(
            f"✅ [K200F_CODE] 현재 유효 선물코드: {codes}"
        )
        return codes

    # 비상 fallback
    fallback = [
        "A01612",
        "A01603",
        "A01606",
    ]

    log_to_file(
        f"⚠️ [K200F_CODE] 자동 산출 실패 → fallback={fallback}"
    )

    return fallback

def fetch_k200_futures_quote():
    """
    KOSPI200 선물 현재가 조회.

    - 정규장: F  (지수선물)
    - 야간장: CM (야간선물)
    - 장 시작 전 08:45~09:00: 전일 야간선물 마지막 체결값이
      API에서 조회되면 그것을 사용.
    - 장 마감 후 15:45~18:00: 야간 개장 전 상태.

    KIS 국내선물옵션 현재가 API:
        TR_ID = FHMIF10000000
        GET /uapi/domestic-futureoption/v1/quotations/inquire-price

    반환:
        {
            "price": float,      # 현재/마지막 체결가
            "prev": float,       # 전일 선물 종가
            "pt": float,         # 전일 대비 포인트
            "pct": float,        # 전일 대비 %
            "code": str,         # 종목코드
            "session": str,      # 야간/주간/야간마감
            "market_div": str    # CM / F
        }

    실패 시 None
    """

    try:
        url = (
            f"{CONFIG.get('URL_BASE')}"
            f"/uapi/domestic-futureoption/v1/quotations/inquire-price"
        )

        headers = build_headers("FHMIF10000000")
        if not headers:
            log_to_file("⚠️ [K200F] API 헤더 생성 실패")
            return None

        # ----------------------------------------------------------
        # KST 기준 시간
        # ----------------------------------------------------------
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        hhmm = now.hour * 100 + now.minute

        # ----------------------------------------------------------
        # 세션 결정
        #
        # 18:00~06:00  → 야간선물 CM
        # 08:45~15:45  → 주간선물 F
        # 그 외         → 야간마감
        # ----------------------------------------------------------
        if hhmm >= 1800 or hhmm < 600:
            session = "야간"
            market_divs = ("CM", "F")
        elif 845 <= hhmm <= 1545:
            session = "주간"
            market_divs = ("F", "CM")
        else:
            session = "야간마감"
            # 장 시작 전에는 야간선물 마지막 시세를 우선
            # 장 마감 후 야간장 시작 전에는 주간 시세를 우선
            if hhmm < 845:
                market_divs = ("CM", "F")
            else:
                market_divs = ("F", "CM")

        # ----------------------------------------------------------
        # 최근월물 코드 탐색
        # ----------------------------------------------------------
        try:
            codes = kospi200_front_fut_codes()
        except Exception as e:
            log_to_file(f"⚠️ [K200F] 최근월물 코드 조회 실패: {e}")
            return None

        if not codes:
            log_to_file("⚠️ [K200F] 최근월물 코드가 없습니다.")
            return None

        # 문자열 정리 + 중복 제거
        clean_codes = []
        seen = set()

        for code in codes:
            code = str(code or "").strip().upper()
            if not code:
                continue
            if code in seen:
                continue
            seen.add(code)
            clean_codes.append(code)

        # ----------------------------------------------------------
        # 세션별 조회
        # ----------------------------------------------------------
        for div in market_divs:

            for code in clean_codes:

                try:
                    params = {
                        "FID_COND_MRKT_DIV_CODE": div,
                        "FID_INPUT_ISCD": code,
                    }

                    response = kis_request(
                        "GET",
                        url,
                        headers=headers,
                        params=params,
                        timeout=6,
                    )

                    data = response.json()

                    # ★ K200 선물 KIS 원본 응답 디버깅
                    log_to_file(
                        f"🔎 [K200F_RAW] code={code} div={div} "
                        f"rt_cd={data.get('rt_cd')} "
                        f"msg1={data.get('msg1')} "
                        f"msg_cd={data.get('msg_cd')} "
                        f"body={data}"
                    )

                    rt_cd = str(data.get("rt_cd", "")).strip()

                    if rt_cd != "0":
                        log_to_file(
                            f"⚠️ [K200F] 조회실패 "
                            f"code={code} div={div} "
                            f"rt_cd={rt_cd} "
                            f"msg={data.get('msg1', '')}"
                        )
                        continue

                    # ------------------------------------------------
                    # 중요:
                    # FHMIF10000000은 output1이 선물 상세정보
                    # output2/output3은 기초자산 정보
                    # ------------------------------------------------
                    out1 = data.get("output1")

                    if not isinstance(out1, dict):
                        log_to_file(
                            f"⚠️ [K200F] output1 형식 이상 "
                            f"code={code} div={div} "
                            f"type={type(out1).__name__}"
                        )
                        continue

                    # ------------------------------------------------
                    # 현재가
                    # ------------------------------------------------
                    price = _safe_float(
                        out1.get("futs_prpr")
                    )

                    # ------------------------------------------------
                    # 전일 대비 포인트
                    # ------------------------------------------------
                    pt = _safe_float(
                        out1.get("futs_prdy_vrss")
                    )

                    # ------------------------------------------------
                    # 전일 대비 %
                    # ------------------------------------------------
                    pct = _safe_float(
                        out1.get("futs_prdy_ctrt")
                    )

                    # ------------------------------------------------
                    # 전일 종가
                    # ------------------------------------------------
                    prev = _safe_float(
                        out1.get("futs_prdy_clpr")
                    )

                    # ------------------------------------------------
                    # 일부 API 응답에서는 다른 필드명만 오는 경우
                    # 방어적으로 보조값 사용
                    # ------------------------------------------------
                    if price <= 0:
                        price = _safe_float(
                            out1.get("prpr")
                            or out1.get("futs_prpr")
                        )

                    if prev <= 0:
                        prev = _safe_float(
                            out1.get("prdy_clpr")
                        )

                    # ------------------------------------------------
                    # API가 pt/pct를 비워주는 경우 직접 계산
                    # ------------------------------------------------
                    if price > 0 and prev > 0:

                        if abs(pt) < 1e-12:
                            pt = price - prev

                        if abs(pct) < 1e-12:
                            pct = ((price / prev) - 1.0) * 100.0

                    # ------------------------------------------------
                    # 현재가 없으면 잘못된 월물/세션일 가능성
                    # ------------------------------------------------
                    if price <= 0:
                        log_to_file(
                            f"⚠️ [K200F] 현재가 0 "
                            f"code={code} div={div} "
                            f"output1={str(out1)[:500]}"
                        )
                        continue

                    # ------------------------------------------------
                    # 로그
                    # ------------------------------------------------
                    log_to_file(
                        f"📡 [K200F] "
                        f"{code} "
                        f"div={div} "
                        f"{session} "
                        f"현재={price:.2f} "
                        f"전일종가={prev:.2f} "
                        f"대비={pt:+.2f}pt "
                        f"({pct:+.2f}%)"
                    )

                    return {
                        "price": price,
                        "prev": prev,
                        "pt": pt,
                        "pct": pct,
                        "code": code,
                        "session": session,
                        "market_div": div,
                    }

                except Exception as e:
                    log_to_file(
                        f"⚠️ [K200F] "
                        f"{code}/{div} 예외: {type(e).__name__}: {e}"
                    )
                    continue

        log_to_file(
            f"⚠️ [K200F] 근월물 시세 조회 실패 "
            f"| session={session} "
            f"| market_divs={market_divs} "
            f"| codes={clean_codes}"
        )

        return None

    except Exception as e:
        log_to_file(
            f"❌ [K200F] 전체 조회 예외: "
            f"{type(e).__name__}: {e}"
        )
        return None

def monitor_kor_futures_etf_divergence():
    """국장 개장 직후 K200 선물과 KODEX 레버리지/인버스의 방향 괴리를 감시한다.

    감시 구간: KST 09:00~설정 종료시각(기본 10:30)
    수집: 기본 5분 간격
    판단: 최근 10분 변화율 비교

    1차 알림(🟡 관찰):
      - K200 선물과 KODEX 레버리지/인버스의 방향이 의미 있게 어긋남

    2차 알림(🔴 포지션 위험 경고):
      - 1차 괴리가 최소 지속시간 이상 유지되고
      - 이후 K200 선물이 반대 방향으로 충분히 전환되며
      - 보유 중인 KODEX 레버리지/인버스가 그 반전 방향을 확인할 때

    중요한 점:
      - 감시 기능은 자동 주문/자동 전환을 수행하지 않는다.
      - 1차 괴리와 2차 위험 경고는 중복 발송하지 않는다.
      - 정상 정렬로 복귀하면 다음 괴리부터 다시 감시한다.
    """
    global KOR_DIVERGENCE_HISTORY
    global KOR_DIVERGENCE_LAST_SNAPSHOT_TS
    global KOR_DIVERGENCE_LAST_ALERT_TS
    global KOR_DIVERGENCE_ACTIVE
    global KOR_DIVERGENCE_RISK_LAST_ALERT_TS
    global KOR_DIVERGENCE_RISK_ACTIVE

    if not bool(LIVE_CONFIG.get("KOR_DIVERGENCE_MONITOR_ENABLED", True)):
        return False

    now = datetime.now(ZoneInfo("Asia/Seoul"))
    if now.weekday() >= 5:
        return False

    hm = now.strftime("%H%M")
    end_hm = str(LIVE_CONFIG.get("KOR_DIVERGENCE_MONITOR_END_KST", "1030") or "1030")
    if not ("0900" <= hm < end_hm):
        return False

    now_ts = time.time()
    snap_interval = int(LIVE_CONFIG.get("KOR_DIVERGENCE_SNAPSHOT_INTERVAL_SEC", 300) or 300)
    if now_ts - KOR_DIVERGENCE_LAST_SNAPSHOT_TS < snap_interval:
        return False

    try:
        k200 = fetch_k200_futures_quote()
    except Exception as e:
        log_to_file(f"⚠️ [KOR DIVERGENCE] K200 선물 조회 실패: {e}")
        return False
    if not k200:
        return False

    lev_price = 0.0
    inv_price = 0.0
    try:
        lev_price = float(fetch_current_price(KOR_LEV, mode="KOR") or 0.0)
    except Exception as e:
        log_to_file(f"⚠️ [KOR DIVERGENCE] KODEX 레버리지 조회 실패: {e}")
    try:
        inv_price = float(fetch_current_price(KOR_INV, mode="KOR") or 0.0)
    except Exception as e:
        log_to_file(f"⚠️ [KOR DIVERGENCE] KODEX 인버스 조회 실패: {e}")

    k200_price = float(k200.get("price", 0.0) or 0.0)
    if k200_price <= 0 or lev_price <= 0:
        return False

    KOR_DIVERGENCE_LAST_SNAPSHOT_TS = now_ts
    KOR_DIVERGENCE_HISTORY.append({
        "ts": now_ts,
        "kst": now.strftime("%H:%M:%S"),
        "k200": k200_price,
        "lev": lev_price,
        "inv": inv_price,    })
    max_history = 36
    if len(KOR_DIVERGENCE_HISTORY) > max_history:
        del KOR_DIVERGENCE_HISTORY[:-max_history]

    def pct(curr, prev):
        if prev is None or float(prev) <= 0 or curr is None:
            return None
        return (float(curr) / float(prev) - 1.0) * 100.0

    def find_base(minutes_ago):
        target_ts = now_ts - float(minutes_ago) * 60.0
        base_item = None
        best_dist = None
        for item in KOR_DIVERGENCE_HISTORY[:-1]:
            ts = float(item.get("ts", 0.0) or 0.0)
            if ts <= 0 or ts > target_ts:
                continue
            dist = target_ts - ts
            if best_dist is None or dist < best_dist:
                best_dist = dist
                base_item = item
        return base_item

    window_min = int(LIVE_CONFIG.get("KOR_DIVERGENCE_WINDOW_MINUTES", 10) or 10)
    base = find_base(window_min)
    if not base:
        log_to_file(
            f"📡 [KOR DIVERGENCE] {now.strftime('%H:%M:%S')} "
            f"데이터 축적 중 ({len(KOR_DIVERGENCE_HISTORY)}회)"
        )
        return False

    k200_10 = pct(k200_price, base.get("k200"))
    lev_10 = pct(lev_price, base.get("lev"))
    inv_10 = pct(inv_price, base.get("inv")) if inv_price > 0 and float(base.get("inv", 0) or 0) > 0 else None
    if k200_10 is None or lev_10 is None:
        return False

    base20 = find_base(20)
    k200_20 = pct(k200_price, base20.get("k200")) if base20 else None
    lev_20 = pct(lev_price, base20.get("lev")) if base20 else None

    fut_min = float(LIVE_CONFIG.get("KOR_DIVERGENCE_FUTURES_MIN_PCT", 0.25) or 0.25)
    etf_min = float(LIVE_CONFIG.get("KOR_DIVERGENCE_ETF_MIN_PCT", 0.05) or 0.05)
    cooldown = int(LIVE_CONFIG.get("KOR_DIVERGENCE_ALERT_COOLDOWN_SEC", 1200) or 1200)
    reset_sec = int(LIVE_CONFIG.get("KOR_DIVERGENCE_RESET_SEC", 600) or 600)

    state = ""
    reason = ""
    if k200_10 >= fut_min and lev_10 <= etf_min:
        state = "FUT_UP_ETF_WEAK"
        reason = "K200 선물 상승 대비 KODEX 레버리지 약세/하락"
    elif k200_10 <= -fut_min and lev_10 >= -etf_min:
        state = "FUT_DOWN_ETF_STRONG"
        reason = "K200 선물 하락 대비 KODEX 레버리지 강세/상승"
    elif inv_10 is not None and k200_10 >= fut_min and inv_10 >= etf_min:
        state = "FUT_UP_INV_UP"
        reason = "K200 선물 상승인데 KODEX 인버스도 상승"
    elif inv_10 is not None and k200_10 <= -fut_min and inv_10 <= -etf_min:
        state = "FUT_DOWN_INV_DOWN"
        reason = "K200 선물 하락인데 KODEX 인버스도 하락"

    # 현재 포지션은 강제 잔고조회를 하지 않고 최근 캐시를 사용한다.
    # KIS 초당 호출 제한 때문에 감시 루프에서 매번 잔고를 직접 조회하지 않는다.
    cached_holdings = (BALANCE_CACHE.get("KOR") or {}).get("holdings") or {}
    lev_qty = float((cached_holdings.get(KOR_LEV) or {}).get("qty", 0) or 0)
    inv_qty = float((cached_holdings.get(KOR_INV) or {}).get("qty", 0) or 0)
    held_lev = lev_qty > 0
    held_inv = inv_qty > 0

    # ----------------------------------------------------------
    # 2차 위험 경고: 1차 괴리가 지속된 뒤 실제 K200 반전과 ETF 확인
    # ----------------------------------------------------------
    active_since = float(LIVE_CONFIG.get("_KOR_DIVERGENCE_ACTIVE_TS", 0.0) or 0.0)
    risk_enabled = bool(LIVE_CONFIG.get("KOR_DIVERGENCE_RISK_ESCALATE_ENABLED", True))
    persist_min = float(LIVE_CONFIG.get("KOR_DIVERGENCE_RISK_PERSIST_MINUTES", 10) or 10)
    reversal_min = float(LIVE_CONFIG.get("KOR_DIVERGENCE_RISK_FUTURES_REVERSAL_MIN_PCT", 0.20) or 0.20)
    etf_confirm_min = float(LIVE_CONFIG.get("KOR_DIVERGENCE_RISK_ETF_CONFIRM_MIN_PCT", 0.15) or 0.15)
    risk_cooldown = int(LIVE_CONFIG.get("KOR_DIVERGENCE_RISK_ALERT_COOLDOWN_SEC", 1200) or 1200)

    persisted = bool(active_since and (now_ts - active_since) >= persist_min * 60.0)
    # 레버리지 보유자: K200 하락 + 레버리지 하락이 함께 확인되면 위험
    lev_risk = bool(
        held_lev
        and k200_10 <= -reversal_min
        and lev_10 <= -etf_confirm_min
    )
    # 인버스 보유자: K200 상승 + 인버스 하락이 함께 확인되면 위험
    inv_risk = bool(
        held_inv
        and k200_10 >= reversal_min
        and inv_10 is not None
        and inv_10 <= -etf_confirm_min
    )

    # 1차 괴리가 활성화되어 있을 때만 2차 승격을 허용한다.
    if (
        risk_enabled
        and KOR_DIVERGENCE_ACTIVE
        and persisted
        and (lev_risk or inv_risk)
        and (now_ts - KOR_DIVERGENCE_RISK_LAST_ALERT_TS >= risk_cooldown)
        and not KOR_DIVERGENCE_RISK_ACTIVE
    ):
        KOR_DIVERGENCE_RISK_LAST_ALERT_TS = now_ts
        KOR_DIVERGENCE_RISK_ACTIVE = True
        LIVE_CONFIG["KOR_DIVERGENCE_RISK_LAST_ALERT_TS"] = now_ts
        LIVE_CONFIG["KOR_DIVERGENCE_RISK_ACTIVE"] = True

        position_lines = []
        if lev_risk:
            position_lines.append("🔴 KODEX 레버리지 보유 → 상승 포지션 위험 확인")
        if inv_risk:
            position_lines.append("🔴 KODEX 인버스 보유 → 하락 포지션 위험 확인")

        risk_msg = (
            "🔴 [KOR 포지션 위험 경고]\n"
            f"⏰ KST {now.strftime('%H:%M:%S')} | 1차 괴리 {int((now_ts - active_since) / 60)}분 지속\n"
            f"• K200 선물 최근 {window_min}분: {k200_10:+.2f}% ({base.get('k200'):.2f} → {k200_price:.2f})\n"
            f"• KODEX 레버리지 최근 {window_min}분: {lev_10:+.2f}% ({base.get('lev'):.2f} → {lev_price:.2f})\n"
        )
        if inv_10 is not None:
            risk_msg += f"• KODEX 인버스 최근 {window_min}분: {inv_10:+.2f}%\n"
        if k200_20 is not None:
            risk_msg += f"• 최근 20분: K200 {k200_20:+.2f}%"
            if lev_20 is not None:
                risk_msg += f" | 레버리지 {lev_20:+.2f}%"
            risk_msg += "\n"
        risk_msg += (
            "• 🔄 1차 괴리 이후 K200 선물 방향 반전 + ETF 반전 확인\n"
            + "\n".join(position_lines)
            + "\n• 판단: 단순 일시 괴리보다 포지션에 불리한 상황으로 승격했습니다.\n"
            "• 행동: 즉시 반전매매하지 말고, 기존 포지션의 청산 여부를 검토하세요.\n"
            "• 자동매매: 이 알림 자체로 주문/전환은 하지 않습니다."
        )
        log_to_all(COL_SUMM, risk_msg)
        send_telegram_message(risk_msg)
        log_to_file(
            f"🔴 [KOR DIVERGENCE RISK] active={KOR_DIVERGENCE_ACTIVE} "
            f"K200_10={k200_10:+.2f}% LEV_10={lev_10:+.2f}% "
            f"INV_10={inv_10 if inv_10 is not None else 'N/A'} "
            f"held_lev={held_lev} held_inv={held_inv}"
        )
        return True

    # ----------------------------------------------------------
    # 정상 정렬: 일정 시간 유지하면 1차/2차 상태 초기화
    # ----------------------------------------------------------
    if not state:
        if KOR_DIVERGENCE_ACTIVE:
            LIVE_CONFIG["_KOR_DIVERGENCE_LAST_ALIGNED_TS"] = now_ts
            if active_since and now_ts - active_since >= reset_sec:
                KOR_DIVERGENCE_ACTIVE = ""
                LIVE_CONFIG["KOR_DIVERGENCE_ACTIVE"] = ""
                KOR_DIVERGENCE_RISK_ACTIVE = False
                LIVE_CONFIG["KOR_DIVERGENCE_RISK_ACTIVE"] = False
                log_to_file("✅ [KOR DIVERGENCE] 정상 방향 정렬 복귀 → 괴리/위험 상태 초기화")
        return False

    # 현재 괴리 상태가 그대로 지속되면 반복 1차 알림 금지
    if state == KOR_DIVERGENCE_ACTIVE:
        return False

    # 다른 괴리 종류로 전환된 경우에도 cooldown은 적용
    if now_ts - KOR_DIVERGENCE_LAST_ALERT_TS < cooldown:
        return False

    # ----------------------------------------------------------
    # 새로운 1차 괴리: 🟡 관찰 알림
    # ----------------------------------------------------------
    KOR_DIVERGENCE_ACTIVE = state
    KOR_DIVERGENCE_LAST_ALERT_TS = now_ts
    LIVE_CONFIG["KOR_DIVERGENCE_ACTIVE"] = state
    LIVE_CONFIG["KOR_DIVERGENCE_LAST_ALERT_TS"] = now_ts
    LIVE_CONFIG["_KOR_DIVERGENCE_ACTIVE_TS"] = now_ts
    KOR_DIVERGENCE_RISK_ACTIVE = False
    LIVE_CONFIG["KOR_DIVERGENCE_RISK_ACTIVE"] = False

    msg = (
        "🟡 [KOR 장중 방향 괴리 — 관찰]\n"
        f"⏰ KST {now.strftime('%H:%M:%S')} | 최근 {window_min}분\n"
        f"• K200 선물: {k200_10:+.2f}% ({base.get('k200'):.2f} → {k200_price:.2f})\n"
        f"• KODEX 레버리지(069500): {lev_10:+.2f}% ({base.get('lev'):.2f} → {lev_price:.2f})\n"
    )
    if inv_10 is not None:
        msg += f"• KODEX 인버스(114800): {inv_10:+.2f}%\n"
    if k200_20 is not None:
        msg += f"• 최근 20분: K200 {k200_20:+.2f}%"
        if lev_20 is not None:
            msg += f" | 레버리지 {lev_20:+.2f}%"
        msg += "\n"
    msg += (
        f"• ⚠️ {reason}\n"
        "• 의미: 장전 예상과 실제 장의 방향이 어긋나는 구간입니다.\n"
        "• 행동: 우선 관찰하고, 신규 진입/방향전환은 서두르지 않습니다.\n"
        "• 다음 단계: 괴리 지속 여부와 K200 선물 방향 반전을 확인합니다.\n"
        "• 자동매매: 이 알림 자체로 주문/전환은 하지 않습니다."
    )

    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)
    log_to_file(
        f"🟡 [KOR DIVERGENCE] state={state} "
        f"K200_10={k200_10:+.2f}% LEV_10={lev_10:+.2f}% "
        f"INV_10={inv_10 if inv_10 is not None else 'N/A'} "
        f"held_lev={held_lev} held_inv={held_inv}"
    )
    return True


def bias_from_daily_closes(closes):
    """5일·20일 수익률/이평 투표 → 상승/하락/중립."""
    if not closes or len(closes) < 6:
        return "중립", "일봉 부족", 0
    last = closes[-1]
    ret5 = (last / closes[-6] - 1.0) * 100.0
    ret20 = (last / closes[-21] - 1.0) * 100.0 if len(closes) >= 21 else None
    sma5 = sum(closes[-5:]) / 5.0
    sma20 = sum(closes[-20:]) / 20.0 if len(closes) >= 20 else None
    up5 = sum(1 for i in range(-5, 0) if closes[i] > closes[i - 1])

    votes = 0
    votes += 1 if ret5 > 0 else (-1 if ret5 < 0 else 0)
    if ret20 is not None:
        votes += 1 if ret20 > 0 else (-1 if ret20 < 0 else 0)
    votes += 1 if last > sma5 else (-1 if last < sma5 else 0)
    if sma20 is not None:
        votes += 1 if sma5 > sma20 else (-1 if sma5 < sma20 else 0)
    votes += 1 if up5 >= 3 else (-1 if up5 <= 2 else 0)

    if votes >= 2:
        bias = "상승"
    elif votes <= -2:
        bias = "하락"
    else:
        bias = "중립"

    parts = [f"5일 {ret5:+.2f}%", f"5일양봉 {up5}/5", f"종가/5이평 {last:.2f}/{sma5:.2f}"]
    if ret20 is not None:
        parts.insert(1, f"20일 {ret20:+.2f}%")
    if sma20 is not None:
        parts.append(f"5이평/20이평 {sma5:.2f}/{sma20:.2f}")
    return bias, " · ".join(parts), votes


def ret_nd(closes, n):
    if not closes or len(closes) < n + 1:
        return None
    return (closes[-1] / closes[-1 - n] - 1.0) * 100.0


def fetch_premarket_news(symbols, max_items=6):
    """Yahoo Finance 검색 API에서 장전 최신 뉴스/실적 관련 헤드라인을 수집한다."""
    import time as _time
    items = []
    seen = set()
    for symbol in symbols:
        try:
            url = "https://query1.finance.yahoo.com/v1/finance/search"
            params = {"q": symbol, "newsCount": 5, "quotesCount": 0, "enableFuzzyQuery": "false"}
            r = requests.get(url, params=params, timeout=5, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                continue
            data = r.json() or {}
            for n in data.get("news", []) or []:
                title = str(n.get("title") or "").strip()
                if not title:
                    continue
                key = title.lower()
                if key in seen:
                    continue
                seen.add(key)
                publisher = str(n.get("publisher") or "").strip()
                pub = n.get("providerPublishTime")
                if pub:
                    try:
                        ts = datetime.fromtimestamp(float(pub), tz=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Seoul"))
                        age_h = (datetime.now(ZoneInfo("Asia/Seoul")) - ts).total_seconds() / 3600.0
                    except Exception:
                        age_h = 999.0
                else:
                    age_h = 999.0
                # 최신 기사와 실적/가이던스 관련 기사를 우선한다.
                low = title.lower()
                earn_kw = ("earnings", "guidance", "forecast", "revenue", "eps", "profit", "outlook",
                           "실적", "가이던스", "매출", "이익", "전망")
                is_earn = any(k in low for k in earn_kw)
                items.append((0 if age_h <= 24 else 1, 0 if is_earn else 1, age_h, symbol, publisher, title))
        except Exception as e:
            log_to_file(f"⚠️ [PREMARKET NEWS] {symbol} 조회 실패: {e}")
        _time.sleep(0.15)

    items.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for _, _, age_h, symbol, publisher, title in items[:max_items]:
        age_txt = f"{age_h:.1f}h" if age_h < 100 else "older"
        source = f"/{publisher}" if publisher else ""
        out.append(f"[{symbol}{source}, {age_txt}] {title[:150]}")
    return " · ".join(out) if out else "최신 뉴스 데이터 없음"

def ask_gemini_premarket(market, name, stat_bias, detail):
    """
    장 시작 직전 최신 세션 우선 가중치 기반 BULLISH/BEARISH 판단.

    핵심 원칙
    - USA: 전일 정규장 등락은 방향 판단에서 제외하고 장전/애프터 최신값 우선.
    - KOR: 전일 미국 정규장 등락은 배경으로만 취급하고,
           애프터/장전 최신값 + KOSPI200 선물을 우선.
    - KOR의 전일 KODEX200 일변화율은 오늘 09:00 방향 판단 근거에서 제외.
    """
    market_type = str(market or "").strip().upper()
    LIVE_CONFIG["PREMARKET_SIGNAL_STRENGTH"] = "WAIT"
    journal_context = get_trade_journal_context(market_type, limit=8)
    key_candidates = _gemini_key_candidates_for_market(market_type)
    if not (GEMINI_ENABLED and key_candidates and _GENAI_OK and genai):
        return "중립", "Gemini 없음"

    system_instruction = (
        "당신은 한국 또는 미국 주식시장 장 시작 직전 방향성을 판단하는 "
        "엄격한 트레이딩 분석 AI다. "

        "목표는 당일 장초반 상승 또는 하락 방향을 판단하는 것이다. "

        "충분한 근거가 있으면 상승 또는 하락을 명확히 선택하고, "
        "상승과 하락 근거가 거의 같거나 데이터가 부족할 때만 중립을 선택한다. "

        "제공된 수치와 뉴스만 사용하며 없는 정보를 추측하지 않는다. "

        "가장 중요한 원칙은 '판단 시점에 가장 가까운 최신 세션의 가격 움직임'이다. "

        "USA 장전에서는 전일 정규장 등락률 자체를 방향 판단에 사용하지 말고, "
        "전일 정규 종가 대비 현재 장전/애프터 움직임과 NQ 선물을 우선한다. "

        "KOR 장전에서는 전일 미국 정규장 등락률과 전일 KODEX200 일등락률을 "
        "오늘 09:00 방향 판단의 직접 근거로 사용하지 않는다. "
        "대신 애프터/장전 최신 움직임과 KOSPI200 선물의 현재 방향을 우선한다. "

        "KOR 장전에서는 KOSPI200 선물이 가장 중요한 핵심 선행지표다. "
        "현재 등락률뿐 아니라 장전 5분·15분·30분·60분 가격 변화가 같은 방향으로 정렬되는지 반드시 확인한다. "
        "KOSPI200 선물 모멘텀이 강하게 한 방향으로 유지되면 다른 해외 보조지표보다 우선해서 판단한다. "
        "다만 K200 선물과 해외 핵심지표가 명확히 충돌하면 STRONG을 남발하지 않고 NORMAL 또는 WAIT로 낮춘다. "

        "KOR 장전에서 '정규 -5%'와 '애프터 +1%'처럼 표시된 경우, "
        "정규 -5%는 과거 배경 정보이고 애프터 +1%가 최신 방향 신호다. "
        "두 값을 평균내거나 합계값으로 다시 판단하지 않는다. "

        "KOR에서 KOSPI200 전일 -3.74%와 같은 값은 이미 끝난 전일 국내장 결과이므로 "
        "오늘 시초 방향을 결정하는 직접 신호로 사용하지 않는다. "

        "USA 장전 최종판단은 다음 핵심 데이터에 집중한다: "
        "NQ 선물 현재 방향, NQ 최근 5/15/30분 변화, SOXX, NVDA, MU, VIX, QQQ, "
        "그리고 SOXL의 최신 장전 가격 변화. "
        "이 핵심 데이터가 다른 보조 데이터보다 우선한다. "
        "NQ의 5/15/30분 변화가 모두 같은 방향으로 유지되고 SOXX/NVDA/MU가 동조하며 VIX가 반대 방향이면 STRONG을 고려한다. "
        "NQ 현재 등락률 하나만으로 STRONG을 판정하지 않는다. "

        "전쟁/지정학 국면에서는 원유·금·국채·VIXY가 같이 오르면 "
        "위험자산에 부정적으로 본다. "
        "10년 금리는 보조 지표다. "

        "MU는 메모리/반도체 대표 종목이므로 최신 장전/애프터 반응을 중요하게 본다. "
        "SOXL은 실제 매매 대상이고 SOXX/SMH는 반도체 섹터 방향 확인용이다. "

        "핵심 지표가 같은 방향이면 그 방향을 우선한다. "
        "지표가 충돌하면 최신 세션 데이터와 높은 가중치 지표를 우선한다. "

        "과거 거래 저널은 보조 참고자료일 뿐이다. "
        "과거 성공률만으로 STRONG을 결정하지 않는다. "
        "현재 최신 시장 데이터와 직접 충돌하는 과거 패턴은 무시한다. "

        "뉴스/실적은 현재 가격이 실제로 어떻게 반응했는지를 함께 판단한다. "
        "이미 가격에 충분히 반영된 과거 뉴스는 과대평가하지 않는다. "

        "JSON만 답한다. keys=bias,strength,comment. "
        "bias는 반드시 상승|하락|중립 중 하나다. "
        "strength는 반드시 STRONG|NORMAL|WAIT 중 하나다. "
        "STRONG은 실제 장전 진입 후보로 사용할 수 있는 등급이다. "
        "STRONG_BULLISH에 해당하는 상승 판단은 NQ 현재 방향과 5/15/30분 변화가 상승으로 정렬되고 SOXX/NVDA/MU가 대체로 상승하며 VIX가 하락할 때만 사용한다. "
        "STRONG_BEARISH는 그 반대 조건에서만 사용한다. "
        "핵심 지표가 충돌하거나 단기 방향이 약해지면 NORMAL 또는 WAIT로 낮춘다. "
        "NORMAL은 방향은 있으나 강도가 보통일 때 사용한다. "
        "WAIT는 방향 근거가 부족하거나 서로 충돌할 때 사용한다. "
        "comment는 핵심 근거를 담은 한글 한 줄이다."
    )

    user_prompt = (
        f"시장={market}\n"
        f"분석대상={name}\n"
        f"판단시점={detail}\n"
        f"기존통계판단={stat_bias}\n\n"
        "아래 데이터는 판단 시점의 최신 시장 데이터다.\n\n"
        "공통 원칙:\n"
        "1) 최신 세션 가격 움직임을 가장 중요하게 본다.\n"
        "2) 과거 정규장 급등락은 배경 정보일 뿐 최신 방향 신호가 아니다.\n"
        "3) 뉴스는 현재 가격 반응과 함께 본다.\n\n"
        "KOR이면 추가 원칙:\n"
        "- 애프터/장전 최신 움직임을 최우선으로 본다.\n"
        "- KOSPI200 선물을 가장 중요한 선행지표로 본다.\n"
        "- KOSPI200 선물 현재값과 5/15/30/60분 변화율을 함께 본다.\n"
        "- KOSPI200 선물의 방향이 강하게 유지되면 보조지표보다 우선한다.\n"
        "- 전일 미국 정규장 등락률은 방향 판단에서 제외한다.\n"
        "- 전일 KODEX200 등락률도 방향 판단에서 제외한다.\n"
        "- '합계' 수익률은 판단 근거로 재계산하지 않는다.\n\n"
        "KOR 장전 판단 우선순위:\n"
        "① KOSPI200 선물 현재 방향 + 최근 5/15/30/60분 변화\n"
        "② 미국 반도체 및 하이닉스/엔비디아/마이크론 동조 여부\n"
        "③ VIXY 등 위험지표\n"
        "KOSPI200 선물의 단기 모멘텀이 여러 구간에서 같은 방향으로 유지되면 그 방향을 가장 우선한다.\n\n"
        "USA이면 추가 원칙:\n"
        "- 장전/애프터 최신 움직임과 NQ 선물을 최우선으로 본다.\n"
        "- 전일 정규장 등락률은 방향 판단에서 제외한다.\n\n"
        "USA 장전 판단 우선순위:\n"
        "① NQ 선물 현재 방향 + 최근 5/15/30분 변화\n"
        "② SOXX\n"
        "③ NVDA + MU\n"
        "④ VIX\n"
        "⑤ QQQ\n"
        "⑥ SOXL 최신 장전 가격 변화\n\n"
        "최근 실제 거래 저널은 과거 참고자료로만 사용한다. "
        "같은 패턴의 과거 승패는 현재 진입을 직접 결정하지 않는다. "
        "현재 시장 데이터가 항상 우선한다.\n"
        f"최근 실제 거래 저널:\n{json.dumps(journal_context, ensure_ascii=False, indent=2, default=str)}\n\n"
         f"최근 장마감 AI 복기:\n{json.dumps(get_ai_trade_review_context(market_type, limit=2), ensure_ascii=False, indent=2, default=str)}\n\n"
        "중립은 데이터가 부족하거나 최신 데이터 기준 상승·하락 근거가 "
        "실질적으로 비슷할 때만 사용한다.\n"
        "내부 계산과정은 출력하지 말고 최종 JSON만 출력한다."
    )

    last_error = None
    tried = []

    # 모델 fallback과 Key fallback을 분리한다.
    # 3.7 FREE → 3.5 FREE → 3.7 PAYED → 3.5 PAYED 순서.
    for model_name in GEMINI_MODEL_FALLBACKS:
        for key_label, api_key in key_candidates:
            tried.append(f"{key_label}/{model_name}")
            try:
                client = genai.Client(api_key=api_key)
                log_to_file(
                    f"🧠 [GEMINI 장전] {market} 호출 시도 "
                    f"KEY={key_label} MODEL={model_name}"
                )

                # 장전 Gemini는 PREMARKET 카운터만 증가시킨다.
                # AI BRAIN용 market_type 변수를 여기서 사용하면 안 된다.
                gemini_call_no = _gemini_call_counter(
                    "PREMARKET", market
                )
                log_to_file(
                    f"📞 [GEMINI CALL #{gemini_call_no}] PREMARKET "
                    f"{market} | KEY={key_label} | MODEL={model_name}"
                )

                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        max_output_tokens=2048,
                        response_mime_type="application/json",
                    ),
                )

                raw = getattr(response, "text", "") or ""
                log_to_file(
                    f"🧾 [GEMINI 장전] {market} KEY={key_label} "
                    f"MODEL={model_name} RAW={raw[:300]}"
                )

                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as je:
                    m = re.search(r'"bias"\s*:\s*"(상승|하락|중립)"', raw)
                    if m:
                        bias = m.group(1)
                        log_to_file(
                            f"⚠️ [GEMINI 장전] {market} JSON 일부 손상 "
                            f"→ bias 복구={bias} | KEY={key_label} "
                            f"MODEL={model_name}: {je}"
                        )
                        return bias, "AI 응답 JSON 일부 손상(방향 복구)"
                    raise

                bias = str(data.get("bias") or "중립").strip()
                if bias not in ("상승", "하락", "중립"):
                    bias = "중립"

                strength = str(data.get("strength") or "").strip().upper()
                if strength not in ("STRONG", "NORMAL", "WAIT"):
                    strength = "WAIT" if bias == "중립" else "NORMAL"
                LIVE_CONFIG["PREMARKET_SIGNAL_STRENGTH"] = strength

                comment = str(data.get("comment") or "").strip()[:120]
                if not comment:
                    comment = "코멘트 없음"

                return bias, comment

            except Exception as e:
                last_error = e
                log_to_file(
                    f"⚠️ [GEMINI 장전] {market} 실패 "
                    f"KEY={key_label} MODEL={model_name}: "
                    f"{type(e).__name__}: {e}"
                )
                continue

    log_to_file(
        f"❌ [GEMINI 장전] {market} 모든 모델 호출 실패 | "
        f"시도={','.join(tried)} | 마지막오류={last_error}"
    )
    return "중립", "호출 실패"


# ==============================================================================
# 12-1. AI BRAIN V2 — Quant 후보 + 진입품질 + 외부지표 + AI 최종판정
# ==============================================================================
# Quant = 기술적 후보 방향
# Quality = 가격/MA20/SuperTrend/RSI2/NQ/SOXX/NVDA/MU 진입 품질
# AI = 시장 맥락/리스크/반전 판단
# Final = 실제 신규진입 방향 또는 WAIT
# AI 실패 시 기존 Quant fallback을 유지한다.
# ==============================================================================

AI_BRAIN_VERSION = "9.21.20-GEMINI-FINAL-SWITCH"


def _ai_norm_direction(value):
    value = str(value or "").strip().upper()
    if value in ("BULLISH", "BULL", "상승", "매수"):
        return "BULLISH"
    if value in ("BEARISH", "BEAR", "하락", "매도"):
        return "BEARISH"
    return "NEUTRAL"

def _set_ai_final_direction(direction):
    """Gemini 최종 판단을 표시용 AI 상태값에 동시에 기록한다."""
    d = _ai_norm_direction(direction)
    LIVE_CONFIG["AI_TREND_DIRECTION"] = d
    LIVE_CONFIG["AI_FINAL_DIRECTION"] = d
    return d



def _ai_norm_risk(value):
    value = str(value or "").strip().upper()
    if value in ("LOW", "낮음"):
        return "LOW"
    if value in ("HIGH", "높음", "위험"):
        return "HIGH"
    return "MEDIUM"


def _ai_norm_regime(value):
    value = str(value or "").strip().upper()
    allowed = {
        "TRENDING_UP", "TRENDING_DOWN", "SIDEWAYS",
        "BREAKOUT", "BREAKDOWN", "REVERSAL", "PANIC", "EVENT_RISK"
    }
    return value if value in allowed else "SIDEWAYS"


def _ai_default_result(quant_direction="NEUTRAL", reason="AI 미실행"):
    return {
        "valid": False,
        "direction": _ai_norm_direction(quant_direction),
        "confidence": 0,
        "risk": "MEDIUM",
        "regime": "SIDEWAYS",
        "quant_agreement": False,
        "event_risk": False,
        "reason": reason,
        "raw": "",
        "partial_json": False,
        "version": AI_BRAIN_VERSION,
    }


def _ai_extract_json(raw):
    """Gemini JSON을 정상/부분 응답 모두에서 최대한 안전하게 복구한다."""
    if not raw:
        return None

    text = str(raw).strip()
    text = re.sub(r'^\s*```json\s*', '', text, flags=re.IGNORECASE)
    text = re.sub(r'```\s*$', '', text).strip()

    # 1) 정상 JSON
    try:
        return json.loads(text)
    except Exception:
        pass

    # 2) 설명이 앞/뒤에 붙은 JSON
    start = text.find('{')
    end = text.rfind('}')
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass

    # 3) JSON이 잘려도 핵심 필드를 개별 복구한다.
    def _field(patterns, default=None):
        for pattern in patterns:
            m = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
            if m:
                return m.group(1).strip()
        return default

    direction = _field([
        r'["\']direction["\']\s*:\s*["\'](BULLISH|BEARISH|NEUTRAL)["\']',
        r'["\']bias["\']\s*:\s*["\'](BULLISH|BEARISH|NEUTRAL)["\']',
        r'["\']방향["\']\s*:\s*["\'](상승|하락|중립)["\']',
    ])
    action = _field([
        r'["\']action["\']\s*:\s*["\'](ENTRY|WAIT|REVERSE|EXIT|BUY|SELL|HOLD)["\']',
        r'["\']매매["\']\s*:\s*["\'](ENTRY|WAIT|REVERSE|EXIT|BUY|SELL|HOLD|진입|대기|청산)["\']',
    ])
    confidence_raw = _field([
        r'["\']confidence["\']\s*:\s*(-?\d+(?:\.\d+)?)',
        r'["\']신뢰도["\']\s*:\s*(-?\d+(?:\.\d+)?)',
    ])
    risk = _field([
        r'["\']risk["\']\s*:\s*["\'](LOW|MEDIUM|HIGH|낮음|보통|높음)["\']',
        r'["\']위험도["\']\s*:\s*["\'](LOW|MEDIUM|HIGH|낮음|보통|높음)["\']',
    ])
    regime = _field([r'["\']regime["\']\s*:\s*["\']([A-Za-z_]+)["\']'])
    event_raw = _field([r'["\']event_risk["\']\s*:\s*(true|false)'])
    reason = _field([r'["\']reason["\']\s*:\s*["\']([^"\']{1,300})'])

    if direction or action or confidence_raw or risk or regime or reason:
        return {
            'direction': direction,
            'action': action,
            'confidence': confidence_raw,
            'risk': risk,
            'regime': regime,
            'event_risk': event_raw.lower() == 'true' if event_raw is not None else False,
            'reason': reason or 'AI JSON 일부 손상 → 핵심 필드 복구',
            '_partial_json': True,
        }
    return None
def _ai_num(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def _ai_norm_action(value):
    value = str(value or "").strip().upper()
    mapping = {
        "ENTRY": "ENTRY",
        "BUY": "ENTRY",
        "진입": "ENTRY",
        "WAIT": "WAIT",
        "HOLD": "WAIT",
        "관망": "WAIT",
        "보류": "WAIT",
        "REVERSE": "REVERSE",
        "FLIP": "REVERSE",
        "반전": "REVERSE",
        "EXIT": "EXIT",
        "SELL": "EXIT",
        "청산": "EXIT",
    }
    return mapping.get(value, "WAIT")


def _ai_context_cache_get(symbol, ttl_sec=60.0):
    """Yahoo 기반 보조시장 현재 등락률을 60초 캐시로 가져온다."""
    symbol = str(symbol or "").strip()
    if not symbol:
        return None

    now_ts = time.time()
    cache = LIVE_CONFIG.get(f"_AI_CTX_{symbol}")
    if isinstance(cache, dict):
        try:
            if now_ts - float(cache.get("ts", 0) or 0) < ttl_sec:
                return cache
        except Exception:
            pass

    try:
        # AI 호출 직전의 현재값만 빠르게 확보한다.
        # 기존 premarket 함수는 8초 timeout이어서 4종목 조회 시 데이터 루프가
        # 오래 막힐 수 있으므로, AI context 전용 3초 조회를 사용한다.
        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(symbol, safe="")
        )
        res = requests.get(
            url,
            params={
                "interval": "1m",
                "range": "1d",
                "includePrePost": "true",
            },
            timeout=3,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if res.status_code != 200:
            return None

        chart = (res.json().get("chart") or {}).get("result") or []
        if not chart:
            return None
        obj = chart[0] or {}
        meta = obj.get("meta") or {}
        timestamps = obj.get("timestamp") or []
        quotes = (obj.get("indicators") or {}).get("quote") or []
        closes = (quotes[0] or {}).get("close") or [] if quotes else []

        valid = []
        for ts, px in zip(timestamps, closes):
            if px is None:
                continue
            try:
                px = float(px)
            except Exception:
                continue
            if px > 0:
                valid.append((int(ts), px))
        if not valid:
            return None

        yahoo_ts, latest = valid[-1]
        reference = meta.get("chartPreviousClose") or meta.get("previousClose")
        try:
            reference = float(reference)
        except Exception:
            reference = None
        if reference is None or reference <= 0:
            return None
        pct = (latest / reference - 1.0) * 100.0

        data = {
            "latest_price": float(latest),
            "reference_price": float(reference),
            "pct": float(pct),
            "source_ts": int(yahoo_ts),
            "ts": now_ts,
        }
        LIVE_CONFIG[f"_AI_CTX_{symbol}"] = data
        return data
    except Exception as e:
        log_to_file(f"⚠️ [AI CTX] {symbol} 조회 실패: {type(e).__name__}: {e}")
        return None


def _ai_external_context(market_type):
    market_type = str(market_type or "USA").upper()
    symbols = (
        ["NQ=F", "SOXX", "NVDA", "MU", "QQQ", "VIXY"]
        if market_type == "USA"
        else ["SOXX", "NVDA", "MU", "VIXY", "TLT", "EWY"]
    )

    out = {}
    for symbol in symbols:
        item = _ai_context_cache_get(symbol, ttl_sec=60.0)
        if item is not None:
            out[symbol] = {
                "pct": item.get("pct"),
                "source": "YAHOO_1M_CURRENT",
            }
    return out


def calculate_entry_quality(snapshot, candidate_direction, market_type):
    """
    0~100의 '진입 품질'을 계산한다.
    방향 예측 자체보다 '지금 이 순간 들어갈 만한가'를 평가한다.
    """
    direction = _ai_norm_direction(candidate_direction)
    market_type = str(market_type or "USA").upper()
    if direction not in ("BULLISH", "BEARISH"):
        return {
            "score": 0.0,
            "grade": "WAIT",
            "external_agree": 0,
            "external_total": 0,
            "hard_block": False,
            "reasons": ["후보 방향 없음"],
        }

    score = 50.0
    reasons = []

    price = _ai_num(snapshot.get("price"), np.nan)
    ma20 = _ai_num(snapshot.get("ma20"), np.nan)
    st = _ai_num(snapshot.get("supertrend_value"), np.nan)
    st_gap_pct = np.nan
    ma20_gap_pct = _ai_num(snapshot.get("price_vs_ma20_pct"), np.nan)
    if np.isfinite(price) and np.isfinite(st) and price != 0:
        st_gap_pct = (price / st - 1.0) * 100.0

    rsi = _ai_num(snapshot.get("rsi2"), np.nan)
    change_1m = _ai_num(snapshot.get("change_1m_pct"), np.nan)
    change_5m = _ai_num(snapshot.get("change_5m_pct"), np.nan)

    if direction == "BULLISH":
        # 추세 정렬
        if np.isfinite(ma20_gap_pct):
            if ma20_gap_pct >= 0.50:
                score += 15
            elif ma20_gap_pct >= 0.10:
                score += 8
            elif ma20_gap_pct < -0.10:
                score -= 18
                reasons.append("가격이 MA20 아래")

        if np.isfinite(st_gap_pct):
            min_gap = float(LIVE_CONFIG.get(
                "AI_ENTRY_ST_GAP_MIN_PCT_USA" if market_type == "USA" else "AI_ENTRY_ST_GAP_MIN_PCT_KOR",
                0.30 if market_type == "USA" else 0.10,
            ) or 0.30)
            if st_gap_pct >= max(min_gap * 1.5, min_gap + 0.25):
                score += 15
            elif st_gap_pct >= min_gap:
                score += 8
            elif st_gap_pct > 0:
                score -= 7
                reasons.append("ST 이격이 약함")
            else:
                score -= 18
                reasons.append("가격이 ST 아래")

        # RSI timing: KOR/USA 공통 과매수 추격 방지
        if np.isfinite(rsi):
            hi = float(LIVE_CONFIG.get(
                "AI_ENTRY_RSI_HIGH_USA" if market_type == "USA" else "AI_ENTRY_RSI_HIGH_KOR",
                90.0,
            ) or 90.0)
            lo = float(LIVE_CONFIG.get(
                "AI_ENTRY_RSI_LOW_USA" if market_type == "USA" else "AI_ENTRY_RSI_LOW_KOR",
                10.0,
            ) or 10.0)
            mid_hi = 80.0 if market_type == "USA" else 85.0
            if rsi >= hi:
                score -= 22
                reasons.append(f"RSI2 과매수 {rsi:.1f}")
            elif rsi >= mid_hi:
                score -= 8
                reasons.append(f"RSI2 고점권 {rsi:.1f}")
            elif rsi <= lo:
                score += 2

    else:
        if np.isfinite(ma20_gap_pct):
            if ma20_gap_pct <= -0.50:
                score += 15
            elif ma20_gap_pct <= -0.10:
                score += 8
            elif ma20_gap_pct > 0.10:
                score -= 18
                reasons.append("가격이 MA20 위")

        if np.isfinite(st_gap_pct):
            min_gap = float(LIVE_CONFIG.get(
                "AI_ENTRY_ST_GAP_MIN_PCT_USA" if market_type == "USA" else "AI_ENTRY_ST_GAP_MIN_PCT_KOR",
                0.30 if market_type == "USA" else 0.10,
            ) or 0.30)
            if st_gap_pct <= -max(min_gap * 1.5, min_gap + 0.25):
                score += 15
            elif st_gap_pct <= -min_gap:
                score += 8
            elif st_gap_pct < 0:
                score -= 7
                reasons.append("ST 이격이 약함")
            else:
                score -= 18
                reasons.append("가격이 ST 위")

        if np.isfinite(rsi):
            hi = float(LIVE_CONFIG.get(
                "AI_ENTRY_RSI_HIGH_USA" if market_type == "USA" else "AI_ENTRY_RSI_HIGH_KOR",
                90.0,
            ) or 90.0)
            lo = float(LIVE_CONFIG.get(
                "AI_ENTRY_RSI_LOW_USA" if market_type == "USA" else "AI_ENTRY_RSI_LOW_KOR",
                10.0,
            ) or 10.0)
            mid_lo = 20.0 if market_type == "USA" else 15.0
            if rsi <= lo:
                score -= 22
                reasons.append(f"RSI2 과매도 {rsi:.1f}")
            elif rsi <= mid_lo:
                score -= 8
                reasons.append(f"RSI2 저점권 {rsi:.1f}")
            elif rsi >= hi:
                score += 2

    # 단기 momentum
    if np.isfinite(change_1m):
        aligned_1m = change_1m if direction == "BULLISH" else -change_1m
        score += max(-6.0, min(6.0, aligned_1m * 3.0))
    if np.isfinite(change_5m):
        aligned_5m = change_5m if direction == "BULLISH" else -change_5m
        score += max(-8.0, min(8.0, aligned_5m * 2.0))

    atr_ratio = _ai_num(snapshot.get("atr_ratio"), np.nan)
    if np.isfinite(atr_ratio):
        if atr_ratio >= 1.60:
            score -= 5
            reasons.append(f"ATR 변동성 높음 {atr_ratio:.2f}x")
        elif atr_ratio <= 0.65:
            score -= 4
            reasons.append(f"ATR 변동성 낮음 {atr_ratio:.2f}x")

    external = snapshot.get("external_context") or {}
    external_agree = 0
    external_total = 0
    positive = 0
    negative = 0
    core_symbols = ["NQ=F", "SOXX", "NVDA", "MU"] if market_type == "USA" else ["SOXX", "NVDA", "MU", "EWY"]
    for symbol in core_symbols:
        item = external.get(symbol)
        if not isinstance(item, dict):
            continue
        pct = _ai_num(item.get("pct"), np.nan)
        if not np.isfinite(pct):
            continue
        external_total += 1
        aligned = pct if direction == "BULLISH" else -pct
        if aligned > 0.05:
            external_agree += 1
            positive += 1
            score += 7
        elif aligned < -0.05:
            negative += 1
            score -= 7

    need_agree = int(LIVE_CONFIG.get("AI_ENTRY_EXTERNAL_MIN_AGREE", 2) or 2)
    if external_total >= need_agree and external_agree >= need_agree:
        score += 5
        reasons.append(f"외부지표 {external_agree}/{external_total} 동조")
    elif external_total >= need_agree and (external_agree <= 1 and negative >= 2):
        score -= 10
        reasons.append(f"외부지표 반대 {negative}/{external_total}")

    score = max(0.0, min(100.0, score))
    hard_block = False
    # 매우 극단적인 역정렬만 즉시 차단한다.
    if np.isfinite(ma20_gap_pct):
        if direction == "BULLISH" and ma20_gap_pct <= -0.30:
            hard_block = True
        if direction == "BEARISH" and ma20_gap_pct >= 0.30:
            hard_block = True
    if np.isfinite(st_gap_pct):
        if direction == "BULLISH" and st_gap_pct <= -0.10:
            hard_block = True
        if direction == "BEARISH" and st_gap_pct >= 0.10:
            hard_block = True

    if hard_block:
        reasons.append("추세 정렬 하드블록")

    if score >= 65:
        grade = "STRONG"
    elif score >= 50:
        grade = "OK"
    elif score >= 40:
        grade = "WEAK"
    else:
        grade = "WAIT"

    return {
        "score": round(float(score), 1),
        "grade": grade,
        "external_agree": external_agree,
        "external_total": external_total,
        "hard_block": hard_block,
        "reasons": reasons[:8],
    }


def build_ai_market_snapshot(df, market_type, quant_result):
    """실시간 분봉 + 현재 외부지표 + 진입품질을 AI 입력으로 구성한다."""
    market_type = str(market_type or LIVE_CONFIG.get("CURRENT_MODE", "KOR")).upper()
    quant_result = quant_result if isinstance(quant_result, dict) else {}

    snapshot = {
        "market_type": market_type,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "quant_direction": _ai_norm_direction(
            quant_result.get("TREND_DIRECTION", quant_result.get("direction", "NEUTRAL"))
        ),
        "quant_reason": str(quant_result.get("REASON", ""))[:300],
        "quant_state": str(quant_result.get("MARKET_STATE", ""))[:100],
    }

    try:
        if df is not None and not df.empty:
            work = drop_forming_bar(df.copy())
            if work is None or work.empty:
                work = df.copy()
            price_col = next((c for c in ("stck_prpr", "close") if c in work.columns), None)
            if price_col:
                closes = pd.to_numeric(work[price_col], errors="coerce").dropna()
                if len(closes) >= 2:
                    current = float(closes.iloc[-1])
                    snapshot["price"] = current
                    snapshot["change_1m_pct"] = (current / float(closes.iloc[-2]) - 1.0) * 100.0
                if len(closes) >= 6:
                    snapshot["change_5m_pct"] = (float(closes.iloc[-1]) / float(closes.iloc[-6]) - 1.0) * 100.0
                if len(closes) >= 16:
                    snapshot["change_15m_pct"] = (float(closes.iloc[-1]) / float(closes.iloc[-16]) - 1.0) * 100.0
                if len(closes) >= 20:
                    current = float(closes.iloc[-1])
                    ma20 = float(closes.iloc[-20:].mean())
                    snapshot["ma20"] = ma20
                    snapshot["price_vs_ma20_pct"] = (current / ma20 - 1.0) * 100.0 if ma20 else 0.0
    except Exception as e:
        log_to_file(f"⚠️ [AI BRAIN] 분봉 snapshot 생성 실패: {e}")

    snapshot["supertrend_direction"] = str(LIVE_CONFIG.get("SUPER_TREND_DIR", ""))
    snapshot["supertrend_value"] = _ai_num(LIVE_CONFIG.get("SUPER_TREND_VALUE", 0))
    snapshot["trend_direction"] = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL"))
    if market_type == "KOR":
        snapshot["rsi2"] = LIVE_CONFIG.get("RSI2_VALUE_KOR")
        snapshot["rsi2_prev"] = LIVE_CONFIG.get("RSI2_PREV_KOR")
    else:
        snapshot["rsi2"] = LIVE_CONFIG.get("USA_RSI2_VALUE", LIVE_CONFIG.get("RSI2_VALUE_USA"))
        snapshot["rsi2_prev"] = LIVE_CONFIG.get("USA_RSI2_PREV")
    snapshot["atr_ratio"] = _ai_num(LIVE_CONFIG.get("SUPER_TREND_ATR_RATIO", 1.0), 1.0)

    # 과거 장전 캐시가 아니라 현재 1분 외부데이터를 사용한다.
    if market_type in ("KOR", "USA"):
        snapshot["external_context"] = _ai_external_context(market_type)
    else:
        snapshot["external_context"] = {}

    # 과거 실제 체결 결과를 AI가 참고할 수 있도록 최근 저널을 함께 제공한다.
    snapshot["trade_journal"] = get_trade_journal_context(market_type, limit=8)
    snapshot["trade_review"] = get_ai_trade_review_context(market_type, limit=2)
    log_ai_review_input_trace(market_type, snapshot)

    candidate = snapshot["quant_direction"]
    quality = calculate_entry_quality(snapshot, candidate, market_type)
    snapshot["entry_quality"] = quality

    log_to_file(
        f"📐 [ENTRY QUALITY] {market_type} candidate={candidate} "
        f"score={quality.get('score', 0):.1f} "
        f"grade={quality.get('grade', 'WAIT')} "
        f"external={quality.get('external_agree', 0)}/{quality.get('external_total', 0)} "
        f"reason={' / '.join(quality.get('reasons', [])[:3]) or '정렬 양호'}"
    )

    # 실제 마지막 매매/반전 이후 경과시간도 AI가 참고한다.
    last_switch = float(LIVE_CONFIG.get("LAST_AI_SWITCH_TS", 0.0) or 0.0)
    snapshot["seconds_since_last_switch"] = (
        max(0.0, time.time() - last_switch) if last_switch > 0 else None
    )

    return snapshot

def build_ai_brain_prompt(snapshot):
    return f"""당신은 WaveEngine 자동매매의 '최종 진입 판단 AI'다.

핵심 목표:
- 단순히 Quant 방향을 맞히는 것이 아니라, 손실이 큰 진입을 줄인다.
- 특히 KOR/USA 레버리지-인버스의 잦은 스위칭, 추격매수/추격매도, RSI 극단구간 진입을 피한다.
- Quant가 후보 방향을 만들고, 당신은 현재 진입 품질과 외부시장 동조 여부를 검증한다.

반드시 다음을 지킨다.
1. 제공된 숫자만 사용한다. 없는 값은 추측하지 않는다.
2. 가격/MA20/SuperTrend 방향이 후보와 반대면 신규 진입을 쉽게 승인하지 않는다.
3. RSI2가 극단값이면 '추세 방향'과 '지금 진입 타이밍'을 구분한다.
4. NQ=F, SOXX, NVDA, MU 등 외부지표가 후보 방향과 다수 불일치하면 WAIT를 우선한다.
5. Quant와 AI가 반대라면 단순 반대 예측이 아니라 '실제 추세 전환 근거'가 있는 경우에만 REVERSE를 선택한다.
6. AI confidence는 0~100 정수이며, 근거가 약하면 낮게 준다.
7. risk=HIGH는 신규 진입에 불리한 이유가 실제로 있을 때만 사용한다.
8. 과거 trade_journal은 보조 참고자료일 뿐이며 미래 결과를 보장하지 않는다. 현재 시장 데이터와 실제 체결 기록을 우선한다.
9. 과거 거래에서 같은 패턴이 반복되었는지 확인하되, 과거 승패만으로 현재 ENTRY를 결정하지 않는다.
10. FINAL 판단은 다음 action 중 하나다: ENTRY / WAIT / REVERSE / EXIT.
11. 데이터가 부족하면 WAIT를 사용한다.
12. 반드시 JSON 하나만 출력한다.

현재 입력:
{json.dumps(snapshot, ensure_ascii=False, indent=2, default=str)}

trade_journal 해석:
- 최근 실제 완료거래의 승패와 손익은 과거 참고자료다.
- 현재 시장 데이터와 충돌하면 현재 데이터를 우선한다.
- journal의 PNL_UNAVAILABLE/EXIT_ONLY는 성과 통계에 포함하지 않는다.
- 최근 trade_review는 이전 장의 사후평가 요약이며 현재 시장 데이터보다 우선하지 않는다.

JSON 형식:
{{
  "direction": "BULLISH|BEARISH|NEUTRAL",
  "action": "ENTRY|WAIT|REVERSE|EXIT",
  "confidence": 0,
  "risk": "LOW|MEDIUM|HIGH",
  "regime": "TRENDING_UP|TRENDING_DOWN|SIDEWAYS|BREAKOUT|BREAKDOWN|REVERSAL|PANIC|EVENT_RISK",
  "quant_agreement": true,
  "event_risk": false,
  "reason": "핵심 근거 한 줄"
}}
"""

def _gemini_call_counter(kind, market_type):
    """Gemini 실제 API 요청 횟수를 누적하고 현재 번호를 반환한다."""
    try:
        kind = str(kind or "OTHER").strip().upper()
        market_type = str(market_type or "UNKNOWN").strip().upper()

        total = int(LIVE_CONFIG.get("GEMINI_CALL_TOTAL", 0) or 0) + 1
        LIVE_CONFIG["GEMINI_CALL_TOTAL"] = total

        if kind == "AI_BRAIN":
            key = "GEMINI_CALL_AI_BRAIN"
        elif kind == "PREMARKET":
            key = "GEMINI_CALL_PREMARKET"
        elif kind == "POST_REVIEW":
            key = "GEMINI_CALL_POST_REVIEW"
        else:
            key = None

        if key:
            LIVE_CONFIG[key] = int(LIVE_CONFIG.get(key, 0) or 0) + 1

        if market_type in ("KOR", "USA"):
            mkey = f"GEMINI_CALL_{market_type}"
            LIVE_CONFIG[mkey] = int(LIVE_CONFIG.get(mkey, 0) or 0) + 1

        log_to_file(
            f"🔢 [GEMINI COUNT] TOTAL={total} | "
            f"{kind}={LIVE_CONFIG.get(key, 0) if key else '-'} | "
            f"{market_type}={LIVE_CONFIG.get(f'GEMINI_CALL_{market_type}', 0) if market_type in ('KOR','USA') else '-'}"
        )
        return total
    except Exception as e:
        log_to_file(f"⚠️ [GEMINI COUNT] 카운터 오류: {e}")
        return 0


def get_gemini_call_count_text():
    """현재 Gemini 호출 누적 횟수를 사람이 읽기 쉽게 반환한다."""
    try:
        return (
            f"TOTAL={int(LIVE_CONFIG.get('GEMINI_CALL_TOTAL', 0) or 0)} "
            f"AI={int(LIVE_CONFIG.get('GEMINI_CALL_AI_BRAIN', 0) or 0)} "
            f"PRE={int(LIVE_CONFIG.get('GEMINI_CALL_PREMARKET', 0) or 0)} "
            f"KOR={int(LIVE_CONFIG.get('GEMINI_CALL_KOR', 0) or 0)} "
            f"USA={int(LIVE_CONFIG.get('GEMINI_CALL_USA', 0) or 0)}"
        )
    except Exception:
        return "TOTAL=0 AI=0 PRE=0 KOR=0 USA=0"


def call_ai_brain_gemini(prompt, market_type):
    """시장별 무료 Gemini + 유료 fallback 구조로 호출한다."""

    market_type = str(market_type or "").strip().upper()
    key_candidates = _gemini_key_candidates_for_market(market_type)

    if not (
        GEMINI_ENABLED
        and key_candidates
        and _GENAI_OK
        and genai
    ):
        return None

    system_instruction = (
        "당신은 자동매매 시스템의 엄격한 시장 감독 AI다. "
        "제공된 숫자와 데이터만 사용하고 없는 정보를 추측하지 않는다. "
        "신규 진입 위험을 찾는 것이 중요하다. "
        "반드시 유효한 JSON만 출력한다."
    )

    last_error = None

    # 모델 fallback과 Key fallback을 분리한다.
    # 3.7 FREE → 3.5 FREE → 3.7 PAYED → 3.5 PAYED 순서.
    for model_name in GEMINI_MODEL_FALLBACKS:
        for key_label, api_key in key_candidates:
            try:
                log_to_file(
                    f"🧠 [AI BRAIN {AI_BRAIN_VERSION}] "
                    f"{market_type} 호출 KEY={key_label} MODEL={model_name}"
                )

                client = genai.Client(api_key=api_key)

                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        max_output_tokens=2048,
                        response_mime_type="application/json",
                    ),
                )

                raw = getattr(response, "text", "") or ""

                # Gemini가 JSON을 생성하다 중간에서 멈추는 경우가 있어
                # finish_reason을 함께 기록한다.
                try:
                    candidates = getattr(response, "candidates", None) or []
                    finish_reason = (
                        getattr(candidates[0], "finish_reason", None)
                        if candidates
                        else None
                    )
                except Exception:
                    finish_reason = None

                log_to_file(
                    f"🧾 [AI BRAIN] {market_type} RAW={raw[:500]} "
                    f"| FINISH={finish_reason}"
                )

                parsed = _ai_extract_json(raw)

                if isinstance(parsed, dict) and not parsed.get("_partial_json"):
                    parsed["_raw"] = raw
                    return parsed

                # ------------------------------------------------------
                # 9.21.12: 부분 JSON이면 '짧은 응답 재시도'를 1회 한다.
                #
                # 기존에는 잘린 JSON을 그대로 복구해서 끝냈기 때문에
                # direction/confidence/risk는 살지만 reason이 잘린 상태가
                # 반복되었다. 이번에는 Gemini에게 7개 필드만 아주 짧게
                # 다시 요청하고, 성공하면 완전한 JSON을 사용한다.
                # ------------------------------------------------------
                partial = parsed if isinstance(parsed, dict) else None

                compact_prompt = (
                    "다음 시장 판단을 반드시 완전한 JSON 하나로만 다시 출력하라. "
                    "설명, 마크다운, 줄바꿈 설명 금지. "
                    "reason은 40자 이내 한 문장으로 매우 짧게 작성하라. "
                    "반드시 모든 필드를 닫아라. "
                    "direction은 BULLISH/BEARISH/NEUTRAL 중 하나, "
                    "action은 ENTRY/WAIT/REVERSE/EXIT 중 하나, "
                    "confidence는 0~100 정수, "
                    "risk는 LOW/MEDIUM/HIGH, "
                    "regime은 TRENDING_UP/TRENDING_DOWN/SIDEWAYS/BREAKOUT/"
                    "BREAKDOWN/REVERSAL/PANIC/EVENT_RISK 중 하나, "
                    "quant_agreement와 event_risk는 true/false다.\n\n"
                    + "원래 판단 데이터:\n"
                    + prompt[:12000]
                )

                try:
                    retry_response = client.models.generate_content(
                        model=model_name,
                        contents=compact_prompt,
                        config=genai_types.GenerateContentConfig(
                            system_instruction=(
                                "유효한 JSON만 출력한다. "
                                "reason은 반드시 40자 이내로 한다. "
                                "JSON을 절대로 중간에 끊지 않는다."
                            ),
                            max_output_tokens=512,
                            response_mime_type="application/json",
                        ),
                    )
                    retry_raw = getattr(retry_response, "text", "") or ""
                    retry_parsed = _ai_extract_json(retry_raw)

                    log_to_file(
                        f"🔁 [AI BRAIN RETRY] {market_type} "
                        f"RAW={retry_raw[:500]}"
                    )

                    if isinstance(retry_parsed, dict) and not retry_parsed.get(
                        "_partial_json"
                    ):
                        retry_parsed["_raw"] = retry_raw
                        retry_parsed["_retry"] = True
                        return retry_parsed

                    # 재시도도 잘렸다면 최초 partial을 사용한다.
                    if partial is None and isinstance(retry_parsed, dict):
                        retry_parsed["_raw"] = retry_raw
                        retry_parsed["_partial_json"] = True
                        retry_parsed["_retry"] = True
                        return retry_parsed

                except Exception as retry_e:
                    log_to_file(
                        f"⚠️ [AI BRAIN RETRY] {market_type} 실패: "
                        f"{type(retry_e).__name__}: {retry_e}"
                    )

                if isinstance(partial, dict):
                    partial["_raw"] = raw
                    partial["_partial_json"] = True
                    return partial


            except Exception as e:
                last_error = e
                log_to_file(
                    f"⚠️ [AI BRAIN] {market_type} 실패 "
                    f"KEY={key_label} MODEL={model_name}: "
                    f"{type(e).__name__}: {e}"
                )

    log_to_file(
        f"❌ [AI BRAIN] {market_type} 전체 호출 실패: {last_error}"
    )

    return None


def ai_market_analysis(market_type, quant_result, market_data):
    """Gemini 결과를 단일 정규화 객체로 만들어 이후 모든 단계가 동일 객체를 사용한다."""
    quant_direction = _ai_norm_direction(
        quant_result.get("TREND_DIRECTION", "NEUTRAL") if isinstance(quant_result, dict) else "NEUTRAL"
    )

    result = _ai_default_result(quant_direction, "AI 분석 미실행")

    if not LIVE_CONFIG.get("AI_BRAIN_ENABLED", True):
        result["reason"] = "AI BRAIN OFF"
        return result

    snapshot = market_data if isinstance(market_data, dict) else {}

    try:
        parsed = call_ai_brain_gemini(build_ai_brain_prompt(snapshot), market_type)
        if not isinstance(parsed, dict):
            result["reason"] = "Gemini 호출 실패"
            return result

        direction = _ai_norm_direction(parsed.get("direction"))
        action = _ai_norm_action(parsed.get("action"))
        risk = _ai_norm_risk(parsed.get("risk"))
        regime = _ai_norm_regime(parsed.get("regime"))

        try:
            confidence = int(float(parsed.get("confidence", 0)))
        except Exception:
            confidence = 0
        confidence = max(0, min(100, confidence))

        quality = snapshot.get("entry_quality") or {}
        quality_score = _ai_num(quality.get("score"), 0.0)
        ai_quality = calculate_entry_quality(snapshot, direction, market_type)
        ai_quality_score = _ai_num(ai_quality.get("score"), 0.0)

        # AI가 EXIT를 말했지만 현재 엔진에는 명시적 강제청산 API가 없으므로
        # 안전하게 WAIT로 변환한다. 실제 포지션 청산은 Quant/손절 엔진이 담당한다.
        if action == "EXIT":
            action = "WAIT"

        partial_json = bool(parsed.get("_partial_json", False))

        result = {
            "valid": True,
            "direction": direction,
            "action": action,
            "confidence": confidence,
            "risk": risk,
            "regime": regime,
            "quant_agreement": quant_direction != "NEUTRAL" and direction == quant_direction,
            "event_risk": bool(parsed.get("event_risk", False)),
            "reason": str(parsed.get("reason", "AI 분석 완료")).strip()[:180],
            "raw": str(parsed.get("_raw", "")),
            "partial_json": partial_json,
            "entry_quality_score": quality_score,
            "entry_quality_grade": str(quality.get("grade", "WAIT")),
            "ai_entry_quality_score": ai_quality_score,
            "ai_entry_quality_grade": str(ai_quality.get("grade", "WAIT")),
            "version": AI_BRAIN_VERSION,
        }

        log_to_file(
            f"✅ [AI PARSED] {market_type} "
            f"DIR={direction} ACTION={action} CONF={confidence}% "
            f"RISK={risk} REGIME={regime} "
            f"QQUALITY={quality_score:.1f} AIQUALITY={ai_quality_score:.1f} "
            f"EVENT={result['event_risk']} PARTIAL_JSON={partial_json}"
        )

        return result

    except Exception as e:
        log_to_file(f"❌ [AI BRAIN] 분석 처리 오류: {e}")
        result["reason"] = f"AI 처리 오류: {type(e).__name__}"
        return result

def ai_risk_gate(quant_result, ai_result):
    """기본 위험조건. 세부 최종판정은 final_judge에서 한다."""
    quant_direction = _ai_norm_direction(
        quant_result.get("TREND_DIRECTION", "NEUTRAL") if isinstance(quant_result, dict) else "NEUTRAL"
    )

    if not isinstance(ai_result, dict) or not ai_result.get("valid", False):
        return {
            "allow_entry": True,
            "reason": "AI 실패 → Quant fallback",
            "risk": "UNKNOWN",
        }

    if bool(ai_result.get("event_risk", False)):
        return {"allow_entry": False, "reason": "AI EVENT RISK", "risk": _ai_norm_risk(ai_result.get("risk"))}

    return {
        "allow_entry": True,
        "reason": "AI 기본 위험조건 통과",
        "risk": _ai_norm_risk(ai_result.get("risk")),
    }


def final_judge(quant_result, ai_result):
    """
    Gemini 최종판정.

    원칙:
      1) Quant는 1차 기술 신호를 만든다.
      2) Quant 신호가 발생하면 Gemini에게 시장상황을 함께 전달한다.
      3) Gemini의 direction이 최종 매매 방향이다.
      4) Gemini=NEUTRAL 또는 action=WAIT이면 신규진입하지 않는다.
      5) confidence / entry_quality / external agreement는 Python에서
         별도 진입 필터로 다시 차단하지 않는다. Gemini가 종합 판단한다.
      6) EVENT_RISK / HIGH_RISK 같은 명시적 위험 차단과
         주문/계좌/손절 등 기계적 Risk Gate는 유지한다.
      7) Gemini 호출 실패/무효이면 자동매매하지 않는다.
    """
    quant_direction = _ai_norm_direction(
        quant_result.get("TREND_DIRECTION", "NEUTRAL")
        if isinstance(quant_result, dict) else "NEUTRAL"
    )

    if not isinstance(ai_result, dict) or not ai_result.get("valid", False):
        return {
            "direction": "NEUTRAL",
            "entry_allowed": False,
            "candidate": False,
            "ai_used": False,
            "ai_confidence": 0,
            "risk": "UNKNOWN",
            "source": "AI_REQUIRED",
            "action": "WAIT",
            "reason": "Gemini 무효/실패 → 자동매매 금지",
            "entry_quality_score": 0.0,
            "entry_quality_grade": "WAIT",
        }

    ai_direction = _ai_norm_direction(ai_result.get("direction"))
    ai_action = _ai_norm_action(ai_result.get("action"))
    confidence = int(ai_result.get("confidence", 0) or 0)
    risk = _ai_norm_risk(ai_result.get("risk"))
    event_risk = bool(ai_result.get("event_risk", False))
    quality_score = _ai_num(ai_result.get("entry_quality_score"), 0.0)
    quality_grade = str(ai_result.get("entry_quality_grade", "WAIT") or "WAIT")

    # Gemini NEUTRAL = 신규진입 금지
    if ai_direction == "NEUTRAL":
        neutral_reason = str(
            ai_result.get("reason", "") or "AI 방향 근거 부족"
        ).strip()[:180]
        return {
            "direction": "NEUTRAL",
            "entry_allowed": False,
            "candidate": False,
            "ai_used": True,
            "ai_confidence": confidence,
            "risk": risk,
            "source": "AI_NEUTRAL",
            "action": "WAIT",
            "reason": (
                f"Quant={quant_direction} / AI=NEUTRAL → AI 중립 유지, 신규매매 보류"
                + (f" → {neutral_reason}" if neutral_reason else "")
            ),
            "entry_quality_score": quality_score,
            "entry_quality_grade": quality_grade,
        }

    # 명시적인 위험 이벤트는 Gemini 방향과 무관하게 하드 차단
    if event_risk:
        return {
            "direction": ai_direction,
            "entry_allowed": False,
            "candidate": False,
            "ai_used": True,
            "ai_confidence": confidence,
            "risk": risk,
            "source": "AI_EVENT_RISK",
            "action": "WAIT",
            "reason": f"Gemini={ai_direction} / EVENT_RISK → 신규진입 차단",
            "entry_quality_score": quality_score,
            "entry_quality_grade": quality_grade,
        }

    if bool(LIVE_CONFIG.get("AI_BRAIN_BLOCK_HIGH_RISK", True)) and risk == "HIGH":
        return {
            "direction": ai_direction,
            "entry_allowed": False,
            "candidate": False,
            "ai_used": True,
            "ai_confidence": confidence,
            "risk": risk,
            "source": "AI_HIGH_RISK",
            "action": "WAIT",
            "reason": f"Gemini={ai_direction} / HIGH RISK → 신규진입 차단",
            "entry_quality_score": quality_score,
            "entry_quality_grade": quality_grade,
        }

    # Gemini가 action=WAIT라고 판단하면 방향이 있어도 신규진입하지 않는다.
    if ai_action == "WAIT":
        return {
            "direction": ai_direction,
            "entry_allowed": False,
            "candidate": False,
            "ai_used": True,
            "ai_confidence": confidence,
            "risk": risk,
            "source": "AI_WAIT",
            "action": "WAIT",
            "reason": f"Gemini={ai_direction} / action=WAIT",
            "entry_quality_score": quality_score,
            "entry_quality_grade": quality_grade,
        }

    # 이번 Gemini 호출은 Quant 신호에 의해 시작되므로 Quant=NEUTRAL이면
    # AI 단독 신규진입은 허용하지 않는다.
    if quant_direction == "NEUTRAL":
        return {
            "direction": ai_direction,
            "entry_allowed": False,
            "candidate": False,
            "ai_used": True,
            "ai_confidence": confidence,
            "risk": risk,
            "source": "AI_ONLY_BLOCK",
            "action": "WAIT",
            "reason": f"Gemini={ai_direction}이지만 Quant=NEUTRAL → AI 단독 신규진입 금지",
            "entry_quality_score": quality_score,
            "entry_quality_grade": quality_grade,
        }

    direction_source = (
        "AI_OVERRIDE"
        if quant_direction != ai_direction
        else "BOTH_AGREE"
    )

    # 핵심: confidence / entry_quality / external agreement는 여기서
    # 다시 진입을 차단하지 않는다. Gemini가 이미 종합 판단한 결과를 따른다.
    return {
        "direction": ai_direction,
        "entry_allowed": True,
        "candidate": True,
        "ai_used": True,
        "ai_confidence": confidence,
        "risk": risk,
        "source": direction_source,
        "action": "ENTRY",
        "reason": (
            f"Gemini={ai_direction} 최종 방향"
            + (
                f" / Quant={quant_direction} → Gemini 우선"
                if quant_direction != ai_direction
                else " / Quant 동일 방향"
            )
            + f" / CONF={confidence}%"
        ),
        "entry_quality_score": quality_score,
        "entry_quality_grade": quality_grade,
    }


def run_ai_decision_pipeline(
    market_type,
    quant_result,
    market_data,
):
    ai_result = ai_market_analysis(
        market_type=market_type,
        quant_result=quant_result,
        market_data=market_data,
    )

    final_result = final_judge(
        quant_result=quant_result,
        ai_result=ai_result,
    )

    return {
        "version": AI_BRAIN_VERSION,
        "quant": quant_result,
        "ai": ai_result,
        "final": final_result,
    }


def format_ai_decision_message(
    market_type,
    pipeline,
):
    """
    사용자 표시용 AI 판단 메시지.

    표시 원칙:
      1) AI 의견을 가장 먼저 표시한다.
      2) '방향'과 '매매 행동'을 분리한다.
      3) FINAL=NEUTRAL / SOURCE=AI_BLOCK 같은 내부 판정 용어는 사용자 표시에서 제거한다.
      4) AI가 BULLISH이면서 ACTION=WAIT인 경우:
         '상승으로 보지만 지금은 매수하지 않음'으로 명확하게 표시한다.
      5) 내부 pipeline/final 구조와 실제 자동매매 로직은 변경하지 않는다.
    """
    q = pipeline.get("quant", {}) if isinstance(pipeline, dict) else {}
    a = pipeline.get("ai", {}) if isinstance(pipeline, dict) else {}
    f = pipeline.get("final", {}) if isinstance(pipeline, dict) else {}

    qdir = _ai_norm_direction(
        q.get("TREND_DIRECTION", "NEUTRAL")
    )
    adir = _ai_norm_direction(
        a.get("direction", "NEUTRAL")
    )

    confidence = int(a.get("confidence", 0) or 0)
    risk = _ai_norm_risk(a.get("risk", "MEDIUM"))
    regime = _ai_norm_regime(a.get("regime", "SIDEWAYS"))

    ai_action = _ai_norm_action(a.get("action", "WAIT"))
    final_allowed = bool(f.get("entry_allowed", False))
    final_direction = _ai_norm_direction(f.get("direction", "NEUTRAL"))

    qscore = q.get("SCORE", q.get("score", ""))

    quality_score = _ai_num(
        f.get("entry_quality_score", a.get("entry_quality_score", 0)),
        0.0,
    )
    quality_grade = str(
        f.get("entry_quality_grade", a.get("entry_quality_grade", "")) or ""
    )

    ai_reason = str(
        a.get("reason", "")
        or f.get("reason", "")
        or ""
    ).strip()[:180]

    # ----------------------------------------------------------
    # 사용자용 '매매 행동' 문구
    # ----------------------------------------------------------
    # Google Sheets E열도 이와 동일한 "실제 매매 행동"을 표시한다.
    # 방향(BULLISH/BEARISH)만으로 매수/매도를 표시하지 않는다.
    if adir == "BULLISH":
        if final_allowed and ai_action in ("ENTRY", "REVERSE"):
            action_text = "🟢 매수"
        else:
            action_text = "⏸️ 매수 대기"
    elif adir == "BEARISH":
        if final_allowed and ai_action in ("ENTRY", "REVERSE"):
            action_text = "🔴 인버스 매수"
        else:
            action_text = "⏸️ 인버스 매수 대기"
    else:
        action_text = "⏸️ 대기"

    direction_text = {
        "BULLISH": "🟢 상승",
        "BEARISH": "🔴 하락",
        "NEUTRAL": "⚪ 중립",
    }.get(adir, "⚪ 중립")

    # E열용 행동 상태를 Telegram의 "매매" 항목과 동일하게 유지한다.
    LIVE_CONFIG["AI_SHEET_ACTION"] = action_text.replace("🟢 ", "").replace("🔴 ", "").replace("⏸️ ", "")

    risk_text = {
        "LOW": "낮음",
        "MEDIUM": "보통",
        "HIGH": "높음",
    }.get(risk, risk)

    # AI가 상승/하락을 명확히 봤지만 WAIT인 경우,
    # '방향은 유지 + 현재 진입은 대기'로 한 줄에 설명한다.
    if adir in ("BULLISH", "BEARISH") and not final_allowed:
        if ai_reason:
            decision_text = (
                f"{direction_text}이지만 현재는 진입하지 않음 → {ai_reason}"
            )
        else:
            decision_text = f"{direction_text}이지만 현재는 진입하지 않음"
    elif adir == "NEUTRAL":
        decision_text = "⚪ 방향 근거 부족 → 매매 대기"
        if ai_reason:
            decision_text += f" → {ai_reason}"
    else:
        decision_text = f"{direction_text} → {action_text}"
        if ai_reason:
            decision_text += f" → {ai_reason}"

    lines = [
        f"🧠 [AI 판단] {market_type}",
        f"• 의견: {direction_text}",
        f"• 매매: {action_text}",
        f"• 신뢰도: {confidence}%",
        f"• 위험도: 🔴 높음" if risk == "HIGH" else f"• 위험도: {risk_text}",
        f"• 판단: {decision_text}",
        "",
        "📊 [기술신호]",
        f"• 방향: {'🟢 상승' if qdir == 'BULLISH' else '🔴 하락' if qdir == 'BEARISH' else '⚪ 중립'}"
        + (f" ({qscore})" if qscore != "" else ""),
        f"• 진입품질: {quality_score:.1f}" + (f" ({quality_grade})" if quality_grade else ""),
        f"• Regime: {regime}",
    ]

    return "\n".join(lines)


def evaluate_ai_for_signal(df, mode, quant_result):
    snapshot = build_ai_market_snapshot(
        df=df,
        market_type=mode,
        quant_result=quant_result,
    )

    pipeline = run_ai_decision_pipeline(
        market_type=mode,
        quant_result=quant_result,
        market_data=snapshot,
    )

    final_result = pipeline.get("final", {})

    LIVE_CONFIG["AI_BRAIN_LAST_TS"] = time.time()
    LIVE_CONFIG["AI_BRAIN_LAST_RESULT"] = pipeline

    # ★ 9.21.16: Gemini 최종 방향을 별도 상태변수로 고정.
    # Google Sheet D열과 최종 매매 표시에서는 이 값을 사용한다.
    ai_final_direction = _ai_norm_direction(
        final_result.get("direction", "NEUTRAL")
    )
    _set_ai_final_direction(ai_final_direction)

    log_ai_final_trace(mode, pipeline)

    return pipeline, final_result



def collect_premarket_snapshot(market):
    """장전 핵심 데이터를 시장별 설정 간격으로 수집한다.

    Gemini를 호출하지 않고 외부 데이터만 저장한다. 최종판단 시점에
    누적된 이력을 한 번에 Gemini에 전달한다.
    KOR: 미국 반도체/리스크 지표 + KOSPI200 선물
    USA: NQ 선물 + SOXX/NVDA/MU/VIX/QQQ/SOXL
    """
    market = str(market or "").upper().strip()
    if market not in ("KOR", "USA"):
        return None

    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    snapshot = {
        "ts": time.time(),
        "kst": now_kst.strftime("%H:%M"),
        "data": {},
    }

    if market == "USA":
        symbols = [
            ("NQ=F", "NQ"),
            ("SOXX", "SOXX"),
            ("NVDA", "NVDA"),
            ("MU", "MU"),
            ("^VIX", "VIX"),
            ("QQQ", "QQQ"),
            ("SOXL", "SOXL"),
        ]
        for symbol, label in symbols:
            try:
                ref_mode = "futures" if symbol == "NQ=F" else ("index" if symbol in ("^VIX", "^TNX") else "last_rth")
                price, ref, pct, ts = fetch_yahoo_last_change(
                    symbol,
                    reference_mode=ref_mode,
                )
                if pct is not None:
                    snapshot["data"][label] = {
                        "price": float(price) if price is not None else None,
                        "pct": float(pct),
                    }
            except Exception as e:
                log_to_file(f"⚠️ [PREMARKET SNAPSHOT] USA {symbol} 실패: {e}")

        try:
            nq = fetch_yahoo_intraday_window_changes("NQ=F", (5, 15, 30))
            if nq:
                snapshot["data"]["NQ_WINDOW"] = {
                    k: float(v) for k, v in nq.items()
                    if isinstance(v, (int, float))
                }
        except Exception as e:
            log_to_file(f"⚠️ [PREMARKET SNAPSHOT] USA NQ window 실패: {e}")

    else:
        symbols = [
            ("SOXX", "SOXX"),
            ("MU", "MU"),
            ("SKHY", "SKHY"),
            ("NVDA", "NVDA"),
            ("SOXL", "SOXL"),
            ("VIXY", "VIXY"),
            ("QQQ", "QQQ"),
        ]
        for symbol, label in symbols:
            try:
                ref_mode = "index" if symbol in ("^VIX", "^TNX") else "last_rth"
                price, ref, pct, ts = fetch_yahoo_last_change(
                    symbol,
                    reference_mode=ref_mode,
                )
                if pct is None:
                    pct = fetch_yahoo_daily_change(symbol)
                if pct is not None:
                    snapshot["data"][label] = {
                        "price": float(price) if price is not None else None,
                        "pct": float(pct),
                    }
            except Exception as e:
                log_to_file(f"⚠️ [PREMARKET SNAPSHOT] KOR {symbol} 실패: {e}")

        try:
            k200f = fetch_k200_futures_quote()
            if k200f:
                snapshot["data"]["K200F"] = {
                    "price": float(k200f.get("price", 0) or 0),
                    "pct": float(k200f.get("pct", 0) or 0),
                    "pt": float(k200f.get("pt", 0) or 0),
                }
        except Exception as e:
            log_to_file(f"⚠️ [PREMARKET SNAPSHOT] KOR K200F 실패: {e}")

    history = PREMARKET_HISTORY.setdefault(market, [])
    history.append(snapshot)
    max_len_key = ("USA_PREMARKET_HISTORY_MAX" if market == "USA" else "PREMARKET_HISTORY_MAX")
    max_len = int(LIVE_CONFIG.get(max_len_key, 20) or 20)
    if len(history) > max_len:
        del history[:-max_len]

    PREMARKET_LAST_SNAPSHOT_TS[market] = time.time()
    log_to_file(
        f"📡 [PREMARKET {market}] {snapshot['kst']} 데이터 수집 "
        f"({len(history)}회 / {int(LIVE_CONFIG.get("USA_PREMARKET_OBSERVE_MINUTES", 120) or 120) if market == "USA" else 60}분 관찰)"
    )
    return snapshot



def _premarket_window_changes(market, label, minutes=(5, 15, 30, 60)):
    """장전 누적 스냅샷의 가격으로 최근 N분 변화율을 계산한다."""
    market = str(market or "").upper().strip()
    label = str(label or "").upper().strip()
    history = PREMARKET_HISTORY.get(market, []) or []
    if not history:
        return {}

    now_ts = float(history[-1].get("ts") or time.time())
    latest = (history[-1].get("data", {}) or {}).get(label, {}) or {}
    try:
        latest_price = float(latest.get("price"))
    except Exception:
        latest_price = 0.0
    if latest_price <= 0:
        return {}

    out = {}
    for mins in minutes:
        target_ts = now_ts - float(mins) * 60.0
        base_price = None
        best_distance = None
        for snap in history:
            ts = float(snap.get("ts") or 0.0)
            if ts <= 0 or ts > target_ts:
                continue
            item = (snap.get("data", {}) or {}).get(label, {}) or {}
            try:
                price = float(item.get("price"))
            except Exception:
                continue
            if price <= 0:
                continue
            dist = target_ts - ts
            if best_distance is None or dist < best_distance:
                best_distance = dist
                base_price = price

        # 해당 구간의 과거 스냅샷이 충분히 쌓이지 않았으면
        # 임의로 첫 값을 대입하지 않고 해당 구간을 생략한다.
        if base_price is None:
            continue

        if base_price and base_price > 0:
            out[f"change_{mins}m_pct"] = (latest_price / base_price - 1.0) * 100.0

    out["current"] = latest_price
    return out

def format_premarket_history(market):
    """누적 장전 이력을 Gemini에 전달하기 위한 압축 문자열."""
    history = PREMARKET_HISTORY.get(str(market or "").upper(), [])
    if not history:
        return "장전 관찰 이력 없음"

    if len(history) <= 4:
        selected = history
    else:
        # 시작/중간/최근 흐름을 남기되 입력량은 과도하게 늘리지 않는다.
        idxs = sorted(set([0, len(history)//3, (2*len(history))//3, len(history)-1]))
        selected = [history[i] for i in idxs]

    observe_minutes = 120 if str(market).upper() == "USA" else 60
    lines = [f"[{market} 장전 {observe_minutes}분 추세]"]
    if market == "USA":
        labels = ["NQ", "SOXX", "NVDA", "MU", "VIX", "QQQ", "SOXL"]

        # 2시간 관찰 전체 구간의 NQ 모멘텀을 Gemini에게 별도로 전달한다.
        nq_window = _premarket_window_changes("USA", "NQ", (5, 15, 30, 60, 120))
        if nq_window:
            wbits = []
            for m in (5, 15, 30, 60, 120):
                v = nq_window.get(f"change_{m}m_pct")
                if v is not None:
                    wbits.append(f"{m}m {float(v):+.2f}%")
            if wbits:
                lines.append("NQ 모멘텀 | " + " | ".join(wbits))
    else:
        labels = ["K200F", "SOXX", "NVDA", "MU", "SKHY", "SOXL", "VIXY"]

        k200_window = _premarket_window_changes("KOR", "K200F", (5, 15, 30, 60))
        if k200_window:
            wbits = []
            for m in (5, 15, 30, 60):
                v = k200_window.get(f"change_{m}m_pct")
                if v is not None:
                    wbits.append(f"{m}m {float(v):+.2f}%")
            if wbits:
                lines.append("K200F 모멘텀 | " + " | ".join(wbits))

    for snap in selected:
        d = snap.get("data", {})
        parts = [snap.get("kst", "--:--")]
        for label in labels:
            item = d.get(label)
            if item and item.get("pct") is not None:
                parts.append(f"{label} {float(item['pct']):+.2f}%")
        if market == "USA":
            nw = d.get("NQ_WINDOW") or {}
            vals = []
            for m in (5, 15, 30):
                v = nw.get(f"change_{m}m_pct")
                if v is not None:
                    vals.append(f"{m}m {float(v):+.2f}%")
            if vals:
                parts.append("NQ[" + ", ".join(vals) + "]")
        lines.append(" | ".join(parts))

    return "\n".join(lines)


def fetch_premarket_news_items(queries, max_per_query=5):
    """
    Yahoo Finance 검색 API에서 장전 시장영향 뉴스 후보를 구조화해서 가져온다.
    동일 제목/링크는 dedupe하고 중요도 점수를 부여한다.
    """
    items = []
    seen = set()
    tz = ZoneInfo("Asia/Seoul")

    important_kw = {
        "fed": 5, "fomc": 5, "powell": 5, "rate cut": 5,
        "interest rate": 4, "inflation": 4, "cpi": 4, "ppi": 4,
        "jobs": 3, "payroll": 3, "tariff": 5, "sanction": 5,
        "export control": 5, "trade war": 5, "china": 4, "taiwan": 5,
        "war": 5, "missile": 5, "ceasefire": 5, "invasion": 5,
        "geopolitical": 5, "geopolit": 5, "middle east": 5,
        "nvidia": 4, "nvda": 4, "micron": 5, "sandisk": 5,
        "semiconductor": 4, "chip": 3, "ai": 3, "soxx": 3,
        "earnings": 5, "guidance": 5, "forecast": 4, "revenue": 4,
        "eps": 4, "profit": 4, "outlook": 4, "acquisition": 5,
        "merger": 5, "lawsuit": 4, "sec": 4, "downgrade": 4,
        "upgrade": 3, "recall": 3, "bankruptcy": 5,
    }

    for query in queries:
        try:
            url = "https://query1.finance.yahoo.com/v1/finance/search"
            params = {
                "q": query,
                "newsCount": max_per_query,
                "quotesCount": 0,
                "enableFuzzyQuery": "false",
            }
            resp = requests.get(
                url,
                params=params,
                timeout=5,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if resp.status_code != 200:
                continue

            data = resp.json() or {}
            for n in data.get("news", []) or []:
                title = str(n.get("title") or "").strip()
                if not title:
                    continue

                link = str(n.get("link") or "").strip()
                publisher = str(n.get("publisher") or "").strip()
                key = (link or title).strip().lower()
                if key in seen:
                    continue
                seen.add(key)

                pub_ts = n.get("providerPublishTime")
                published_kst = None
                age_minutes = 999999

                if pub_ts:
                    try:
                        published_kst = datetime.fromtimestamp(
                            float(pub_ts),
                            tz=ZoneInfo("UTC"),
                        ).astimezone(tz)
                        age_minutes = max(
                            0,
                            int(
                                (datetime.now(tz) - published_kst).total_seconds()
                                / 60.0
                            ),
                        )
                    except Exception:
                        pass

                low = title.lower()
                score = 0
                matched = []
                for kw, weight in important_kw.items():
                    if kw in low:
                        score += weight
                        matched.append(kw)

                qlow = str(query).lower()
                if any(x in qlow for x in (
                    "nvidia", "nvda", "micron", "mu",
                    "sandisk", "semiconductor", "soxx"
                )):
                    score += 1

                if age_minutes > 36 * 60:
                    continue

                freshness = max(0, 6 - int(age_minutes / 60))
                score += freshness

                items.append({
                    "key": key,
                    "title": title,
                    "publisher": publisher,
                    "link": link,
                    "published_ts": float(pub_ts) if pub_ts else 0.0,
                    "published_kst": (
                        published_kst.strftime("%m/%d %H:%M")
                        if published_kst else "--/-- --:--"
                    ),
                    "age_minutes": age_minutes,
                    "score": score,
                    "matched": matched[:8],
                    "query": query,
                })

        except Exception as e:
            log_to_file(f"⚠️ [PREMARKET NEWS] {query} 조회 실패: {e}")

        time.sleep(0.12)

    items.sort(
        key=lambda x: (
            -int(x.get("score", 0)),
            int(x.get("age_minutes", 999999)),
        )
    )
    return items


def _premarket_news_importance(item):
    """뉴스 중요도 등급: 🔴 HIGH / 🟠 MEDIUM."""
    score = int(item.get("score", 0) or 0)
    matched = set(item.get("matched") or [])

    if score >= 10 or matched.intersection({
        "fed", "fomc", "powell", "tariff", "sanction",
        "export control", "war", "missile", "invasion",
        "geopolitical", "geopolit", "middle east",
        "earnings", "guidance", "acquisition", "merger",
        "bankruptcy", "micron", "sandisk",
    }):
        return "🔴 HIGH"

    return "🟠 MEDIUM"


def _premarket_news_queries():
    """미국장 장전 판단과 직접 연결되는 핵심 검색어."""
    return [
        "NVIDIA NVDA",
        "Micron MU",
        "SanDisk SNDK",
        "semiconductor SOXX",
        "Nasdaq futures NQ",
        "Federal Reserve Powell",
        "US China Taiwan tariffs",
        "geopolitical markets",
    ]


def send_premarket_news_report(force_final=False):
    """
    19:00~22:30 KST 장전 뉴스 리포트.

    일반 회차:
      - 10분마다 뉴스 검색
      - 이전에 보낸 적 없는 중요 뉴스만 Telegram 전송
      - 신규 중요 뉴스가 없으면 Telegram 미전송

    최종 회차(22:20):
      - 19:00 이후 누적된 중요 뉴스 중 핵심만 1회 종합 전송
    """
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    hm = now.strftime("%H%M")
    state = PREMARKET_NEWS_STATE
    today = now.strftime("%Y-%m-%d")

    if state.get("date") != today:
        state["date"] = today
        state["last_check_ts"] = 0.0
        state["final_sent"] = False
        state["seen_keys"] = set()
        state["collected"] = []

    start_hm = str(
        LIVE_CONFIG.get("NEWS_REPORT_START_KST", "1900") or "1900"
    )
    end_hm = str(
        LIVE_CONFIG.get("NEWS_REPORT_END_KST", "2230") or "2230"
    )
    interval = int(
        LIVE_CONFIG.get("NEWS_REPORT_INTERVAL_SEC", 600) or 600
    )

    if force_final:
        if state.get("final_sent"):
            return False
    else:
        if not (start_hm <= hm < end_hm):
            return False

        if (
            state.get("last_check_ts", 0.0)
            and time.time() - float(state["last_check_ts"]) < interval
        ):
            return False

    state["last_check_ts"] = time.time()

    items = fetch_premarket_news_items(
        _premarket_news_queries(),
        max_per_query=4,
    )

    new_items = []
    min_importance = int(
        LIVE_CONFIG.get("NEWS_REPORT_MIN_IMPORTANCE", 3) or 3
    )

    for item in items:
        key = item.get("key")
        score = int(item.get("score", 0) or 0)

        if score < min_importance:
            continue
        if not key or key in state["seen_keys"]:
            continue

        state["seen_keys"].add(key)
        state["collected"].append(item)
        new_items.append(item)

    state["collected"] = state["collected"][-60:]

    if len(state["seen_keys"]) > 500:
        state["seen_keys"] = set(
            x.get("key")
            for x in state["collected"]
            if x.get("key")
        )

    if force_final:
        final_max = int(
            LIVE_CONFIG.get("NEWS_REPORT_FINAL_MAX_ITEMS", 8) or 8
        )
        final_items = sorted(
            state["collected"],
            key=lambda x: (
                -int(x.get("score", 0) or 0),
                int(x.get("age_minutes", 999999)),
            ),
        )[:final_max]

        lines = [
            "📰 [미국장 장전 뉴스 최종 리포트]",
            f"⏰ KST {now.strftime('%H:%M')}",
            "📌 19:00 이후 누적된 신규 중요 뉴스 종합",
        ]

        if not final_items:
            lines.append("• 중요 뉴스 없음")
        else:
            for idx, item in enumerate(final_items, 1):
                level = _premarket_news_importance(item)
                title = item.get("title", "").strip()
                publisher = item.get("publisher", "").strip()
                pub = item.get("published_kst", "--/-- --:--")
                source = f" / {publisher}" if publisher else ""
                lines.append(
                    f"{idx}. {level} {title}\n"
                    f"   └ {pub}{source}"
                )
                link = item.get("link")
                if link:
                    lines.append(f"   🔗 {link}")

        lines.append(
            "⚠️ 뉴스 리포트는 매매 신호가 아니며, 신규 중요 뉴스만 자동 전송됩니다."
        )

        msg = "\n".join(lines)
        log_to_all(COL_SUMM, msg)
        send_telegram_message(msg)
        state["final_sent"] = True
        return True

    if not new_items:
        log_to_file(
            f"📰 [PREMARKET NEWS] KST {hm} 신규 중요 뉴스 없음 → Telegram 미전송"
        )
        return False

    max_items = int(
        LIVE_CONFIG.get("NEWS_REPORT_MAX_ITEMS", 5) or 5
    )
    new_items = sorted(
        new_items,
        key=lambda x: (
            -int(x.get("score", 0) or 0),
            int(x.get("age_minutes", 999999)),
        ),
    )[:max_items]

    lines = [
        "📰 [미국장 장전 뉴스]",
        f"⏰ KST {now.strftime('%H:%M')}",
        f"🆕 신규 중요 뉴스 {len(new_items)}건",
    ]

    for idx, item in enumerate(new_items, 1):
        level = _premarket_news_importance(item)
        title = item.get("title", "").strip()
        publisher = item.get("publisher", "").strip()
        pub = item.get("published_kst", "--/-- --:--")
        source = f" / {publisher}" if publisher else ""
        lines.append(
            f"{idx}. {level} {title}\n"
            f"   └ {pub}{source}"
        )
        link = item.get("link")
        if link:
            lines.append(f"   🔗 {link}")

    lines.append("📌 다음 검색: 10분 후")

    msg = "\n".join(lines)
    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)
    return True


def check_premarket_news_report():
    """
    장전 뉴스 전용 스케줄러.
    시장 모드(KOR/USA/NONE), 자동매매 ON/OFF와 무관하게 동작한다.
    """
    if not bool(LIVE_CONFIG.get("NEWS_REPORT_ENABLED", True)):
        return

    now = datetime.now(ZoneInfo("Asia/Seoul"))
    hm = now.strftime("%H%M")
    state = PREMARKET_NEWS_STATE

    if state.get("date") != now.strftime("%Y-%m-%d"):
        state["date"] = now.strftime("%Y-%m-%d")
        state["last_check_ts"] = 0.0
        state["final_sent"] = False
        state["seen_keys"] = set()
        state["collected"] = []

    if "1900" <= hm < "2220":
        send_premarket_news_report(force_final=False)
        return

    if "2220" <= hm < "2230" and not state.get("final_sent"):
        send_premarket_news_report(force_final=True)



def send_premarket_bias(market, stage="OPEN"):
    """
    장 시작 직전 방향성 판단.

    KOR:
      - 전일 정규장 / 전일 KODEX200 일등락은 참고 표시만
      - 애프터/장전 최신 세션을 통계와 Gemini 판단에 우선 사용
      - KOSPI200 선물 현재 방향을 별도 핵심 데이터로 사용

    USA:
      - 전일 정규장은 참고 표시만
      - 현재 장전/애프터 + NQ 선물 중심
    """

    extra = []
    gemini_news = ""
    kor_gemini_lines = []

    # ==============================================================
    # KOREA
    # ==============================================================
    if market == "KOR":

        name = "KOSPI200"
        when = "국장 09:00 직전"

        peer_symbols = {
            "MU": "마이크론",
            "SKHY": "하이닉스ADR",
            "NVDA": "엔비디아",
            "AVGO": "브로드컴",
            "TSM": "TSMC",
            "SOXL": "SOXL",
            "SOXX": "SOXX",
            "SMH": "SMH",
            "VIXY": "VIXY",
            "CL=F": "원유",
            "GC=F": "금",
            "TLT": "미국채",
            "^TNX": "10년금리",
        }

        peer_changes = {}
        latest_session_label = {}

        for symbol, label in peer_symbols.items():
            ref_mode = "index" if symbol in ("^VIX", "^TNX") else "last_rth"
            price, ref, pct, ts = fetch_yahoo_last_change(
                symbol,
                reference_mode=ref_mode,
            )

            if pct is None:
                pct = fetch_yahoo_daily_change(symbol)

            if pct is None:
                continue

            # 최신 판단값:
            # AH/장전 값이 별도로 있으면 그것을 우선.
            # 없으면 fetch_yahoo_last_change()의 최신값 사용.
            ah_p = LIVE_CONFIG.get(f"_PREMARKET_AH_{symbol}")
            rth_p = LIVE_CONFIG.get(f"_PREMARKET_RTH_{symbol}")
            combo_p = LIVE_CONFIG.get(f"_PREMARKET_COMBO_{symbol}")
            sess = str(
                LIVE_CONFIG.get(f"_PREMARKET_SESS_{symbol}") or ""
            ).strip()

            # ★ 9.21.07: 함수가 선택한 상품별 기준가격의 pct를 그대로 판단에 사용.
            # ah_p는 표시용(정규장 종가 대비 장전 변화)일 뿐, NQ/VIX 등의
            # 선물/지수 기준값을 덮어쓰면 안 된다.
            judge_pct = pct
            peer_changes[symbol] = float(judge_pct)

            if ah_p is not None:
                session_text = (
                    "장전" if sess == "장전"
                    else "애프터" if sess == "애프터"
                    else "최신"
                )
            else:
                session_text = "최신"

            latest_session_label[symbol] = session_text

            # Telegram 표시용: 합계/정규/최신을 모두 표시
            parts = []

            if combo_p is not None:
                parts.append(f"합계{float(combo_p):+.2f}%")

            if rth_p is not None:
                parts.append(f"정규{float(rth_p):+.2f}%")

            if ah_p is not None:
                parts.append(f"{session_text}{float(ah_p):+.2f}%")
            else:
                parts.append(f"최신{float(judge_pct):+.2f}%")

            detail_s = "/".join(parts)

            if price:
                extra.append(f"{label} {price:.2f}({detail_s})")
            else:
                extra.append(f"{label} {detail_s}")

            # Gemini에는 과거 정규/합계 값을 보내지 않고
            # 최신 판단값만 보냄.
            kor_gemini_lines.append(
                f"{label}={float(judge_pct):+.2f}% [{session_text}]"
            )

        # ----------------------------------------------------------
        # KOSPI200 선물: 장전 방향 판단 핵심
        # ----------------------------------------------------------
        k200f = fetch_k200_futures_quote()

        if k200f:
            extra.append(
                f"K200{k200f['session']}선물 "
                f"{k200f['price']:.2f}"
                f"({k200f['pt']:+.2f}pt/{k200f['pct']:+.2f}%)"
            )

            k200_window = _premarket_window_changes(
                "KOR", "K200F", (5, 15, 30, 60)
            )
            wbits = []
            for mins in (5, 15, 30, 60):
                value = k200_window.get(f"change_{mins}m_pct")
                if value is not None:
                    wbits.append(f"{mins}분 {float(value):+.3f}%")
            if wbits:
                extra.append("K200 선물 모멘텀: " + " / ".join(wbits))

            kor_gemini_lines.append(
                f"KOSPI200선물={k200f['pct']:+.2f}% "
                f"(현재 {k200f['price']:.2f})"
            )
            if wbits:
                kor_gemini_lines.append(
                    "KOSPI200선물 최근변화=" + " / ".join(wbits)
                )

        # ----------------------------------------------------------
        # 통계: 최신 세션 방향만 사용
        # ----------------------------------------------------------
        if k200f:
            peer_changes["K200F"] = float(k200f.get("pct", 0.0) or 0.0)

        weights = {
            "K200F": 5.0,            "SOXL": 1.5,
            "SOXX": 1.5,
            "MU": 1.5,
            "SKHY": 2.0,
            "NVDA": 1.5,
            "AVGO": 1.2,
            "TSM": 1.2,
            "SMH": 0.8,
            "VIXY": 1.2,
            "CL=F": 1.0,
            "GC=F": 0.8,
            "TLT": 0.8,
        }

        weighted_sum = 0.0
        weighted_count = 0.0

        for symbol, weight in weights.items():
            pct = peer_changes.get(symbol)
            if pct is None:
                continue

            # 안전자산/리스크 지표는 반대 방향으로 해석
            if symbol in ("VIXY", "CL=F", "GC=F", "TLT"):
                pct = -pct

            if pct > 0:
                direction = 1.0
            elif pct < 0:
                direction = -1.0
            else:
                direction = 0.0

            weighted_sum += direction * weight
            weighted_count += weight

        # KODEX200 일변화율은 표시만 하고 통계/AI 방향 판단에서 제외.
        k200 = fetch_yahoo_daily_change("069500.KS")
        if k200 is None:
            k200 = fetch_yahoo_daily_change("^KS11")

        if k200 is not None:
            extra.append(f"KODEX200 전일참고{k200:+.2f}%")
            kor_gemini_lines.append(
                f"KODEX200 전일등락={k200:+.2f}% [참고만, 방향판단 제외]"
            )

        if weighted_count > 0:
            score = weighted_sum / weighted_count

            if score >= 0.35:
                stat_bias = "상승"
            elif score <= -0.35:
                stat_bias = "하락"
            else:
                stat_bias = "중립"
        else:
            stat_bias = "중립"

        news = fetch_premarket_news(
            [
                "MU", "SKHY", "NVDA", "AVGO", "TSM",
                "SOXL", "SOXX", "VIXY", "CL=F", "GC=F"
            ],
            max_items=6,
        )
        log_to_file(f"📰 [장전뉴스][KOR] {news}")
        gemini_news = news

        detail = "\n".join(extra) if extra else "미국 장전 데이터 없음"

        # Gemini 전용 데이터:
        # 정규/합계 숫자를 아예 전달하지 않고 최신값만 전달.
        kor_latest_detail = (
            "KOR 최신세션 판단데이터\n"
            + "\n".join(kor_gemini_lines)
        )

    # ==============================================================
    # USA
    # ==============================================================
    else:

        name = "SOXL"

        if str(stage).upper() == "MANUAL":
            when = "수동 /ai(/ge,/gem) · 미장 장전만"
        else:
            when = "뉴욕 09:30 직전 (섬머타임이면 한국 22:30)"

        usa_symbols = [
            ("NQ=F", "NQ선물"),
            ("SOXL", "SOXL"),
            ("SOXX", "SOXX"),
            ("SMH", "SMH"),
            ("MU", "마이크론"),
            ("SKHY", "하이닉스ADR"),
            ("NVDA", "엔비디아"),
            ("AVGO", "브로드컴"),
            ("TSM", "TSMC"),
            ("VIXY", "VIXY"),
            ("^VIX", "VIX"),
            ("QQQ", "QQQ"),
            ("CL=F", "원유"),
            ("GC=F", "금"),
            ("TLT", "미국채"),
            ("^TNX", "10년금리"),
        ]

        usa_data = {}
        extra_lines = []

        for symbol, label in usa_symbols:
            ref_mode = "futures" if symbol.endswith("=F") else ("index" if symbol in ("^VIX", "^TNX") else "last_rth")
            price, ref, pct, ts = fetch_yahoo_last_change(
                symbol,
                reference_mode=ref_mode,
            )
            if pct is None:
                continue

            ah_p = LIVE_CONFIG.get(f"_PREMARKET_AH_{symbol}")
            rth_p = LIVE_CONFIG.get(f"_PREMARKET_RTH_{symbol}")
            combo_p = LIVE_CONFIG.get(f"_PREMARKET_COMBO_{symbol}")
            sess = str(
                LIVE_CONFIG.get(f"_PREMARKET_SESS_{symbol}") or ""
            )

            # ★ 9.21.07: 상품별 reference_mode로 계산된 pct를 판단값으로 사용.
            # 특히 NQ=F / ^VIX / ^TNX는 ah_p(주식 RTH 기준)를 사용하면 안 된다.
            judge_pct = pct

            usa_data[symbol] = {
                "price": price,
                "pct": float(judge_pct),
            }

            bits = []

            if combo_p is not None:
                bits.append(f"합계{float(combo_p):+.2f}%")

            if rth_p is not None:
                bits.append(f"정규{float(rth_p):+.2f}%")

            if ah_p is not None:
                tag = (
                    "장전" if sess == "장전"
                    else "애프터" if sess == "애프터"
                    else "최신"
                )
                bits.append(f"{tag}{float(ah_p):+.2f}%")
            else:
                bits.append(f"장전{float(judge_pct):+.2f}%")

            detail_s = "/".join(bits)

            if price is not None:
                extra_lines.append(
                    f"{label} {price:.2f}({detail_s})"
                )
            else:
                extra_lines.append(f"{label} ({detail_s})")

        # 장전 핵심 데이터: NQ 최근 5/15/30분 변화율
        nq_window = fetch_yahoo_intraday_window_changes("NQ=F", (5, 15, 30))
        LIVE_CONFIG["PREMARKET_NQ_WINDOW"] = nq_window
        for mins in (5, 15, 30):
            value = nq_window.get(f"change_{mins}m_pct")
            if value is not None:
                extra_lines.append(f"NQ {mins}분변화={float(value):+.3f}%")
        if nq_window.get("current") is not None:
            extra_lines.append(f"NQ 현재={float(nq_window['current']):.2f}")

        # Gemini 장전 판단에는 핵심 데이터만 전달한다.
        # NQ + 5/15/30분 변화, SOXX, NVDA, MU, VIX, QQQ, SOXL.
        core_lines = ["[USA PREMARKET CORE]"]
        if nq_window.get("current") is not None:
            core_lines.append(f"NQ 선물 현재={float(nq_window['current']):.2f}")
        for mins in (5, 15, 30):
            value = nq_window.get(f"change_{mins}m_pct")
            if value is not None:
                core_lines.append(f"NQ 최근 {mins}분 변화={float(value):+.3f}%")

        for symbol, label in (("SOXX", "SOXX"), ("NVDA", "NVDA"), ("MU", "MU"), ("^VIX", "VIX"), ("QQQ", "QQQ"), ("SOXL", "SOXL")):
            item = usa_data.get(symbol)
            if not item:
                core_lines.append(f"{label}=데이터없음")
                continue
            core_lines.append(
                f"{label} 현재={float(item['price']):.2f} / 장전변화={float(item['pct']):+.3f}%"
                if item.get("price") is not None
                else f"{label} 장전변화={float(item['pct']):+.3f}%"
            )

        gemini_core_detail = "\n".join(core_lines)

        weights = {
            "NQ=F": 0.20,
            "SOXL": 0.12,
            "SOXX": 0.08,
            "MU": 0.08,
            "SKHY": 0.05,
            "NVDA": 0.07,
            "VIXY": 0.07,
            "SMH": 0.06,
            "AVGO": 0.06,
            "CL=F": 0.06,
            "GC=F": 0.05,
            "TLT": 0.05,
            "TSM": 0.03,
            "QQQ": 0.02,
        }

        weighted_score = 0.0
        available_weight = 0.0

        for symbol, weight in weights.items():
            item = usa_data.get(symbol)
            if not item:
                continue

            pct = item.get("pct")
            if pct is None:
                continue

            pct = float(pct)

            if symbol in ("VIXY", "CL=F", "GC=F", "TLT"):
                pct = -pct

            if pct >= 0.20:
                direction_score = min(pct / 0.50, 1.0)
            elif pct <= -0.20:
                direction_score = max(pct / 0.50, -1.0)
            else:
                direction_score = (pct / 0.20) * 0.25

            weighted_score += direction_score * weight
            available_weight += weight

        if available_weight >= 0.40:
            normalized_score = weighted_score / available_weight

            if normalized_score >= 0.20:
                stat_bias = "상승"
            elif normalized_score <= -0.20:
                stat_bias = "하락"
            else:
                stat_bias = "중립"
        else:
            stat_bias = "중립"
            normalized_score = 0.0

        extra_lines.append(f"장전통계점수={normalized_score:+.2f}")
        extra_lines.append(
            f"사용데이터={available_weight * 100:.0f}%"
        )

        news = fetch_premarket_news(
            [
                "NQ=F", "SOXL", "SOXX", "MU", "SKHY",
                "NVDA", "AVGO", "CL=F", "GC=F"
            ],
            max_items=6,
        )
        log_to_file(f"📰 [장전뉴스][USA] {news}")
        gemini_news = news

        detail = (
            "\n".join(extra_lines)
            if extra_lines
            else "미국 장전 데이터 없음"
        )

        # USA Gemini에는 위에서 만든 핵심 데이터만 전달한다.
        detail = gemini_core_detail if gemini_core_detail else "미국 장전 핵심 데이터 없음"

        kor_latest_detail = ""

    # ==============================================================
    # Gemini 입력 데이터
    # ==============================================================
    stage_line = f"판단시점={stage}"

    history_detail = format_premarket_history(str(market).upper())

    if str(market).upper() == "KOR":
        # KOR은 최신 세션 + 장전 60분 추세를 Gemini에 전달.
        gemini_detail = f"{stage_line}\n{history_detail}\n{kor_latest_detail}"
    else:
        # USA는 최신 핵심 데이터 + 장전 60분 추세를 Gemini에 전달.
        gemini_detail = f"{stage_line}\n{history_detail}\n{detail}"

    ai_bias, ai_comment = ask_gemini_premarket(
        market,
        name,
        stat_bias,
        gemini_detail,
    )

    # ==============================================================
    # Gemini 실패 여부
    # ==============================================================
    gemini_failed = (
        not ai_comment
        or ai_comment in (
            "호출 실패",
            "Gemini 없음",
            "코멘트 없음",
        )
    )

    if gemini_failed:
        final = stat_bias
        agree = "AI실패→통계"
    else:
        final = (
            ai_bias
            if ai_bias in ("상승", "하락", "중립")
            else stat_bias
        )

        if final == stat_bias:
            agree = "AI·통계 일치"
        else:
            agree = "AI 가중판단 우선"

    # ==============================================================
    # 장전 1회 진입용 공동판단 분류
    # Quant/Gemini가 반대 방향이면 무조건 WAIT.
    # 한쪽이 중립이면 반대 의견이 아니므로 후보 방향을 유지한다.
    # ==============================================================
    ai_strength = str(LIVE_CONFIG.get("PREMARKET_SIGNAL_STRENGTH") or "WAIT").upper()
    premarket_signal = "NEUTRAL"
    if not gemini_failed:
        if stat_bias == "상승" and ai_bias == "상승":
            premarket_signal = "STRONG_BULLISH" if ai_strength == "STRONG" else "BULLISH"
        elif stat_bias == "하락" and ai_bias == "하락":
            premarket_signal = "STRONG_BEARISH" if ai_strength == "STRONG" else "BEARISH"
        elif stat_bias == "상승" and ai_bias == "중립":
            premarket_signal = "BULLISH"
        elif stat_bias == "하락" and ai_bias == "중립":
            premarket_signal = "BEARISH"
        elif stat_bias == "중립" and ai_bias == "상승":
            premarket_signal = "BULLISH"
        elif stat_bias == "중립" and ai_bias == "하락":
            premarket_signal = "BEARISH"
        # 상승↔하락 정반대는 NEUTRAL/WAIT로 차단

    LIVE_CONFIG["PREMARKET_FINAL_SIGNAL"] = premarket_signal
    LIVE_CONFIG["PREMARKET_AI_COMMENT"] = ai_comment
    LIVE_CONFIG["PREMARKET_DECISION_TS"] = time.time()
    LIVE_CONFIG["PREMARKET_HOLD_ACTIVE"] = (
        str(market).upper() == "USA" and premarket_signal in (
            "STRONG_BULLISH", "STRONG_BEARISH"
        )
    )

    # ==============================================================
    # 최종 표시
    # ==============================================================
    final_emoji = (
        "🟢" if final == "상승"
        else "🔴" if final == "하락"
        else "⚪"
    )

    stock_block = "\n".join(
        (ln if str(ln).startswith("•") else f"• {ln}")
        for ln in str(detail).split("\n")
        if str(ln).strip()
    ) or "• 데이터 없음"

    if str(market).upper() == "USA":
        msg = (
            f"📌 [장전 {market}] {name}\n"
            f"• 최종판단: {final_emoji} {final} ({agree})\n"
            f"• 대비: {when}\n"
            f"• 통계판단: {stat_bias} (정규 제외, 장전 최신값 우선)\n"
            f"• {stage_line}\n"
            f"{stock_block}\n"
            f"• AI판단: {ai_bias} | {ai_comment}\n"
            f"• 장전분류: {premarket_signal}\n"
            f"• 정규장 등락은 참고만 하고 최신 장전/애프터를 우선 반영. "
            f"엔진 신호 아님"
        )
    else:
        msg = (
            f"📌 [장전 {market}] {name}\n"
            f"• 최종판단: {final_emoji} {final} ({agree})\n"
            f"• 대비: {when}\n"
            f"• 통계판단: {stat_bias} "
            f"(애프터/장전 최신값 + K200선물 우선)\n"
            f"• {stage_line}\n"
            f"{stock_block}\n"
            f"• AI판단: {ai_bias} | {ai_comment}\n"
            f"• 전일 정규장/KODEX200은 참고만. "
            f"최신 장전·애프터 세션을 우선 반영. 엔진 신호 아님"
        )

    # 최종 Telegram에는 장전 관찰을 했다는 사실과 핵심 추세만 간단히 표시한다.
    history = PREMARKET_HISTORY.get(str(market).upper(), [])
    if history:
        first = history[0].get("data", {})
        last = history[-1].get("data", {})
        if str(market).upper() == "USA":
            trend_labels = ["NQ", "SOXX", "NVDA", "MU", "VIX", "SOXL"]
        else:
            trend_labels = ["K200F", "SOXX", "NVDA", "MU", "SKHY", "SOXL"]
        trend_bits = []
        for label in trend_labels:
            a = first.get(label, {}).get("pct")
            b = last.get(label, {}).get("pct")
            if a is not None and b is not None:
                trend_bits.append(f"{label} {float(a):+.2f}%→{float(b):+.2f}%")
        if trend_bits:
            observe_label = "120분" if str(market).upper() == "USA" else "60분"
        msg += f"\n• 장전 {observe_label} 추세: " + " | ".join(trend_bits)

    log_to_all(
        COL_SUMM,
        msg,
    )

    send_telegram_message(msg)




def send_premarket_interval_report(market, snapshot=None):
    """장전 중간 리포트. Gemini는 호출하지 않는다.

    KOR: 장 시작 30분 전부터 10분 간격 Telegram 리포트.
         K200 선물 5/15/30/60분 모멘텀을 핵심으로 표시한다.
    USA: NY 07:30부터 10분 간격 Telegram 리포트.
         NQ 5/15/30/60/120분 모멘텀을 함께 표시한다.
    """
    market = str(market or "").upper().strip()
    if market not in ("KOR", "USA"):
        return False

    history = PREMARKET_HISTORY.get(market, []) or []
    if not history and snapshot is None:
        return False

    snap = snapshot or history[-1]
    data = snap.get("data", {}) or {}
    kst = snap.get("kst", "--:--")
    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(ZoneInfo("America/New_York"))

    def _pct(label):
        item = data.get(label, {}) or {}
        value = item.get("pct")
        try:
            return float(value) if value is not None else None
        except Exception:
            return None

    def _price(label):
        item = data.get(label, {}) or {}
        value = item.get("price")
        try:
            return float(value) if value is not None else None
        except Exception:
            return None

    def _window_line(label, minutes):
        values = _premarket_window_changes(market, label, minutes)
        parts = []
        for mins in minutes:
            value = values.get(f"change_{mins}m_pct")
            if value is not None:
                parts.append(f"{mins}분 {float(value):+.2f}%")
        return values, parts

    if market == "KOR":
        elapsed_minutes = 0
        if history:
            try:
                elapsed_minutes = max(
                    0,
                    int(round(
                        (float(history[-1].get("ts", 0)) - float(history[0].get("ts", 0))) / 60.0
                    )),
                )
            except Exception:
                elapsed_minutes = 0

        k200_pct = _pct("K200F")
        k200_price = _price("K200F")
        k200_window, k200_parts = _window_line("K200F", (5, 15, 30, 60))

        lines = [
            "📡 [KOR 장전 리포트]",
            f"⏰ KST {kst}",
            f"📊 장전 관찰: {elapsed_minutes}분 누적 / 09:00 개장",
        ]

        if k200_pct is None:
            lines.append("🔥 K200 선물: N/A")
        elif k200_price is None:
            lines.append(f"🔥 K200 선물: {k200_pct:+.2f}%")
        else:
            lines.append(f"🔥 K200 선물: {k200_price:.2f} ({k200_pct:+.2f}%)")

        if k200_parts:
            lines.append("  └ K200 모멘텀: " + " | ".join(k200_parts))

        for label in ("SOXX", "NVDA", "MU", "SKHY", "SOXL", "VIXY"):
            value = _pct(label)
            price = _price(label)
            if value is None:
                lines.append(f"• {label}: N/A")
            elif price is None:
                lines.append(f"• {label}: {value:+.2f}%")
            else:
                lines.append(f"• {label}: {value:+.2f}% ({price:.2f})")

        lines.append("🧠 Gemini: 08:50 최종판단 예정")
        lines.append("⏳ 다음 장전 리포트: 10분 후")

        msg = "\n".join(lines)
        log_to_all(COL_SUMM, msg)
        send_telegram_message(msg)
        return True

    # USA
    nq_window, nq_parts = _window_line("NQ", (5, 15, 30, 60, 120))
    elapsed_minutes = 0
    if history:
        try:
            elapsed_minutes = max(
                0,
                int(round(
                    (float(history[-1].get("ts", 0)) - float(history[0].get("ts", 0))) / 60.0
                )),
            )
        except Exception:
            elapsed_minutes = 0

    progress = min(120, max(0, elapsed_minutes))
    remain = max(0, 120 - progress)

    lines = [
        "📡 [USA 장전 리포트]",
        f"⏰ NY {now_ny.strftime('%H:%M')} / KST {kst}",
        f"📊 장전 관찰: {progress}분 경과 / 약 {remain}분 후 정규장",
    ]

    nq_pct = _pct("NQ")
    nq_price = _price("NQ")
    if nq_pct is None:
        lines.append("• NQ 선물: N/A")
    elif nq_price is None:
        lines.append(f"• NQ 선물: {nq_pct:+.2f}%")
    else:
        lines.append(f"• NQ 선물: {nq_pct:+.2f}% ({nq_price:.2f})")

    for mins in (5, 15, 30, 60, 120):
        value = nq_window.get(f"change_{mins}m_pct")
        if value is not None:
            lines.append(f"  └ NQ {mins}분: {float(value):+.2f}%")

    for label in ("SOXX", "NVDA", "MU", "VIX", "QQQ", "SOXL"):
        value = _pct(label)
        price = _price(label)
        if value is None:
            lines.append(f"• {label}: N/A")
        elif price is None:
            lines.append(f"• {label}: {value:+.2f}%")
        else:
            lines.append(f"• {label}: {value:+.2f}% ({price:.2f})")

    if nq_window:
        parts = []
        for mins in (15, 30, 60, 120):
            value = nq_window.get(f"change_{mins}m_pct")
            if value is not None:
                parts.append(f"{mins}분 {float(value):+.2f}%")
        if parts:
            lines.append("📈 NQ 모멘텀: " + " | ".join(parts))

    lines.append("🧠 Gemini: 최종판단 전")
    lines.append("⏳ 10분 후 다음 리포트 / 최종판단은 NY 09:20 전후 1회")

    msg = "\n".join(lines)
    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)

    LIVE_CONFIG["_USA_PREMARKET_LAST_REPORT_TS"] = time.time()
    return True


def check_pre_market_time():
    """KOR/USA 장전 데이터 관찰 및 리포트 스케줄.

    Gemini는 반복 호출하지 않는다.
    - KOR: 거래일에만 08:00부터 5분 간격 관찰 → 08:30부터 10분 간격 Telegram 리포트 → 08:50~09:00 최종판단 1회
    - USA: 거래일에만 NY 07:30부터 10분 간격 관찰+Telegram 리포트 → NY 09:20~09:30 최종판단 1회
    - KOR/USA 공휴일은 서로 독립 판정하여 휴장 시장의 장전 리포트/Gemini를 차단
    """
    global KOR_NOTIFY_DONE, USA_EARLY_NOTIFY_DONE, USA_OPEN_NOTIFY_DONE, KOR_PREMARKET_LAST_REPORT_TS
    global KOR_DIVERGENCE_HISTORY, KOR_DIVERGENCE_LAST_SNAPSHOT_TS, KOR_DIVERGENCE_LAST_ALERT_TS, KOR_DIVERGENCE_ACTIVE

    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    kst_time = now_kst.strftime("%H%M")
    ny_time = now_ny.strftime("%H%M")
    now_ts = time.time()

    # ★ 시장별 휴장일을 완전히 독립 처리한다.
    #    KOR 휴장일이어도 USA가 정상 거래일이면 USA 장전 리포트/Gemini는 동작한다.
    #    USA 휴장일이어도 KOR가 정상 거래일이면 KOR 장전 리포트/Gemini는 동작한다.
    #    FORCE_TEST_MARKET=KOR/USA이면 기존 강제 테스트 동작을 유지한다.
    force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
    kor_trade_day, kor_trade_reason = is_trading_day(mode="KOR")
    usa_trade_day, usa_trade_reason = is_trading_day(mode="USA")
    if force_test_market == "KOR":
        kor_trade_day = True
    elif force_test_market == "USA":
        usa_trade_day = True

    if not kor_trade_day:
        log_event_keepalive(
            "KOR_PREMARKET_HOLIDAY",
            f"🛑 [KOR 장전] 오늘 장전 리포트/Gemini 실행 안 함 | {kor_trade_reason}"
        )
    if not usa_trade_day:
        log_event_keepalive(
            "USA_PREMARKET_HOLIDAY",
            f"🛑 [USA 장전] 오늘 장전 리포트/Gemini 실행 안 함 | {usa_trade_reason}"
        )

    if kst_time == "0000":
        KOR_NOTIFY_DONE = False
        USA_EARLY_NOTIFY_DONE = False
        USA_OPEN_NOTIFY_DONE = False
        PREMARKET_HISTORY["KOR"] = []
        PREMARKET_HISTORY["USA"] = []
        PREMARKET_LAST_SNAPSHOT_TS["KOR"] = 0.0
        PREMARKET_LAST_SNAPSHOT_TS["USA"] = 0.0
        KOR_PREMARKET_LAST_REPORT_TS = 0.0
        LIVE_CONFIG["PREMARKET_FINAL_SIGNAL"] = "NEUTRAL"
        LIVE_CONFIG["PREMARKET_ENTRY_ATTEMPTED"] = False
        LIVE_CONFIG["PREMARKET_HOLD_ACTIVE"] = False
        LIVE_CONFIG["PREMARKET_SESSION_DATE"] = ""
        KOR_DIVERGENCE_HISTORY = []
        KOR_DIVERGENCE_LAST_SNAPSHOT_TS = 0.0
        KOR_DIVERGENCE_LAST_ALERT_TS = 0.0
        KOR_DIVERGENCE_ACTIVE = ""
        LIVE_CONFIG["KOR_DIVERGENCE_ACTIVE"] = ""
        LIVE_CONFIG["KOR_DIVERGENCE_LAST_ALERT_TS"] = 0.0
        LIVE_CONFIG["_KOR_DIVERGENCE_ACTIVE_TS"] = 0.0

    # --------------------------------------------------------------
    # KOR: 09:00 시작 기준 60분 전부터 5분 간격 데이터 관찰
    #      Telegram 리포트는 장 시작 30분 전부터 10분 간격
    # --------------------------------------------------------------
    if kor_trade_day and "0800" <= kst_time < "0900":
        interval = int(LIVE_CONFIG.get("PREMARKET_SNAPSHOT_INTERVAL_SEC", 300) or 300)
        if now_ts - PREMARKET_LAST_SNAPSHOT_TS.get("KOR", 0.0) >= interval:
            snap = collect_premarket_snapshot("KOR")
            if snap:
                # 08:30부터 10분 간격으로 일반 리포트. 08:50은 최종판단으로 대체.
                if ("0830" <= kst_time < "0850" and
                        now_ts - KOR_PREMARKET_LAST_REPORT_TS >= int(LIVE_CONFIG.get("KOR_PREMARKET_REPORT_INTERVAL_SEC", 600) or 600)):
                    if send_premarket_interval_report("KOR", snap):
                        KOR_PREMARKET_LAST_REPORT_TS = now_ts

    # 서버가 08:30 이후 처음 실행되는 경우에도 즉시 리포트가 가능하도록 별도 체크
    if (kor_trade_day and "0830" <= kst_time < "0850" and
            PREMARKET_HISTORY.get("KOR") and
            now_ts - KOR_PREMARKET_LAST_REPORT_TS >= int(LIVE_CONFIG.get("KOR_PREMARKET_REPORT_INTERVAL_SEC", 600) or 600)):
        if send_premarket_interval_report("KOR", PREMARKET_HISTORY["KOR"][-1]):
            KOR_PREMARKET_LAST_REPORT_TS = now_ts

    # KOR 최종판단: 장 시작 10분 전부터 1회
    if kor_trade_day and "0850" <= kst_time < "0900" and not KOR_NOTIFY_DONE:
        send_premarket_bias("KOR", stage="OPEN")
        KOR_NOTIFY_DONE = True

    # --------------------------------------------------------------
    # USA: NY 09:30 시작 기준 설정된 관찰시간(기본 120분)부터 10분 간격 관찰/리포트
    #       - 데이터 스냅샷: 10분마다
    #       - Telegram 장전 리포트: 10분마다
    #       - Gemini 최종판단: NY 09:20~09:30에 1회
    # --------------------------------------------------------------
    usa_observe_minutes = int(
        LIVE_CONFIG.get("USA_PREMARKET_OBSERVE_MINUTES", 120) or 120
    )
    usa_open_dt = datetime.combine(
        now_ny.date(),
        dtime(hour=9, minute=30),
        tzinfo=ZoneInfo("America/New_York"),
    )
    usa_premarket_start = (usa_open_dt - timedelta(minutes=usa_observe_minutes)).strftime("%H%M")

    if usa_trade_day and usa_premarket_start <= ny_time < "0930":
        interval = int(
            LIVE_CONFIG.get("USA_PREMARKET_SNAPSHOT_INTERVAL_SEC", 600) or 600
        )
        if now_ts - PREMARKET_LAST_SNAPSHOT_TS.get("USA", 0.0) >= interval:
            snap = collect_premarket_snapshot("USA")
            # NY 09:20 회차는 일반 리포트를 생략하고
            # 최신 스냅샷을 포함한 Gemini 최종판단 메시지로 대체한다.
            if snap and not ("0920" <= ny_time < "0930"):
                send_premarket_interval_report("USA", snap)

    # USA 최종판단: NY 09:20~09:30 (DST면 KST 22:20~22:30)
    # 10분 간격 장전 리포트의 마지막 회차를 Gemini 최종판단으로 대체한다.
    if usa_trade_day and "0920" <= ny_time < "0930" and not USA_OPEN_NOTIFY_DONE:
        LIVE_CONFIG["PREMARKET_SESSION_DATE"] = now_ny.strftime("%Y-%m-%d")
        LIVE_CONFIG["PREMARKET_ENTRY_ATTEMPTED"] = False
        LIVE_CONFIG["PREMARKET_HOLD_ACTIVE"] = False
        send_premarket_bias("USA", stage="OPEN")
        USA_OPEN_NOTIFY_DONE = True


def check_market_time():
    """장 시간 검사 및 장마감 임박 시 강제 청산"""
    mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    kst_str = now_kst.strftime("%H%M")
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    ny_str = now_ny.strftime("%H%M")

    if mode == "KOR":
        if "1520" <= kst_str <= "1530":
            if LIVE_CONFIG.get("MARKET_CLOSE_DONE"):
                return False
            if not LIVE_CONFIG.get("MARKET_CLOSE_NOTIFIED"):
                close_msg = "⏰ [장마감 청산] 국내장 마감 임박 (15:20) → 보유 포지션 전량 청산 개시"
                log_to_all(COL_SUMM, close_msg)
                send_telegram_message(close_msg)
                LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
            close_all_positions_at_market_close()
            return False
        elif kst_str < "0900":
            if now_kst.second < 10:
                log_to_file(f"🕘 [KOR 장전] 현재 시각({now_kst.strftime('%H:%M')}) - 09:00 정규장 시작 대기")
            return False
        elif kst_str > "1530":
            if now_kst.second < 10:
                log_to_file(f"🛑 [KOR 장마감] 현재 시각({now_kst.strftime('%H:%M')}) - 정규장 종료")
            return False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False

    elif mode == "USA":
        # 정규장만: 뉴욕 09:30~16:00. 프리/애프터/한투 주간 데이타임 없음
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        ny_str = now_ny.strftime("%H%M")
        if now_ny.weekday() >= 5:
            if now_ny.second < 10:
                log_to_file(f"🛑 [USA 주말] 뉴욕 {now_ny.strftime('%H:%M')}")
            return False
        if "0930" <= ny_str < "1545":
            LIVE_CONFIG["USA_SESSION"] = "REGULAR"
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True
        if "1545" <= ny_str <= "1600":
            if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                close_msg = (
                    f"⏰ [장마감 청산] 미국 정규장 마감 임박 (뉴욕 {now_ny.strftime('%H:%M')}) → 전량 청산"
                )
                log_to_all(COL_SUMM, close_msg)
                send_telegram_message(close_msg)
                close_all_positions_at_market_close()
            return False
        if now_ny.second < 10:
            kst = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%H:%M")
            log_to_file(
                f"🛑 [USA 장외] NY {now_ny.strftime('%H:%M')} / KST {kst} "
                f"— 정규장만 (NY 09:30~16:00, DST면 한국 22:30~05:00)"
            )
        return False

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    return True


def resolve_session_mode():
    """AUTO: 국장 08:50~15:30 KST → NONE → USA 정규 09:30~16:00 ET. 시트 KOR/USA/NONE은 고정."""
    raw = str(
        LIVE_CONFIG.get("RAW_CURRENT_MODE")
        or LIVE_CONFIG.get("MarketType")
        or "AUTO"
    ).strip().upper()
    if raw == "WAIT":
        raw = "NONE"
    if raw in ("TREND", "SIDEWAYS", "", "AUTO"):
        raw = "AUTO"
    if raw in ("KOR", "USA", "NONE"):
        return raw, raw

    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    kst_wd = now_kst.weekday()
    kst_t = now_kst.strftime("%H%M")
    if kst_wd < 5 and "0850" <= kst_t < "1530":
        return "AUTO", "KOR"
    if is_usa_regular_hours(now_ny):
        return "AUTO", "USA"
    return "AUTO", "NONE"


def log_mode_keepalive(mode, raw_mode=None):
    """같은 모드 유지 로그는 일정 간격으로만 남긴다."""
    key = f"{mode}:{raw_mode}"
    now_ts = time.time()
    last_ts = _LAST_MODE_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < MODE_KEEPALIVE_LOG_INTERVAL_SEC:
        return
    _LAST_MODE_KEEPALIVE_LOG[key] = now_ts
    # AUTO는 시트의 원시 설정값일 뿐, 실제 적용 시장을 표시할 때는
    # 절대로 AUTO를 노출하지 않는다.
    display_mode = str(mode or "NONE").upper()
    if display_mode == "AUTO":
        resolved = str(
            LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE")
            or LIVE_CONFIG.get("CURRENT_MODE")
            or "NONE"
        ).upper()
        display_mode = resolved if resolved in ("KOR", "USA", "NONE") else "NONE"
    log_to_file(f"ℹ️ [MODE] 유지: {display_mode} (MarketType={display_mode})")


def log_event_keepalive(key, msg, interval_sec=EVENT_KEEPALIVE_LOG_INTERVAL_SEC):
    """반복 상태 이벤트는 일정 간격으로만 남긴다."""
    now_ts = time.time()
    last_ts = _LAST_EVENT_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < interval_sec:
        return
    _LAST_EVENT_KEEPALIVE_LOG[key] = now_ts
    log_to_file(msg)

def update_hybrid_market_mode():
    """시장 모드 자동 전환 (AUTO / KOR / USA / NONE)"""
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV

    try:
        raw_mode, target_mode = resolve_session_mode()

        LIVE_CONFIG["CURRENT_MODE"] = target_mode
        LIVE_CONFIG["RAW_CURRENT_MODE"] = raw_mode

        if target_mode == "USA":
            CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            sync_resolved_engine_display("USA")
        elif target_mode == "KOR":
            CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            sync_resolved_engine_display("KOR")

        if target_mode != CURRENT_MODE:
            old_mode = CURRENT_MODE
            CURRENT_MODE = target_mode

            # =====================================================
            # KOR
            # =====================================================
            if target_mode == "KOR":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                msg = (
                    f"🇰🇷 [MODE] {old_mode} → "
                    f"KOR 정규장 (KST 09:00~15:30)"
                )

                log_to_all(COL_SUMM, msg)
                send_telegram_message(msg)

            # =====================================================
            # USA
            # =====================================================
            elif target_mode == "USA":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                msg = (
                    f"🇺🇸 [MODE] {old_mode} → "
                    f"USA 정규장 (NY 09:30~16:00)"
                )

                log_to_all(COL_SUMM, msg)
                send_telegram_message(msg)

            # =====================================================
            # NONE
            # =====================================================
            elif target_mode == "NONE":
                sync_resolved_engine_display("NONE")
                msg = (
                    f"☕ [MODE] {old_mode} → "
                    f"NONE (거래시장 없음 | MarketType=NONE)"
                )

                log_to_file(msg)

        else:
            log_mode_keepalive(CURRENT_MODE, raw_mode)

    except Exception as e:
        log_to_file(
            f"❌ [MODE] update_hybrid_market_mode 오류: {e}"
        )



# ==============================================================================
# 13. Risk / Stop-Loss Thread
# ==============================================================================
def _lev_inv_sets():
    lev = {str(KOR_LEV).upper(), str(USA_LEV).upper(), str(CURRENT_LEV or "").upper()}
    inv = {str(KOR_INV).upper(), str(USA_INV).upper(), str(CURRENT_INV or "").upper()}
    return lev, inv


def position_aligned_with_trend(ticker: str) -> bool:
    """엔진 방향과 보유 종목이 같으면 True (손절하지 않음)."""
    trend = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()
    t = str(ticker or "").strip().upper()
    lev, inv = _lev_inv_sets()
    if trend == "BULLISH" and t in lev:
        return True
    if trend == "BEARISH" and t in inv:
        return True
    return False


def position_on_correct_st_side(ticker: str) -> bool:
    """가격이 ST 올바른 쪽에 있으면 소프트스탑 매도 금지."""
    t = str(ticker or "").strip().upper()
    lev, inv = _lev_inv_sets()
    st_val = float(LIVE_CONFIG.get("SUPER_TREND_VALUE") or 0)
    st_dir = LIVE_CONFIG.get("SUPER_TREND_DIR")
    px = float(LIVE_CONFIG.get("LAST_PRICE") or 0)
    if st_val <= 0:
        return False
    if t in lev and (st_dir == 1 or st_dir == 1.0 or str(st_dir) == "1"):
        if px <= 0 or px >= st_val:
            return True
    if t in inv and (st_dir == -1 or st_dir == -1.0 or str(st_dir) == "-1"):
        if px <= 0 or px <= st_val:
            return True
    return False


def check_market_trend_reversal(ticker: str, mode: str = "KOR") -> bool:
    """
    대장주/지수 추세 확인 → 소프트스탑 매도 유예 여부
    True = 유예(Hold), False = 즉시 매도
    """
    try:
        ref_ticker = "005930" if mode == "KOR" else "SOXL"
        df = fetch_market_dataframe(ref_ticker, mode=mode)

        if df is not None and not df.empty and len(df) >= 2:
            price_col = "stck_prpr" if "stck_prpr" in df.columns else "close"
            c_now = float(df[price_col].iloc[-1])
            # open 컬럼이 없을 수 있으므로 이전 종가로 대체
            o_now = float(df[price_col].iloc[-2]) if len(df) >= 2 else c_now

            is_bullish = c_now > o_now
            is_bearish = c_now < o_now

            if ticker in (KOR_LEV, USA_LEV):
                return is_bullish
            elif ticker in (KOR_INV, USA_INV):
                return is_bearish
    except Exception as e:
        log_to_file(f"⚠️ [TREND_CHECK] 추세 확인 실패: {e}")
    return False


def _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=0.0):
    """손절 주문 실행 및 전역 상태 업데이트"""
    global TODAY_LOSS_COUNT, CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    if is_observation_mode():
        log_to_all(COL_SUMM, f"👁️ [관망 모드] {ticker} 하드/소프트스탑 조건 도달했으나 실주문 및 손절 카운트 차단됨")
        return False

    with STATE_LOCK:
        STOP_LOSS_IN_PROGRESS = True

    try:
        sell_qty = int(qty) if bal_mode == "KOR" else qty
        # is_manual=False: 관망 모드에서 손절 실주문 금지 (텔레그램 수동만 통과)
        success = execute_order(ticker, "SELL", sell_qty, is_manual=False, mode=bal_mode)

        if success:
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails.pop(str(ticker).upper(), None)
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            BALANCE_REFRESH_REQUESTED = True
            order_result=LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
            if bool(order_result.get("fully_filled",False)):
                record_full_sell_pnl(ticker, source="STOP")
            else:
                log_to_file(f"⚠️ [STOP] {ticker} 부분체결 → 전량 청산 전 손익 확정하지 않음")
            return True
        else:
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails[str(ticker).upper()] = time.time() + 30
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            log_to_all(COL_SUMM, f"❌ [STOP_LOSS_FAIL] {ticker} 손절 주문 실패 — 30초 후 재시도")
            return False
    finally:
        with STATE_LOCK:
            STOP_LOSS_IN_PROGRESS = False



# ==============================================================================
# 14. Telegram Command Handler
# ==============================================================================
def get_telegram_updates(offset=None):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    params = {"timeout": 5, "offset": offset}
    try:
        res = requests.get(url, params=params, timeout=10).json()
        if res.get("ok"):
            return res.get("result", [])
    except Exception:
        pass
    return []


def run_switch(mode, buy_ticker, label, source="SWITCH"):
    """전량 매도 후 buy_ticker 매수. /sw 수동 전환 공용.

    ★ 9.22.2: 자동매매 대상 LEV/INV 두 종목만 전환한다.
    계좌의 다른 보유종목(NVDA/AAPL/삼성전자 등)은 절대 매도하지 않는다.
    """
    global STOP_LOSS_COOLDOWN_UNTIL, MANUAL_PROTECTED_TICKERS

    mode = mode if mode in ("KOR", "USA") else (
        CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"
    )

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV
    managed_tickers = {str(target_lev).upper(), str(target_inv).upper()}

    # 호출자가 다른 종목을 지정해도 현재 시장의 LEV/INV 외 종목은 차단한다.
    requested_ticker = str(buy_ticker or "").strip().upper()
    if requested_ticker not in managed_tickers:
        log_to_file(
            f"🛑 [{source}] 허용되지 않은 전환 대상 차단 | "
            f"mode={mode} requested={requested_ticker} "
            f"allowed={sorted(managed_tickers)}"
        )
        send_telegram_message(
            f"🛑 [{source}] 전환 차단\n"
            f"• 시장: {mode}\n"
            f"• 허용 대상: {target_lev} / {target_inv}\n"
            f"• 요청 종목: {requested_ticker or '-'}"
        )
        return False

    # /sw 전환은 현재 시장에서 운용하는 LEV/INV 쌍만 청산한다.
    _, _, holdings = account_balance(mode=mode, force=True)
    holdings = holdings or {}
    STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
    send_telegram_message(f"🔄 [{source}] {mode} {label} 전환 중...")

    sold_any = False
    for ticker in (target_lev, target_inv):
        data = holdings.get(ticker) or holdings.get(str(ticker).upper()) or {}
        raw_qty = float(data.get("qty", 0) or 0)
        sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
        if sell_qty <= 0:
            continue

        order_price = fetch_current_price(ticker, mode=mode) if mode == "USA" else None
        res = execute_order(
            ticker,
            "SELL",
            sell_qty,
            order_price=order_price,
            is_manual=True,
            mode=mode,
        )
        log_to_file(
            f"💰 [{source}][{ticker}] 매도 {sell_qty}주 {'OK' if res else 'FAIL'}"
        )
        if res:
            order_result = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
            sold_any = True
            sold_ok = wait_until_sold(
                ticker,
                mode,
                timeout=8.0 if not bool(order_result.get("fully_filled", False)) else 5.0,
                interval=0.5,
            )
            if not sold_ok:
                send_telegram_message(
                    f"🛑 [{source}] {ticker} 전량 매도 체결 확인 실패 "
                    f"→ {buy_ticker} 신규 매수 금지"
                )
                return False

    if sold_any:
        time.sleep(0.35)

    # 매도 체결 후 같은 LEV/INV 계열만 다시 확인한다.
    _, _, post_holdings = account_balance(mode=mode, force=True)
    post_holdings = post_holdings or {}
    residuals = []
    for ticker in (target_lev, target_inv):
        info = post_holdings.get(ticker) or post_holdings.get(str(ticker).upper()) or {}
        q = float(info.get("qty", 0) or 0)
        if q > 0:
            residuals.append(f"{ticker}:{q:g}")

    if residuals:
        send_telegram_message(
            f"🛑 [{source}] 전환 중단\n"
            f"• LEV/INV 잔량 확인: {', '.join(residuals)}\n"
            f"• 목표 {buy_ticker} 신규 매수 금지"
        )
        return False

    res = execute_buy(buy_ticker, mode=mode, is_manual=True, fast=True)
    LIVE_CONFIG["HUMAN_ASK_AGAINST"] = True
    if res:
        protect_sec = float(LIVE_CONFIG.get("MANUAL_PROTECT_SEC", 180) or 180)
        protected = LIVE_CONFIG.get("MANUAL_PROTECTED_UNTIL") or {}
        protected[buy_ticker] = time.time() + max(0.0, protect_sec)
        LIVE_CONFIG["MANUAL_PROTECTED_UNTIL"] = protected
        MANUAL_PROTECTED_TICKERS.add(buy_ticker)
        send_telegram_message(
            f"✅ [{source} 완료] {buy_ticker} ({label}) 매수 완료\n"
            f"🛡️ 자동 손절 {protect_sec:.0f}초 보호 적용"
        )
        return True

    send_telegram_message(
        f"⚠️ [{source}] {buy_ticker} 매수 결과: 실패 또는 잔고 부족"
    )
    return False
def run_manual_ai_brain(market: str, chat_id=None) -> bool:
    """
    Telegram /ai 수동 호출:
    장중 자동 AI BRAIN(Quant → Gemini → 최종판정 → 실행)과 동일한
    판단/상태 갱신을 즉시 1회 수행한다.
    """
    market = str(market or "").upper().strip()
    if market not in ("KOR", "USA"):
        market = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if market == "USA" else KOR_LEV

    try:
        df_lev = fetch_market_dataframe(target_lev, mode=market)
    except Exception as e:
        log_to_file(f"⚠️ [/ai] {market} 시세 조회 실패: {type(e).__name__}: {e}")
        send_telegram_message(f"⚠️ /ai {market} 시세 조회 실패: {e}")
        return False

    if df_lev is None or df_lev.empty or len(df_lev) < 2:
        n = 0 if df_lev is None or df_lev.empty else len(df_lev)
        send_telegram_message(f"⚠️ /ai {market} 분봉 데이터 부족 (n={n})")
        return False

    try:
        quant_result = master_quant_engine(df_lev)
        quant_signal = _ai_norm_direction(
            quant_result.get("TREND_DIRECTION", "NEUTRAL")
        )
        reason = quant_result.get("REASON", "사유 없음")

        if quant_signal not in ("BULLISH", "BEARISH"):
            msg = (
                f"🧠 [/ai] {market}\n"
                f"📊 기술신호: ⚪ 중립\n"
                f"• {reason}\n"
                f"⏸️ Gemini 호출/신규매매: 없음"
            )
            log_to_file(msg.replace("\n", " | "))
            send_telegram_message(msg)
            return False

        now_ts = time.time()

        # 5분 자동 호출과 동일하게 호출 시각을 먼저 기록한다.
        LIVE_CONFIG["TREND_DIRECTION"] = quant_signal
        LIVE_CONFIG["AI_BRAIN_LAST_TS"] = now_ts

        ai_pipeline, ai_final = evaluate_ai_for_signal(
            df=df_lev,
            mode=market,
            quant_result=quant_result,
        )

        ai_msg = format_ai_decision_message(
            market_type=market,
            pipeline=ai_pipeline,
        )

        gemini_original_direction = _ai_norm_direction(
            ai_final.get("direction", "NEUTRAL")
        )
        LIVE_CONFIG["AI_ORIGINAL_DIRECTION"] = gemini_original_direction

        entry_allowed = bool(ai_final.get("entry_allowed", False))
        retry_sec = float(
            LIVE_CONFIG.get("AI_BRAIN_RETRY_SEC", 300) or 300
        )

        if not entry_allowed:
            LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = f"{market}|{quant_signal}"
            LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = (
                time.time() + max(60.0, retry_sec)
            )
        else:
            LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
            LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0

        decision_signal = _ai_norm_direction(
            ai_final.get("direction", "NEUTRAL")
        )
        final_exec_signal = (
            decision_signal
            if decision_signal in ("BULLISH", "BEARISH")
            else quant_signal
        )

        auto_on = not is_observation_mode()
        kst = datetime.now(ZoneInfo("Asia/Seoul"))
        ny = datetime.now(ZoneInfo("America/New_York"))
        market_open = (
            (market == "KOR" and 9 <= kst.hour < 15)
            or (market == "USA" and is_usa_regular_hours(ny))
        )

        trade_result = None
        if auto_on and market_open and not TRADING_SHUTDOWN_TODAY:
            trade_result = execute_decision(
                final_exec_signal,
                df=df_lev,
                quant_result=quant_result,
                initial_entry_signal=decision_signal,
                initial_entry_allowed=entry_allowed,
            )

        if auto_on and market_open:
            status = (
                f"🤖 자동매매 실행 결과: "
                f"{'실행/처리' if trade_result else '보류/차단'}"
            )
        else:
            status = "👁️ 분석만 수행 (장외/장전 또는 자동매매 OFF)"

        manual_msg = (
            f"🔎 [/ai 수동 재평가] {market}\n"
            f"📊 Quant: {'🟢 상승' if quant_signal == 'BULLISH' else '🔴 하락'}\n"
            f"{ai_msg}\n"
            f"🎯 최종 실행 후보: {final_exec_signal}\n"
            f"• {status}\n"
            f"• 다음 자동 Gemini: "
            f"{'NEUTRAL이면 5분 후 재평가' if gemini_original_direction == 'NEUTRAL' else '동일 방향 유지 시 5분 재호출 없음'}"
        )
        log_to_file(manual_msg.replace("\n", " | "))
        send_telegram_message(manual_msg)
        return True

    except Exception as e:
        log_to_file(
            f"⚠️ [/ai] {market} AI BRAIN 수동 재평가 실패: "
            f"{type(e).__name__}: {e}"
        )
        send_telegram_message(f"⚠️ /ai {market} Gemini 재평가 실패: {e}")
        return False


def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    global MANUAL_PROTECTED_TICKERS, STOP_LOSS_COOLDOWN_UNTIL
    global TODAY_TRADE_COUNT, BUY_DISABLED, CONSECUTIVE_LOSS_COUNT, TODAY_CUMULATIVE_LOSS_PCT

    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    try:
        sync_sheet_settings()
        log_to_file("🔄 [TELEGRAM] 메시지 수신에 따른 구글 시트 자동 동기화 완료")
    except Exception as e:
        log_to_file(f"⚠️ [TELEGRAM] 구글 싱크 중 오류: {e}")

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    if cmd in ["/help", "/도움말"]:
        msg = (
            "🤖 WaveEngine 텔레그램 명령어 안내\n\n"
            "• /help 또는 /도움말 : 명령어 안내\n"
            "• /status 또는 /상태 : 시스템 현황 및 잔고 조회\n"
            "• /reset 또는 /리셋 : 당일 셧다운/손절횟수/보호종목 등 상태 변수 초기화\n"
            "• /sync 또는 /싱크 : 구글 시트 설정값 즉시 동기화\n"
            "• /ai : 15:30 후=미장, 미장 정규 종료(새벽)~국장=국장\n"
            "• /ai usa / /ai kor : 시장 지정\n"
            "• /mode kor / /mode usa / /mode auto : 매매 시장 모드 변경\n"
            "• /stop : 자동 매매 전체 즉시 중지 (매수/매도 모두 정지)\n"
            "• /stop2 : 신규 매수만 중지 (기존 포지션 매도는 정상 실행)\n"
            "• /start : 매매 엔진 재개, 매수 금지 해제 및 셧다운 해제\n"
            "• /buy [lev/inv] [가격] : 지정 종목 지정가(시장가 아님) 매수\n"
            "• /sell : 현재 모드 보유 종목 전량 매도\n"
            "• /sell [lev/inv] [가격] : 지정 종목 지정가(시장가 아님) 매도\n"
            "• /sw : 보유 포지션 반대 전환 (인버스→레버리지 / 레버리지→인버스)\n"
            "• /sw lev 또는 /switch lev : 전량 매도 후 레버리지 매수\n"
            "• /sw inv 또는 /switch inv : 전량 매도 후 인버스 매수\n"
            "• /auto on : 자동매매 ON (실주문 허용)\n"
            "• /at on : /auto on 단축 명령\n"
            "• /auto off : 자동매매 OFF → 관망 모드\n"
            "• /auto : 현재 자동매매 상태 조회\n"
            "• /geo on [사유] : GEOPOLITICAL SHOCK ON (신규 자동매수 차단, 매도 허용)\n"
            "• /geo off : GEOPOLITICAL SHOCK OFF\n"
            "• /geo : 현재 GEOPOLITICAL SHOCK 상태 조회\n"
        )
        send_telegram_message(msg)

    elif cmd in ["/geo", "/geopolitical", "/지정학"]:
        arg = parts[1].lower() if len(parts) >= 2 else ""
        reason = " ".join(parts[2:]).strip() if len(parts) >= 3 else ""
        if arg in ("on", "1", "true", "enable", "enabled", "발동"):
            status = set_geopolitical_shock(True, reason=reason or "수동 Risk Event")
            send_telegram_message(
                "🚨 [GEOPOLITICAL SHOCK] ON\n"
                "• 신규 자동매수: 🔴 차단\n"
                "• 기존 포지션 매도/손절: 🟢 허용\n"
                "• 수동 /buy /sw: 🟢 허용\n"
                f"• 사유: {LIVE_CONFIG.get('GEOPOLITICAL_SHOCK_REASON', '') or '수동 Risk Event'}\n"
                f"• 상태: {status}"
            )
        elif arg in ("off", "0", "false", "disable", "disabled", "해제"):
            status = set_geopolitical_shock(False)
            send_telegram_message(
                "🟢 [GEOPOLITICAL SHOCK] OFF\n"
                "• 신규 자동매수: 정상 허용\n"
                f"• 상태: {status}"
            )
        else:
            send_telegram_message(
                "🚨 [GEOPOLITICAL SHOCK] 상태\n"
                f"• {geopolitical_shock_status_text()}\n\n"
                "사용법:\n"
                "/geo on [사유]\n"
                "/geo off"
            )

    elif cmd in ["/re","/reset", "/리셋"]:
        reset_daily_variables()
        BUY_DISABLED = False
        STOP_LOSS_COOLDOWN_UNTIL = 0
        MANUAL_PROTECTED_TICKERS.clear()
        LIVE_CONFIG["_LAST_FLAT_FILL"] = None
        LIVE_CONFIG["_LAST_OBS_DECISION"] = None

        try:
            account_balance(mode="ALL", force=True)
        except Exception:
            pass

        max_c = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3) or 3)
        max_p = float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)
        log_to_file("🔄 [RESET] 텔레그램 /reset — 셧다운·연속손실·누적손실 초기화")
        send_telegram_message(
            "🔄 /reset 완료 — 당일 리스크 상태 초기화\n\n"
            "• 당일 셧다운: 🟢 해제\n"
            "• 매수: 🟢 허용\n"
            f"• 연속 손실: 0 / {max_c}\n"
            f"• 누적 손실률: 0.00% / {max_p:.2f}%\n"
            "• 당일 손절·매매 횟수: 0\n"
            "• 손절 쿨다운·보호종목: 초기화"
        )

    elif cmd in ["/sy","/sync", "/싱크", "/sheet"]:
        send_telegram_message("🔄 구글 시트 설정 동기화를 시작합니다...")
        try:
            sync_sheet_settings()
            send_telegram_message("✅ 구글 시트 설정값 동기화가 완료되었습니다.")
        except Exception as e:
            send_telegram_message(f"❌ 구글 시트 동기화 실패:\n<code>{e}</code>")

    elif cmd in ["/ai","/ge","/gem", "/gemini"]:
        # /ai는 장전 리포트가 아니라 장중 AI BRAIN 수동 재평가다.
        arg = parts[1].lower() if len(parts) >= 2 else ""
        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        hhmm = now_kst.strftime("%H%M")

        if arg in ("usa", "us", "미장", "soxl"):
            market = "USA"
        elif arg in ("kor", "kr", "국장"):
            market = "KOR"
        elif "0850" <= hhmm < "1530":
            market = "KOR"
        elif is_usa_regular_hours(now_ny) or hhmm >= "1530":
            market = "USA"
        else:
            market = "KOR"

        send_telegram_message(
            f"🧠 /ai 즉시 재평가 | {market} | KST {now_kst.strftime('%H:%M')}"
        )
        run_manual_ai_brain(market, chat_id=chat_id)

    elif cmd in ["/auto", "/at", "/자동"]:
        # 자동매매 상태의 단일 진입점. 서버 시작 기본값은 OFF = 관망.
        global OBSERVATION_MODE
        arg = parts[1].lower() if len(parts) >= 2 else ""

        if arg in ("on", "true", "1", "auto", "자동"):
            OBSERVATION_MODE = False
            LIVE_CONFIG["OBSERVATION_MODE"] = False
            LIVE_CONFIG["STOP_ARM_TS"] = time.time() + 180
            send_telegram_message(
                "🤖 자동매매 ON → AUTO 모드\n"
                "엔진 신호에 따라 실제 매수/매도가 실행됩니다.\n"
                "※ 3분간 기존 포지션 손절 유예. BULLISH+레버리지 / BEARISH+인버스는 손절하지 않습니다."
            )
        elif arg in ("off", "false", "0", "관망"):
            OBSERVATION_MODE = True
            LIVE_CONFIG["OBSERVATION_MODE"] = True
            send_telegram_message(
                "👁️ 자동매매 OFF → 관망 모드\n"
                "신호는 계속 확인하지만 신규 자동 실주문은 차단합니다.\n"
                "수동 매매: /sw /buy /sell"
            )
        else:
            auto_on = not is_observation_mode()
            send_telegram_message(
                f"🤖 자동매매: {'ON' if auto_on else 'OFF'}\n"
                f"• 현재 모드: {'AUTO' if auto_on else 'OB (관망)'}\n"
                "• 변경: /auto on 또는 /auto off"
            )

    elif cmd in ["/st","/status", "/상태"]:
        k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = account_balance(mode="ALL", force=True)

        def _fmt_holdings(holdings, currency_prefix=""):
            lines = []
            for tk, data in holdings.items():
                lines.append(f"   └ {tk}: {data['qty']}주 (평단: {currency_prefix}{data['avg_price']:,.2f})")
            return "\n".join(lines) if lines else "   └ 보유 종목 없음"

        if not IS_ENGINE_RUNNING:
            buy_status_str = "🔴 전체 정지 (/stop)"
        elif BUY_DISABLED:
            buy_status_str = "🟠 매수 금지 중 (/stop2)"
        else:
            buy_status_str = "🟢 정상 작동"

        msg = (
            f"📊 WaveEngine 시스템 상태 보고\n\n"
            f"• 시장 모드: {CURRENT_MODE}\n"
            f"• 자동매매: {'🟢 ON' if not is_observation_mode() else '🔴 OFF (관망모드)'}\n"
            f"• 엔진 상태: {'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 매수 상태: {buy_status_str}\n"
            f"• 적용 엔진: {LIVE_CONFIG.get('CURRENT_RESOLVED_MARKET_TYPE', 'UNKNOWN')}\n"
            f"• 당일 셧다운: {'🔴 발동됨 (매매불가, /reset 으로 해제)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n"
            f"• GEOPOLITICAL SHOCK: {geopolitical_shock_status_text()}\n\n"
            f"🇰🇷 국내 (KOR)\n"
            f"• 총 평가금: ₩{k_tot:,.0f}\n"
            f"• 예수금: ₩{k_cash:,.0f} (예비금 ₩{float(LIVE_CONFIG.get('RESERVE_CASH', 0) or 0):,.0f} 제외하고 매수)\n"
            f"• 보유:\n{_fmt_holdings(k_hold, '₩')}\n\n"
            f"🇺🇸 해외 (USA)\n"
            f"• 총 평가금: ${u_tot:,.2f}\n"
            f"• 외화 예수금: ${u_cash:,.2f}\n"
            f"• 보유:\n{_fmt_holdings(u_hold, '$')}\n\n"
            f"💰 매매\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회\n"
            f"• 연속 손실: {CONSECUTIVE_LOSS_COUNT} / {int(LIVE_CONFIG.get('MAX_CONSECUTIVE_LOSS', 3) or 3)}\n"
            f"• 실제 Equity 손실률: {float((LIVE_CONFIG.get('DAILY_EQUITY_LOSS_PCT') or {}).get(mode, 0) or 0):.2f}% / {float(LIVE_CONFIG.get('MAX_DAILY_LOSS_PERCENT', 1.5) or 1.5):.2f}%"
        )
        send_telegram_message(msg)

    elif cmd in ["/mo","/mode"]:
        if len(parts) > 1:
            target_mode = parts[1].upper()
            if target_mode in ["KOR", "USA", "NONE", "WAIT"]:
                target_mode = "NONE" if target_mode == "WAIT" else target_mode
                LIVE_CONFIG["RAW_CURRENT_MODE"] = target_mode
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                update_hybrid_market_mode()
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경됨")
                send_telegram_message(
                    f"✅ 매매 모드가 수동 [{target_mode}] 모드로 변경되었습니다.\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            elif target_mode == "AUTO":
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                update_hybrid_market_mode()
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 AUTO로 전환됨")
                send_telegram_message(
                    f"🔄 매매 모드가 [AUTO]로 전환되었습니다.\n"
                    f"• 현재 판정 모드: {CURRENT_MODE}\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            else:
                send_telegram_message("❌ 올바른 모드를 입력하세요 (예: /mode kor, /mode usa, /mode none, /mode auto)")
        else:
            raw_m = str(LIVE_CONFIG.get("RAW_CURRENT_MODE", LIVE_CONFIG.get("CURRENT_MODE", "NONE")) or "NONE").upper()
            display_m = raw_m
            if display_m == "AUTO":
                resolved_m = str(
                    LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE")
                    or LIVE_CONFIG.get("CURRENT_MODE")
                    or "NONE"
                ).upper()
                display_m = resolved_m if resolved_m in ("KOR", "USA", "NONE") else "NONE"
            send_telegram_message(f"ℹ️ 현재 실행 모드: {CURRENT_MODE}\n• 실제 적용 시장: {display_m}")

    elif cmd in ["/stop", "/중지"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지")
        send_telegram_message("⛔ 자동 매매 엔진이 일시 정지되었습니다. (매수/매도 전체 중지)")

    elif cmd in ["/stop2", "/매수중지"]:
        BUY_DISABLED = True
        log_to_file("🟠 [ENGINE] 텔레그램 명령으로 신규 자동 매수만 중지")
        send_telegram_message(
            "🟠 신규 자동 매수가 중지되었습니다.\n"
            "<i>※ 기존 보유 종목의 자동 익절/손절/스케줄 매도는 계획대로 계속 작동합니다.</i>"
        )

    elif cmd in ["/start", "/시작"]:
        IS_ENGINE_RUNNING = True
        BUY_DISABLED = False
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개 및 당일 셧다운 해제")
        send_telegram_message("▶️ 자동 매매 엔진 재개, 신규 매수 허용 및 당일 셧다운 상태가 해제되었습니다.")

    elif cmd in ["/bu", "/buy"]:
        STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
        log_to_file("🛡️ [TELEGRAM] 수동 지정가 매수 명령 수신 — 손절 스레드 60초간 유예")

        # 신규 수동 매수 문법:
        # /buy lev [가격]
        # /buy inv [가격]
        # 수량은 지정하지 않고, 해당 가격으로 잔여 예수금 범위 내 최대 수량을 계산한다.
        if len(parts) != 3:
            send_telegram_message(
                "❌ 사용법: /buy [lev/inv] [가격]\n"
                "예) /buy lev 12000\n"
                "예) /buy inv 35000\n"
                "※ 지정가 주문이며 시장가 주문이 아닙니다."
            )
            return

        symbol_arg = parts[1].lower()
        if symbol_arg in ("lev", "leverage", "레버리지"):
            ticker = target_lev
            label = "레버리지"
        elif symbol_arg in ("inv", "inverse", "인버스"):
            ticker = target_inv
            label = "인버스"
        else:
            send_telegram_message("❌ 종목은 lev 또는 inv만 사용할 수 있습니다.\n예) /buy lev 12000")
            return

        try:
            limit_price = float(str(parts[2]).replace(",", "").strip())
        except (TypeError, ValueError):
            send_telegram_message(f"❌ 지정가가 올바르지 않습니다: {parts[2]}")
            return

        if limit_price <= 0:
            send_telegram_message("❌ 지정가는 0보다 커야 합니다.")
            return

        # KOR은 원 단위 정수, USA는 소수 가격을 허용
        if mode == "KOR":
            limit_price = int(round(limit_price))
        else:
            limit_price = round(limit_price, 2)

        try:
            reserve_cash = (
                float(LIVE_CONFIG.get("RESERVE_CASH_USD", 0) or 0)
                if mode == "USA"
                else float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0)
            )

            buy_qty = int(get_buy_qty_with_retry(
                ticker,
                limit_price,
                mode=mode,
                reserve_cash=reserve_cash,
                retries=4,
                gap=0.5,
            ) or 0)
        except Exception as e:
            log_to_file(f"❌ [TELEGRAM BUY] 지정가 매수 가능수량 계산 실패: {e}")
            send_telegram_message(f"❌ [{ticker}] 지정가 매수 가능수량 계산 실패")
            return

        if buy_qty <= 0:
            send_telegram_message(
                f"⚠️ [{ticker}] 지정가 {('₩' + format(limit_price, ',.0f')) if mode == 'KOR' else ('$' + format(limit_price, ',.2f'))} "
                "매수 가능 수량이 0주입니다."
            )
            return

        price_text = f"₩{limit_price:,.0f}" if mode == "KOR" else f"${limit_price:,.2f}"
        send_telegram_message(
            f"🛒 [{ticker}] {label} 지정가 매수 주문\n"
            f"• 가격: {price_text}\n"
            f"• 수량: {buy_qty}주\n"
            f"• 시장가 아님 / 잔여 예수금 기준"
        )

        res = execute_order(
            ticker,
            "BUY",
            buy_qty,
            order_price=limit_price,
            is_manual=True,
            mode=mode,
        )

        if res:
            MANUAL_PROTECTED_TICKERS.add(ticker)
            send_telegram_message(
                f"✅ [{ticker}] 지정가 매수 주문 성공\n"
                f"• {price_text} × {buy_qty}주\n"
                f"🛡️ 자동 손절 보호 적용"
            )
        else:
            send_telegram_message(f"❌ [{ticker}] 지정가 매수 주문 실패")

    elif cmd in ["/se", "/sell"]:
        _, _, holdings = account_balance(mode=mode, force=True)
        holdings = holdings or {}

        # /sell 만 입력하면 기존 기능 유지: 현재 모드 보유종목 전량 청산.
        # 이 경로는 기존 자동/수동 청산 기능을 유지하며, 지정가 주문은 /sell lev/inv [가격]을 사용한다.
        if len(parts) == 1:
            if not holdings:
                send_telegram_message(f"⚠️ [{mode}] 보유 중인 종목이 없습니다.")
                return

            send_telegram_message(f"🚨 [{mode}] 보유 종목 전체 매도(전량 청산)를 시작합니다.")
            for ticker, data in list(holdings.items()):
                raw_qty = float(data.get("qty", 0) or 0)
                sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
                if sell_qty > 0:
                    # 기존 /sell 전량 청산은 호환성을 위해 기존 주문가격 경로를 유지한다.
                    price = fetch_current_price(ticker, mode=mode)
                    order_price = price if mode == "USA" else None
                    res = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=order_price,
                        is_manual=True,
                        mode=mode,
                    )
                    send_telegram_message(
                        f"💰 [{ticker}] {sell_qty}주 매도: {'✅ 성공' if res else '❌ 실패'}"
                    )
            return

        # 신규 수동 지정가 매도 문법:
        # /sell lev [가격]
        # /sell inv [가격]
        # 수량은 보유수량 전량으로 처리한다.
        if len(parts) != 3:
            send_telegram_message(
                "❌ 사용법: /sell [lev/inv] [가격]\n"
                "예) /sell lev 12500\n"
                "예) /sell inv 34500\n"
                "※ 지정가 주문이며 시장가 주문이 아닙니다."
            )
            return

        symbol_arg = parts[1].lower()
        if symbol_arg in ("lev", "leverage", "레버리지"):
            ticker = target_lev
            label = "레버리지"
        elif symbol_arg in ("inv", "inverse", "인버스"):
            ticker = target_inv
            label = "인버스"
        else:
            send_telegram_message("❌ 종목은 lev 또는 inv만 사용할 수 있습니다.\n예) /sell lev 12500")
            return

        try:
            limit_price = float(str(parts[2]).replace(",", "").strip())
        except (TypeError, ValueError):
            send_telegram_message(f"❌ 지정가가 올바르지 않습니다: {parts[2]}")
            return

        if limit_price <= 0:
            send_telegram_message("❌ 지정가는 0보다 커야 합니다.")
            return

        if mode == "KOR":
            limit_price = int(round(limit_price))
        else:
            limit_price = round(limit_price, 2)

        holding_qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)
        if holding_qty <= 0:
            send_telegram_message(f"⚠️ [{ticker}] 보유 중인 잔고가 없습니다.")
            return

        sell_qty = int(holding_qty) if mode == "KOR" else int(holding_qty)
        if sell_qty <= 0:
            send_telegram_message(f"⚠️ [{ticker}] 매도 가능한 보유수량이 없습니다.")
            return

        price_text = f"₩{limit_price:,.0f}" if mode == "KOR" else f"${limit_price:,.2f}"
        send_telegram_message(
            f"💰 [{ticker}] {label} 지정가 매도 주문\n"
            f"• 가격: {price_text}\n"
            f"• 수량: {sell_qty}주\n"
            f"• 시장가 아님 / 보유수량 전량"
        )

        res = execute_order(
            ticker,
            "SELL",
            sell_qty,
            order_price=limit_price,
            is_manual=True,
            mode=mode,
        )

        send_telegram_message(
            f"{'✅' if res else '❌'} [{ticker}] 지정가 매도 주문 {'성공' if res else '실패'}\n"
            f"• {price_text} × {sell_qty}주"
        )

    # --------------------------------------------------------------------------
    # 🔄 스위칭: 전량 매도 후 lev/inv 매수 (/sw, /switch, /swich)
    # --------------------------------------------------------------------------
    elif cmd in ["/sw", "/switch", "/swich", "/스위칭"]:
        _, _, holdings = account_balance(mode=mode, force=True)
        holdings = holdings or {}
        lev_qty = float((holdings.get(target_lev) or {}).get("qty", 0) or 0)
        inv_qty = float((holdings.get(target_inv) or {}).get("qty", 0) or 0)

        if len(parts) < 2:
            # /sw 만 치면 보유 포지션의 반대로 스위칭
            if inv_qty > 0 and lev_qty <= 0:
                buy_ticker, label = target_lev, "레버리지"
            elif lev_qty > 0 and inv_qty <= 0:
                buy_ticker, label = target_inv, "인버스"
            elif lev_qty > 0 and inv_qty > 0:
                send_telegram_message(
                    f"⚠️ [{mode}] 레버리지/인버스 둘 다 보유 중입니다.\n"
                    f"• {target_lev} {lev_qty}주 / {target_inv} {inv_qty}주\n"
                    f"/sw lev 또는 /sw inv 로 지정해 주세요."
                )
                return
            else:
                send_telegram_message(
                    f"⚠️ [{mode}] 전환할 보유 포지션이 없습니다.\n"
                    f"/sw lev 또는 /sw inv 로 신규 진입하세요."
                )
                return
        else:
            symbol_arg = parts[1].lower()
            if symbol_arg in ("lev", "leverage", "레버리지"):
                buy_ticker = target_lev
                label = "레버리지"
            elif symbol_arg in ("inv", "inverse", "인버스"):
                buy_ticker = target_inv
                label = "인버스"
            else:
                return

        run_switch(mode, buy_ticker, label, source="SWITCH")

    else:
        if cmd.startswith("/"):
            send_telegram_message(
                f"❌ 알 수 없는 명령어입니다: <code>{cmd}</code>\n\n"
                f"💡 사용 가능한 명령어를 확인하려면 /help 또는 /도움말을 입력하세요."
            )



# ==============================================================================
# 15. Background Threads
# ==============================================================================
def maybe_ask_human_near_st(df, mode: str, signal: str, reason: str):
    """
    ST는 아직 반전되지 않았지만 가격이 ST 근처에서
    현재 엔진 방향과 반대로 움직일 때 사람에게 참고 알림을 보낸다.

    ※ 중요:
       이 함수는 엔진의 방향을 바꾸지 않는다.
       실제 BULLISH/BEARISH 전환은 master_quant_engine의 확정봉 조건이 판단한다.
    """
    if signal not in ("BULLISH", "BEARISH"):
        return

    if "⏳" in str(reason):
        return

    last_ts = float(
        LIVE_CONFIG.get("HUMAN_ASK_TS", 0) or 0
    )

    # 같은 참고 알림 반복 방지: 20분
    if last_ts and (time.time() - last_ts) < 1200:
        return

    price_col = next(
        (
            c
            for c in ["stck_prpr", "close"]
            if c in df.columns
        ),
        None,
    )

    if not price_col:
        return

    closes = pd.to_numeric(
        df[price_col],
        errors="coerce",
    ).dropna()

    if len(closes) < 6:
        return

    st_val = float(
        LIVE_CONFIG.get("SUPER_TREND_VALUE") or 0
    )

    curr = float(closes.iloc[-1])

    if st_val <= 0 or curr <= 0:
        return

    gap = curr - st_val
    gap_pct = (gap / curr) * 100.0

    # 단순한 5분 조정만으로 경고하지 않습니다.
    # 실제 Supertrend 이탈 위험이 있을 때만 경고합니다.
    near_lim = 0.60 if mode == "USA" else 0.40
    if abs(gap_pct) > near_lim:
        return

    move_n = ((float(closes.iloc[-1]) - float(closes.iloc[-6])) / float(closes.iloc[-6])) * 100.0

    # 정상적인 눌림목은 제외하고, ST에 매우 근접하면서 강한 반대 움직임일 때만 경고
    move_need = 0.45 if mode == "USA" else 0.30
    st_risk_gap = 0.08 if mode == "USA" else 0.06
    against = False

    if signal == "BEARISH" and gap < 0 and gap_pct >= -st_risk_gap and move_n >= move_need:
        against = True
        hold_name = "인버스(하락)"
        situation = "ST 아래에서 반등 폭이 커져 반전 위험이 증가했습니다. 아직 BEARISH 확정 전환은 아닙니다."
    elif signal == "BULLISH" and gap > 0 and gap_pct <= st_risk_gap and move_n <= -move_need:
        against = True
        hold_name = "레버리지(상승)"
        situation = "ST 위에서 하락 폭이 커져 ST 이탈 위험이 증가했습니다. 아직 BEARISH 확정 전환은 아닙니다."

    if not against:
        return

    LIVE_CONFIG["HUMAN_ASK_TS"] = time.time()

    market = "국장" if mode == "KOR" else "미장"

    # 기존의 "바꿀지 선택" 표현을 제거하고,
    # 현재 엔진 상태와 실제 전환 확정 조건을 명확하게 표시한다.
    msg = (
        f"⚠️ [경고] {hold_name} 유지 중 — 단기 반대 움직임 감지\n"
        f"• {market} | 현재 {curr:,.2f} / ST {st_val:,.2f} | 간격 {gap_pct:+.2f}%\n"
        f"• 최근 5분 {move_n:+.2f}% | {situation}\n"
        f"• 현재 엔진 방향: {signal}\n"
        f"• 아직 반대 방향 확정 신호는 아닙니다.\n"
        f"• 수동으로 바꾸려면: /sw\n"
        f"• 그대로 유지: 무시"
    )

    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)


def telegram_command_thread():
    log_to_file("📱 [TELEGRAM] 대화형 폴링 멀티스레드 가동 시작\n")
    offset = None
    while True:
        try:
            updates = get_telegram_updates(offset)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message", {})
                text = message.get("text", "")
                chat_id = str(message.get("chat", {}).get("id", ""))
                if str(chat_id) == str(CONFIG.get("CHAT_ID")):
                    handle_telegram_command(text, chat_id)
        except Exception as e:
            log_to_file(f"❌ [TELEGRAM] 폴링 스레드 루프 예외: {e}")
        time.sleep(2)


def _run_premarket_one_shot_entry(mode: str, df=None) -> bool:
    """USA 장 시작 시 장전 Gemini/Quant 최종판단으로 당일 1회만 진입한다."""
    mode = str(mode or "").upper().strip()
    if mode != "USA":
        return False

    signal = str(LIVE_CONFIG.get("PREMARKET_FINAL_SIGNAL") or "NEUTRAL").upper()
    if signal not in ("STRONG_BULLISH", "STRONG_BEARISH"):
        return False
    if bool(LIVE_CONFIG.get("PREMARKET_ENTRY_ATTEMPTED", False)):
        return False

    # 장전 판단은 같은 미국 세션에서만 사용한다.
    session_date = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    if LIVE_CONFIG.get("PREMARKET_SESSION_DATE") != session_date:
        return False

    direction = "BULLISH" if "BULLISH" in signal else "BEARISH"
    strength = "STRONG" if signal.startswith("STRONG_") else "NORMAL"
    LIVE_CONFIG["PREMARKET_ENTRY_ATTEMPTED"] = True

    log_to_file(
        f"🚀 [PREMARKET 1SHOT] USA {signal} → {direction} 진입 | strength={strength}"
    )
    send_telegram_message(
        f"🚀 [장전 1회 진입] USA\n"
        f"• 장전판단: {signal}\n"
        f"• 실행: {'SOXL' if direction == 'BULLISH' else 'SOXS'}\n"
        f"• 장중 방향전환 매매 없이 보유"
    )

    try:
        ok = execute_decision(
            direction,
            df=df,
            quant_result={"TREND_DIRECTION": direction, "REASON": "장전 Gemini 1회 진입"},
            initial_entry_signal=direction,
            initial_entry_allowed=True,
            ignore_open_quiet=True,
        )
        if not ok:
            log_to_file("⚠️ [PREMARKET 1SHOT] 진입 실행 실패 → 당일 추가 자동진입 없음")
        return bool(ok)
    except Exception as e:
        log_to_file(f"❌ [PREMARKET 1SHOT] 실행 예외 → 당일 추가 자동진입 없음: {e}")
        return False


def data_thread():
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    log_boot_to_sheet()
    last_sheet_sync_time = 0
    state_applied_sessions = {}

    while True:
        try:
            now_ts = time.time()

            # 구글 시트 동기화 (10초 주기)
            if now_ts - last_sheet_sync_time > 10:
                try:
                    sync_sheet_settings()
                    last_sheet_sync_time = now_ts
                except Exception as sheet_e:
                    log_to_file(f"⚠️ [DATA_THREAD] 구글 시트 동기화 실패: {sheet_e}")

            update_hybrid_market_mode()
            _, target_mode = resolve_session_mode()

            # =============================================================
            # 휴장일/장외 강제 테스트 모드
            # FORCE_TEST_MARKET=KOR/USA이면 실제 거래일/거래시간과 무관하게
            # 해당 시장 엔진까지 진행시킨다. 단, 주문 실행 여부는
            # OBSERVATION_MODE / BUY_DISABLED 등 기존 안전장치가 결정한다.
            # =============================================================
            force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
            if force_test_market in ("KOR", "USA"):
                if target_mode != force_test_market:
                    log_event_keepalive(
                        "FORCE_TEST_MODE",
                        f"🧪 [FORCE TEST] {target_mode} → {force_test_market} 강제 실행 | 휴장/장외 테스트"
                    )
                target_mode = force_test_market
                LIVE_CONFIG["FORCE_TEST_MARKET_ACTIVE"] = True
            else:
                LIVE_CONFIG["FORCE_TEST_MARKET_ACTIVE"] = False

            CURRENT_MODE = target_mode
            LIVE_CONFIG["CURRENT_MODE"] = target_mode
            mode = target_mode
            if mode == "USA":
                CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            elif mode == "KOR":
                CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            sync_resolved_engine_display(mode)

            if mode in ("KOR", "USA"):
                current_session_key = f"{mode}:{_session_date(mode)}"

                if state_applied_sessions.get(mode) != current_session_key:
                    # 먼저 해당 시장의 거래일을 판단하고,
                    # 그 다음 해당 시장 상태만 복원한다.
                    maybe_rollover_engine_session(mode)
                    apply_saved_engine_state(mode)
                    state_applied_sessions[mode] = current_session_key

            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            try:
                check_pre_market_time()
            except NameError:
                pass

            # ★ 9.21.04: 미국장 장전 뉴스 전용 리포트
            # 19:00 KST부터 10분 간격으로 신규 중요 뉴스만 전송하고,
            # 22:20 KST에 누적 최종 리포트를 1회 전송한다.
            try:
                check_premarket_news_report()
            except Exception as news_e:
                log_to_file(
                    f"⚠️ [PREMARKET NEWS SCHEDULER] {type(news_e).__name__}: {news_e}"
                )

            if not is_running or is_shutdown:
                why = "셧다운" if is_shutdown else "엔진 정지"
                log_to_file(f"ℹ️ [LOOP] {why} | {datetime.now().strftime('%H:%M:%S')}")
                time.sleep(10)
                continue

            force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
            force_test_active = force_test_market in ("KOR", "USA")

            # 휴장일 / NONE 체크
            if mode in ("KOR", "USA") and not force_test_active:
                is_open, reason = is_trading_day(mode=mode)
                if not is_open:
                    log_to_file(f"🛑 [{mode} 장 휴장] {reason} — 60초 후 재확인")
                    time.sleep(60)
                    continue

            if mode == "NONE":
                time.sleep(10)
                continue

            # 미국: 정규장(NY 09:30~16:00)만. 프리/애프터 없음
            # 강제 테스트 모드에서는 거래시간 체크도 우회한다.
            if not force_test_active and not check_market_time():
                now_s = datetime.now().strftime("%H:%M:%S")
                if mode == "KOR":
                    hm = datetime.now().strftime("%H%M")
                    if "1520" <= hm < "1530":
                        log_event_keepalive("KOR_CLOSE_SETTLE", f"🛑 [KOR 마감] now={now_s} | 15:20 청산 구간")
                    elif hm < "0900":
                        log_event_keepalive("KOR_PREOPEN", f"🕘 [KOR 장전] now={now_s} | 09:00부터 슈퍼트렌드")
                    else:
                        log_event_keepalive("KOR_AFTER", f"🛑 [KOR 장마감 후] now={now_s} | 정규장 종료")
                elif mode == "USA":
                    ny = datetime.now(ZoneInfo("America/New_York")).strftime("%H:%M")
                    log_event_keepalive(
                        "USA_OUTSIDE",
                        f"🛑 [USA 장외] now={now_s} NY={ny} | 정규장만 "
                        f"(NY 09:30~16:00 / DST면 한국 22:30~05:00)"
                    )
                else:
                    log_event_keepalive(f"{mode}_OUTSIDE", f"🛑 [{mode} 장외] now={now_s}")
                time.sleep(10)
                continue

            # 국장 개장 직후 K200 선물 ↔ KODEX 실제 가격 방향 괴리 감시
            if mode == "KOR":
                try:
                    monitor_kor_futures_etf_divergence()
                except Exception as div_e:
                    log_to_file(f"⚠️ [KOR DIVERGENCE] 감시 예외: {type(div_e).__name__}: {div_e}")

            now = datetime.now()
            if mode == "KOR" and now.hour < 9:
                log_event_keepalive("KOR_BEFORE_OPEN", f"🕘 [KOR 장전] now={now.strftime('%H:%M:%S')} | 09:00부터 슈퍼트렌드")
                time.sleep(5)
                continue

            # 시세 수신 및 퀀트 분석
            fetch_mode = mode if mode in ("KOR", "USA") else "USA"
            df_lev = fetch_market_dataframe(CURRENT_LEV, mode=fetch_mode)

            if df_lev is None or df_lev.empty or len(df_lev) < 2:
                n = 0 if df_lev is None or df_lev.empty else len(df_lev)
                log_to_file(f"⚠️ [DATA] {mode} {CURRENT_LEV} 분봉 부족 (n={n})")
                time.sleep(5)
                continue

            # USA 장전 1회 전략: 09:20~09:30 NY Gemini 판단으로 장당 1회 진입 후 보유
            if mode == "USA" and LIVE_CONFIG.get("PREMARKET_HOLD_ACTIVE", False):
                _run_premarket_one_shot_entry(mode, df=df_lev)
                # 장전 판단이 있으면 장중 Quant/AI 방향전환 매매를 하지 않는다.
                # 단, check_market_time()이 루프 상단에서 마감 전 전량청산을 계속 처리한다.
                if LIVE_CONFIG.get("PREMARKET_ENTRY_ATTEMPTED", False):
                    time.sleep(10)
                    continue

            # [핵심 수정 1] 이전 신호를 변수에 미리 백업
            prev_signal = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            
            quant_result = master_quant_engine(df_lev)
            new_signal = quant_result.get("TREND_DIRECTION", "NEUTRAL")
            reason = quant_result.get("REASON", "사유 없음")

            # 시스템 로그: 매 루프 파일 기록
            log_to_file(
                f"🔍 [QUANT] {prev_signal} → {new_signal} | "
                f"bars={len(df_lev)} | mode={mode} | {reason}"
            )

            # KOR: 초기 시간 가드 없음. USA: 기존 시초 가드 유지.
            open_quiet = is_session_open_quiet(mode)
            if open_quiet:
                qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
                log_to_file(
                    f"⏳ [OPEN] {mode} 시초 {qmin}분 관망 | "
                    f"{datetime.now().strftime('%H:%M:%S')} 자동매매 없음"
                )
            if (
                not open_quiet
                and new_signal in ("BULLISH", "BEARISH")
                and "⏳" not in str(reason)
            ):
                maybe_ask_human_near_st(df_lev, mode, new_signal, reason)

            real_flip = (
                new_signal != prev_signal
                and new_signal in ("BULLISH", "BEARISH")
                and not open_quiet
                and "⏳" not in str(reason)
                and "시초" not in str(reason)
            )

            # ==========================================================
            # 9.22.6: QUANT → GEMINI 최종의사결정 구조
            #
            # 1) Quant 방향이 BULLISH ↔ BEARISH로 전환되면 Gemini 즉시 호출
            # 2) 같은 방향이 유지되어도 마지막 Gemini 호출 후 5분마다 재평가
            # 3) 첫 유효 BULLISH/BEARISH 신호는 AI_BRAIN_LAST_TS=0이면 즉시 호출
            # 4) 방향 전환은 5분 타이머와 무관하게 즉시 호출
            #
            # 중요:
            # 9.22.5처럼 "Gemini가 신규매매를 보류했을 때만" 5분 재평가하지 않는다.
            # Gemini가 허용했든 보류했든 같은 방향이면 5분마다 다시 확인한다.
            #
            # Quant 자체는 계속 약 10초마다 계산한다.
            # ==========================================================
            now_ts = time.time()
            last_ai_ts = float(
                LIVE_CONFIG.get("AI_BRAIN_LAST_TS", 0.0) or 0.0
            )
            refresh_sec = float(
                LIVE_CONFIG.get("AI_BRAIN_RETRY_SEC", 300) or 300
            )
            # 5분 주기 Gemini 재평가는 "AI가 NEUTRAL로 판단한 경우"에만 수행한다.
            # - Quant BULLISH/BEARISH 전환 → real_flip으로 즉시 호출
            # - Gemini BULLISH/BEARISH 유지 → 반복 호출하지 않음
            # - Gemini NEUTRAL → 마지막 Gemini 판단 후 5분마다 재호출
            # - 최초 Gemini 호출은 AI_ORIGINAL_DIRECTION이 없거나 NEUTRAL이면 허용
            ai_original_direction = _ai_norm_direction(
                LIVE_CONFIG.get("AI_ORIGINAL_DIRECTION", "NEUTRAL")
            )
            periodic_due = (
                ai_original_direction == "NEUTRAL"
                and last_ai_ts > 0.0
                and now_ts - last_ai_ts >= max(60.0, refresh_sec)
            )
            first_ai_due = (
                ai_original_direction == "NEUTRAL"
                and last_ai_ts <= 0.0
            )

            ai_refresh_due = (
                (real_flip or periodic_due or first_ai_due)
                and new_signal in ("BULLISH", "BEARISH")
                and not open_quiet
                and "⏳" not in str(reason)
                and "시초" not in str(reason)
            )

            usa_after = mode == "USA" and (
                bool(LIVE_CONFIG.get("MARKET_CLOSE_DONE"))
                or str(LIVE_CONFIG.get("USA_SESSION", "")).upper() in ("AFTER", "EXT")
            )
            
            if ai_refresh_due:
                # ==========================================================
                # AI BRAIN FINAL DECISION:
                # - Quant 방향 전환 시 즉시 Gemini 재평가
                # - 같은 방향 지속 시 마지막 호출 후 5분마다 재평가
                # - Gemini 허용/보류 여부와 관계없이 5분 타이머는 유지
                # ==========================================================
                LIVE_CONFIG["TREND_DIRECTION"] = new_signal

                # Gemini 호출 시각은 성공/실패와 무관하게 즉시 기록한다.
                # 그래야 API 오류나 JSON 오류가 발생해도 약 10초 루프에서
                # Gemini가 연속 재호출되지 않고 다음 재평가까지 5분 대기한다.
                LIVE_CONFIG["AI_BRAIN_LAST_TS"] = now_ts

                try:
                    ai_pipeline, ai_final = evaluate_ai_for_signal(
                        df=df_lev,
                        mode=mode,
                        quant_result=quant_result,
                    )

                    ai_msg = format_ai_decision_message(
                        market_type=mode,
                        pipeline=ai_pipeline,
                    )

                    # Gemini 원판단을 별도로 보존한다.
                    # 이후 entry_allowed=False 또는 re-entry cooldown으로
                    # ai_final["direction"]이 NEUTRAL로 바뀌더라도
                    # E열에는 Gemini가 처음 판단한 매수/매도를 표시한다.
                    gemini_original_direction = _ai_norm_direction(
                        ai_final.get("direction", "NEUTRAL")
                    )
                    LIVE_CONFIG["AI_ORIGINAL_DIRECTION"] = gemini_original_direction

                    log_to_file(
                        ai_msg.replace("\n", " | ")
                    )

                    if not ai_final.get("entry_allowed", False):
                        block_key = f"{mode}|{new_signal}"
                        retry_sec = float(
                            LIVE_CONFIG.get(
                                "AI_BRAIN_RETRY_SEC",
                                300,
                            )
                            or 300
                        )

                        LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = block_key
                        LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = (
                            time.time() + max(60.0, retry_sec)
                        )
                    else:
                        LIVE_CONFIG["AI_BRAIN_BLOCKED_KEY"] = ""
                        LIVE_CONFIG["AI_BRAIN_BLOCKED_UNTIL"] = 0.0

                    if usa_after and not is_observation_mode():

                        log_to_file(
                            f"🌙 [AFTER] 정규장 마감 후 자동매매 차단 | "
                            f"{prev_signal} → {new_signal} | {reason}"
                        )

                    elif is_observation_mode():

                        decision_signal = _ai_norm_direction(
                            ai_final.get(
                                "direction",
                                "NEUTRAL",
                            )
                        )

                        hint_signal = (
                            decision_signal
                            if decision_signal
                            in (
                                "BULLISH",
                                "BEARISH",
                            )
                            else new_signal
                        )

                        quant_action_text = signal_action_text(new_signal, mode)
                        final_action_text = signal_action_text(
                            decision_signal if decision_signal in ("BULLISH", "BEARISH") else "NEUTRAL",
                            mode,
                        )

                        manual_hint = (
                            "/sw lev  (또는 /sw)"
                            if hint_signal == "BULLISH"
                            else "/sw inv  (또는 /sw)"
                            if hint_signal == "BEARISH"
                            else "/sw  (관망 유지)"
                        )

                        obs_msg = (
                            f"📌 [Quant 신호] "
                            f"{prev_signal} → {new_signal}\n"
                            f"🚨 [Quant 후보 의미] {quant_action_text}\n"
                            f"🎯 [AI 최종 방향] {decision_signal}\n"
                            f"⏸️ [최종 매매] "
                            f"{'매수/레버리지 진입 허용' if decision_signal == 'BULLISH' and ai_final.get('entry_allowed', False) else '매도/인버스 진입 허용' if decision_signal == 'BEARISH' and ai_final.get('entry_allowed', False) else 'WAIT / 신규매매 보류'}\n"
                            f"• 시장: {mode} | {reason}\n"
                            f"{ai_msg}\n"
                            f"• 수동 참고: {manual_hint}"
                        )

                        log_to_all(COL_SUMM, obs_msg)
                        send_telegram_message(obs_msg)

                    else:

                        # AI가 최종으로 선택한 방향을 실제 주문에 사용한다.
                        decision_signal = _ai_norm_direction(
                            ai_final.get(                                "direction",
                                new_signal,
                            )
                        )

                        # 최근 실제 스위칭 직후의 재반전은 추가로 억제한다.
                        last_exec_signal = _ai_norm_direction(
                            LIVE_CONFIG.get("LAST_EXECUTED_SIGNAL", "NEUTRAL")
                        )
                        last_switch_ts = float(
                            LIVE_CONFIG.get("LAST_AI_SWITCH_TS", 0.0) or 0.0
                        )
                        switch_cooldown = float(
                            LIVE_CONFIG.get("AI_FINAL_SWITCH_COOLDOWN_SEC", 300)
                            or 300
                        )
                        cooldown_active = (
                            decision_signal in ("BULLISH", "BEARISH")
                            and last_exec_signal in ("BULLISH", "BEARISH")
                            and decision_signal != last_exec_signal
                            and last_switch_ts > 0
                            and (time.time() - last_switch_ts) < switch_cooldown
                        )

                        if cooldown_active:
                            requested_signal = decision_signal
                            remain = int(
                                max(0, switch_cooldown - (time.time() - last_switch_ts))
                            )
                            ai_final["entry_allowed"] = False
                            ai_final["direction"] = "NEUTRAL"
                            decision_signal = "NEUTRAL"
                            ai_final["action"] = "WAIT"
                            ai_final["reason"] = (
                                f"AI re-entry cooldown {remain}s → "
                                f"급격한 재반전 방지"
                            )
                            log_to_file(
                                f"⏸️ [AI HYSTERESIS] {mode} 재반전 차단 "
                                f"{last_exec_signal}→{requested_signal} remain={remain}s"
                            )

                        # AI_FINAL_DIRECTION은 Gemini 원판단을 유지한다.
                        # cooldown은 실제 실행 decision만 NEUTRAL로 만든다.

                        final_action_text = signal_action_text(
                            decision_signal,
                            mode,
                        )

                        live_msg = (
                            f"🔄 [SIGNAL] "
                            f"{prev_signal} → {new_signal}\n"
                            f"📊 bars={len(df_lev)} | {reason}\n"
                            f"{ai_msg}\n"
                            f"🎯 [FINAL EXEC] "
                            f"{decision_signal}\n"
                            f"🚨 [최종 매매 의미] {final_action_text}"
                        )

                        log_to_all(
                            COL_SUMM,
                            live_msg,
                        )
                        send_telegram_message(
                            live_msg
                        )

                        # --------------------------------------------------
                        # 핵심 변경:
                        # AI가 최초 진입을 WAIT로 막았더라도 기존 포지션이
                        # 반대편에 있으면 먼저 청산한다.
                        #
                        # FINAL이 방향성이면 그 방향을 '현재 최종 후보'로 쓰고,
                        # FINAL이 NEUTRAL이면 Quant의 실제 flip을 청산 트리거로 쓴다.
                        # 단, re-entry cooldown이 활성화된 경우에는
                        # 청산/재진입 모두 멈춘다.
                        #
                        # 청산 후에는 execute_decision 내부에서 최신 데이터로
                        # Quant + AI를 다시 계산한다.
                        # --------------------------------------------------
                        if cooldown_active:
                            log_to_file(
                                f"⏸️ [AI FINAL] {mode} 재반전 cooldown 유지 "
                                f"→ 청산/재진입 모두 보류"
                            )
                        else:
                            effective_signal = (
                                decision_signal
                                if decision_signal in ("BULLISH", "BEARISH")
                                else new_signal
                            )

                            exec_ok = execute_decision(
                                effective_signal,
                                df=df_lev,
                                quant_result=quant_result,
                                initial_entry_signal=decision_signal,
                                initial_entry_allowed=bool(
                                    ai_final.get("entry_allowed", False)
                                ),
                            )

                            if not exec_ok:
                                log_to_file(
                                    f"⏸️ [AI FINAL] {mode} "
                                    f"Quant={new_signal} → FINAL={decision_signal} "
                                    f"| 실행 결과={exec_ok} "
                                    f"| {ai_final.get('reason', '')}"
                                )

                except Exception as ai_e:
                    log_to_file(
                        f"⚠️ [AI BRAIN] 실시간 판단 오류 → "
                        f"기존 Quant 유지 | "
                        f"{type(ai_e).__name__}: {ai_e}"
                    )

                    if usa_after and not is_observation_mode():
                        pass

                    elif is_observation_mode():

                        action_text = signal_action_text(new_signal, mode)
                        manual_hint = (
                            "/sw lev  (또는 /sw)"
                            if new_signal == "BULLISH"
                            else "/sw inv  (또는 /sw)"
                        )

                        obs_msg = (
                            f"📌 [Quant 신호] "
                            f"{prev_signal} → {new_signal}\n"
                            f"🚨 [Quant 후보 의미] {action_text}\n"
                            f"🎯 [AI 최종 방향] 확인불가\n"
                            f"⏸️ [최종 매매] WAIT / 신규매매 보류\n"
                            f"• 시장: {mode} | {reason}\n"
                            f"• 🧠 AI 오류 → 자동매매 보류\n"
                            f"• 수동 참고: {manual_hint}"
                        )

                        log_to_all(COL_SUMM, obs_msg)
                        send_telegram_message(obs_msg)

                    else:

                        live_msg = (
                            f"🔄 [SIGNAL] "
                            f"{prev_signal} → {new_signal}\n"
                            f"📊 bars={len(df_lev)} | {reason}\n"
                            f"• 🧠 AI 오류 → Gemini 최종판단 확인불가\n"
                            f"🎯 [최종 매매] WAIT / 신규매매 보류"
                        )

                        log_to_all(COL_SUMM, live_msg)
                        send_telegram_message(live_msg)
                        log_to_file(
                            f"⏸️ [AI REQUIRED] {mode} Gemini 실패 → "
                            f"Quant 단독 자동매매 금지"
                        )

            else:
                # 관망: 같은 신호 반복 진입 없음
                # 실전: 무포지션이면 해당 신호당 1회만 보완 진입
                if (not is_observation_mode()) and (not usa_after) and (not open_quiet) and new_signal in ("BULLISH", "BEARISH"):
                    try:
                        # AI Gate가 직전 신호를 차단했다면 재평가 전까지 진입하지 않는다.
                        ai_block_key = str(
                            LIVE_CONFIG.get(
                                "AI_BRAIN_BLOCKED_KEY",
                                "",
                            )
                            or ""
                        )
                        ai_block_until = float(
                            LIVE_CONFIG.get(
                                "AI_BRAIN_BLOCKED_UNTIL",
                                0,
                            )
                            or 0
                        )
                        current_ai_key = f"{mode}|{new_signal}"

                        if (
                            ai_block_key == current_ai_key
                            and time.time() < ai_block_until
                        ):
                            log_to_file(
                                f"⏸️ [AI GATE] {current_ai_key} 차단 유지 "
                                f"(재평가까지 "
                                f"{max(0, int(ai_block_until - time.time()))}초)"
                            )
                            time.sleep(10)
                            continue

                        # 차단 시간이 지나면 동일 신호도 AI 재평가
                        if (
                            ai_block_key == current_ai_key
                            and time.time() >= ai_block_until
                        ):
                            try:
                                ai_pipeline, ai_final = evaluate_ai_for_signal(
                                    df=df_lev,
                                    mode=mode,
                                    quant_result=quant_result,
                                )

                                ai_msg = format_ai_decision_message(
                                    market_type=mode,
                                    pipeline=ai_pipeline,
                                )

                                decision_signal = _ai_norm_direction(
                                    ai_final.get(
                                        "direction",
                                        new_signal,
                                    )
                                )

                                LIVE_CONFIG[
                                    "AI_FINAL_DIRECTION"
                                ] = decision_signal

                                log_to_file(
                                    ai_msg.replace("\n", " | ")
                                    + f" | FINAL_EXEC={decision_signal}"
                                )

                                if not ai_final.get(
                                    "entry_allowed",
                                    False,
                                ):
                                    retry_sec = float(
                                        LIVE_CONFIG.get(
                                            "AI_BRAIN_RETRY_SEC",
                                            300,
                                        )
                                        or 300
                                    )

                                    LIVE_CONFIG[
                                        "AI_BRAIN_BLOCKED_UNTIL"
                                    ] = (
                                        time.time()
                                        + max(60.0, retry_sec)
                                    )

                                    log_to_all(
                                        COL_SUMM,
                                        ai_msg + "\n⏸️ AI Gate 재차단",
                                    )
                                    send_telegram_message(
                                        ai_msg + "\n⏸️ AI Gate 재차단"
                                    )

                                    time.sleep(10)
                                    continue

                                LIVE_CONFIG[
                                    "AI_BRAIN_BLOCKED_KEY"
                                ] = ""

                                LIVE_CONFIG[
                                    "AI_BRAIN_BLOCKED_UNTIL"
                                ] = 0.0

                            except Exception as retry_ai_e:
                                log_to_file(
                                    f"⚠️ [AI GATE] 재평가 실패 → "
                                    f"이번 진입 대기: {retry_ai_e}"
                                )
                                time.sleep(10)
                                continue

                        target_mode = mode if mode in ("KOR", "USA") else "USA"
                        fill_key = f"{new_signal}|{target_mode}"
                        if LIVE_CONFIG.get("_LAST_FLAT_FILL") == fill_key:
                            pass
                        else:
                            cache = BALANCE_CACHE.get(target_mode) or {}
                            holdings = cache.get("holdings") or {}
                            cache_age = time.time() - float(cache.get("timestamp", 0) or 0)
                            if cache_age > 45 or not holdings:
                                _, _, holdings = account_balance(mode=target_mode, force=False)
                            lev = USA_LEV if target_mode == "USA" else KOR_LEV
                            inv = USA_INV if target_mode == "USA" else KOR_INV
                            lev_q = float((holdings.get(lev) or {}).get("qty", 0) or 0)
                            inv_q = float((holdings.get(inv) or {}).get("qty", 0) or 0)
                            if lev_q <= 0 and inv_q <= 0:
                                decision_signal = _ai_norm_direction(
                                    LIVE_CONFIG.get(
                                        "AI_FINAL_DIRECTION",
                                        new_signal,
                                    )
                                )

                                if decision_signal not in (
                                    "BULLISH",
                                    "BEARISH",
                                ):
                                    log_to_file(
                                        f"⏸️ [SIGNAL_HOLD] "
                                        f"Quant={new_signal} → "
                                        f"FINAL={decision_signal} "
                                        f"무포지션 진입 생략"
                                    )
                                else:
                                    log_to_file(
                                        f"ℹ️ [SIGNAL_HOLD] "
                                        f"Quant={new_signal} → "
                                        f"FINAL={decision_signal} "
                                        f"무포지션 → 1회 진입"
                                    )

                                    ai_last_pipeline = LIVE_CONFIG.get("AI_BRAIN_LAST_RESULT") or {}
                                    ai_last_final = (
                                        ai_last_pipeline.get("final", {})
                                        if isinstance(ai_last_pipeline, dict)
                                        else {}
                                    )
                                    ai_entry_allowed = bool(
                                        ai_last_final.get("entry_allowed", False)
                                    )

                                    if not ai_entry_allowed:
                                        log_to_file(
                                            f"⏸️ [SIGNAL_HOLD] Quant={new_signal} "
                                            f"→ Gemini FINAL={decision_signal} "
                                            f"entry_allowed=False → 신규진입 보류"
                                        )
                                        time.sleep(10)
                                        continue

                                    if execute_decision(
                                        decision_signal,
                                        df=df_lev,
                                        quant_result=quant_result,
                                        initial_entry_signal=decision_signal,
                                        initial_entry_allowed=ai_entry_allowed,
                                    ):
                                        LIVE_CONFIG[
                                            "_LAST_FLAT_FILL"
                                        ] = (
                                            f"{decision_signal}|{target_mode}"
                                        )
                    except Exception as hold_e:
                        log_to_file(f"⚠️ [SIGNAL_HOLD] 잔고 확인 실패: {hold_e}")

            # 상태 저장
            save_engine_state()
            time.sleep(10)

        except Exception as e:
            log_to_file(f"❌ [DATA_THREAD] 메인 루프 예외: {e}\n{traceback.format_exc()}")
            time.sleep(10)

# ==============================================================================
# 16. Main Entry Point
# ==============================================================================
if __name__ == "__main__":
    t_data = threading.Thread(target=data_thread, name="DataThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)

    t_data.start()
    t_stop.start()
    t_tele.start()

    log_to_file("🚀 [SYSTEM] SnowBall Engine의 모든 백그라운드 멀티스레드가 정상 가동되었습니다.")

    ny_tz = ZoneInfo("America/New_York")
    kr_reset_done_today = False
    us_reset_done_today = False
    last_check_day_kr = datetime.now().day
    last_check_day_us = datetime.now(ny_tz).day

    while True:
        try:
            now_kr = datetime.now()
            now_ny = datetime.now(ny_tz)

            if now_kr.day != last_check_day_kr:
                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            if now_ny.day != last_check_day_us:
                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # 한국장 리셋: 08:30 이후면 정각을 놓쳐도 당일 1회 (이미 오늘 세션이면 신호는 유지)
            if (now_kr.hour > 8 or (now_kr.hour == 8 and now_kr.minute >= 30)) and not kr_reset_done_today:
                log_to_all(COL_SUMM, "🇰🇷 [SYSTEM] 한국장 당일 일일 변수 초기화")
                reset_daily_variables()
                maybe_rollover_engine_session("KOR")
                sync_sheet_settings()
                kr_reset_done_today = True

            # 미국장 리셋: KST 17:00 이후 1회만
            # ★ 중요: 오전/낮 KOR 장중에는 USA 일일 변수를 절대 초기화하지 않음
            # ★ Equity 기준값은 USA 정규장 09:30 ET 직전/직후에 별도로 1회 캡처한다.
            kst_hm = now_kr.strftime("%H%M")
            if (kst_hm >= "1700"
                    and not us_reset_done_today):
                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [SYSTEM] 미국 프리마켓 일일 변수 초기화 (KST {now_kr.strftime('%H:%M')})"
                )
                reset_daily_variables()
                maybe_rollover_engine_session("USA")
                sync_sheet_settings()
                us_reset_done_today = True

            # ★ 9.20.9: Equity 기준값은 거래일 시작/재시작 시점이 아니라
            # 각 시장의 정규장 시작 시점에 1회만 캡처한다.
            ensure_session_equity_baseline()

        except Exception as e:
            log_to_file(f"❌ [MAIN LOOP ERROR] {e}")

        time.sleep(1)
  