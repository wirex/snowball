import sqlite3

conn = sqlite3.connect('/root/trading/trading.db')
cursor = conn.cursor()

# 1. DB 안에 존재하는 모든 테이블 목록 조회
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = cursor.fetchall()

print("=== 📂 현재 DB에 존재하는 테이블 목록 ===")
if not tables:
    print("⚠️ 테이블이 아무것도 없습니다! DB 파일이 비어있거나 경로가 다를 수 있습니다.")
else:
    for table in tables:
        print(f"- {table[0]}")
        
    # 2. 첫 번째 테이블이 있다면 해당 테이블의 컬럼 구조 출력
    first_table = tables[0][0]
    print(f"\n=== 📊 '{first_table}' 테이블의 컬럼 구조 ===")
    cursor.execute(f"PRAGMA table_info({first_table});")
    columns = cursor.fetchall()
    for col in columns:
        print(f"컬럼 ID: {col[0]} | 컬럼명: {col[1]} | 타입: {col[2]}")

conn.close()