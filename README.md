# 📈 NGX Stock Analyst Bot

An autonomous AI-powered investment intelligence and portfolio management platform for the **Nigerian Stock Exchange (NGX)**. Built with FastAPI, Google Gemini AI, Supabase, and Resend.

---

## 🌟 Key Features

* **Real-Time NGX Market Feed:** Live tracking of All-Share Index (ASI), top daily gainers/losers, market cap, and trading volume.
* **Autonomous Opportunity Radar:** Continual algorithmic scan across 80+ listed companies to spot breakout momentum, 52-week highs, and value reversal setups.
* **Google Gemini AI Equity Analyst:** Multi-factor stock analysis evaluating technicals (RSI, MACD, Bollinger Bands, Moving Averages) and fundamentals (P/E, EPS, dividend yields) with clear BUY / HOLD / SELL confidence ratings.
* **Private User Portfolios & Watchlists:** Cloud persistence backed by **Supabase PostgreSQL & Auth** — each user enjoys private portfolios, custom price alerts, and automated AI portfolio diagnoses.
* **Email Alerts via Resend:** Transactional email digests and breakout alerts dispatched directly to user inboxes.
* **24/7 Cloud Background Scanner:** Autonomous scheduled scanner running in the cloud to monitor the exchange and send alerts even when your computer is off.

---

## 🚀 Quick Start (Local Development)

### 1. Clone & Set Up Virtual Environment
```bash
git clone https://github.com/dsunday05034-crypto/ngx-analyst.git
cd ngx-analyst
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `env.example` to `.env`:
```bash
cp env.example .env
```
Fill in your credentials:
```env
NGN_MARKET_API_KEY=your_ngn_market_api_key
GEMINI_API_KEY=your_gemini_api_key
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your_supabase_anon_key
RESEND_API_KEY=your_resend_api_key
RESEND_FROM_EMAIL=onboarding@resend.dev
```

### 3. Apply the Supabase migrations
Run `supabase/supabase_rls_setup.sql`, then `supabase/supabase_price_history.sql`, in the Supabase SQL Editor. The second table stores the daily closes that power real (short) price history while the market-data provider's historical chart endpoint remains plan-gated.

Optional tuning:
```env
PRICE_HISTORY_MIN_BARS=30      # bars required before stored history replaces the simulated chart
ENABLE_PRICE_SNAPSHOTS=true    # disable to stop the daily snapshot job
```
The snapshot job runs at 17:10 WAT on trading days, catches up on a later restart, and can also be triggered by an external cron with `POST /api/cron/snapshot-prices` and the `X-Cron-Secret` header.

### 4. Run the App
```bash
uvicorn backend.main:app --reload --port 8000
```
Open your browser at `http://127.0.0.1:8000`.

---

## ☁️ Deploy to Render

This repository includes a `render.yaml` blueprint:
1. Sign in to [render.com](https://render.com) with GitHub.
2. Click **New +** ➔ **Blueprint** (or **Web Service**).
3. Connect `ngx-analyst` and add your environment variables (`NGN_MARKET_API_KEY`, `GEMINI_API_KEY`, etc.).
4. Click **Deploy**!

---

## 📄 License
MIT. For educational and research purposes only. Not financial advice.
