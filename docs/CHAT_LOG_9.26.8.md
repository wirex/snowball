# Snowball CHAT LOG 9.26.8

## 요청
필터가 지나치게 많아지는 것을 피하고, 쓸모없어진 기존 구조 로직은 제거한다.

## 반영
- EMA5/EMA13 기반 시장구조 보조 계산 제거.
- 시장구조 점수의 EMA 요소 제거.
- `USA_STRUCTURE_MIN_SCORE` 제거.
- Swing High / Swing Low 구조만으로 시장구조 방향을 판정.
- LH+LL 직접 확인으로 하락구조를 판정.
- HH+HL 직접 확인으로 상승구조를 판정.
- HH+LL은 확장형 충돌 대기를 유지.
- Supertrend 및 기존 리스크/보호 필터는 변경하지 않음.

## Version
9.26.8
