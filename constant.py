import os
import sys
import time
import json
import requests
import threading
import sqlite3
import numpy as np
import pandas as pd
import gspread
import re

from google.oauth2.service_account import Credentials
from google import genai
from datetime import datetime, timedelta, timezone

SYS_DIR = '/Users/wirex/src/trading'   # 마지막에 / 빼는 게 좋음
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
#
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

# --- [🎯 매매 타겟 정의] ---
KOR_MONITOR = "000660"          # 선행 지표: SK하이닉스
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 레버리지
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스

# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
MAX_ALLOWED_LOSSES = 3        
TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        # /start, /stop 제어용 글로벌 플래그
MANUAL_CLEAR_LOCK = False       # 💡 [신규] /sell 청산 혹은 손절 후 당일 자동 재진입 금지 플래그
# ⏳ 토글 및 역상 스위칭 방지를 위한 글로벌 제어 변수
LAST_POSITION_SWITCH_TIME = datetime.now() - timedelta(minutes=10)  # 초기화 (즉시 진입 가능 상태)
LAST_TRIGGERED_SIGNAL = "neutral"                                   # 마지막으로 발동된 신호 저장 ('bullish' 또는 'bearish')

# 글로벌 제어 변수 정의 구역에 추가
CURRENT_LEV_SLOPE = 0.0
CURRENT_HYNIX_SLOPE = 0.0
#
LAST_ORDER_SIGNAL = None
spreadsheet = None

# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
LIVE_CONFIG = {
    # 🧠 [AI 일간 거시 영역]
    "DAILY_MACRO_VIEW": "DYNAMIC_WAIT",  # AI 일간 시황 (RANGE / BULL_MARKET / BEAR_MARKET 등)
    "DAILY_TREND": "NEUTRAL",            # AI 일간 방향 (BULLISH / BEARISH / NEUTRAL)
    "AI_SUMMARY": "AI 시황 브리핑 수집 대기 중", # 👈 기존 SUMMARY를 AI_SUMMARY로 분리

    # 📐 [실시간 분당 정량 영역]
    "REALTIME_ENGINE_STATE": "RANGE",    # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    "REALTIME_SIGNAL": "NEUTRAL",        # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    
    # 설정값 및 기타
    "BUY_SLOPE_THRESHOLD": 0.12,
    "SELL_SLOPE_THRESHOLD": -0.12,
    "MAX_INVEST_RATIO": 0.4,
    "MAX_ENTRY_COUNT": 3,
    "SUMMARY": "시스템 가동 시작 및 감시 중",
    "DECISION": "판단 보류"
}
BASELINE_CONFIG = {}
