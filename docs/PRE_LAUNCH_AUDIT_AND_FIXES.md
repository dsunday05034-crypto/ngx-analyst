# Pre-Launch Technical Audit & Remediation Guide
**Project:** NGX Stock Analysis Bot & Portfolio Tracker  
**Target Domain:** `https://analyst.danielsunday.name.ng`  
**Date:** October 2, 2026  
**Auditor:** Senior Infrastructure & Security Review  
**Status:** 🛑 **DO NOT LAUNCH UNTIL BLOCKERS ARE RESOLVED**

---

## 1. Executive Summary & Verdict

### Verdict: DO NOT LAUNCH
The core intelligence features of the application are currently relying on **synthetic pseudo-random price data** for technical indicators, while the email notification system will fail for 100% of public subscribers due to domain verification restrictions. Launching in this state risks severe reputational damage from giving inaccurate financial advice and exposes users to potential cross-contamination if Supabase connectivity drops.

| Severity Level | Count | Action Required |
| :--- | :--- | :--- |
| 🛑 **BLOCKER** | 3 | Immediate remediation required prior to any public traffic. |
| ⚠️ **SERIOUS** | 4 | Fix within the first 7 days post-launch. |
| ℹ️ **MINOR** | 3 | Address during routine maintenance cycles. |

---

## 2. Findings & Concrete Implementation Fixes

---

### Finding B1: Technical Indicators & Charts Run on Fake Random Walk Data
* **Severity:** 🛑 **BLOCKER**
* **Affected File:** `backend/services/ngx_data.py` (Lines 188–224)
* **What Breaks:** All technical indicators (RSI, MACD, Bollinger Bands, Moving Averages) and historical chart curves presented to users are computed using `np.random.normal()` and `np.random.seed(hash(resolved) % 2**32)`. The application never requests historical price data from the NGN Market API. Users are making financial decisions based on synthetic math.
* **Root Cause Code:**
  ```python
  # backend/services/ngx_data.py
  np.random.seed(hash(resolved) % 2**32)
  returns = np.random.normal(0.0006, 0.018, period_days)
  prices = [base_price * 0.82] 
  for r in returns[1:]:
      prices.append(prices[-1] * (1 + r))
  ```

#### Implementation Fix:
Rewrite `get_historical_data()` to query NGN Market API's chart endpoint (`/v1/companies/{symbol}/chart?period=1y`). If the API fails or historical candles are unavailable, fail gracefully or explicitly flag historical data as unavailable rather than generating random walks.

```python
# backend/services/ngx_data.py
async def get_historical_data(self, ticker: str, period_days: int = 200, base_price: Optional[float] = None) -> pd.DataFrame:
    resolved = self._resolve_ticker(ticker)

    # 1. Fetch real historical OHLCV chart from NGN Market API
    if not self.use_mock_data and self.api_key:
        try:
            url = f"{self.base_url}/companies/{resolved}/chart"
            timeout_cfg = httpx.Timeout(6.0, connect=3.0)
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                res = await client.get(url, params={"period": "1y"}, headers=self.headers)
                if res.status_code == 200:
                    body = res.json()
                    candles = body.get("data", [])
                    if isinstance(candles, list) and len(candles) > 10:
                        records = []
                        for c in candles:
                            # Standard NGN Market chart structure: timestamp/date, open, high, low, close, volume
                            records.append({
                                "date": pd.to_datetime(c.get("date") or c.get("timestamp")),
                                "open": float(c.get("open", c.get("close", 0.0))),
                                "high": float(c.get("high", c.get("close", 0.0))),
                                "low": float(c.get("low", c.get("close", 0.0))),
                                "close": float(c.get("close", 0.0)),
                                "volume": float(c.get("volume", 0.0))
                            })
                        df = pd.DataFrame(records).sort_values("date")
                        df.set_index("date", inplace=True)
                        return df.tail(period_days)
        except Exception as e:
            logger.error(f"Failed to fetch live chart candles for {resolved}: {e}")

    # 2. Strict Fallback Handling (No fake numbers)
    # When real historical data is missing, anchor accurately or raise informative error
    raise ValueError(f"Historical market candles unavailable for {resolved}. Technical indicators cannot be reliably generated.")
```

