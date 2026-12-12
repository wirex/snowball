# FILTER MAP 9.26.15 — /ai 분석 데이터

## USA
1. SOXL 일봉: 최근 6개월, 최근 30개 일봉을 모델 입력
2. SOXL 5분 완료봉: 5/15/30/60분, EMA9/20, RSI14, ATR14, RVOL20, 최근 고저점
3. SOXL Swing Structure: HH/HL/LH/LL
4. SOXX 5분 완료봉: 반도체 지수 방향/구조
5. NQ 선물 5분 완료봉: 시장 단기 선행 모멘텀
6. NVDA/MU/AMD/AVGO/TSM 5분 완료봉: 반도체 리더 동조 확인
7. SOXS 현재가: BEARISH 목표가격 산출용

## KOR
1. KOSPI200 야간선물: 현재가/등락/5/15/30/60분 모멘텀
2. KODEX200 5분 완료봉: 모멘텀/EMA20/RSI14/ATR14/RVOL20/고저점
3. KODEX200 Swing Structure: HH/HL/LH/LL
4. KODEX200 완료 일봉: SMA20/50/RSI14/MACD/20·60일 수익률/변동성
5. 미국 반도체 TOP10: 실제 기초지수 비중 기반 가격/등락률
6. SKHY/VIXY/SOXL/SOXX: 보조 최신 세션 데이터
7. KODEX200/인버스 현재가: AI 목표종목 가격 산출용

## 공통
- 마지막 진행 5분봉/일봉은 AI 입력에서 제외.
- 구조 충돌 시 NEUTRAL을 허용.
- /ai 결과는 자동매매 방향을 변경하지 않음.
