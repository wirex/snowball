# 12.02.13 — USA 5분봉 이력 누적 NameError 수정

## 원인
- market_data_runtime.py의 _usa_market_regime_history_merge() 함수는 server.py의 공유 전역 공간으로 재바인딩됩니다.
- 그런데 usa_market_cycle_key와 merge_usa_market_session_bars를 모듈 전역 이름으로 참조해 런타임에서 NameError가 발생했습니다.
- 이 오류가 KIS 5분봉 응답을 받은 직후 이력 병합 단계에서 발생해 SOXX/VIXY/USO/IEF 등 추세봉 누적을 막았습니다.

## 수정
- 두 전략 helper를 _usa_market_regime_history_merge() 내부에서 직접 import하도록 변경했습니다.
- 재바인딩된 실제 함수로 첫 수집과 다음 수집의 완료 5분봉이 누적되는 회귀 테스트를 추가했습니다.
- KIS 요청 파라미터, 점수 산식, 가중치, 매수·매도 및 포지션 관리 규칙은 변경하지 않았습니다.

## 버전
- server.py, decision_engine.py, forecast_engine.py: 12.02.13
