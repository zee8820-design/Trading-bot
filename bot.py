import os
import yfinance as yf
import pandas as pd
import ta
from groq import Groq
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# =====================
# CONFIG (dari Environment Variables)
# =====================
GROQ_API_KEY   = os.environ.get('GROQ_API_KEY')
TELEGRAM_TOKEN = os.environ.get('TELEGRAM_TOKEN')

# =====================
# FUNGSI ANALISIS
# =====================
def get_xauusd_data(interval='1h', period='5d'):
    ticker = yf.Ticker('GC=F')
    df = ticker.history(interval=interval, period=period)
    df = df[['Open','High','Low','Close','Volume']].dropna()
    df['EMA20']  = ta.trend.ema_indicator(df['Close'], window=20)
    df['EMA50']  = ta.trend.ema_indicator(df['Close'], window=50)
    df['EMA200'] = ta.trend.ema_indicator(df['Close'], window=200)
    df['RSI']    = ta.momentum.rsi(df['Close'], window=14)
    df['ATR']    = ta.volatility.average_true_range(df['High'], df['Low'], df['Close'])
    return df

def prepare_context(df, tf_name='H1'):
    recent     = df.tail(20).copy()
    latest     = df.iloc[-1]
    highs      = recent['High'].nlargest(3).values
    lows       = recent['Low'].nsmallest(3).values
    last_highs = recent['High'].tail(10).values
    last_lows  = recent['Low'].tail(10).values
    bullish    = last_highs[-1] > last_highs[-3] and last_lows[-1] > last_lows[-3]
    bearish    = last_highs[-1] < last_highs[-3] and last_lows[-1] < last_lows[-3]
    structure  = 'BULLISH (HH-HL)' if bullish else ('BEARISH (LH-LL)' if bearish else 'RANGING')
    return f"""
XAUUSD [{tf_name}] | {df.index[-1]}
Price     : {latest['Close']:.2f} | H:{latest['High']:.2f} L:{latest['Low']:.2f}
EMA       : 20={latest['EMA20']:.2f} | 50={latest['EMA50']:.2f} | 200={latest['EMA200']:.2f}
RSI       : {latest['RSI']:.1f} | ATR: {latest['ATR']:.2f}
Structure : {structure}
Highs     : {highs}
Lows      : {lows}
Last 10 candles:
{recent[['Open','High','Low','Close']].tail(10).to_string()}
"""

def ask_ai(prompt, system):
    client = Groq(api_key=GROQ_API_KEY)
    r = client.chat.completions.create(
        model='llama-3.3-70b-versatile',
        messages=[
            {'role': 'system', 'content': system},
            {'role': 'user',   'content': prompt}
        ],
        temperature=0.3,
        max_tokens=800
    )
    return r.choices[0].message.content

SYSTEM_H1 = """
Kamu analis XAU/USD profesional (SMC approach).
Format jawaban SELALU:
📊 BIAS: [BULLISH/BEARISH/NEUTRAL]
🔍 ANALISIS: [singkat, max 3 kalimat]
⚡ SETUP:
- Entry : [harga]
- SL    : [harga]
- TP1   : [harga]
- TP2   : [harga]
- RR    : 1:[X]
⚠️ RISIKO: [1 kalimat]
Jawab Bahasa Indonesia. Jangan beri setup jika market ranging.
"""

SYSTEM_MTF = """
Kamu analis XAU/USD, gunakan top-down analysis:
H4 = bias utama | H1 = konfirmasi | M15 = sniper entry
Format:
🌐 BIAS H4   : [BULLISH/BEARISH]
📈 H1        : [konfirmasi/divergen]
🎯 ENTRY M15 :
📋 SETUP FINAL:
- Entry : [harga]
- SL    : [harga]
- TP1   : [harga]
- TP2   : [harga]
- RR    : 1:[X]
💡 CONFLUENCE: [alasan singkat]
Jawab Bahasa Indonesia.
"""

# =====================
# TELEGRAM HANDLERS
# =====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "🤖 *AI Gold Trading Analyzer*\n\n"
        "Perintah tersedia:\n"
        "`/analisis` — Analisis H1 XAU/USD\n"
        "`/mtf` — Multi-Timeframe H4+H1+M15\n"
        "`/harga` — Cek harga gold sekarang\n\n"
        "⚠️ Gunakan sebagai referensi, konfirmasi di chart MT4 kamu ya!"
    )
    await update.message.reply_text(msg, parse_mode='Markdown')

async def harga(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        df     = get_xauusd_data('1h', '1d')
        latest = df.iloc[-1]
        msg = (
            f"💰 *XAU/USD (Gold Futures)*\n\n"
            f"Harga   : `{latest['Close']:.2f}`\n"
            f"High    : `{latest['High']:.2f}`\n"
            f"Low     : `{latest['Low']:.2f}`\n"
            f"RSI     : `{latest['RSI']:.1f}`\n"
            f"ATR     : `{latest['ATR']:.2f}`\n\n"
            f"_Update: {df.index[-1]}_"
        )
        await update.message.reply_text(msg, parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f'❌ Error: {str(e)}')

async def analisis(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('🔄 Menganalisis H1... tunggu sebentar ⏳')
    try:
        df     = get_xauusd_data('1h', '5d')
        ctx    = prepare_context(df, 'H1')
        result = ask_ai(f'Analisis data ini:\n{ctx}', SYSTEM_H1)
        await update.message.reply_text(result)
    except Exception as e:
        await update.message.reply_text(f'❌ Error: {str(e)}')

async def mtf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('🔄 Multi-Timeframe Analysis H4+H1+M15\nTunggu ~20 detik ⏳')
    try:
        combined = ''
        for name, interval, period in [('H4','4h','30d'),('H1','1h','5d'),('M15','15m','2d')]:
            df       = get_xauusd_data(interval, period)
            combined += f'\n### {name}\n' + prepare_context(df, name)
        result = ask_ai(f'Top-down analysis:\n{combined}', SYSTEM_MTF)
        await update.message.reply_text(result)
    except Exception as e:
        await update.message.reply_text(f'❌ Error: {str(e)}')

# =====================
# MAIN
# =====================
if __name__ == '__main__':
    print('🚀 Bot starting...')
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler('start',    start))
    app.add_handler(CommandHandler('harga',    harga))
    app.add_handler(CommandHandler('analisis', analisis))
    app.add_handler(CommandHandler('mtf',      mtf))
    print('✅ Bot aktif 24/7!')
    app.run_polling()
