from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
import asyncio
import os
import logging
from .api.routes import stocks, analysis, portfolio, watchlist, email
from .config import settings
from .services.opportunity_scanner import opportunity_scanner
from .services.email_notifier import email_notifier
from .models.supabase_db import supabase_db

logger = logging.getLogger(__name__)

# In-memory flag to ensure only 1 automated daily digest dispatch per day
_last_automated_digest_date = None

async def _autonomous_daily_digest_worker():
    """
    Autonomous background worker running 24/7 inside the app.
    Because the 10-minute cron keep-alive pings /healthz continuously, the server never sleeps.
    Every 2 minutes, this worker checks if it is 5:00 PM Lagos Time (after NGX close at 2:30 PM),
    and automatically dispatches the daily AI investment digest to all active subscribers.
    """
    global _last_automated_digest_date
    logger.info("Autonomous daily digest scheduler started (Target: 17:00 WAT / Africa/Lagos).")
    
    while True:
        try:
            # Nigeria is UTC+1 (WAT)
            lagos_now = datetime.now(timezone(timedelta(hours=1)))
            today_str = lagos_now.strftime("%Y-%m-%d")
            
            # Fire once daily at 17:00 WAT (5:00 PM) on trading days
            if lagos_now.hour == 17 and _last_automated_digest_date != today_str:
                logger.info(f"Target hour reached ({lagos_now.strftime('%H:%M')} WAT). Triggering automated daily digest dispatch for {today_str}...")
                _last_automated_digest_date = today_str
                
                # Fetch subscribers
                subs = await supabase_db.get_subscribers()
                if subs:
                    logger.info(f"Dispatching daily digest to {len(subs)} subscribers...")
                    for sub in subs:
                        target = sub.get("email")
                        if target:
                            try:
                                await email_notifier.send_investment_brief(target)
                                await supabase_db.update_subscriber_last_sent(target)
                                logger.info(f"Autonomous digest sent to {target}")
                            except Exception as sub_err:
                                logger.error(f"Error sending autonomous digest to {target}: {sub_err}")
                else:
                    logger.info("No subscribers registered for daily digest.")
                    
        except Exception as loop_err:
            logger.error(f"Error in autonomous digest loop: {loop_err}")
            
        # Check every 120 seconds
        await asyncio.sleep(120)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start the autonomous background worker on server startup
    worker_task = asyncio.create_task(_autonomous_daily_digest_worker())
    yield
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass

app = FastAPI(title="NGX Stock Analysis Bot", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure directories exist
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
static_dir = os.path.join(base_dir, "frontend", "static")
templates_dir = os.path.join(base_dir, "frontend", "templates")

os.makedirs(static_dir, exist_ok=True)
os.makedirs(templates_dir, exist_ok=True)

app.mount("/static", StaticFiles(directory=static_dir), name="static")
templates = Jinja2Templates(directory=templates_dir)

# Register Supabase keys globally in Jinja2
templates.env.globals["supabase_url"] = settings.SUPABASE_URL
templates.env.globals["supabase_anon_key"] = settings.SUPABASE_ANON_KEY

# Healthcheck for Render & Cloudflare monitors
@app.get("/healthz")
@app.head("/healthz")
async def health_check():
    return {"status": "ok"}

# Routers
app.include_router(stocks.router, prefix="/api/stocks", tags=["stocks"])
app.include_router(analysis.router, prefix="/api/analyze", tags=["analysis"])
app.include_router(portfolio.router, prefix="/api/portfolio", tags=["portfolio"])
app.include_router(watchlist.router, prefix="/api/watchlist", tags=["watchlist"])
app.include_router(email.router, prefix="/api/email", tags=["email"])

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
