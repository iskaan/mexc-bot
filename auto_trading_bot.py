import os
import time
import threading
import ccxt
import pandas as pd
import requests
from flask import Flask

# ==================== RENDER УЧУН КИЧИК ВЕБ-СЕРВЕР ====================
app = Flask(__name__)

@app.route('/')
def home():
    return "MEXC Futures Bot is running 24/7!"

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

# ==================== СИЗНИНГ МАЪЛУМОТЛАР ====================
TELEGRAM_TOKEN = "8818207747:AAHQprdop7p3yVyu-1GjUpH4oSA8TZ8gKzc"   # BotFather токени
CHAT_ID = "179469846"          # Telegram ID

API_KEY = "mx0vglWyuf6cwcrXwt"          # MEXC API Key
SECRET_KEY = "ed854710bd9d44068943665419a20de7"       # MEXC Secret Key

# ==================== САВДО СОЗЛАМАЛАРИ ====================
LEVERAGE = 10
USDT_AMOUNT = 2
TIMEFRAME = '15m'
BOT_ACTIVE = True    # Ботнинг иш ҳолати

SYMBOLS = [
    'SOL/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT', 'BNB/USDT:USDT', 'XRP/USDT:USDT', 
    'DOGE/USDT:USDT', 'ADA/USDT:USDT', 'AVAX/USDT:USDT', 'SUI/USDT:USDT', 'LINK/USDT:USDT'
]

# MEXC Фьючерс уланиши
exchange = ccxt.mexc({
    'apiKey': API_KEY,
    'secret': SECRET_KEY,
    'enableRateLimit': True,
    'options': {
        'defaultType': 'swap'
    }
})

def send_telegram_msg(message):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": message, "parse_mode": "Markdown"}
    try:
        requests.post(url, json=payload, timeout=5)
    except Exception as e:
        print(f"Telegram хатолик: {e}")

# Telegram Командалари
def handle_telegram_commands():
    global BOT_ACTIVE
    last_update_id = 0
    while True:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates?offset={last_update_id + 1}&timeout=10"
            res = requests.get(url, timeout=12).json()
            if res.get("ok") and res.get("result"):
                for update in res["result"]:
                    last_update_id = update["update_id"]
                    if "message" in update and "text" in update["message"]:
                        text = update["message"]["text"].strip()
                        sender_id = str(update["message"]["chat"]["id"])

                        if sender_id != str(CHAT_ID):
                            continue

                        if text == "/start":
                            BOT_ACTIVE = True
                            send_telegram_msg("✅ **Бот савдога қайта ишга туширилди!**")
                        elif text == "/stop":
                            BOT_ACTIVE = False
                            send_telegram_msg("⛔️ **Бот савдодан тўхтатилди.**")
                        elif text == "/status":
                            status = "🟢 Ишламоқда" if BOT_ACTIVE else "🔴 Тўхтатилган"
                            send_telegram_msg(f"ℹ️ **Бот Ҳолати:** {status}\n📊 **Кузатилаётган монеталар:** {len(SYMBOLS)} та")
                        elif text == "/balance":
                            try:
                                bal = exchange.fetch_balance(params={'type': 'swap'})
                                usdt_free = bal.get('USDT', {}).get('free', 0)
                                if usdt_free == 0 and 'free' in bal:
                                    usdt_free = bal['free'].get('USDT', 0)
                                send_telegram_msg(f"💰 **MEXC Фьючерс Баланс:** `{usdt_free:.2f} USDT`")
                            except Exception as e:
                                send_telegram_msg(f"❌ Балансни олишда хатолик: {e}")
        except Exception:
            pass
        time.sleep(2)

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