---

### Finding B2: Email Digest Fails for All External Subscribers (Resend Restriction)
* **Severity:** 🛑 **BLOCKER**
* **Affected File:** `backend/services/email_notifier.py` (Lines 41–47) & Render Environment Config
* **What Breaks:** The application sends from `onboarding@resend.dev`. Resend's security policy strictly forbids `onboarding@resend.dev` from sending emails to any recipient other than the single email address registered to your Resend account. Every external user who subscribes to the daily digest receives a `403 Forbidden` failure.
* **Root Cause Code:**
  ```python
  # backend/services/email_notifier.py
  from_email = settings.RESEND_FROM_EMAIL.strip() or "onboarding@resend.dev"
  payload = {
      "from": f"NGX Analyst <{from_email}>",
      "to": [recipient],
      "subject": subject,
      "html": html_content
  }
  ```

#### Implementation Fix:
1. **DNS & Resend Dashboard Setup:**
   * In your Resend Dashboard, click **Add Domain** -> Enter `analyst.danielsunday.name.ng` (or root domain `danielsunday.name.ng`).
   * Add the required **TXT (DKIM/SPF)** and **MX** records in your DNS provider (Cloudflare / Namecheap).
   * Verify domain status changes to **Verified**.
2. **Environment Variable Configuration:**
   * In Render Environment Variables, set:
     ```env
     RESEND_FROM_EMAIL=digest@analyst.danielsunday.name.ng
     ```
3. **Backend Validation:**
   Add a pre-flight check in `_dispatch_email` to ensure `from_email` does not fall back to `onboarding@resend.dev` in production.

---

### Finding B3: Silent Fallback to Shared Local SQLite Exposes Data Cross-Contamination
* **Severity:** 🛑 **BLOCKER**
* **Affected File:** `backend/models/supabase_db.py` (Lines 40–42, 68–70)
* **What Breaks:** If Supabase PostgREST encounters a transient network timeout or service error, the backend silently catches the exception and falls back to a shared SQLite database (`local_db`). Authenticated users will see default local data or data left behind by other sessions.
* **Root Cause Code:**
  ```python
  # backend/models/supabase_db.py
  except Exception as e:
      logger.error(f"Supabase get_portfolio error: {e}")
  return local_db.get_portfolio_items()
  ```

#### Implementation Fix:
Fail closed. Never serve unauthenticated or shared local database records to an authenticated cloud user during an outage.

```python
# backend/models/supabase_db.py
async def get_portfolio_items(self, user_id: Optional[str] = None, user_token: Optional[str] = None) -> List[Dict[str, Any]]:
    if not settings.HAS_SUPABASE or not user_id:
        return []

    url = f"{self.rest_url}/portfolio_items"
    params = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.get(url, params=params, headers=self._headers(user_token))
            if res.status_code == 200:
                return res.json()
            logger.warning(f"Supabase get_portfolio_items error: {res.status_code} {res.text}")
    except Exception as e:
        logger.error(f"Supabase get_portfolio error: {e}")
        raise HTTPException(status_code=503, detail="Cloud portfolio service unreachable. Please retry momentarily.")
        
    return []
```

---

### Finding S1: Insecure CORS Configuration with Credentials
* **Severity:** ⚠️ **SERIOUS**
* **Affected File:** `backend/main.py` (Lines 78–84)
* **What Breaks:** `allow_origins=["*"]` combined with `allow_credentials=True` violates the W3C Fetch specification. Browsers will refuse to expose responses to requests containing cookies or authorization headers.
* **Root Cause Code:**
  ```python
  # backend/main.py
  app.add_middleware(
      CORSMiddleware,
      allow_origins=["*"],
      allow_credentials=True,
      allow_methods=["*"],
      allow_headers=["*"],
  )
  ```

#### Implementation Fix:
Specify exact permitted production and development origins.

```python
# backend/main.py
ALLOWED_ORIGINS = [
    "https://analyst.danielsunday.name.ng",
    "http://localhost:8000",
    "http://127.0.0.1:8000"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Forwarded-For"],
)
```

