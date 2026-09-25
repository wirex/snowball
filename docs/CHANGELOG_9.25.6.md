# Snowball CHANGELOG 9.25.6

## USA 기준가격 오류 수정

### 문제
USA DAY/PREMARKET 리포트에서 현재가 자체는 최신값이었지만, 일부 표시 등락률과 SOXX 구성종목 등락률이 `prev_rth`(이전 정규장 종가)를 기준으로 계산되는 경로가 남아 있었습니다. 이 때문에 장전/주간거래에서 이틀 전 정규장 종가가 기준가처럼 표시될 수 있었습니다.

### 수정
- USA 주식/ETF용 `reference_mode="session"` 추가
  - REGULAR: 직전 정규장 종가(`prev_rth`) 기준
  - DAY/PREMARKET/AFTER: 가장 최근 완료된 정규장 종가(`last_rth`) 기준
- USA 핵심 종목(SOXL, SOXX, NVDA, MU, QQQ 등)의 통계 등락률 계산에 session 기준 적용
- SOXX TOP10 구성종목 등락률도 동일한 session 기준 적용
- USA CORE 표시를 `정규장 기준가 → 현재가` 형식으로 통일
- USA 데이터에 실제 기준가격(`reference_price`)을 함께 보관해 표시값과 계산값의 기준을 일치시킴

## 검증
- GitHub 반영 전 정적 테스트 통과
- GitHub 반영 후 `server.py` 재조회하여 9.25.6 및 기준가격 분기 로직 확인
- 기존 잘못된 USA CORE `prev_rth` 직접 참조 제거 확인

## 버전
- `VERSION = "9.25.6"`
- Commit: `ef8bec1b9a3950e827cef04c0d4d281a3d3b3830`