# РЕНДЕРДА СТАБИЛ ИШЛАШИ УЧУН СВОП/СПOТ АПИ'ДАН СВЕЧА ОЛИШ
def get_market_data(symbol, timeframe):
    try:
        clean_symbol = symbol.split(':')[0].replace('/', '')
        interval_map = {'1m': '1m', '5m': '5m', '15m': '15m', '30m': '30m', '1h': '60m', '4h': '4h', '1d': '1d'}
        interval = interval_map.get(timeframe, '15m')

        url = f"https://api.mexc.com/api/v3/klines?symbol={clean_symbol}&interval={interval}&limit=200"
        headers = {'User-Agent': 'Mozilla/5.0'}

        response = requests.get(url, headers=headers, timeout=10)
        res = response.json()

        if not isinstance(res, list) or len(res) < 100:
            return None

        df = pd.DataFrame(res, columns=['open_time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_volume'])
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = df[col].astype(float)

        df['RSI'] = calculate_rsi(df['close'], period=14)
        df['EMA_FAST'] = df['close'].ewm(span=9, adjust=False).mean()
        df['EMA_SLOW'] = df['close'].ewm(span=21, adjust=False).mean()
        df['EMA_TREND'] = df['close'].ewm(span=200, adjust=False).mean()
        df['VOL_MA'] = df['volume'].rolling(window=20).mean()
        return df
    except Exception as e:
        print(f"Маълумот олишда хатолик ({symbol}): {e}")
        return None

def open_futures_order(symbol, side, price):
    try:
        try:
            exchange.set_leverage(LEVERAGE, symbol)
        except Exception:
            pass

        amount = round((USDT_AMOUNT * LEVERAGE) / price, 2)
        if amount <= 0:
            amount = 1

        order_side = 'buy' if side == "LONG" else 'sell'

        order = exchange.create_order(
            symbol=symbol,
            type='market',
            side=order_side,
            amount=amount,
            params={'type': 'swap'}
        )

        tp_price = round(price * 1.025, 4) if side == 'LONG' else round(price * 0.975, 4)
        sl_price = round(price * 0.985, 4) if side == 'LONG' else round(price * 1.015, 4)

        return True, tp_price, sl_price
    except Exception as e:
        print(f"Ордер хатолиги ({symbol}): {e}")
        return False, None, None

def check_signals():
    if not BOT_ACTIVE:
        return
    for symbol in SYMBOLS:
        df = get_market_data(symbol, TIMEFRAME)
        if df is None or len(df) < 200:
            continue
        last = df.iloc[-2]
        prev = df.iloc[-3]
        close_price = last['close']
        rsi = last['RSI']
        ema_trend = last['EMA_TREND']
        vol_spike = last['volume'] > (last['VOL_MA'] * 1.2)

        long_cond = (prev['EMA_FAST'] <= prev['EMA_SLOW'] and last['EMA_FAST'] > last['EMA_SLOW'] and close_price > ema_trend and rsi < 65 and vol_spike)
        short_cond = (prev['EMA_FAST'] >= prev['EMA_SLOW'] and last['EMA_FAST'] < last['EMA_SLOW'] and close_price < ema_trend and rsi > 35 and vol_spike)

        clean_symbol_name = symbol.split(':')[0]

        if long_cond:
            success, tp, sl = open_futures_order(symbol, "LONG", close_price)
            if success:
                send_telegram_msg(f"⚡️ **LONG ОЧИЛДИ!**\n\n🪙 `{clean_symbol_name}`\n💵 Нарх: `{close_price}`\n🎯 TP: `{tp}` | 🛑 SL: `{sl}`")
        elif short_cond:
            success, tp, sl = open_futures_order(symbol, "SHORT", close_price)
            if success:
                send_telegram_msg(f"⚡️ **SHORT ОЧИЛДИ!**\n\n🪙 `{clean_symbol_name}`\n💵 Нарх: `{close_price}`\n🎯 TP: `{tp}` | 🛑 SL: `{sl}`")

def main_loop():
    print("🤖 MEXC Фьючерс Бот ишга тушмоқда...")
    send_telegram_msg("🤖 **MEXC Фьючерс Бот Render булутида активлаштирилди!**\nКомандалар: /balance, /status, /start, /stop")
    threading.Thread(target=handle_telegram_commands, daemon=True).start()
    while True:
        try:
            check_signals()
            time.sleep(120)
        except Exception as e:
            print(f"Асосий циклда хатолик: {e}")
            time.sleep(10)

if __name__ == "__main__":
    # 1. Асосий савдо мантиғини алоҳида потокда юргизиш
    threading.Thread(target=main_loop, daemon=True).start()
    # 2. Render учун Flask веб-серверни ишга тушириш
    run_web_server()
