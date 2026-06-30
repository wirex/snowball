# -*- coding: utf-8 -*-
import time
import subprocess
import os

def is_server_running():
    # 현재 메모리에 server.py가 돌아가고 있는지 프로세스 개수를 체크합니다.
    try:
        output = subprocess.check_output(["ps", "-ef"])
        output_str = output.decode("utf-8", errors="ignore")
        # grep 자격 제외하고 실제 server.py가 포함된 라인 수 카운트
        count = 0
        for line in output_str.split("\n"):
            if "server.py" in line and "grep" not in line and "auto_start.py" not in line:
                count += 1
        return count > 0
    except Exception as e:
        return False

def start_server():
    # ⚠️ 중복 실행을 원천 차단하기 위해, 실행 직전 한 번 더 메모리를 체크합니다.
    if is_server_running():
        print("[보디가드] 이미 server.py가 실행 중이므로 중복 실행하지 않습니다.")
        return

    print("[보디가드] 숨어있는 구버전 찌꺼기를 청소하고 server.py를 딱 1개만 새로 깨웁니다.")
    os.system("pkill -9 -f server.py")
    time.sleep(1)
    
    # 정확하게 딱 1개의 server.py만 백그라운드로 실행합니다.
    log_path = "/root/trading/server.log"
    cmd = f"nohup /root/miniconda3/bin/python /root/trading/server.py >> {log_path} 2>&1 &"
    os.system(cmd)

if __name__ == "__main__":
    print("[보디가드] 매매 엔진 전담 마크 감시(auto_start)를 시작합니다.")
    
    # 최초 실행 시 딱 1번 실행 시도
    start_server()
    
    # 이후 10초마다 유령처럼 죽었는지 살았는지만 감시 (절대 중복 실행 안 함)
    while True:
        try:
            if not is_server_running():
                print("[경고] 매매 엔진(server.py)이 다운된 것이 감지되었습니다! 재가동합니다.")
                start_server()
        except Exception as e:
            pass
        time.sleep(10)