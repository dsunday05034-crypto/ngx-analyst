from fastapi import FastAPI, Request, Response, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from typing import Optional
import asyncio
import os
import hmac
import hashlib
import html
import logging
from .api.routes import stocks, analysis, portfolio, watchlist, email, planner, account
from .config import settings
from .services.opportunity_scanner import opportunity_scanner
from .services.email_notifier import email_notifier
from .services.price_history import record_daily_price_snapshot
from .models.supabase_db import supabase_db

logger = logging.getLogger(__name__)

# Nigeria is UTC+1 (WAT)
WAT = timezone(timedelta(hours=1))

async def _dispatch_daily_digest_batch(trigger_source: str = "autonomous_worker"):
    """
    Dispatches the daily AI closing digest to subscribers safely:
    - Skips weekends (Saturday/Sunday).
    - Checks per-subscriber last_sent_date for idempotency across container restarts.
    - Enforces 0.6s rate-limit delay to respect Resend 2 req/sec limit.
    - Limits total sends to 85/day to stay safely under Resend free plan cap (100/day).
    """
    lagos_now = datetime.now(WAT)
    today_str = lagos_now.strftime("%Y-%m-%d")

    if lagos_now.weekday() >= 5:
        logger.info(f"[{trigger_source}] Weekend detected (Day {lagos_now.weekday()}). NGX market is closed. Skipping digest.")
        return {"status": "skipped", "reason": "market_closed_weekend"}

    # Purge any accounts whose 30-day grace period has elapsed
    try:
        purged = await supabase_db.purge_expired_accounts()
        if purged > 0:
            logger.info(f"[{trigger_source}] Purged {purged} expired deleted accounts.")
    except Exception as purge_err:
        logger.warning(f"[{trigger_source}] Expired account purge check note: {purge_err}")

    subs = await supabase_db.get_subscribers()
    if not subs:
        logger.info(f"[{trigger_source}] No active subscribers found.")
        return {"status": "no_subscribers", "sent": 0}

    logger.info(f"[{trigger_source}] Initiating daily digest dispatch for {today_str} to up to {len(subs)} subscribers...")
    sent_count = 0
    max_daily_quota = 85  # Safety buffer under Resend 100/day limit

    for sub in subs:
        if sent_count >= max_daily_quota:
            logger.warning(f"[{trigger_source}] Reached daily sending cap ({max_daily_quota}). Halting dispatch.")
            break

        target = sub.get("email")
        last_date = sub.get("last_sent_date")

        if not target:
            continue

        # Idempotency check per subscriber
        if last_date == today_str:
            continue

        try:
            res = await email_notifier.send_investment_brief(target)
            if res.get("success"):
                await supabase_db.update_subscriber_last_sent(target, date_str=today_str)
                sent_count += 1
                logger.info(f"[{trigger_source}] Digest sent to {target} ({sent_count}/{len(subs)})")
        except Exception as e:
            logger.error(f"[{trigger_source}] Failed dispatch to {target}: {e}")
        finally:
            # Enforce delay on both success and failure to respect Resend 2/sec rate limit
            await asyncio.sleep(0.6)

    return {"status": "completed", "sent": sent_count, "date": today_str}

async def _autonomous_daily_digest_worker():
    """
    Autonomous background worker running 24/7.
    Checks time every 2 minutes. When 17:00 WAT on a trading day arrives, triggers dispatch.
    """
    logger.info("Autonomous daily digest scheduler active (Target: 17:00 WAT, Monday - Friday).")
    _last_run_date = None

    while True:
        try:
            lagos_now = datetime.now(WAT)
            today_str = lagos_now.strftime("%Y-%m-%d")

            # Fire at 17:00 WAT (5:00 PM) on trading days
            if lagos_now.hour == 17 and lagos_now.weekday() < 5 and _last_run_date != today_str:
                _last_run_date = today_str
                await _dispatch_daily_digest_batch(trigger_source="scheduler")
        except Exception as err:
            logger.error(f"Error in autonomous digest loop: {err}")

        await asyncio.sleep(120)

