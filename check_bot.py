import os
import subprocess
import time
import psutil
import requests
import threading
import json
import yfinance as yf

from queue import Queue

def load_config():
    # 봇이 config.json을 찾을 경로 리스트 (우선순위대로)
    search_paths = [
        '/root/trading/config.json',
        '/root/upbit/config.json',
        '/root/engine/config.json',
        '/root/newsbot/config.json',
        '/root/config.json',
        'config.json'
    ]
    
    for path in search_paths:
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    print(f"🟢 [성공] 설정 파일 로드 완료: {path}")
                    return json.load(f)
            except Exception as e:
                print(f"⚠️ 파일은 찾았으나 읽기 실패: {path}, 에러: {e}")
    
    raise FileNotFoundError("❌ 모든 경로를 뒤졌지만 config.json을 찾을 수 없습니다!")

# CONFIG = load_config()
# 사용 시
config = load_config()
TELEGRAM_TOKEN = config["TELEGRAM_TOKEN"]
CHAT_ID = config["CHAT_ID"]


# 📥 메시지를 안전하게 적재할 백그라운드 우편함(Queue) 생성
msg_queue = Queue()

def telegram_worker():
    """메인 루프와 별개로 백그라운드에서 평생 메시지만 대신 발송해 주는 전문 일꾼 스레드"""
    while True:
        try:
            # 우편함에 편지가 들어올 때까지 대기 (CPU를 전혀 쓰지 않고 쉽니다)
            message = msg_queue.get()
            url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
            
            # 여기서 설령 텔레그램 서버 때문에 락이 걸리더라도, 이 일꾼 스레드만 멈출 뿐 메인 루프는 절대 안 멈춥니다!
            requests.post(url, json={"chat_id": CHAT_ID, "text": message}, timeout=3)
            
            # 완료 신호
            msg_queue.task_done()
        except Exception as e:
            print(f"[Worker Error] 메시지 발송 실패: {e}")
        time.sleep(0.5)  # 연속 발송 방지를 위한 미세한 휴식


def send_telegram_message(message):
    """[혁신] 이제 직접 발송하지 않고 백그라운드 우편함에 편지를 휙 던지고 0초 만에 탈출합니다."""
    msg_queue.put(message)
    print("[Queue] 발송 우편함에 메시지 적재 완료 (비동기 처리)")


def check_server_status():
    """현재 자동매매 봇 상태와 서버 하드웨어(CPU/RAM) 사용량을 체크하는 함수"""
    try:
        # 1. 하드웨어 상태 측정 (0.1초 렉 방지)
        cpu_usage = psutil.cpu_percent(interval=0.1)  
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        # 2. 순수 파이썬으로 무중단 프로세스 조회
        server_running = False
        for proc in psutil.process_iter(['cmdline']):
            try:
                cmdline = proc.info['cmdline']
                if cmdline and any('server.py' in arg for arg in cmdline):
                    server_running = True
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        if server_running:
            status_icon = "🟢"
            status_text = "정상 가동 중"
        else:
            status_icon = "🔴"
            status_text = "중지됨 (⚠️ 확인 필요)"

        # 3. 순수 파이썬으로 무중단 로그 파일 읽기
        log_tail = ""
        log_path = "/root/trading/nohup.out"
        if os.path.exists(log_path):
            try:
                with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
                    log_tail = "".join(lines[-3:]) if lines else "로그가 비어있습니다."
            except Exception as log_err:
                log_tail = f"로그 읽기 실패: {log_err}"

        # 4. 텔레그램 보낼 메시지 조립
        msg = (
            f"{status_icon} [서버 상태 보고서]\n\n"
            f"🖥️ 엔진 상태: {status_text}\n"
            f"📊 CPU 사용량: {cpu_usage}%\n"
            f"💾 메모리(RAM): {ram.percent}% (사용 가능: {ram.available / (1024**3):.1f} GB)\n"
            f"💽 디스크 공간: {disk.percent}% (남은 용량: {disk.free / (1024**3):.1f} GB)\n\n"
            f"👇 최근 실시간 로그:\n"
            f"{log_tail}"
        )

        send_telegram_message(msg)

    except Exception as e:
        print(f"[ERROR] check_server_status 내부 오류: {e}")


def get_last_update_id(offset=None):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
    params = {"timeout": 1, "offset": offset}
    try:
        res = requests.get(url, params=params, timeout=3).json()
        return res.get("result", [])
    except:
        return []


if __name__ == "__main__":
    print("하드웨어 감지 기능 탑재 완료! (명령어: /ping)")
    
    # 🚀 봇이 켜질 때 발송 전용 백그라운드 일꾼 일터로 출근시키기
    worker_thread = threading.Thread(target=telegram_worker, daemon=True)
    worker_thread.start()

    offset = None
    updates = get_last_update_id()
    if updates:
        offset = updates[-1]["update_id"] + 1

    while True:
        try:
            #print("[Loop] 텔레그램 신호 감시 중.")
            updates = get_last_update_id(offset)
            for update in updates:
                offset = update["update_id"] + 1
                if "message" in update and "text" in update["message"]:
                    chat_id = str(update["message"]["chat"]["id"])
                    text = update["message"]["text"].strip()

                    if chat_id == CHAT_ID and text in ["/ping", "/status"]:
                        print(f"<< 사용자 명령 catch (Chat ID: {chat_id}, Command: {text})")
                        check_server_status()

                    # 🚀 박사님의 요청: /report 명령 추가
                    elif chat_id == CHAT_ID and text == "/report":
                        print(f"<< 사용자 명령 catch (Chat ID: {chat_id}, Command: {text})")
                        try:
                            # 1. KODEX 레버리지 데이터 조회 (현재는 yfinance로 직접 조회)
                            ticker = yf.Ticker("122630.KS")
                            hist = ticker.history(period="1d")
                            curr_price = hist['Close'].iloc[-1]
                            
                            # 2. 버퍼 및 목표가 계산
                            base_buffer = 0.04
                            ai_multiplier = 1.0 # 필요시 서버에서 상태값을 가져오도록 확장 가능
                            target_buffer = base_buffer * ai_multiplier
                            buy_price = curr_price * (1 - target_buffer)
                            
                            # 3. 메시지 발송 (msg_queue에 넣으면 백그라운드 일꾼이 발송)
                            msg = (
                                f"📊 [KODEX 레버리지 즉시 리포트]\n"
                                f"💰 현재가: {curr_price:,.0f}원\n"
                                f"🎯 매수 타겟: {buy_price:,.0f}원\n"
                                f"⚙️ 버퍼 설정: {target_buffer*100:.2f}%\n"
                                f"🤖 AI 리스크 가중치: {ai_multiplier:.2f}배"
                            )
                            msg_queue.put(msg)
                        except Exception as e:
                            msg_queue.put(f"리포트 생성 중 오류 발생: {e}")

        except Exception as e:
            print(f"오류 발생: {e}")

        time.sleep(1)