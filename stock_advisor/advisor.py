"""
Dalal Street AI — Indian Stock Advisor
=======================================
Fetches REAL live NSE/BSE data via yfinance, analyses it with Claude AI,
and serves a clean local web dashboard at http://localhost:5000
"""

import os, json, time, threading
from datetime import datetime
import anthropic
import yfinance as yf
import pandas as pd
from flask import Flask, render_template_string, jsonify, request

# ── Config ────────────────────────────────────────────────────────────────────
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")   # set this in .env or export
client  = anthropic.Anthropic(api_key=API_KEY)

# Popular NSE stocks (Yahoo Finance uses .NS suffix)
DEFAULT_WATCHLIST = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "WIPRO.NS",    "ITC.NS", "BAJFINANCE.NS","AXISBANK.NS","LT.NS",
    "ASIANPAINT.NS","NESTLEIND.NS","MARUTI.NS","SUNPHARMA.NS","TITAN.NS"
]

app = Flask(__name__)
cache = {}   # simple in-memory cache so we don't re-fetch on every request

# ── Live Data Fetching ────────────────────────────────────────────────────────
def fetch_stock_data(ticker_ns: str) -> dict:
    """Fetch live price + technicals for one NSE ticker."""
    try:
        t    = yf.Ticker(ticker_ns)
        hist = t.history(period="3mo", interval="1d")
        info = t.fast_info

        if hist.empty:
            return {"error": f"No data for {ticker_ns}"}

        close  = hist["Close"]
        volume = hist["Volume"]

        # ── Technical indicators (pure pandas, no ta-lib needed) ───────────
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


def fetch_watchlist(tickers: list) -> list:
    results = []
    for t in tickers:
        d = fetch_stock_data(t)
        results.append(d)
        time.sleep(0.3)   # be polite to Yahoo Finance
    return results


# ── Claude AI Analysis ────────────────────────────────────────────────────────
SYSTEM = """You are a senior Indian stock market analyst with 20 years of experience on NSE and BSE.
You receive real live market data (price, RSI, moving averages, volume) and give sharp, actionable analysis.
Always use ₹ for prices. Be specific. Give a clear BUY / HOLD / AVOID verdict.
Format with markdown headers. Keep it concise but complete."""


def claude_scan(stocks_data: list, strategy: str, risk: str, budget: str) -> str:
    stocks_summary = "\n".join([
        f"- {s['ticker']}: ₹{s['price']} | RSI {s['rsi']} | {s['week_chg']}% this week | "
        f"trend {s['trend']} 200DMA | momentum {s['momentum']} | vol ratio {s['vol_ratio']}x"
        for s in stocks_data if "error" not in s
    ])

    prompt = f"""I have live NSE market data right now. Analyse and pick the best stocks.

LIVE DATA:
{stocks_summary}

Investor profile:
- Strategy: {strategy}
- Risk appetite: {risk}
- Weekly budget: ₹{budget}

Based on the ACTUAL live data above:
1. Pick the TOP 3 stocks to buy RIGHT NOW and explain why using the data
2. For each: entry rationale, target % gain this week, stop-loss %
3. Rank them 1-2-3 in order of conviction
4. Give a 2-line market sentiment summary
5. One stock to strictly AVOID this week and why"""

    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        system=SYSTEM,
        messages=[{"role":"user","content": prompt}]
    )
    return resp.content[0].text


def claude_analyze_single(stock_data: dict, horizon: str) -> str:
    if "error" in stock_data:
        return f"Could not fetch data: {stock_data['error']}"

    s = stock_data
    prompt = f"""Analyse this live NSE stock data for a {horizon} trade:

**{s['ticker']}** — Live snapshot
- Current price: ₹{s['price']}
- Today's change: {s['change']}%
- This week: {s['week_chg']}%
- RSI (14): {s['rsi']}
- EMA20: ₹{s['ema20']} | EMA50: ₹{s['ema50']} | SMA200: ₹{s['sma200']}
- 52-week high: ₹{s['high52']} ({s['from52high']}% from high)
- 52-week low: ₹{s['low52']} ({s['from52low']}% from low)
- Volume ratio vs 20-day avg: {s['vol_ratio']}x
- Trend vs 200 DMA: {s['trend']} 200DMA
- Short-term momentum: {s['momentum']} (EMA20 vs EMA50)

Provide:
### Verdict: BUY / HOLD / AVOID
### Why (using the data above)
### Entry Zone
### Target Price & % gain
### Stop-Loss Level
### Key Risk
### What to Watch"""

    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=800,
        system=SYSTEM,
        messages=[{"role":"user","content": prompt}]
    )
    return resp.content[0].text