---

### Finding S2: Uncached Supabase Token Verification (DoS & Rate Limit Risk)
* **Severity:** ⚠️ **SERIOUS**
* **Affected File:** `backend/api/auth.py` (Lines 21–26)
* **What Breaks:** Every single authenticated request to `/api/portfolio/` or `/api/watchlist/` triggers an external synchronous HTTPS call to `https://vobiwfjfzouwsmacoazl.supabase.co/auth/v1/user`. When 30 users are concurrently active, this generates hundreds of outbound calls per minute, leading to high latency and potential rate limiting from Supabase.
* **Root Cause Code:**
  ```python
  # backend/api/auth.py
  async with httpx.AsyncClient(timeout=5.0) as client:
      res = await client.get(url, headers=headers)
  ```

#### Implementation Fix:
Add an in-memory TTL cache (60 seconds) keyed on the SHA-256 hash of the bearer token so that repeated requests from the same user session do not incur network round-trips.

```python
# backend/api/auth.py
import hashlib
import time
from typing import Dict, Any, Optional

_TOKEN_CACHE: Dict[str, Tuple[Dict[str, Any], float]] = {}
_CACHE_TTL_SECONDS = 60.0

async def verify_supabase_token(token: str) -> Optional[Dict[str, Any]]:
    if not settings.HAS_SUPABASE or not token:
        return None

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = time.time()
    
    # Check cache
    if token_hash in _TOKEN_CACHE:
        cached_user, timestamp = _TOKEN_CACHE[token_hash]
        if now - timestamp < _CACHE_TTL_SECONDS:
            return cached_user

    url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user"
    headers = {
        "Authorization": f"Bearer {token}",
        "apikey": settings.SUPABASE_ANON_KEY
    }
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            res = await client.get(url, headers=headers)
            if res.status_code == 200:
                user = res.json()
                user_dict = {
                    "id": user.get("id"),
                    "email": user.get("email"),
                    "user_metadata": user.get("user_metadata", {})
                }
                # Store in cache
                _TOKEN_CACHE[token_hash] = (user_dict, now)
                return user_dict
    except Exception as e:
        logger.warning(f"Error validating Supabase token: {e}")
    return None
```

---

### Finding S3: Resend Rate Limit Crash in Daily Digest Background Worker
* **Severity:** ⚠️ **SERIOUS**
* **Affected File:** `backend/main.py` (Lines 47–55)
* **What Breaks:** The autonomous worker sends emails in a tight sequential loop without delay. Resend's free tier allows a maximum of **2 requests per second**. On subscriber #3, Resend rejects the dispatch with `429 Too Many Requests`.

#### Implementation Fix:
Add an explicit sleep delay between dispatches to adhere strictly to the 2 req/sec rate limit.

```python
# backend/main.py
for sub in subs:
    target = sub.get("email")
    if target:
        try:
            await email_notifier.send_investment_brief(target)
            await supabase_db.update_subscriber_last_sent(target)
            logger.info(f"Autonomous digest sent to {target}")
            # Respect Resend 2 req/sec rate limit
            await asyncio.sleep(0.6)
        except Exception as sub_err:
            logger.error(f"Error sending autonomous digest to {target}: {sub_err}")
```

---

### Finding S4: Digest Fires on Weekends and Re-dispatches on Deploy
* **Severity:** ⚠️ **SERIOUS**
* **Affected File:** `backend/main.py` (Lines 35–42)
* **What Breaks:** 
  1. The worker does not check if the market is open; it dispatches emails on Saturdays and Sundays when NGX is closed.
  2. `_last_automated_digest_date` is an in-memory variable (`None`). If Render redeploys or restarts between 17:00 and 17:59, the digest is sent a second time to all subscribers.

#### Implementation Fix:
Check for trading days (Monday–Friday) and record the last dispatch date in Supabase.