async def _autonomous_price_snapshot_worker():
    """
    Records one daily close snapshot after the NGX session closes.

    Runs at/after 17:10 WAT on trading days and also catches up immediately if
    the process starts later in the evening. Idempotent upserts make reruns safe.
    """
    logger.info("Autonomous price snapshot scheduler active (Target: 17:10 WAT, Monday - Friday).")
    _last_run_date = None

    while True:
        try:
            lagos_now = datetime.now(WAT)
            today_str = lagos_now.strftime("%Y-%m-%d")
            after_close = lagos_now.hour > 17 or (lagos_now.hour == 17 and lagos_now.minute >= 10)

            if lagos_now.weekday() < 5 and after_close and _last_run_date != today_str:
                _last_run_date = today_str
                await record_daily_price_snapshot(trigger_source="scheduler")
        except Exception as err:
            logger.error(f"Error in autonomous price snapshot loop: {err}")

        await asyncio.sleep(120)

@asynccontextmanager
async def lifespan(app: FastAPI):
    digest_task = asyncio.create_task(_autonomous_daily_digest_worker())
    snapshot_task = asyncio.create_task(_autonomous_price_snapshot_worker())
    yield
    for task in (digest_task, snapshot_task):
        task.cancel()
    for task in (digest_task, snapshot_task):
        try:
            await task
        except asyncio.CancelledError:
            pass

app = FastAPI(title="NGX Stock Analysis Bot", lifespan=lifespan)

# Standard Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# Strict CORS Whitelist
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Forwarded-For", "X-Cron-Secret"],
)

base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
static_dir = os.path.join(base_dir, "frontend", "static")
templates_dir = os.path.join(base_dir, "frontend", "templates")

os.makedirs(static_dir, exist_ok=True)
os.makedirs(templates_dir, exist_ok=True)

app.mount("/static", StaticFiles(directory=static_dir), name="static")
templates = Jinja2Templates(directory=templates_dir)

templates.env.globals["supabase_url"] = settings.SUPABASE_URL
templates.env.globals["supabase_anon_key"] = settings.SUPABASE_ANON_KEY
templates.env.globals["support_email"] = settings.SUPPORT_EMAIL
templates.env.globals["turnstile_site_key"] = settings.TURNSTILE_SITE_KEY

# Healthcheck & DB Keep-Alive
@app.get("/healthz")
@app.head("/healthz")
async def health_check():
    db_ok = await supabase_db.ping()
    return {"status": "ok", "database": "connected" if db_ok else "unreachable"}

# External Cron Trigger for 100% Reliable Digest Dispatching (e.g. via cron-job.org)
@app.post("/api/cron/dispatch-digest")
@app.get("/api/cron/dispatch-digest")
async def trigger_cron_digest(request: Request, secret: Optional[str] = Query(None)):
    auth_secret = secret or request.headers.get("X-Cron-Secret") or request.headers.get("X-Cron-Key")
    if not settings.CRON_SECRET or not auth_secret or not hmac.compare_digest(auth_secret, settings.CRON_SECRET):
        raise HTTPException(status_code=403, detail="Unauthorized cron trigger")

    # Run dispatch in background task so cron-job.org receives an immediate 200 OK (<50ms)
    # and never times out or disables the job
    asyncio.create_task(_dispatch_daily_digest_batch(trigger_source="external_cron_endpoint"))
    return {"status": "accepted", "message": "Daily digest dispatch initiated in background"}

