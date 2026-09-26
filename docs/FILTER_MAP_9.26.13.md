# SnowBall FILTER MAP — 9.26.13

## 시장구조 로그 보강

실제 Swing Point 기반 HH/HL/LH/LL 결과를 기존 EARLY_REVERSAL의 LH/HL과 구분할 수 있도록 QUANT/SUPERTREND 로그에 명시한다.

### USA 예시
`📐 [USA STRUCTURE] BULLISH | HH=Y HL=Y LH=N LL=N | H=...→... L=...→...`

### KOR 예시
`📐 [KOR STRUCTURE] MIXED | HH=N HL=Y LH=Y LL=N | H=...→... L=...→...`

로그의 STRUCTURE는 실제 Swing Point 알고리즘의 결과이며, EARLY_REVERSAL의 `LH=Y/HL=Y`와 별개다.

매매 판단 로직은 변경하지 않고 진단 정보만 보강했다.