```python
# backend/main.py
lagos_now = datetime.now(timezone(timedelta(hours=1)))
today_str = lagos_now.strftime("%Y-%m-%d")

# 1. Skip Saturday (5) and Sunday (6)
if lagos_now.weekday() >= 5:
    await asyncio.sleep(120)
    continue

# 2. Check trading hour & ensure single execution
if lagos_now.hour == 17 and _last_automated_digest_date != today_str:
    # Check database to ensure no prior dispatch occurred today across restarts
    already_sent = await supabase_db.check_digest_dispatched_today(today_str)
    if not already_sent:
        _last_automated_digest_date = today_str
        await supabase_db.record_digest_dispatch(today_str)
        # Proceed with dispatch...
```

---

### Finding M1: Client IP Spoofing on Guest Rate Limiter
* **Severity:** ℹ️ **MINOR**
* **Affected File:** `backend/services/rate_limiter.py` (Lines 31–36)
* **What Breaks:** `rate_limiter.py` blindly accepts client-supplied `X-Forwarded-For` headers. A user can pass `X-Forwarded-For: 10.0.0.X` with varying values to bypass the 3-stock daily limit.
* **Implementation Fix:** On Render behind Cloudflare, trust `CF-Connecting-IP` first, then Render's forwarded header, or enforce single-token validation.

---

### Finding M2: Unconstrained Date & Notes Fields in Portfolio Creation
* **Severity:** ℹ️ **MINOR**
* **Affected File:** `backend/api/routes/portfolio.py` (Lines 23–24)
* **What Breaks:** `buy_date` and `notes` accept arbitrarily long strings.
* **Implementation Fix:**
  ```python
  class PortfolioItemCreate(BaseModel):
      ticker: str = Field(..., max_length=15, example="MTN")
      shares: float = Field(..., gt=0, lt=1e9, example=500)
      buy_price: float = Field(..., gt=0, lt=1e7, example=820.0)
      buy_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$", example="2026-08-15")
      notes: Optional[str] = Field(default="", max_length=300, example="Long-term hold via Bamboo")
  ```

---

## 3. Missing Evidence Checklist

Before public launch, provide or verify:
1. **Supabase Row-Level Security (RLS) Policies:**
   Execute in Supabase SQL Editor:
   ```sql
   ALTER TABLE portfolio_items ENABLE ROW LEVEL SECURITY;
   CREATE POLICY "Users can only view their own holdings"
   ON portfolio_items FOR SELECT USING (auth.uid() = user_id);

   CREATE POLICY "Users can only modify their own holdings"
   ON portfolio_items FOR ALL USING (auth.uid() = user_id);
   ```
2. **Render Spin-Down Confirmation:**
   Verify `cron-job.org` HTTP 200 logs to confirm zero cold-start occurrences over 48 consecutive hours.

---

## 4. Pre-Launch Verification Checklist

| # | Action | Expected Result | Pass/Fail |
| :--- | :--- | :--- | :--- |
| 1 | Send email via `email_notifier.send_investment_brief('external@gmail.com')` | Returns HTTP 200 from Resend API (requires verified domain) | [ ] |
| 2 | Query `https://<supabase-url>/rest/v1/portfolio_items` with only `anon_key` | Returns `[]` (empty); does not leak other users' items | [ ] |
| 3 | User B attempts `DELETE /api/portfolio/{user_a_item_id}` | Returns HTTP 404 or 403 Forbidden | [ ] |
| 4 | Offline Supabase simulation (invalid URL) | UI displays clean 503 error; does not load SQLite guest data | [ ] |
| 5 | Verify `/stock/DANGCEM` chart data against actual NGX history | Candlesticks match genuine market close history | [ ] |
| 6 | Guest user analyzes 4 distinct tickers | 4th stock displays "Free Daily Limit Reached (3/3)" | [ ] |
| 7 | Guest user refreshes stock #1 5 times | Counter remains at 1 of 3 used; refresh is free | [ ] |
| 8 | Trigger digest worker at 17:00 on Saturday | Logs: "Weekend detected, market closed. Dispatch skipped." | [ ] |
| 9 | Submit `POST /api/portfolio/` with `shares: -50` | Returns HTTP 422 Unprocessable Entity | [ ] |
| 10 | Inspect browser DevTools Console on live custom domain | Zero Mixed Content, CORS, or SSL warnings | [ ] |
