import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime
import time

st.set_page_config(page_title="Dalal Street AI (Streamlit)", layout="wide", page_icon="📈")

# ── Config & Setup ────────────────────────────────────────────────────────────

DEFAULT_WATCHLIST = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "WIPRO.NS",    "ITC.NS", "BAJFINANCE.NS","AXISBANK.NS","LT.NS",
    "ASIANPAINT.NS","NESTLEIND.NS","MARUTI.NS","SUNPHARMA.NS","TITAN.NS"
]

@st.cache_data(ttl=60)
def fetch_stock_data(ticker_ns: str) -> dict:
    """Fetch live price + technicals for one NSE ticker."""
    try:
        t    = yf.Ticker(ticker_ns)
        hist = t.history(period="3mo", interval="1d")

        if hist.empty:
            return {"error": f"No data for {ticker_ns}", "ticker": ticker_ns.replace(".NS","")}

        close  = hist["Close"]
        volume = hist["Volume"]

        # ── Technical indicators ───────────
        close14  = close.tail(14)
        delta    = close14.diff()
        gain     = delta.clip(lower=0).mean()
        loss     = (-delta.clip(upper=0)).mean()
        rsi      = 100 - (100 / (1 + gain / loss)) if loss != 0 else 50

        ema20    = close.ewm(span=20).mean().iloc[-1]
        ema50    = close.ewm(span=50).mean().iloc[-1]
        sma200   = close.tail(200).mean()

        current  = close.iloc[-1]
        prev     = close.iloc[-2]
        chg_pct  = (current - prev) / prev * 100

        week_ago = close.iloc[-6] if len(close) >= 6 else close.iloc[0]
        week_chg = (current - week_ago) / week_ago * 100

        high52   = close.tail(252).max()
        low52    = close.tail(252).min()

        avg_vol  = volume.tail(20).mean()
        today_vol= volume.iloc[-1]
        vol_ratio= today_vol / avg_vol if avg_vol else 1

        name = ticker_ns.replace(".NS","")

        return {
            "ticker":    name,
            "ticker_ns": ticker_ns,
            "price":     round(current, 2),
            "change":    round(chg_pct, 2),
            "week_chg":  round(week_chg, 2),
            "rsi":       round(rsi, 1),
            "ema20":     round(ema20, 2),
            "ema50":     round(ema50, 2),
            "sma200":    round(sma200, 2),
            "high52":    round(high52, 2),
            "low52":     round(low52, 2),
            "vol_ratio": round(vol_ratio, 2),
            "from52high": round((current - high52) / high52 * 100, 1),
            "from52low":  round((current - low52)  / low52  * 100, 1),
            "trend":     "above" if current > sma200 else "below",
            "momentum":  "bullish" if ema20 > ema50 else "bearish",
            "updated":   datetime.now().strftime("%H:%M:%S"),
        }
    except Exception as e:
        return {"error": str(e), "ticker": ticker_ns.replace(".NS","")}

@st.cache_data(ttl=60)
def fetch_watchlist(tickers: list) -> list:
    results = []
    for t in tickers:
        d = fetch_stock_data(t)
        results.append(d)
        time.sleep(0.1) # Be polite
    return results

# ── Rule-Based "AI" Replacements ──────────────────────────────────────────────

