# -*- coding: utf-8 -*-
import time
import requests
import yfinance as yf
from google import genai
from google.genai import types

# -------------------------------------------------------------
GEMINI_API_KEY = "YOUR_GEMINI_API_KEY_HERE"
# -------------------------------------------------------------

TELEGRAM_TOKEN = "8624098101:AAEaeFZu4ZS58simjeDXdA2jrmgXIrPH-fg"
CHAT_ID = "7148396191"

# 🚀 [업데이트] 반도체 전략 포트폴리오 19개 심볼
TICKERS = ["NVDA", "AMD", "ASML", "QCOM", "KORU", "SOXL", "SOXX", "AVGO",
           "MU", "SNDK", "TSM", "ARM", "INTC", "NXPI", "MCHP", "ON",
           "MRVL", "KLAC", "LRCX"]

sent_articles = set()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

def analyze_news_sentiment(title):
    if GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE": return "UNKNOWN", "0%"
    prompt = f"Analyze this semiconductor news: '{title}'. Return: [POSITIVE/NEGATIVE/NEUTRAL]|Confidence(%). Example: POSITIVE|95%"
    try:
        response = ai_client.models.generate_content(model='gemini-2.5-flash', contents=prompt)
        result = response.text.strip()
        if "|" in result: return result.split("|")[0].strip(), result.split("|")[1].strip()
        return "NEUTRAL", "50%"
    except: return "ERROR", "0%"

def send_signal_to_trading_server(ticker, sentiment, confidence):
    try: requests.post("http://127.0.0.1:5000/news_signal", json={"ticker": ticker, "sentiment": sentiment, "confidence": confidence}, timeout=2)
    except: pass

def send_telegram_news(ticker, title, publisher, link, sentiment, confidence):
    emoji = "🟢" if sentiment == "POSITIVE" else "🔴" if sentiment == "NEGATIVE" else "⚪"
    msg = f"🎫 ${ticker}\n📌 {title}\n📊 AI: {emoji} {sentiment} ({confidence})\n🔗 {link}"
    requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": msg}, timeout=5)

def check_yahoo_finance_news():
    print(f"Checking news for {len(TICKERS)} tickers...")
    for ticker_code in TICKERS:
        try:
            news = yf.Ticker(ticker_code).news
            for item in news[:2]: # 각 종목당 최신 2개 뉴스만
                link = item.get('link')
                if link not in sent_articles:
                    sent_articles.add(link)
                    sentiment, confidence = analyze_news_sentiment(item.get('title'))
                    send_signal_to_trading_server(ticker_code, sentiment, confidence)
                    send_telegram_news(ticker_code, item.get('title'), item.get('publisher'), link, sentiment, confidence)
                    time.sleep(1)
        except: continue

if __name__ == "__main__":
    while True:
        check_yahoo_finance_news()
        time.sleep(600) # 10분 주기
