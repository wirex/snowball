# SnowBall CHANGELOG 9.26.13

## 시장구조 진단 로그 보강
- USA/KOR 실제 Swing Point 기반 시장구조를 `📐 [USA STRUCTURE]`, `📐 [KOR STRUCTURE]`로 명시.
- HH/HL/LH/LL 네 가지 상태와 최근/이전 Swing High/Low 값을 함께 기록.
- 기존 EARLY_REVERSAL의 `LH=Y`, `HL=Y`와 실제 Market Structure를 로그에서 구분 가능.
- 매매 판단 로직과 필터 조건은 변경하지 않음.

Version: 9.26.13