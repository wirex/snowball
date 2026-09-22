# CHANGELOG 9.22.42

## USA 프리마켓 자동매매 활성화

### 문제
- `check_market_time()`은 USA PREMARKET에서 이미 `True`를 반환하고 있었습니다.
- 그러나 `data_thread()`에 별도의 PREMARKET 대기 가드가 남아 있어,
  04:00~09:30 ET 동안 Quant/Supertrend와 `execute_decision()`이 실행되지 않았습니다.
- 그 결과 19:00~22:30 KST USA 프리마켓에서는 데이터/뉴스 확인만 하고 실제 자동매매는 정규장 22:30 KST까지 대기했습니다.

### 수정
- USA PREMARKET 대기 가드를 제거했습니다.
- PREMARKET에서도 다음 경로가 정상 실행됩니다.
  - 현재가/프리마켓 데이터 수집
  - USA Supertrend/Quant 신호 계산
  - Risk Gate / Preflight
  - `execute_decision()`
  - KIS 해외주식 주문
- 프리마켓 보유 포지션에 대해서도 Hard Stop / Soft Stop / Trend Exit 감시를 수행하도록 리스크 감시 조건을 확장했습니다.
- USA AFTER/CLOSED에서는 기존처럼 자동매매를 실행하지 않습니다.

### 세션
- PREMARKET: 04:00~09:30 ET
- REGULAR: 09:30~16:00 ET
- AFTER: 16:00~20:00 ET
- CLOSED: 그 외

### 버전
- `server.py`: **9.22.42**
