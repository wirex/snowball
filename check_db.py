import os
import sqlite3
import pandas as pd

# 1. DB 파일명 설정 (기존에 잘 찾아갔던 이름을 적어주세요. 예: trading.db)
db_name = "trading.db" 
db_path = os.path.join(os.path.dirname(__file__), db_name)
if not os.path.exists(db_path):
    db_path = db_name

print(f"🔄 연결된 DB 경로: {os.path.abspath(db_path)}\n")
conn = sqlite3.connect(db_path)

def check_table(table_name):
    print(f"=== 📊 '{table_name}' 테이블 구조 및 샘플 ===")
    try:
        # 1. 컬럼 정보 가져오기
        cursor = conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name});")
        columns = [row[1] for row in cursor.fetchall()]
        print(f"🔹 컬럼 목록: {columns}")
        
        # 2. 데이터 샘플 5개만 가져오기
        df = pd.read_sql_query(f"SELECT * FROM {table_name} LIMIT 5", conn)
        if not df.empty:
            print("🔹 데이터 샘플:")
            print(df)
        else:
            print("🔹 데이터가 비어 있습니다.")
    except Exception as e:
        print(f"❌ 오류 발생: {e}")
    print("-" * 50 + "\n")

# 조회하고 싶은 테이블들 순회
tables = ["states", "order_events", "price_history", "news_signals"]
for table in tables:
    check_table(table)

conn.close()