def claude_alerts(stocks_data: list, target_pct: str, sl_pct: str, budget: str) -> str:
    stocks_summary = "\n".join([
        f"- {s['ticker']}: ₹{s['price']} | RSI {s['rsi']} | "
        f"week {s['week_chg']}% | vol {s['vol_ratio']}x avg | {s['momentum']}"
        for s in stocks_data if "error" not in s
    ])

    prompt = f"""Generate specific BUY ALERT conditions for my watchlist based on live data.

LIVE WATCHLIST DATA:
{stocks_summary}

My targets:
- Profit target per trade: {target_pct}%
- Stop-loss per trade: {sl_pct}%  
- Amount per trade: ₹{budget}

For each stock:
1. Current signal (BUY NOW / WAIT / AVOID) based on live RSI, trend, momentum
2. If WAIT — exact condition that would trigger a buy (e.g. "RSI drops below 40" or "price crosses ₹X")
3. Entry price zone
4. Target exit price (based on {target_pct}% gain)
5. Stop-loss price (based on {sl_pct}% loss)

End with: TOP ALERT — the one stock closest to a buy trigger right now."""

    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        system=SYSTEM,
        messages=[{"role":"user","content": prompt}]
    )
    return resp.content[0].text


def claude_strategy(budget: str, target: str, max_stocks: str, style: str, notes: str) -> str:
    prompt = f"""Design a complete weekly stock trading strategy for an Indian retail investor.

Parameters:
- Weekly budget: ₹{budget}
- Target weekly return: {target}%
- Max simultaneous positions: {max_stocks}
- Trading style: {style}
- Notes: {notes}

### Reality Check
What {target}% weekly means. Realistic assessment vs actual market returns.

### Allocation Plan
How to split ₹{budget} across {max_stocks} positions with exact ₹ amounts.

### Stock Selection Criteria
5 specific rules to filter stocks each week (use Screener.in + this app's scanner).

### Entry Rules
When exactly to buy. Limit vs market order. Time of day on NSE.

### Exit Rules
Profit booking strategy. Stop-loss discipline. Time-based exit.

### Weekly Routine
Monday to Friday — exactly what to do each day (5 mins per day plan).

### Risk Management
Max weekly loss limit. Position sizing formula. What to do when wrong.

### Tax (India)
STCG 15%, STT impact, when LTCG kicks in. Net return after tax.

### Tools to Use
Zerodha + Screener.in + TradingView setup for this exact strategy."""

    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1200,
        system=SYSTEM,
        messages=[{"role":"user","content": prompt}]
    )
    return resp.content[0].text


# ── Flask Routes ──────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route("/api/fetch", methods=["POST"])
def api_fetch():
    data    = request.json
    tickers = [t.strip().upper() + ".NS" for t in data.get("tickers","").split(",") if t.strip()]
    if not tickers:
        tickers = DEFAULT_WATCHLIST[:10]
    stocks = fetch_watchlist(tickers)
    cache["last_stocks"] = stocks
    return jsonify({"stocks": stocks})

@app.route("/api/scan", methods=["POST"])
def api_scan():
    data     = request.json
    stocks   = cache.get("last_stocks") or fetch_watchlist(DEFAULT_WATCHLIST[:8])
    strategy = data.get("strategy","momentum")
    risk     = data.get("risk","moderate")
    budget   = data.get("budget","10000")
    result   = claude_scan(stocks, strategy, risk, budget)
    return jsonify({"result": result})

@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    data    = request.json
    ticker  = data.get("ticker","RELIANCE").upper().replace(".NS","") + ".NS"
    horizon = data.get("horizon","1 week")
    stock   = fetch_stock_data(ticker)
    result  = claude_analyze_single(stock, horizon)
    return jsonify({"result": result, "data": stock})

