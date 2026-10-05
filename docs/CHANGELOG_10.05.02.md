# 10.05.02 — KOR Regime Snapshot Buffer

## 주요 변경
- KOR 장중 K200F / KOSPI200 현물 / USDKRW를 60초 주기로 별도 관측 버퍼에 저장한다.
- SWITCH_CONTEXT의 K200F 최근 5분 변화 기준값을 기존 09:00~10:30 괴리 감시 이력이 아니라 전용 Regime Snapshot에서 산출한다.
- 따라서 10:30 이후 발생하는 SWITCH도 동일한 기준으로 K200F 5분 변화를 계산할 수 있다.
- 각 외부 데이터의 timestamp를 함께 저장해 데이터 신선도를 확인할 수 있다.

## 매매 영향
- 시장 방향 판정 변경 없음.
- SWITCH 허용/차단 조건 변경 없음.
- 주문 로직 변경 없음.
- Regime 분석용 관측 데이터 수집만 강화했다.