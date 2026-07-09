# 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
if current_price > PEAK_PRICE:
    old_peak = PEAK_PRICE
    PEAK_PRICE = current_price
    save_state_all()
    
    current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
    new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
    
    # 텔레그램 알림이 너무 자주 오는 것을 방지하기 위해 '수익률이 0.5% 올랐을 때만' 알림 발송
    if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005): 
        send_telegram_message(
            f"🔥 {mode_prefix} [국장 고점 실시간 갱신]\n"
            f"📈 KODEX 레버리지 고점 추적 중!\n"
            f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
            f"• 현재 최고수익률: {current_profit:+.2f}%\n"
            f"• 대응 익절기준선: {new_stop_loss:,.0f}원"
        )

     
     
     
        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
if current_price > PEAK_PRICE:
    old_peak = PEAK_PRICE
    PEAK_PRICE = current_price
    save_state_all()
    
    current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
    new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
    
    if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
        send_telegram_message(
            f"🔥 {mode_prefix} [국장 고점 실시간 갱신]\n"
            f"📈 KODEX 인버스2X 고점 추적 중!\n"
            f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
            f"• 현재 최고수익률: {current_profit:+.2f}%\n"
            f"• 대응 익절기준선: {new_stop_loss:,.0f}원"
        )



        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
if current_price > PEAK_PRICE:
    old_peak = PEAK_PRICE
    PEAK_PRICE = current_price
    save_state_all()
    
    current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
    new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
    
    if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
        send_telegram_message(
            f"🔥 {mode_prefix} [미장 고점 실시간 갱신]\n"
            f"📈 SOXL 고점 추적 중!\n"
            f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
            f"• 현재 최고수익률: {current_profit:+.2f}%\n"
            f"• 대응 익절기준선: ${new_stop_loss:.2f}"
        )


        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
if current_price > PEAK_PRICE:
    old_peak = PEAK_PRICE
    PEAK_PRICE = current_price
    save_state_all()
    
    current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
    new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
    
    if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
        send_telegram_message(
            f"🔥 {mode_prefix} [미장 고점 실시간 갱신]\n"
            f"📈 SOXS 고점 추적 중!\n"
            f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
            f"• 현재 최고수익률: {current_profit:+.2f}%\n"
            f"• 대응 익절기준선: ${new_stop_loss:.2f}"
        )