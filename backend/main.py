from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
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

async def run_periodic_market_scanner():
    """Background autonomous scanner running 24/7 in the cloud."""
    # Initial delay on startup
    await asyncio.sleep(60)
    while True:
        try:
            # Run scan every 4 hours
            logger.info("Running 24/7 background autonomous NGX market scanner...")
            radar = await opportunity_scanner.scan_market_for_opportunities()
            subs = await supabase_db.get_subscribers()
            for sub in subs:
                email_addr = sub.get("email")
                if email_addr:
                    await email_notifier.send_opportunity_radar_alert(email_addr)
                    await supabase_db.update_subscriber_last_sent(email_addr)
        except Exception as e:
            logger.warning(f"Background scanner cycle error: {e}")
        # Wait 4 hours between automated market cycles
        await asyncio.sleep(4 * 3600)

@asynccontextmanager
async def lifespan(app: FastAPI):
    bg_task = asyncio.create_task(run_periodic_market_scanner())
    yield
    bg_task.cancel()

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

# Routers
app.include_router(stocks.router, prefix="/api/stocks", tags=["stocks"])
app.include_router(analysis.router, prefix="/api/analyze", tags=["analysis"])
app.include_router(portfolio.router, prefix="/api/portfolio", tags=["portfolio"])
app.include_router(watchlist.router, prefix="/api/watchlist", tags=["watchlist"])
app.include_router(email.router, prefix="/api/email", tags=["email"])

# Web UI Routes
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
async def compare_page(request: Request, tickers: str = "MTN,DANGCEM"):
    return templates.TemplateResponse("compare.html", {"request": request, "tickers": tickers})

@app.get("/portfolio")
async def portfolio_page(request: Request):
    return templates.TemplateResponse("portfolio.html", {"request": request})

@app.get("/watchlist")
async def watchlist_page(request: Request):
    return templates.TemplateResponse("watchlist.html", {"request": request})
