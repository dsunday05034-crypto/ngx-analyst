from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional
import numpy as np
from ...services.ngx_data import NGXDataService
from ...services.technical import TechnicalAnalyzer
from ...services.fundamental import FundamentalAnalyzer
from ...services.ai_analyst import AIAnalyst
from ...services.dip_safety import DipSafetyAnalyzer
from ...services.rate_limiter import guest_rate_limiter
from ...config import settings
from ..auth import get_current_user_optional

router = APIRouter()
data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
tech_analyzer = TechnicalAnalyzer()
fund_analyzer = FundamentalAnalyzer()
ai_analyst = AIAnalyst()

def reconcile_recommendation(
    ai_verdict: Dict[str, Any],
    dip_safety: Optional[Dict[str, Any]],
    company_info: Dict[str, Any],
    price_info: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Reconciles valuation thesis with execution timing & range context to prevent contradictory advice.
    Ensures the headline verdict, conviction score, and action plan speak with a single unified voice.
    """
    if not dip_safety or ai_verdict.get("limit_reached"):
        return ai_verdict

    timing_stance = dip_safety.get("timing_stance", "NEUTRAL")
    ai_verdict["timing_stance"] = timing_stance
    raw_verdict = str(ai_verdict.get("verdict", "HOLD")).upper()
    confidence = float(ai_verdict.get("confidence", 60) or 60)
    discount_pct = dip_safety.get("discount_from_high_pct", 0)
    high_52w = dip_safety.get("52_week_high", price_info.get("price", 0))

    # 1. Falling Knife Protection: Never issue a BUY or ACCUMULATE
    if timing_stance == "AVOID_KNIFE" or dip_safety.get("status") == "FALLING_KNIFE":
        ai_verdict["verdict"] = "AVOID / KNIFE"
        ai_verdict["confidence"] = max(82.0, confidence)
        ai_verdict["reasoning"] = (
            f"CRITICAL WARNING: Despite any optical valuation discounts, {company_info.get('name', 'this stock')} exhibits "
            "severe falling knife risk. The Golden Rule mandates capital preservation: avoid averaging down or buying until "
            "audited financial reports confirm that corporate earnings have genuinely stabilized."
        )
        return ai_verdict

    # 2. Extended at Resistance / 52W High: Demote any BUY to HOLD / WATCHLIST
    if timing_stance == "WAIT_PULLBACK":
        if "BUY" in raw_verdict or "ACCUMULATE" in raw_verdict:
            ai_verdict["verdict"] = "HOLD / WATCHLIST"
            ai_verdict["confidence"] = min(70.0, max(60.0, confidence - 15.0))
            ai_verdict["reasoning"] = (
                f"While {company_info.get('name', 'the company')} maintains solid fundamental credentials, the stock is currently "
                f"trading near overhead resistance / 52-week highs (₦{high_52w:.2f}). Entering at current levels carries an unfavorable "
                "risk-to-reward ratio. Add to your Watchlist and wait for a natural dip toward support before deploying fresh capital on Bamboo."
            )
        return ai_verdict

    # 3. Value Consolidation (e.g. UBA sideways at ₦44.50, +0.00%, ~19% off peak):
    if timing_stance == "ACCUMULATE_TRANCHES":
        if "BUY" in raw_verdict or raw_verdict in ["ACCUMULATE", "HOLD"]:
            ai_verdict["verdict"] = "ACCUMULATE"
            ai_verdict["confidence"] = min(80.0, max(72.0, confidence))
            if "staged" not in ai_verdict.get("reasoning", "").lower() and "accumulate" not in ai_verdict.get("reasoning", "").lower():
                ai_verdict["reasoning"] += (
                    f" Currently consolidating {discount_pct:.1f}% below its 52-week high, the stock offers a high-probability "
                    "accumulation window. Rather than executing unhedged market orders, investors should scale into positions in staged tranches near support on Bamboo."
                )
        return ai_verdict

    # 4. Active Quality Dip: Confirm with BUY (DIP ENTRY)
    if timing_stance == "BUY_DIP":
        if "BUY" in raw_verdict or raw_verdict == "ACCUMULATE":
            ai_verdict["verdict"] = "BUY (DIP ENTRY)"
            ai_verdict["confidence"] = max(80.0, min(92.0, confidence))
        return ai_verdict

    # 5. Bullish Momentum Expansion: Confirm BUY and sanitize any dip references
    if timing_stance == "MOMENTUM_RUN":
        if "BUY" in raw_verdict or raw_verdict == "ACCUMULATE":
            ai_verdict["verdict"] = "BUY"
            ai_verdict["confidence"] = max(80.0, min(92.0, confidence))
            reasoning_lower = ai_verdict.get("reasoning", "").lower()
            if "quality dip" in reasoning_lower or "price softness" in reasoning_lower or "pullback" in reasoning_lower:
                change_val = float(price_info.get("change", 0) or 0)
                ai_verdict["reasoning"] = (
                    f"{company_info.get('name', 'This company')} is experiencing bullish momentum expansion on the NGX ({change_val:+.2f}% 24h change). "
                    f"With strong upward velocity and sitting {discount_pct:.1f}% below its 52-week peak, the stock is breaking higher. "
                    "Momentum buyers can participate with tight trailing stops on Bamboo, while long-term holders should maintain existing positions for continued appreciation."
                )
        return ai_verdict

    return ai_verdict

@router.get("/{ticker}")
async def analyze_stock(ticker: str, request: Request) -> Dict[str, Any]:
    ticker_clean = ticker.strip().upper()

    # 1. Get fundamental info
    company_info = await data_service.get_company_info(ticker_clean)
    if not company_info:
        raise HTTPException(status_code=404, detail="Stock not found")
        
    price_info = await data_service.get_stock_price(ticker_clean)
    
    # 2. Get historical data
    try:
        hist_data = await data_service.get_historical_data(ticker_clean)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
        
    # 3. Perform Technical Analysis
    tech_analysis = tech_analyzer.get_full_analysis(hist_data)
    
    # 4. Perform Fundamental Analysis
    fund_analysis = fund_analyzer.analyze(company_info)
    
    # 5. Evaluate Dip Safety & Falling Knife Detection (Golden Rule & Range Context)
    dip_safety = DipSafetyAnalyzer.evaluate(company_info, price_info, tech_analysis, fund_analysis)

    # 6. Check User Authentication & Guest Daily Quota
    user = await get_current_user_optional(request)

    if user:
        # Authenticated member: Unlimited AI access
        ai_verdict = await ai_analyst.analyze_stock(ticker_clean, price_info, tech_analysis, fund_analysis, company_info, dip_safety=dip_safety)
        ai_verdict = reconcile_recommendation(ai_verdict, dip_safety, company_info, price_info)
        ai_verdict["limit_reached"] = False
        ai_verdict["quota_info"] = {
            "is_authenticated": True,
            "limit_reached": False,
            "limit": None,
            "used": None,
            "remaining": None
        }
    else:
        # Unauthenticated guest: Check distinct daily ticker quota (soft limit)
        client_ip = guest_rate_limiter.get_client_ip(request)
        quota = guest_rate_limiter.consume_stock_quota(client_ip, ticker_clean, limit=settings.GUEST_DAILY_AI_LIMIT)

        if not quota["allowed"]:
            is_locked = True
            ai_verdict = {
                "verdict": "LIMIT_REACHED",
                "confidence": 0,
                "limit_reached": True,
                "quota_info": {
                    "is_authenticated": False,
                    "limit_reached": True,
                    "limit": quota["limit"],
                    "used": quota["used"],
                    "remaining": 0
                },
                "reasoning": f"You've used all {settings.GUEST_DAILY_AI_LIMIT} of your free guest analyses today. Sign in or create a free account to unlock unlimited AI market verdicts, private cloud portfolio tracking, and real-time price alerts on all NGX stocks.",
                "key_points": [
                    f"Daily free limit reached ({quota['limit']} of {quota['limit']} analyses used today)",
                    "Members enjoy 100% unlimited AI analysis across all NGX equities",
                    "Includes instant access to private portfolio and watchlist alerts"
                ],
                "risks": [
                    "Guest sessions do not persist private portfolio holdings",
                    "Create an account to keep your analysis history and custom price targets"
                ]
            }
            # Lock out deep quantitative data so guests cannot view the full model for free
            tech_analysis = None
            fund_analysis = None
            dip_safety = None
            chart_data = None
        else:
            is_locked = False
            ai_verdict = await ai_analyst.analyze_stock(ticker_clean, price_info, tech_analysis, fund_analysis, company_info, dip_safety=dip_safety)
            ai_verdict = reconcile_recommendation(ai_verdict, dip_safety, company_info, price_info)
            ai_verdict["limit_reached"] = False
            ai_verdict["quota_info"] = {
                "is_authenticated": False,
                "limit_reached": False,
                "limit": quota["limit"],
                "used": quota["used"],
                "remaining": quota["remaining"]
            }

            # 7. Extract structured chart data for Chart.js
            dates = [d.strftime("%Y-%m-%d") for d in hist_data.index]
            closes = [round(float(c), 2) for c in hist_data["close"]]
            volumes = [int(v) for v in hist_data["volume"]]
            
            sma20_series = hist_data["close"].rolling(20).mean()
            sma50_series = hist_data["close"].rolling(50).mean()
            
            sma20_vals = [round(float(v), 2) if not np.isnan(v) else None for v in sma20_series]
            sma50_vals = [round(float(v), 2) if not np.isnan(v) else None for v in sma50_series]

            chart_data = {
                "dates": dates,
                "prices": closes,
                "volumes": volumes,
                "sma20": sma20_vals,
                "sma50": sma50_vals
            }

    if user:
        is_locked = False
        # 7. Extract structured chart data for Chart.js
        dates = [d.strftime("%Y-%m-%d") for d in hist_data.index]
        closes = [round(float(c), 2) for c in hist_data["close"]]
        volumes = [int(v) for v in hist_data["volume"]]
        
        sma20_series = hist_data["close"].rolling(20).mean()
        sma50_series = hist_data["close"].rolling(50).mean()
        
        sma20_vals = [round(float(v), 2) if not np.isnan(v) else None for v in sma20_series]
        sma50_vals = [round(float(v), 2) if not np.isnan(v) else None for v in sma50_series]

        chart_data = {
            "dates": dates,
            "prices": closes,
            "volumes": volumes,
            "sma20": sma20_vals,
            "sma50": sma50_vals
        }

    return {
        "ticker": ticker_clean,
        "company_info": company_info,
        "price_info": price_info,
        "technical_analysis": tech_analysis,
        "fundamental_analysis": fund_analysis,
        "ai_recommendation": ai_verdict,
        "dip_safety": dip_safety,
        "chart_data": chart_data,
        "is_locked": is_locked
    }