# External Cron Trigger for the daily price-history snapshot (no emails sent)
@app.post("/api/cron/snapshot-prices")
@app.get("/api/cron/snapshot-prices")
async def trigger_cron_price_snapshot(request: Request, secret: Optional[str] = Query(None)):
    auth_secret = secret or request.headers.get("X-Cron-Secret") or request.headers.get("X-Cron-Key")
    if not settings.CRON_SECRET or not auth_secret or not hmac.compare_digest(auth_secret, settings.CRON_SECRET):
        raise HTTPException(status_code=403, detail="Unauthorized cron trigger")

    asyncio.create_task(record_daily_price_snapshot(trigger_source="external_cron_endpoint"))
    return {"status": "accepted", "message": "Daily price snapshot initiated in background"}

# 1-Click Unsubscribe Endpoint
@app.get("/unsubscribe", response_class=HTMLResponse)
async def unsubscribe_page(email: str = Query(...), token: Optional[str] = Query(None)):
    clean_email = email.strip().lower()

    # Verify required HMAC token
    expected_token = hmac.new(
        settings.SECRET_KEY.encode(),
        clean_email.encode(),
        hashlib.sha256
    ).hexdigest()[:16]

    if not token or not hmac.compare_digest(token.strip(), expected_token):
        raise HTTPException(status_code=403, detail="Invalid or missing unsubscribe token")

    await supabase_db.unsubscribe(clean_email)
    safe_email = html.escape(clean_email)

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Unsubscribed | NGX Analyst</title>
        <link rel="stylesheet" href="/static/css/custom.css">
    </head>
    <body style="margin:0;min-height:100vh;background:#0c1611;color:#ffffff;display:flex;align-items:center;justify-content:center;padding:16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        <div style="max-width:420px;width:100%;background:#0f172a;border:1px solid #1e293b;border-radius:16px;padding:32px;text-align:center;box-shadow:0 25px 50px -12px rgba(0,0,0,0.5);">
            <div style="width:56px;height:56px;border-radius:9999px;background:#022c22;border:1px solid rgba(4,120,87,0.6);display:flex;align-items:center;justify-content:center;margin:0 auto 16px;font-size:24px;">
                🛡️
            </div>
            <h1 style="font-size:20px;font-weight:700;margin:0 0 8px;">Unsubscribed Successfully</h1>
            <p style="font-size:14px;color:#94a3b8;line-height:1.5;margin:0 0 24px;">
                <strong style="color:#f8fafc;">{safe_email}</strong> has been removed from all automated daily market digests and opportunity radar emails.
            </p>
            <a href="/" style="display:inline-block;padding:10px 20px;background:#059669;color:#ffffff;font-weight:700;font-size:12px;border-radius:12px;text-decoration:none;">
                Return to Homepage
            </a>
        </div>
    </body>
    </html>
    """

# Routers
app.include_router(stocks.router, prefix="/api/stocks", tags=["stocks"])
app.include_router(analysis.router, prefix="/api/analyze", tags=["analysis"])
app.include_router(portfolio.router, prefix="/api/portfolio", tags=["portfolio"])
app.include_router(watchlist.router, prefix="/api/watchlist", tags=["watchlist"])
app.include_router(email.router, prefix="/api/email", tags=["email"])
app.include_router(planner.router, prefix="/api/planner", tags=["planner"])
app.include_router(account.router, prefix="/api/account", tags=["account"])

# Web UI Routes
@app.head("/")
async def head_root():
    return Response(status_code=200)

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(os.path.join(static_dir, "favicon.ico"))

@app.get("/")
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/stock/{ticker}")
async def stock_page(request: Request, ticker: str):
    return templates.TemplateResponse("analysis.html", {"request": request, "ticker": ticker.upper()})

@app.get("/compare")
async def compare_page(request: Request, tickers: str = ""):
    return templates.TemplateResponse("compare.html", {"request": request, "tickers": tickers})

@app.get("/portfolio")
async def portfolio_page(request: Request):
    return templates.TemplateResponse("portfolio.html", {"request": request})

@app.get("/watchlist")
async def watchlist_page(request: Request):
    return templates.TemplateResponse("watchlist.html", {"request": request})

@app.get("/planner")
async def planner_page(request: Request):
    return templates.TemplateResponse("planner.html", {"request": request})