def rule_based_analyze(stock: dict, horizon: str) -> str:
    if "error" in stock:
        return f"Could not fetch data: {stock['error']}"

    s = stock
    
    # Simple algorithmic rules instead of Claude
    verdict = "HOLD"
    reason = []
    
    # RSI Logic
    if s['rsi'] < 35:
        reason.append(f"RSI is oversold at {s['rsi']}. Looks like a good dip.")
        verdict = "BUY"
    elif s['rsi'] > 70:
        reason.append(f"RSI is overbought at {s['rsi']}. Consider taking profits.")
        verdict = "AVOID"
    else:
        reason.append(f"RSI is neutral at {s['rsi']}.")

    # Moving Average Logic
    if s['trend'] == 'above':
        reason.append(f"Long-term trend is positive (Trading above 200DMA of ₹{s['sma200']}).")
        if verdict == "HOLD": verdict = "BUY"
    else:
        reason.append(f"Long-term trend is negative (Trading below 200DMA of ₹{s['sma200']}).")
        if verdict == "BUY": verdict = "HOLD" # Downgrade if below 200DMA

    # Momentum Logic
    if s['momentum'] == 'bullish':
        reason.append(f"Short term momentum is bullish (EMA20 > EMA50).")
    else:
        reason.append(f"Short term momentum is bearish (EMA20 < EMA50).")

    # Volume Logic
    if s['vol_ratio'] > 1.5:
        reason.append(f"High trading volume detected ({s['vol_ratio']}x average).")
    
    target_price = round(s['price'] * 1.05, 2)
    sl_price = round(s['price'] * 0.96, 2)
    
    color = "🟢" if verdict == "BUY" else "🔴" if verdict == "AVOID" else "🟡"

    return f"""
### Verdict: {color} **{verdict}**
**Current Price:** ₹{s['price']}

**Why:**
- {"".join(f'<br>• {r}' for r in reason)}

**Action Plan:**
- **Entry Zone:** Around ₹{s['price']}
- **Target Price:** ₹{target_price} (approx +5%)
- **Stop-Loss Level:** ₹{sl_price} (approx -4%)
- **What to Watch:** Keep an eye on the 200DMA level of ₹{s['sma200']}.
"""

# ── UI Layout ────────────────────────────────────────────────────────────

st.markdown("""
<style>
    .stMetric { border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 10px; background: rgba(0,0,0,0.2); }
</style>
""", unsafe_allow_html=True)

st.title("📈 Dalal Street *Intelligence*")
st.caption("Real live NSE/BSE prices + Rule-Based Analysis Engine. Runs entirely free using Yahoo Finance.")

tabs = st.tabs(["◉ Market Scanner", "◎ Analyse a Stock", "◈ Buy Alerts", "◧ Strategy Builder", "👀 Live Watchlist"])

# --- MARKET SCANNER ---
with tabs[0]:
    st.subheader("Market Scanner")
    st.write("Scans live prices and picks top stocks using algorithmic rules.")
    
    sc_tick = st.text_input("Watchlist to scan (comma separated)", "RELIANCE, TCS, HDFCBANK, INFY, ITC")
    strat = st.selectbox("Strategy Filter", ["Momentum (EMA20 > EMA50)", "Oversold Bounce (RSI < 40)", "Breakout (High Volume)"])
    
    if st.button("▶ Fetch & Scan"):
        with st.spinner("Fetching data from Yahoo Finance..."):
            tickers = [t.strip().upper() + ".NS" for t in sc_tick.split(",") if t.strip()]
            stocks = fetch_watchlist(tickers)
            
            st.write("### Filter Results:")
            found = False
            for s in stocks:
                if "error" in s: continue
                # Apply rules
                match = False
                if "Momentum" in strat and s['momentum'] == 'bullish': match = True
                elif "Oversold" in strat and s['rsi'] < 40: match = True
                elif "Breakout" in strat and s['vol_ratio'] > 1.4: match = True
                
                if match:
                    found = True
                    st.success(f"**{s['ticker']}** (₹{s['price']}) - RSI: {s['rsi']} | Vol: {s['vol_ratio']}x")
            
            if not found:
                st.warning("No stocks matched the strategy criteria currently.")

