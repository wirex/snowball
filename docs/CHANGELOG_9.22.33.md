# CHANGELOG 9.22.33

## 변경 내용

### 🧹 3차 호출 경로 기준 dead-code 정리
실제 호출 경로를 다시 추적하여 사용되지 않는 과거 AI Brain 전용 함수들을 제거했습니다.

제거:
- `resolve_engine_type()`
- `_ai_norm_regime()`
- `_ai_default_result()`
- `_ai_context_cache_get()`
- `calculate_entry_quality()`
- `build_ai_brain_prompt()`
- `call_ai_brain_gemini()`

이 함수들은 현재 장중 Quant/Supertrend 구조에서 호출되지 않는 것으로 확인되어 제거했습니다.

### ⚠️ 안전성 수정
이전 import 정리 과정에서 실제 코드에서 사용 중인 별칭 `np` / `pd`를 잘못 판별할 여지가 있어 이번 버전에서 명시적으로 복구했습니다.

- `import numpy as np` 유지
- `import pandas as pd` 유지

현재 코드 기준:
- `np` 실제 참조: 24회
- `pd` 실제 참조: 74회

### 현재 미참조 함수
다음 3개는 `__main__`에서 스레드로 직접 실행되므로 정적 호출 횟수만으로 삭제하면 안 됩니다.
- `stop_loss_thread()`
- `telegram_command_thread()`
- `data_thread()`

### 버전
- `server.py`: **9.22.33**
