from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.templating import Jinja2Templates
from typing import List, Dict, Any, Union
import asyncio
import logging
from ...services.ngx_data import NGXDataService
from ...services.technical import TechnicalAnalyzer
from ...services.fundamental import FundamentalAnalyzer
from ...services.ai_analyst import AIAnalyst
from ...services.dip_safety import DipSafetyAnalyzer
from ...config import settings
from ..auth import get_current_user_required
import os

logger = logging.getLogger(__name__)

router = APIRouter()
data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
tech_analyzer = TechnicalAnalyzer()
fund_analyzer = FundamentalAnalyzer()
ai_analyst = AIAnalyst()

base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
templates_dir = os.path.join(base_dir, "frontend", "templates")
templates = Jinja2Templates(directory=templates_dir)

@router.get("/search")
async def search_stocks(request: Request, q: str = Query("", min_length=0)):
    if not q:
        results = []
    else:
        results = await data_service.search_stocks(q)
    
    # If it's an HTMX request, return HTML partial
    if "hx-request" in request.headers:
        return templates.TemplateResponse("partials/search_results.html", {"request": request, "results": results})
    
    # Otherwise return JSON
    return results

@router.get("/market/overview")
async def get_market_overview() -> Dict[str, Any]:
    return await data_service.get_market_overview()

@router.get("/compare/data")
async def compare_stocks(request: Request, tickers: str = Query("MTN,DANGCEM")) -> Dict[str, Any]:
    await get_current_user_required(request)
    ticker_list = [t.strip().upper() for t in tickers.split(",") if t.strip()][:4]

    async def fetch_stock_item(t: str):
        try:
            info = await data_service.get_company_info(t)
            price = await data_service.get_stock_price(t)
            if not info or not price:
                return None
            current_p = float(price.get("price", 100.0))
            try:
                hist = await data_service.get_historical_data(t, base_price=current_p)
                tech = tech_analyzer.get_full_analysis(hist)
            except Exception:
                tech = {"score": 50, "rsi": {"value": 50, "signal": "neutral"}}
            fund = fund_analyzer.analyze(info)

            # 1. Golden Rule Dip & Range Context Evaluation FIRST
            dip_safety = DipSafetyAnalyzer.evaluate(info, price, tech, fund)

            # 2. AI Composite Verdict (passing company info and dip safety)
            ai = ai_analyst._get_mock_analysis(t, price, tech, fund, company_info=info, dip_safety=dip_safety)

            # 3. Reconcile with Central Recommendation Engine
            from .analysis import reconcile_recommendation
            ai_reconciled = reconcile_recommendation(ai, dip_safety, info, price)
            verdict = ai_reconciled.get("verdict", "HOLD")
            confidence = ai_reconciled.get("confidence", 60)

            # 4. Determine Investment Horizon
            div_yield = float(info.get("dividend_yield", 0.0) or 0.0)
            pe_val = float(info.get("pe_ratio", 0.0) or 0.0)
            fund_score = float(fund.get("score", 50))
            tech_score = float(tech.get("score", 50))
            rsi_val = float(tech.get("rsi", {}).get("value", 50))
            timing_stance = dip_safety.get("timing_stance", "NEUTRAL")

            if "KNIFE" in verdict or timing_stance == "AVOID_KNIFE" or verdict == "SELL":
                horizon_type = "EXIT"
                horizon_badge = "⚠️ Capital Preservation"
                horizon_term = "Avoid / Trim"
                horizon_strategy = "Elevated downside or falling knife risk. Preserve capital; do not average down on Bamboo."
            elif div_yield >= 5.0 or (fund_score >= 65 and 0 < pe_val <= 18):
                horizon_type = "LONG_TERM"
                horizon_badge = "🏛️ Long-Term Core"
                horizon_term = "1 - 3+ Years"
                horizon_strategy = "Core wealth compounder. Best suited for multi-year holding and reinvesting cash dividends on Bamboo."
            elif timing_stance == "MOMENTUM_RUN" or tech_score >= 65 or rsi_val >= 55 or abs(float(price.get("change", 0))) >= 1.5:
                horizon_type = "SHORT_TERM"
                horizon_badge = "⚡ Tactical Momentum"
                horizon_term = "2 - 8 Weeks"
                horizon_strategy = "Tactical momentum expansion. Ride trend with disciplined trailing stops on Bamboo."
            else:
                horizon_type = "HOLD"
                horizon_badge = "⏳ Defensive Hold"
                horizon_term = "Medium-Term Hold"
                horizon_strategy = "Consolidation channel. Keep current shares for dividend payouts; wait for pullbacks before adding."

            # 5. Today's Action Summary based on Reconciled Verdict
            if verdict == "BUY (DIP ENTRY)":
                verdict_action = "Prime quality dip. Attractive entry window for compounding on Bamboo."
            elif verdict == "ACCUMULATE":
                verdict_action = "Consolidating in value zone. Accumulate in staged limit orders on Bamboo."
            elif verdict == "BUY":
                if timing_stance == "MOMENTUM_RUN":
                    verdict_action = "Bullish momentum rally. Ride trend with trailing stops on Bamboo."
                else:
                    verdict_action = "Attractive entry today. Safe to accumulate shares on Bamboo."
            elif verdict == "HOLD / WATCHLIST":
                verdict_action = "Extended near 52W high/resistance. Add to watchlist; wait for pullback to support."
            elif "KNIFE" in verdict or verdict == "SELL":
                verdict_action = "High falling knife or valuation risk. Preserve capital, stay on sidelines."
            else:
                verdict_action = "Hold existing shares for dividends. Wait for a dip before adding fresh cash."

            return {
                "ticker": info.get("ticker", t),
                "name": info.get("name", t),
                "sector": info.get("sector", "Unknown"),
                "price": price.get("price", 0),
                "change": price.get("change", 0),
                "market_cap": info.get("market_cap", 0),
                "pe_ratio": info.get("pe_ratio", 0),
                "dividend_yield": info.get("dividend_yield", 0),
                "tech_score": tech.get("score", 50),
                "rsi": tech.get("rsi", {}).get("value", 50),
                "fund_score": fund.get("score", 50),
                "verdict": verdict,
                "confidence": confidence,
                "verdict_action": verdict_action,
                "horizon_type": horizon_type,
                "horizon_badge": horizon_badge,
                "horizon_term": horizon_term,
                "horizon_strategy": horizon_strategy,
                "dip_safety": dip_safety,
                "dip_badge": dip_safety.get("badge", "Neutral"),
                "dip_action": dip_safety.get("action_plan", "")
            }
        except Exception as e:
            logger.warning(f"Error fetching comparison stock {t}: {e}")
            return None

    tasks = [fetch_stock_item(t) for t in ticker_list]
    fetched = await asyncio.gather(*tasks)
    results = [item for item in fetched if item is not None]

    # Compute quick head-to-head leaders
    summary = {}
    if len(results) >= 2:
        top_fund = max(results, key=lambda s: float(s.get("fund_score", 0)))
        top_yield = max(results, key=lambda s: float(s.get("dividend_yield", 0)))
        top_tech = max(results, key=lambda s: float(s.get("tech_score", 0)))
        summary = {
            "top_fundamental": {"ticker": top_fund["ticker"], "score": top_fund["fund_score"]},
            "top_dividend": {"ticker": top_yield["ticker"], "yield": top_yield["dividend_yield"]},
            "top_momentum": {"ticker": top_tech["ticker"], "score": top_tech["tech_score"]}
        }

    return {"comparison": results, "summary": summary}