# --- ANALYSE A STOCK ---
with tabs[1]:
    st.subheader("Analyse a Stock")
    an_tick = st.text_input("NSE Ticker", "RELIANCE")
    
    if st.button("▶ Fetch & Analyse"):
        with st.spinner("Analyzing..."):
            ticker = an_tick.strip().upper()
            if not ticker.endswith(".NS"): ticker += ".NS"
            
            data = fetch_stock_data(ticker)
            if "error" in data:
                st.error(data["error"])
            else:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Price", f"₹{data['price']}", f"{data['change']}%")
                c2.metric("RSI (14)", f"{data['rsi']}", "Oversold" if data['rsi']<40 else "Overbought" if data['rsi']>70 else "Neutral", delta_color="off")
                c3.metric("Trend vs 200DMA", data['trend'].upper(), "Bullish" if data['trend']=='above' else "Bearish", delta_color="normal" if data['trend']=='above' else "inverse")
                c4.metric("Vol Ratio", f"{data['vol_ratio']}x")
                
                analysis_md = rule_based_analyze(data, "short-term")
                st.markdown(analysis_md, unsafe_allow_html=True)

# --- BUY ALERTS ---
with tabs[2]:
    st.subheader("Buy Alerts Generator")
    al_tick = st.text_input("Watchlist for alerts", "HDFCBANK, TCS, ITC")
    t_pct = st.number_input("Target %", value=3)
    s_pct = st.number_input("Stop-Loss %", value=2)
    
    if st.button("▶ Generate Alerts"):
        with st.spinner("Processing..."):
            tickers = [t.strip().upper() + ".NS" for t in al_tick.split(",") if t.strip()]
            stocks = fetch_watchlist(tickers)
            for s in stocks:
                if "error" in s: continue
                if s['rsi'] < 40 and s['trend'] == 'above':
                    st.success(f"🚨 **BUY ALERT: {s['ticker']}** (₹{s['price']}) - Strong oversold dip in an uptrend.")
                elif s['rsi'] > 75:
                    st.error(f"⚠️ **SELL ALERT: {s['ticker']}** (₹{s['price']}) - Heavily overbought, risk of pullback.")
                else:
                    st.info(f"⏳ **WAIT: {s['ticker']}** (₹{s['price']}) - Neutral zone. Buy if RSI drops below 40.")

# --- STRATEGY BUILDER ---
with tabs[3]:
    st.subheader("Algorithmic Weekly Trading Plan")
    st.write("Generate a mechanical rule-based trading plan.")
    st_budget = st.number_input("Weekly Budget (₹)", value=10000)
    st_max = st.number_input("Max Stocks", value=5)
    
    if st.button("▶ Build Plan"):
        alloc = st_budget / st_max
        st.markdown(f"""
        ### Your Rule-Based Plan
        **Allocation:** ₹{alloc:,.2f} per stock across {st_max} stocks.
        
        **Selection Rules:**
        1. Only pick stocks from Nifty 100.
        2. Price must be > 200 SMA (Long term uptrend).
        3. RSI must be < 40 (Short term pullback).
        
        **Execution Rules:**
        - Enter via limit order between 3:00 PM and 3:15 PM when criteria are met.
        - Target: Sell half at +4%, trail stop-loss for the rest.
        - Stop-Loss: Hard exit at -3% daily close. No exceptions.
        """)

# --- LIVE WATCHLIST ---
with tabs[4]:
    st.subheader("Live Watchlist")
    lv_tick = st.text_input("Tickers to Watch", ", ".join([t.replace('.NS','') for t in DEFAULT_WATCHLIST[:8]]))
    
    if st.button("▶ Fetch Live Board"):
        with st.spinner("Fetching market data..."):
            tickers = [t.strip().upper() + ".NS" for t in lv_tick.split(",") if t.strip()]
            stocks = fetch_watchlist(tickers)
            
            df = pd.DataFrame([s for s in stocks if "error" not in s])
            if not df.empty:
                show_df = df[['ticker', 'price', 'change', 'week_chg', 'rsi', 'trend', 'momentum', 'vol_ratio', 'updated']]
                show_df.columns = ['Ticker', 'Price ₹', 'Today %', 'Week %', 'RSI', 'vs 200DMA', 'Momentum', 'Vol Ratio', 'Last Updated']
                
                # Streamlit dataframe
                st.dataframe(show_df.style.map(
                    lambda v: 'color: green' if v > 0 else 'color: red' if v < 0 else '', subset=['Today %', 'Week %']
                ), use_container_width=True)
            else:
                st.error("No valid data fetched.")
