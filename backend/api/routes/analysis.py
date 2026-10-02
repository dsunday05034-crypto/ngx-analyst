from fastapi import APIRouter, HTTPException
from typing import Dict, Any
import numpy as np
from ...services.ngx_data import NGXDataService
from ...services.technical import TechnicalAnalyzer
from ...services.fundamental import FundamentalAnalyzer
from ...services.ai_analyst import AIAnalyst
from ...services.dip_safety import DipSafetyAnalyzer
from ...config import settings

router = APIRouter()
data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
tech_analyzer = TechnicalAnalyzer()
fund_analyzer = FundamentalAnalyzer()
ai_analyst = AIAnalyst()

@router.get("/{ticker}")
async def analyze_stock(ticker: str) -> Dict[str, Any]:
    # 1. Get fundamental info
    company_info = await data_service.get_company_info(ticker)
    if not company_info:
        raise HTTPException(status_code=404, detail="Stock not found")
        
    price_info = await data_service.get_stock_price(ticker)
    
    # 2. Get historical data
    try:
        hist_data = await data_service.get_historical_data(ticker)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
        
    # 3. Perform Technical Analysis
    tech_analysis = tech_analyzer.get_full_analysis(hist_data)
    
    # 4. Perform Fundamental Analysis
    fund_analysis = fund_analyzer.analyze(company_info)
    
    # 5. Evaluate Dip Safety & Falling Knife Detection (Golden Rule)
    dip_safety = DipSafetyAnalyzer.evaluate(company_info, price_info, tech_analysis, fund_analysis)

    # 6. Get AI Verdict
    ai_verdict = await ai_analyst.analyze_stock(ticker, price_info, tech_analysis, fund_analysis, company_info)
    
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
        "ticker": ticker,
        "company_info": company_info,
        "price_info": price_info,
        "technical_analysis": tech_analysis,
        "fundamental_analysis": fund_analysis,
        "ai_recommendation": ai_verdict,
        "dip_safety": dip_safety,
        "chart_data": chart_data
    }