@router.get("/targets-advisor/{ticker}")
async def get_targets_advisor(ticker: str) -> Dict[str, Any]:
    """
    Calculates realistic target (resistance) and dip (support) alert suggestions
    based on real market findings: live quote, 52-week channel, Bollinger Bands, and moving averages.
    """
    ticker = ticker.strip().upper()
    price_info = await data_service.get_stock_price(ticker)
    if not price_info or not price_info.get("price"):
        raise HTTPException(status_code=404, detail=f"Stock data not found for {ticker}")

    current_price = float(price_info.get("price", 0))
    info = await data_service.get_company_info(ticker) or {}

    # Extract technical indicators from historical OHLCV
    try:
        hist = await data_service.get_historical_data(ticker)
        tech = tech_analyzer.get_full_analysis(hist)
    except Exception:
        tech = {}

    bb = tech.get("bollinger_bands", {})
    bb_upper = bb.get("upper")
    bb_lower = bb.get("lower")
    ma = tech.get("moving_averages", {})
    sma50 = ma.get("sma50")

    # 1. Target Alert (Resistance / Profit-Taking / Breakout level)
    # Check if Upper Bollinger Band is within a realistic 4% to 28% upside band
    if bb_upper and (current_price * 1.04 <= bb_upper <= current_price * 1.28):
        target_price = round(bb_upper, 2)
        target_pct = round(((target_price - current_price) / current_price) * 100, 1)
        target_reason = f"Upper Bollinger volatility resistance band (+{target_pct}%)"
    else:
        target_price = round(current_price * 1.15, 2)
        target_pct = 15.0
        target_reason = "Standard +15.0% medium-term fair value resistance channel"

    # 2. Dip Alert (Support / Key Value Entry level)
    # Check if Lower Bollinger Band is within 4% to 22% downside support
    if bb_lower and (current_price * 0.78 <= bb_lower <= current_price * 0.96):
        dip_price = round(bb_lower, 2)
        dip_pct = round(((dip_price - current_price) / current_price) * 100, 1)
        dip_reason = f"Lower Bollinger band technical support level ({dip_pct}%)"
    elif sma50 and (current_price * 0.82 <= sma50 <= current_price * 0.97):
        dip_price = round(sma50, 2)
        dip_pct = round(((dip_price - current_price) / current_price) * 100, 1)
        dip_reason = f"50-day moving average institutional support line ({dip_pct}%)"
    else:
        dip_price = round(current_price * 0.915, 2)
        dip_pct = -8.5
        dip_reason = "Standard -8.5% pullback & value accumulation support level"

    eps_val = float(info.get("eps", 0) or 0)
    if eps_val < 0:
        dip_reason = f"⚠️ Stop-loss defense level (Negative EPS ₦{eps_val:.2f} — Avoid averaging down)"

    return {
        "ticker": ticker,
        "name": info.get("name", ticker),
        "current_price": current_price,
        "change": price_info.get("change", 0),
        "target_alert": {
            "price": target_price,
            "percent": target_pct,
            "reason": target_reason,
            "type": "resistance"
        },
        "dip_alert": {
            "price": dip_price,
            "percent": dip_pct,
            "reason": dip_reason,
            "type": "support"
        }
    }

@router.get("/{ticker}")
async def get_stock(ticker: str) -> Dict[str, Any]:
    stock = await data_service.get_stock_price(ticker)
    if not stock:
        raise HTTPException(status_code=404, detail="Stock not found")
    return stock
