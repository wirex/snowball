# 휩소 관찰 시트 기록

`whipsaw_observation.py`는 완료봉에서 확정된 EMA 방향 전환을 별도 관찰 행으로 변환하고, `WHIPSAW_OBSERVATION` 탭을 생성해 기록하는 도우미입니다. `MARKET_TYPE`은 `EMA520_WHIPSAW_OBS`이며 실제 체결 이력은 기존 `TRADING` 탭과 분리합니다.

## 기록 항목

- KOR/USA 시장, 세션, 거래일, 관찰 시각(KST)
- 직전 방향과 후보 방향, 완료봉 키, 이벤트 중복 방지 키
- 관찰 창의 EMA 방향 전환/휩소 횟수
- EMA 간격, EMA20 기울기, ATR, RVOL, 직전 5봉 돌파 여부
- BOS 상태·방향과 관찰 사유

## 안전 / 연결 상태

이 함수는 Google Sheets 행만 기록하며 방향·주문·청산·손절을 제어하지 않습니다. **현재 `server.py`의 실시간 루프에서 호출되도록 연결되지는 않았습니다.** 따라서 서버를 실행해도 관찰 탭이 자동 생성되거나 행이 기록되지는 않습니다. 자동 기록을 시작하려면 런타임에서 확정된 EMA 전환과 휩소 상태를 `record_whipsaw_observation()`에 전달하는 연결 작업이 필요합니다. Google 서비스 계정은 기존 스프레드시트에 편집 권한이 있어야 합니다.

## 테스트

```bash
python -m unittest tests.test_whipsaw_observation
```
