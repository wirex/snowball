# 휩소 관찰 시트 기록

`whipsaw_observation.py`는 완료봉에서 확정된 EMA 방향 전환을 별도 관찰 행으로 변환하는 순수 헬퍼입니다. 실제 주문·방향 결정 로직을 호출하지 않으며, Google Sheets `WHIPSAW_OBSERVATION` 탭에 기록할 때 `MARKET_TYPE` 값은 `EMA520_WHIPSAW_OBS`입니다. 실제 체결 이력은 기존 `TRADING` 탭에 유지합니다.

## 관찰 행에 담기는 값

- KOR/USA 시장, 세션, 거래일, 관찰 시각(KST)
- 직전 방향과 전환 후보 방향, 완료봉 키, 중복 제거용 이벤트 키
- 관찰 창의 EMA 방향 전환/휩소 횟수
- EMA 간격, EMA20 기울기, ATR, RVOL, 직전 5봉 돌파 여부
- BOS 상태·방향 및 보류 사유

## 연동 주의

이 모듈은 시트 행 생성과 `append_row` 호출만 제공합니다. 현재 `server.py`의 실시간 루프에서 이 함수를 호출하도록 연결된 것은 아니므로, 이 문서와 헬퍼만 추가했다고 운영 중 시트 기록이 자동 시작되지는 않습니다. 실시간 연결은 별도 작업으로 기존 `TRADING` 체결 필터를 그대로 둔 채 `WHIPSAW_OBSERVATION` worksheet를 찾아 호출해야 합니다. 관찰 이벤트는 `EVENT_KEY`로 중복을 막고, 일반 거래·주문 데이터와 혼합하지 마세요.

## 테스트

```bash
python -m unittest tests.test_whipsaw_observation
```
