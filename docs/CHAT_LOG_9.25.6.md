# Snowball CHAT LOG 9.25.6

## 사용자 요청
USA 장전 리포트에서 SOXL/SOXX/NVDA/MU 및 SOXX TOP10 가격과 등락률이 이상해 보여 기준가격 로직을 재점검하고 수정 요청.

## 확인 내용
`server.py`의 USA 시세 수집 함수는 정규장과 장전/시간외의 기준가격을 구분할 수 있었지만, USA CORE 표시와 SOXX 구성종목 조회에 이전 정규장 값(`prev_rth`)을 사용하거나 `combo` 기준을 사용하는 경로가 남아 있었음.

## 반영
9.25.6에서 다음 원칙으로 통일:
- REGULAR: 직전 정규장 종가 대비
- DAY/PREMARKET/AFTER: 가장 최근 완료된 정규장 종가 대비

USA 핵심 데이터와 SOXX TOP10 모두 동일한 session 기준을 사용하도록 수정.

## 테스트
GitHub 업로드 전에 정적 불변식 테스트를 실행했고 모두 통과.
업로드 후 파일을 다시 조회하여 버전과 핵심 기준가격 로직을 재검증함.
