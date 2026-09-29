from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.templating import Jinja2Templates
from typing import List, Dict, Any, Union
from ...services.ngx_data import NGXDataService
from ...services.technical import TechnicalAnalyzer
from ...services.fundamental import FundamentalAnalyzer
from ...services.ai_analyst import AIAnalyst
from ...config import settings
import os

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
async def compare_stocks(tickers: str = Query("MTN,DANGCEM")) -> Dict[str, Any]:
    ticker_list = [t.strip().upper() for t in tickers.split(",") if t.strip()][:3]
    results = []

    for t in ticker_list:
        info = await data_service.get_company_info(t)
        price = await data_service.get_stock_price(t)
        if not info or not price:
            continue
        try:
            hist = await data_service.get_historical_data(t)
            tech = tech_analyzer.get_full_analysis(hist)
        except Exception:
            tech = {"score": 50, "rsi": {"value": 50, "signal": "neutral"}}
        fund = fund_analyzer.analyze(info)
        ai = await ai_analyst.analyze_stock(t, price, tech, fund, info)

        results.append({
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
            "verdict": ai.get("verdict", "HOLD"),
            "confidence": ai.get("confidence", 50)
        })

    return {"comparison": results}

@router.get("/{ticker}")
async def get_stock(ticker: str) -> Dict[str, Any]:
    stock = await data_service.get_stock_price(ticker)
    if not stock:
        raise HTTPException(status_code=404, detail="Stock not found")
    return stock
