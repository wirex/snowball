# 10.05.01 — SWITCH Regime Audit Logging

## 주요 변경

### SWITCH 시장환경 감사 로그 추가
- 기존 SIGNAL JSONL 로그와 별도로 SWITCH_CONTEXT 이벤트를 기록한다.
- 기록 시점은 BULLISH ↔ BEARISH 확정 전환(real_flip) 순간이다.
- Telegram 알림이나 매매 방향 판정에는 영향을 주지 않는다.

### 기록 항목
- SWITCH 시각 / 세션 / 이전 방향 / 목표 방향
- KODEX 200의 최근 5분·15분 변화
- 직전 5분 변화와 현재 5분 변화의 차이
- 최근 15분 고저폭(range)
- 최근 15분 추세 효율성(trend efficiency)
- K200F 현재가 / 전일 기준가
- 가능한 경우 K200F 최근 5분 변화
- KOSPI200 현물 최근 5분 변화
- K200F-KOSPI200 현재 basis
- K200F와 KOSPI200의 5분 방향 차이
- USD/KRW 현재값 / 최근 5분 변화
- 기존 KOR 선물-ETF 괴리 상태
- 당일/세션 누적 SWITCH 횟수
- SWITCH 발생 시간대
- KOR Entry Filter 상태와 점수
- 각 외부 데이터의 시점/기준 시각(freshness)

### 중요한 제한
- 현재 과거 15건 SWITCH에 대한 K200F/USDKRW의 분 단위 원자료가 없으므로, 이번 버전은 분석용 데이터 수집 단계다.
- 새 Regime 조건을 매매 로직에 아직 적용하지 않는다.
- 충분한 실측 SWITCH 데이터가 쌓인 뒤 TRENDING / REVERSAL / HIGH_VOLATILITY / DIVERGENCE별 성과를 분리 분석하고 Walk-Forward 검증 후에만 전략 반영 여부를 결정한다.

## 운영 영향
- 기존 MAJOR SWING 3M 방향판정 유지
- KOR/USA 매매시간 정책 유지
- 주문 경로 변경 없음
- 추가 로그는 SWITCH 발생 시에만 생성