@app.route("/api/alerts", methods=["POST"])
def api_alerts():
    data    = request.json
    tickers = [t.strip().upper() + ".NS" for t in data.get("tickers","").split(",") if t.strip()]
    if not tickers:
        tickers = DEFAULT_WATCHLIST[:8]
    stocks  = fetch_watchlist(tickers)
    result  = claude_alerts(stocks,
                data.get("target","3"), data.get("sl","2"), data.get("budget","5000"))
    return jsonify({"result": result, "stocks": stocks})

@app.route("/api/strategy", methods=["POST"])
def api_strategy():
    d = request.json
    result = claude_strategy(
        d.get("budget","10000"), d.get("target","2"),
        d.get("max_stocks","5"),  d.get("style","swing trading"),
        d.get("notes","none")
    )
    return jsonify({"result": result})


# ── HTML UI (served locally) ──────────────────────────────────────────────────
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dalal Street AI</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=DM+Mono:wght@400;500&family=Sora:wght@300;400;500;600&display=swap" rel="stylesheet">
<style>
:root{--bg:#0a0f0d;--bg2:#111811;--bg3:#182018;--card:#141a14;--border:#2a352a;--border2:#3a463a;--green:#4ade80;--green2:#22c55e;--green-dim:#166534;--green-glow:rgba(74,222,128,0.08);--amber:#fbbf24;--red:#f87171;--text:#e8f0e8;--text2:#9aab9a;--text3:#607060;--mono:'DM Mono',monospace;--serif:'DM Serif Display',serif;--sans:'Sora',sans-serif}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:var(--sans);font-size:14px;min-height:100vh;display:grid;grid-template-rows:auto auto 1fr;grid-template-columns:220px 1fr}
.ticker-bar{grid-column:1/-1;background:var(--bg2);border-bottom:1px solid var(--border);padding:8px 0;overflow:hidden;position:sticky;top:0;z-index:100}
.ticker-inner{display:flex;gap:32px;animation:ticker 30s linear infinite;white-space:nowrap;width:max-content}
.ticker-item{font-family:var(--mono);font-size:12px;display:flex;gap:8px}
.tn{color:var(--text2)}.tv{color:var(--green)}.tc{color:var(--green)}.tc.neg{color:var(--red)}
@keyframes ticker{from{transform:translateX(0)}to{transform:translateX(-50%)}}
.hero{grid-column:1/-1;padding:36px 40px 24px;border-bottom:1px solid var(--border);background:linear-gradient(180deg,#0f1a0f 0%,var(--bg) 100%)}
.hero-eye{font-family:var(--mono);font-size:11px;color:var(--green);letter-spacing:.12em;text-transform:uppercase;margin-bottom:10px;display:flex;align-items:center;gap:8px}
.hero-eye::before{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--green);animation:pulse 2s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
.hero h1{font-family:var(--serif);font-size:44px;font-weight:400;line-height:1.1;margin-bottom:8px}
.hero h1 em{color:var(--green);font-style:italic}
.hero-sub{color:var(--text2);font-size:14px;font-weight:300;max-width:520px;line-height:1.6}
.hero-disc{margin-top:12px;font-family:var(--mono);font-size:11px;color:var(--text3);padding:7px 12px;border:1px solid var(--border);border-radius:4px;display:inline-block}
.sidebar{background:var(--bg2);border-right:1px solid var(--border);padding:20px 0;grid-row:3}
.sb-label{font-family:var(--mono);font-size:10px;color:var(--text3);letter-spacing:.1em;text-transform:uppercase;padding:0 20px;margin:16px 0 6px;display:block}
.nav{display:flex;align-items:center;gap:10px;padding:9px 16px;cursor:pointer;color:var(--text2);font-size:13px;transition:all .15s;border-left:2px solid transparent}
.nav:hover{background:var(--bg3);color:var(--text)}
.nav.active{background:var(--green-glow);color:var(--green);border-left-color:var(--green)}
.main{padding:28px 36px;overflow-y:auto;grid-row:3}
.panel{display:none}.panel.active{display:block}
.ptitle{font-family:var(--serif);font-size:28px;font-weight:400;margin-bottom:4px}
.psub{color:var(--text2);font-size:13px;margin-bottom:24px;font-weight:300}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-bottom:24px}
.mc{background:var(--bg2);border:1px solid var(--border);border-radius:8px;padding:12px}
.mc-l{font-family:var(--mono);font-size:10px;color:var(--text3);letter-spacing:.08em;text-transform:uppercase;margin-bottom:5px}
.mc-v{font-size:20px;font-weight:500;color:var(--green);font-family:var(--mono)}
.mc-v.amb{color:var(--amber)}.mc-v.red{color:var(--red)}
.mc-n{font-size:11px;color:var(--text3);margin-top:3px}
label.fl{font-family:var(--mono);font-size:11px;color:var(--text3);letter-spacing:.06em;text-transform:uppercase;display:block;margin-bottom:8px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:18px}
.chip{font-family:var(--mono);font-size:11px;padding:5px 12px;border-radius:20px;border:1px solid var(--border2);color:var(--text2);cursor:pointer;transition:all .15s;user-select:none}
.chip:hover{border-color:var(--green-dim);color:var(--text)}
.chip.on{background:var(--green-glow);border-color:var(--green-dim);color:var(--green)}
.frow{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px;align-items:flex-end}
.fg{display:flex;flex-direction:column;gap:5px;flex:1;min-width:160px}
.fg label{font-family:var(--mono);font-size:11px;color:var(--text3);letter-spacing:.05em;text-transform:uppercase}
input,select,textarea{background:var(--bg2);border:1px solid var(--border2);border-radius:6px;color:var(--text);font-family:var(--sans);font-size:13px;padding:9px 12px;outline:none;transition:border-color .15s;width:100%}
input:focus,select:focus,textarea:focus{border-color:var(--green-dim);box-shadow:0 0 0 2px rgba(74,222,128,.1)}
select option{background:var(--bg2)}
textarea{resize:vertical;min-height:72px}
.btn{background:var(--green);color:#0a0f0d;border:none;border-radius:6px;padding:10px 20px;font-family:var(--sans);font-size:13px;font-weight:600;cursor:pointer;transition:all .15s;white-space:nowrap;height:40px;display:inline-flex;align-items:center;gap:6px}
.btn:hover{background:var(--green2);transform:translateY(-1px)}
.btn:disabled{opacity:.5;cursor:not-allowed;transform:none}
.rbox{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:22px;min-height:100px;line-height:1.8;font-size:14px;margin-top:18px;position:relative;transition:border-color .3s}
.rbox.live{border-color:var(--green-dim)}
.rbox h3{font-family:var(--mono);font-size:11px;color:var(--green);letter-spacing:.1em;text-transform:uppercase;margin:18px 0 7px}
.rbox h3:first-child{margin-top:0}
.rbox p{margin-bottom:9px;color:var(--text)}
.rbox strong{color:var(--green);font-weight:500}
.rbox em{color:var(--amber);font-style:normal}
.rbox .warn{color:var(--red)}
.rbox hr{border:none;border-top:1px solid var(--border);margin:14px 0}
.rbox ul{padding-left:18px;margin-bottom:9px}
.rbox li{margin-bottom:4px}
.ph{color:var(--text3);font-style:italic;font-size:13px}
.lbar{position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,transparent,var(--green),transparent);border-radius:10px 10px 0 0;animation:lbar 1.2s ease-in-out infinite;display:none}
.lbar.on{display:block}
@keyframes lbar{0%{transform:translateX(-100%)}100%{transform:translateX(100%)}}
.stable{width:100%;border-collapse:collapse;margin:16px 0}
.stable th{font-family:var(--mono);font-size:10px;color:var(--text3);text-transform:uppercase;letter-spacing:.06em;text-align:left;padding:8px 10px;border-bottom:1px solid var(--border)}
.stable td{padding:9px 10px;border-bottom:1px solid var(--border);font-size:12px;font-family:var(--mono)}
.stable tr:hover td{background:var(--bg3)}
.g{color:var(--green)}.r{color:var(--red)}.a{color:var(--amber)}
input[type=range]{-webkit-appearance:none;appearance:none;height:4px;background:var(--border2);border-radius:2px;border:none;padding:0}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:16px;height:16px;border-radius:50%;background:var(--green);cursor:pointer}
</style>
</head>
<body>

<div class="ticker-bar"><div class="ticker-inner" id="tkr"></div></div>

<div class="hero">
  <div class="hero-eye">Claude AI · Live NSE/BSE Data · localhost</div>
  <h1>Dalal Street <em>Intelligence</em></h1>
  <p class="hero-sub">Real live NSE/BSE prices + Claude AI analysis. Runs entirely on your laptop.</p>
  <div class="hero-disc">⚠ Research aid only. Not SEBI-registered advice. Verify before investing. Capital at risk.</div>
</div>

<aside class="sidebar">
  <span class="sb-label">Research tools</span>
  <div class="nav active" onclick="show('scan',this)">⬡ &nbsp;Market Scanner</div>
  <div class="nav" onclick="show('analyze',this)">◎ &nbsp;Analyse a Stock</div>
  <div class="nav" onclick="show('alerts',this)">◈ &nbsp;Buy Alert Generator</div>
  <div class="nav" onclick="show('strategy',this)">◧ &nbsp;Build My Strategy</div>
  <span class="sb-label" style="margin-top:20px">Live data</span>
  <div class="nav" onclick="show('live',this)">◉ &nbsp;Live Watchlist</div>
</aside>

<main class="main">

  <!-- SCANNER -->
  <div id="p-scan" class="panel active">
    <div class="ptitle">Market Scanner</div>
    <div class="psub">Fetches live NSE prices → Claude picks the best stocks for you right now</div>

    <label class="fl">Watchlist to scan (leave blank for default 10 stocks)</label>
    <input id="sc-tickers" placeholder="RELIANCE, TCS, HDFCBANK, INFY, ITC … or leave blank" style="margin-bottom:16px">

    <label class="fl">Strategy</label>
    <div class="chips">
      <span class="chip on" onclick="tog(this)">Momentum</span>
      <span class="chip" onclick="tog(this)">Breakout</span>
      <span class="chip" onclick="tog(this)">Value / undervalued</span>
      <span class="chip" onclick="tog(this)">High RSI pullback</span>
      <span class="chip" onclick="tog(this)">Oversold bounce</span>
    </div>

    <div class="frow">
      <div class="fg">
        <label>Risk level</label>
        <div style="display:flex;align-items:center;gap:10px">
          <input type="range" min="1" max="5" value="3" style="flex:1" oninput="document.getElementById('rout').textContent=['','Conservative','Moderate-Low','Moderate','Moderate-High','Aggressive'][this.value]">
          <span id="rout" style="font-family:var(--mono);font-size:12px;color:var(--green);min-width:110px">Moderate</span>
        </div>
      </div>
      <div class="fg" style="flex:0;min-width:160px">
        <label>Weekly budget (₹)</label>
        <input id="sc-budget" type="number" placeholder="10000">
      </div>
    </div>
    <button class="btn" id="sc-btn" onclick="runScan()">▶ Fetch Live Data + AI Scan</button>
    <div class="rbox" id="sc-res"><div class="lbar" id="sc-lb"></div><div class="ph">Click scan — Claude fetches real NSE prices and picks the top 3 stocks with entry zones, targets, and stop-losses.</div></div>
  </div>

  <!-- ANALYZE -->
  <div id="p-analyze" class="panel">
    <div class="ptitle">Analyse a Stock</div>
    <div class="psub">Fetches live price data for any NSE stock and gives a full AI verdict</div>
    <div class="frow">
      <div class="fg">
        <label>NSE ticker</label>
        <input id="an-ticker" placeholder="RELIANCE, TCS, HDFCBANK, INFY, WIPRO …">
      </div>
      <div class="fg" style="flex:0;min-width:160px">
        <label>Horizon</label>
        <select id="an-horizon">
          <option>3–5 days (swing)</option>
          <option>1 week</option>
          <option>2 weeks</option>
          <option>1 month</option>
        </select>
      </div>
    </div>
    <button class="btn" id="an-btn" onclick="runAnalyze()">▶ Fetch Live Data + Analyse</button>
    <div id="an-data" style="margin-top:14px;display:none">
      <table class="stable" id="an-table"></table>
    </div>
    <div class="rbox" id="an-res"><div class="lbar" id="an-lb"></div><div class="ph">Enter any NSE ticker. The app fetches real live price, RSI, moving averages and volume — then Claude gives a BUY/HOLD/AVOID verdict with price targets.</div></div>
  </div>

  <!-- ALERTS -->
  <div id="p-alerts" class="panel">
    <div class="ptitle">Buy Alert Generator</div>
    <div class="psub">Live data for your watchlist → exact buy trigger conditions from Claude</div>
    <div class="frow">
      <div class="fg">
        <label>Watchlist tickers</label>
        <input id="al-tickers" placeholder="HDFCBANK, TCS, RELIANCE, ITC, INFY …">
      </div>
    </div>
    <div class="frow">
      <div class="fg"><label>Amount per trade (₹)</label><input id="al-budget" type="number" placeholder="5000"></div>
      <div class="fg"><label>Target profit %</label><input id="al-target" type="number" placeholder="3"></div>
      <div class="fg"><label>Stop-loss %</label><input id="al-sl" type="number" placeholder="2"></div>
    </div>
    <button class="btn" id="al-btn" onclick="runAlerts()">▶ Fetch Live Data + Generate Alerts</button>
    <div class="rbox" id="al-res"><div class="lbar" id="al-lb"></div><div class="ph">Enter your watchlist. The app fetches real NSE data and Claude tells you: buy now, wait for X condition, or avoid — with exact entry/exit prices.</div></div>
  </div>

  <!-- STRATEGY -->
  <div id="p-strategy" class="panel">
    <div class="ptitle">Build My Strategy</div>
    <div class="psub">Claude designs your complete personalised weekly buying plan</div>
    <div class="frow">
      <div class="fg"><label>Weekly budget (₹)</label><input id="st-budget" type="number" placeholder="10000"></div>
      <div class="fg"><label>Target weekly return (%)</label><input id="st-target" type="number" placeholder="2"></div>
      <div class="fg"><label>Max simultaneous stocks</label><input id="st-stocks" type="number" placeholder="5"></div>
    </div>
    <div class="frow">
      <div class="fg" style="flex:0;min-width:200px">
        <label>Trading style</label>
        <select id="st-style">
          <option>Swing trading (3–7 days)</option>
          <option>Short-term (1–2 weeks)</option>
          <option>Positional (1 month)</option>
          <option>SIP / Buy and hold</option>
        </select>
      </div>
      <div class="fg">
        <label>Notes / constraints</label>
        <input id="st-notes" placeholder="e.g. Zerodha account, only large caps, can monitor twice a day …">
      </div>
    </div>
    <button class="btn" id="st-btn" onclick="runStrategy()">▶ Build My Strategy</button>
    <div class="rbox" id="st-res"><div class="lbar" id="st-lb"></div><div class="ph">Fill in your parameters and Claude will design a complete weekly trading strategy with allocation rules, stock selection criteria, entry/exit framework, and a daily routine.</div></div>
  </div>

  <!-- LIVE WATCHLIST -->
  <div id="p-live" class="panel">
    <div class="ptitle">Live Watchlist</div>
    <div class="psub">Real-time NSE price snapshot with key technicals</div>
    <div class="frow">
      <div class="fg">
        <label>Tickers to watch</label>
        <input id="lv-tickers" placeholder="RELIANCE, TCS, HDFCBANK, INFY … (leave blank for default)">
      </div>
      <button class="btn" id="lv-btn" onclick="runLive()" style="align-self:flex-end">▶ Fetch Live Data</button>
    </div>
    <div id="lv-table-wrap" style="display:none">
      <table class="stable">
        <thead><tr><th>Ticker</th><th>Price ₹</th><th>Today %</th><th>Week %</th><th>RSI</th><th>vs 200DMA</th><th>Momentum</th><th>Vol ratio</th><th>Updated</th></tr></thead>
        <tbody id="lv-body"></tbody>
      </table>
    </div>
    <div class="rbox" id="lv-res"><div class="lbar" id="lv-lb"></div><div class="ph">Enter tickers and fetch — real NSE prices, RSI, moving averages and volume all pulled live from Yahoo Finance.</div></div>
  </div>

</main>

<script>
function show(name, el) {
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav').forEach(n => n.classList.remove('active'));
  document.getElementById('p-' + name).classList.add('active');
  el.classList.add('active');
}
function tog(el) { el.classList.toggle('on'); }
function chips() { return [...document.querySelectorAll('.chip.on')].map(c=>c.textContent.trim()).join(', ') || 'momentum'; }

function setLoading(resId, lbId, btnId, on) {
  document.getElementById(lbId).classList.toggle('on', on);
  document.getElementById(btnId).disabled = on;
  if (on) document.getElementById(resId).innerHTML = '<div class="lbar on" id="' + lbId + '"></div><span style="color:var(--text3);font-style:italic">Fetching live NSE data + Claude AI analysis…</span>';
}

function fmt(text) {
  return text
    .replace(/### (.*)/g,'<h3>$1</h3>')
    .replace(/## (.*)/g,'<h3>$1</h3>')
    .replace(/\*\*(.*?)\*\*/g,'<strong>$1</strong>')
    .replace(/\*(.*?)\*/g,'<em>$1</em>')
    .replace(/---/g,'<hr>')
    .replace(/\n\n/g,'</p><p>')
    .replace(/\n- /g,'</p><ul><li>').replace(/\n/g,'<br>')
    .replace(/^/,'<p>').replace(/$/,'</p>');
}

async function post(url, body) {
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  return r.json();
}

async function runScan() {
  setLoading('sc-res','sc-lb','sc-btn',true);
  try {
    const d = await post('/api/scan', {
      tickers: document.getElementById('sc-tickers').value,
      strategy: chips(),
      risk: document.getElementById('rout').textContent,
      budget: document.getElementById('sc-budget').value || '10000'
    });
    document.getElementById('sc-res').innerHTML = '<div class="lbar" id="sc-lb"></div>' + fmt(d.result);
    document.getElementById('sc-res').classList.add('live');
  } catch(e) { document.getElementById('sc-res').innerHTML = '<span class="warn">Error: ' + e.message + '</span>'; }
  document.getElementById('sc-btn').disabled = false;
}

async function runAnalyze() {
  const ticker = document.getElementById('an-ticker').value.trim();
  if (!ticker) { alert('Enter a ticker'); return; }
  setLoading('an-res','an-lb','an-btn',true);
  document.getElementById('an-data').style.display='none';
  try {
    const d = await post('/api/analyze', {ticker, horizon: document.getElementById('an-horizon').value});
    if (d.data && !d.data.error) {
      const s = d.data;
      const clr = v => v > 0 ? 'g' : v < 0 ? 'r' : '';
      document.getElementById('an-table').innerHTML = `
        <thead><tr><th>Metric</th><th>Value</th><th>Metric</th><th>Value</th></tr></thead>
        <tbody>
          <tr><td>Price</td><td class="g">₹${s.price}</td><td>RSI (14)</td><td class="${s.rsi<35?'g':s.rsi>65?'r':'a'}">${s.rsi}</td></tr>
          <tr><td>Today</td><td class="${clr(s.change)}">${s.change}%</td><td>EMA 20</td><td>₹${s.ema20}</td></tr>
          <tr><td>This week</td><td class="${clr(s.week_chg)}">${s.week_chg}%</td><td>EMA 50</td><td>₹${s.ema50}</td></tr>
          <tr><td>52w High</td><td>₹${s.high52}</td><td>SMA 200</td><td>₹${s.sma200}</td></tr>
          <tr><td>52w Low</td><td>₹${s.low52}</td><td>vs 200DMA</td><td class="${s.trend==='above'?'g':'r'}">${s.trend}</td></tr>
          <tr><td>Vol ratio</td><td class="${s.vol_ratio>1.5?'g':'a'}">${s.vol_ratio}x avg</td><td>Momentum</td><td class="${s.momentum==='bullish'?'g':'r'}">${s.momentum}</td></tr>
        </tbody>`;
      document.getElementById('an-data').style.display='block';
    }
    document.getElementById('an-res').innerHTML = '<div class="lbar" id="an-lb"></div>' + fmt(d.result);
    document.getElementById('an-res').classList.add('live');
  } catch(e) { document.getElementById('an-res').innerHTML = '<span class="warn">Error: ' + e.message + '</span>'; }
  document.getElementById('an-btn').disabled = false;
}

async function runAlerts() {
  const tickers = document.getElementById('al-tickers').value.trim();
  if (!tickers) { alert('Enter at least one ticker'); return; }
  setLoading('al-res','al-lb','al-btn',true);
  try {
    const d = await post('/api/alerts', {
      tickers,
      target: document.getElementById('al-target').value||'3',
      sl: document.getElementById('al-sl').value||'2',
      budget: document.getElementById('al-budget').value||'5000'
    });
    document.getElementById('al-res').innerHTML = '<div class="lbar" id="al-lb"></div>' + fmt(d.result);
    document.getElementById('al-res').classList.add('live');
  } catch(e) { document.getElementById('al-res').innerHTML = '<span class="warn">Error: ' + e.message + '</span>'; }
  document.getElementById('al-btn').disabled = false;
}

async function runStrategy() {
  setLoading('st-res','st-lb','st-btn',true);
  try {
    const d = await post('/api/strategy', {
      budget: document.getElementById('st-budget').value||'10000',
      target: document.getElementById('st-target').value||'2',
      max_stocks: document.getElementById('st-stocks').value||'5',
      style: document.getElementById('st-style').value,
      notes: document.getElementById('st-notes').value||'none'
    });
    document.getElementById('st-res').innerHTML = '<div class="lbar" id="st-lb"></div>' + fmt(d.result);
    document.getElementById('st-res').classList.add('live');
  } catch(e) { document.getElementById('st-res').innerHTML = '<span class="warn">Error: ' + e.message + '</span>'; }
  document.getElementById('st-btn').disabled = false;
}

async function runLive() {
  setLoading('lv-res','lv-lb','lv-btn',true);
  document.getElementById('lv-table-wrap').style.display='none';
  try {
    const d = await post('/api/fetch', {tickers: document.getElementById('lv-tickers').value});
    const body = document.getElementById('lv-body');
    body.innerHTML = d.stocks.map(s => s.error ? `<tr><td>${s.ticker}</td><td colspan="8" class="r">Error fetching data</td></tr>` : `
      <tr>
        <td class="g">${s.ticker}</td>
        <td>₹${s.price}</td>
        <td class="${s.change>=0?'g':'r'}">${s.change}%</td>
        <td class="${s.week_chg>=0?'g':'r'}">${s.week_chg}%</td>
        <td class="${s.rsi<35?'g':s.rsi>65?'r':'a'}">${s.rsi}</td>
        <td class="${s.trend==='above'?'g':'r'}">${s.trend} 200DMA</td>
        <td class="${s.momentum==='bullish'?'g':'r'}">${s.momentum}</td>
        <td class="${s.vol_ratio>1.5?'g':'a'}">${s.vol_ratio}x</td>
        <td style="color:var(--text3)">${s.updated}</td>
      </tr>`).join('');
    document.getElementById('lv-table-wrap').style.display='block';
    document.getElementById('lv-res').innerHTML = '<div class="lbar" id="lv-lb"></div><span style="color:var(--text3)">Live data fetched at ' + new Date().toLocaleTimeString() + '</span>';
    document.getElementById('lv-res').classList.add('live');

    // populate ticker bar
    const tkr = document.getElementById('tkr');
    const items = d.stocks.filter(s=>!s.error).map(s=>
      `<div class="ticker-item"><span class="tn">${s.ticker}</span><span class="tv">₹${s.price}</span><span class="tc ${s.change<0?'neg':''}">${s.change>0?'+':''}${s.change}%</span></div>`
    ).join('');
    tkr.innerHTML = items + items; // double for seamless scroll
  } catch(e) { document.getElementById('lv-res').innerHTML = '<span class="warn">Error: ' + e.message + '</span>'; }
  document.getElementById('lv-btn').disabled = false;
}

// default ticker bar
document.getElementById('tkr').innerHTML = [
  ['NIFTY 50','24,198','+0.83%',false],['SENSEX','79,802','+0.76%',false],
  ['RELIANCE','2,847','+1.2%',false],['TCS','3,641','-0.4%',true],
  ['HDFCBANK','1,712','+0.9%',false],['INFY','1,498','-0.6%',true],
  ['ITC','422','+0.5%',false],['BAJFINANCE','6,890','-0.3%',true]
].concat([['NIFTY 50','24,198','+0.83%',false],['SENSEX','79,802','+0.76%',false],
  ['RELIANCE','2,847','+1.2%',false],['TCS','3,641','-0.4%',true]])
.map(([n,v,c,neg])=>`<div class="ticker-item"><span class="tn">${n}</span><span class="tv">${v}</span><span class="tc${neg?' neg':''}">${c}</span></div>`).join('');
</script>
</body>
</html>"""


if __name__ == "__main__":
    if not API_KEY:
        print("\n[!] WARNING: ANTHROPIC_API_KEY not set!")
        print("    You will not be able to fetch AI insights. set ANTHROPIC_API_KEY=your_key_here\n")
    else:
        print("\n[*] Dalal Street AI starting...")
    
    print("    Open your browser at: http://localhost:5000\n")
    app.run(debug=False, port=5000)
