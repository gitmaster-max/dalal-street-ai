# Dalal Street AI — Indian Stock Advisor
## Setup & Run Guide (5 minutes)

---

## Step 1 — Get your Anthropic API key
1. Go to https://console.anthropic.com
2. Sign up / log in → click "API Keys" → "Create Key"
3. Copy the key (starts with `sk-ant-...`)
4. Each scan costs roughly ₹1–2

---

## Step 2 — Install Python (if not already)
- Download from https://python.org (version 3.9 or newer)
- During install on Windows, tick "Add Python to PATH"

---

## Step 3 — Install the app dependencies
Open Terminal (Mac/Linux) or Command Prompt (Windows) and run:

```bash
pip install anthropic yfinance pandas flask
```

---

## Step 4 — Set your API key

**Mac / Linux:**
```bash
export ANTHROPIC_API_KEY=sk-ant-your-key-here
```

**Windows (Command Prompt):**
```cmd
set ANTHROPIC_API_KEY=sk-ant-your-key-here
```

**Windows (PowerShell):**
```powershell
$env:ANTHROPIC_API_KEY="sk-ant-your-key-here"
```

---

## Step 5 — Run the app
```bash
python advisor.py
```

You'll see:
```
✅  Dalal Street AI starting...
    Open your browser at: http://localhost:5000
```

Open http://localhost:5000 in your browser. That's it!

---

## How to use each feature

### Market Scanner
- Leave tickers blank → scans default 10 large-cap NSE stocks
- Or enter: `RELIANCE, TCS, HDFCBANK, INFY, ITC`
- Pick strategy chips → click "Fetch Live Data + AI Scan"
- Claude gets real prices and picks top 3 with entry zones

### Analyse a Stock
- Type any NSE ticker: `WIPRO`, `BAJFINANCE`, `SUNPHARMA`
- See live: price, RSI, EMA20, EMA50, SMA200, volume ratio
- Claude gives BUY / HOLD / AVOID with exact reasoning from live data

### Buy Alert Generator
- Enter your watchlist: `HDFCBANK, TCS, RELIANCE`
- Set your budget and target %
- Claude tells you: buy NOW, or "wait until RSI drops to X" — specific triggers

### Build My Strategy
- Enter budget, target return %, max stocks
- Claude designs your full weekly trading plan

### Live Watchlist
- See real-time prices for any list of NSE stocks
- RSI, trend vs 200 DMA, momentum, volume ratio — all live

---

## NSE Ticker format
This app uses Yahoo Finance. NSE stocks = ticker + `.NS`
The app adds `.NS` automatically. Just type: `RELIANCE`, `TCS`, `INFY` etc.

Common tickers: RELIANCE, TCS, HDFCBANK, INFY, ICICIBANK, WIPRO, ITC,
BAJFINANCE, AXISBANK, LT, ASIANPAINT, MARUTI, SUNPHARMA, TITAN, NESTLEIND

---

## Realistic return expectations
| Strategy          | Realistic weekly return | Risk level |
|-------------------|------------------------|------------|
| Swing trading     | 1–3% (good weeks)      | Medium-High|
| Positional        | 0.5–2%                 | Medium     |
| SIP / buy-hold    | 0.3–0.8% avg           | Lower      |
| 5% weekly target  | Very high risk          | Very High  |

---

## Cost estimate
- Each Claude API call: ~₹1.50–2.50
- 3 scans/day × 30 days = ~₹150–225/month
- Much cheaper than any paid screener subscription
