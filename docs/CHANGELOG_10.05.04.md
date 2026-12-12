# 10.05.04 — KOR SWITCH Major Swing 구조 하드게이트

## 주요 변경
- KOR 실제 방향 전환은 Major Swing 3분 구조의 새 BREAK 확정시에만 유효하도록 이중 검증을 추가했다.
- `MAJOR_SWING_3M_FLIP_CONFIRMED` 플래그로 구조 BREAK 기반의 실제 방향 전환을 명시한다.
- 메인 루프에서도 KOR 반대 방향 신호가 구조 BREAK 확정 없이 전달되면 기존 방향으로 되돌리는 HARD GATE를 추가했다.
- 따라서 Supertrend/후보/보조 로직이 단독으로 BULLISH↔BEARISH 방향을 바꾸더라도 실제 SWITCH로 승격되지 않는다.

## 매매 영향
- KOR Major Swing 구조의 정상적인 BREAK 전환은 그대로 허용한다.
- KOR Entry Filter, 자동매매 시간, 기존 SWITCH 처리 자체는 변경하지 않았다.
- 이번 변경의 목적은 구조 미확정 상태에서 발생하는 휩쏘성 방향 전환을 차단하는 것이다.
