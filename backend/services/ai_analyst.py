import google.generativeai as genai
import json
import re
import logging
import asyncio
import time
from typing import Dict, Any, Optional
from ..config import settings

logger = logging.getLogger(__name__)

# Cache AI analysis responses for 5 minutes (300s) to eliminate repeated expensive Gemini calls
_AI_ANALYSIS_CACHE: Dict[str, tuple[Dict[str, Any], float]] = {}

class AIAnalyst:
    def __init__(self):
        self.model = None
        if settings.GEMINI_API_KEY and settings.GEMINI_API_KEY != 'your_gemini_api_key_here':
            try:
                genai.configure(api_key=settings.GEMINI_API_KEY)
                try:
                    self.model = genai.GenerativeModel('gemini-2.5-flash')
                except Exception:
                    try:
                        self.model = genai.GenerativeModel('gemini-flash-latest')
                    except Exception:
                        self.model = genai.GenerativeModel('gemini-1.5-flash')
            except Exception as e:
                logger.error(f"Failed to configure Gemini API: {e}")

    async def analyze_stock(
        self,
        ticker: str,
        price_data: Dict[str, Any],
        technical_analysis: Dict[str, Any],
        fundamental_analysis: Dict[str, Any],
        company_info: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        cache_key = ticker.strip().upper()
        now = time.time()
        if cache_key in _AI_ANALYSIS_CACHE:
            cached_data, cached_time = _AI_ANALYSIS_CACHE[cache_key]
            if now - cached_time < 300:
                return cached_data

        if not self.model:
            return self._get_mock_analysis(ticker, price_data, technical_analysis, fundamental_analysis)
            
        try:
            name = company_info.get("name", ticker) if company_info else ticker
            sector = company_info.get("sector", "Unknown") if company_info else "Unknown"
            price = price_data.get("price", "Unknown")
            change = price_data.get("change", 0.0)
            
            tech_score = technical_analysis.get("score", 50)
            macd_signal = technical_analysis.get("macd", {}).get("signal", "neutral")
            macd_val = technical_analysis.get("macd", {}).get("macd_line", "N/A")
            rsi_value = technical_analysis.get("rsi", {}).get("value", 50.0)
            rsi_signal = technical_analysis.get("rsi", {}).get("signal", "neutral")
            ma_signal = technical_analysis.get("moving_averages", {}).get("signal", "neutral")
            sma20 = technical_analysis.get("moving_averages", {}).get("sma20", "N/A")
            sma50 = technical_analysis.get("moving_averages", {}).get("sma50", "N/A")
            bollinger_signal = technical_analysis.get("bollinger_bands", {}).get("signal", "neutral")
            
            fund_score = fundamental_analysis.get("score", 50)
            pe_val = company_info.get("pe_ratio", "N/A") if company_info else "N/A"
            pe_assessment = fundamental_analysis.get("pe_assessment", "Neutral")
            eps_val = company_info.get("eps", "N/A") if company_info else "N/A"
            eps_trend = fundamental_analysis.get("eps_trend", "Neutral")
            div_val = company_info.get("dividend_yield", "N/A") if company_info else "N/A"
            dividend_analysis = fundamental_analysis.get("dividend_analysis", "Neutral")
            market_cap_category = fundamental_analysis.get("market_cap_category", "Large Cap")

            prompt = f"""
You are an expert equity research analyst specializing in Nigerian Stock Exchange (NGX) equities.
Analyze the following asset data for {name} ({ticker}) in the {sector} sector:

Current Price: ₦{price}
24h Price Change: {change}%

Technical Indicators (Technical Health Score: {tech_score}/100):
- RSI (14): {rsi_value} ({rsi_signal})
- MACD Line: {macd_val} (Signal: {macd_signal})
- Moving Averages: SMA20={sma20}, SMA50={sma50} (Signal: {ma_signal})
- Bollinger Bands: Signal is {bollinger_signal}

Fundamental Indicators (Fundamental Health Score: {fund_score}/100):
- P/E Ratio: {pe_val} (Assessment: {pe_assessment})
- Earnings Per Share (EPS): ₦{eps_val} (Trend: {eps_trend})
- Dividend Yield: {div_val}% (Assessment: {dividend_analysis})
- Market Cap Tier: {market_cap_category}

Deliver an objective recommendation for a Nigerian retail investor deciding whether to buy this stock today.
Respond ONLY with a valid JSON object matching this schema:
{{
  "verdict": "BUY" | "HOLD" | "SELL",
  "confidence": <integer from 1 to 100>,
  "reasoning": "<concise 2-3 paragraph explanation of the decision, mentioning key catalysts and technical setup in Nigerian Naira>",
  "key_points": [
    "<strength or positive catalyst 1>",
    "<strength or positive catalyst 2>",
    "<strength or positive catalyst 3>"
  ],
  "risks": [
    "<specific risk factor 1>",
    "<specific risk factor 2>",
    "<specific risk factor 3>"
  ]
}}
Do not include markdown codeblocks or text outside the JSON object.
"""
            response = await asyncio.wait_for(
                self.model.generate_content_async(prompt),
                timeout=4.0
            )
            raw_text = response.text.strip()
            
            # Clean possible markdown formatting
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
                raw_text = re.sub(r"\s*```$", "", raw_text)
            
            parsed = json.loads(raw_text)
            _AI_ANALYSIS_CACHE[cache_key] = (parsed, now)
            return parsed
            
        except Exception as e:
            logger.warning(f"AI analysis failed: {e}. Falling back to mock analysis.")
            return self._get_mock_analysis(ticker, price_data, technical_analysis, fundamental_analysis)

    def _get_mock_analysis(self, ticker: str, price_data: Dict[str, Any], tech: Dict[str, Any], fund: Dict[str, Any]) -> Dict[str, Any]:
        tech_score = tech.get("score", 50)
        fund_score = fund.get("score", 50)
        avg_score = (tech_score + fund_score) / 2
        
        if avg_score >= 68:
            verdict = "BUY"
            confidence = round(min(95.0, avg_score + 8), 1)
            reasoning = f"{ticker} exhibits compelling momentum on the NGX. With a fundamental rating of {fund_score}/100 and solid technical alignment ({tech_score}/100), the risk-to-reward ratio currently tilts favorably for accumulation."
        elif avg_score <= 42:
            verdict = "SELL"
            confidence = round(min(90.0, 100 - avg_score), 1)
            reasoning = f"{ticker} is encountering headwinds. With technical weakness at {tech_score}/100 and valuation/earnings pressure ({fund_score}/100), capital preservation and taking profit or waiting on the sidelines is recommended."
        else:
            verdict = "HOLD"
            confidence = round(max(55.0, 100 - abs(50 - avg_score) * 2), 1)
            reasoning = f"{ticker} shows balanced signals. The technical score of {tech_score}/100 and fundamental score of {fund_score}/100 reflect consolidation. Investors should wait for a decisive breakout above resistance before committing new capital."
            
        return {
            "verdict": verdict,
            "confidence": confidence,
            "reasoning": reasoning,
            "key_points": [
                f"Technical Composite: {tech_score}/100 ({tech.get('macd', {}).get('signal', 'neutral')} MACD)",
                f"Fundamental Valuation: {fund_score}/100 ({fund.get('pe_assessment', 'Neutral')})",
                f"Market Capitalization: {fund.get('market_cap_category', 'Large Cap')}"
            ],
            "risks": [
                "Macroeconomic and inflation volatility in Nigeria",
                "Foreign exchange and monetary policy rate adjustments",
                "Sector liquidity and institutional trading volume"
            ]
        }
