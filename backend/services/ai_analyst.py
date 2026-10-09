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
        company_info: Optional[Dict[str, Any]] = None,
        dip_safety: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        cache_key = ticker.strip().upper()
        now = time.time()
        if cache_key in _AI_ANALYSIS_CACHE:
            cached_data, cached_time = _AI_ANALYSIS_CACHE[cache_key]
            if now - cached_time < 300:
                return cached_data

        if not self.model:
            return self._get_mock_analysis(ticker, price_data, technical_analysis, fundamental_analysis, company_info, dip_safety)
            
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

            # Timing & Range Context
            h52 = company_info.get("52_week_high", "N/A") if company_info else "N/A"
            l52 = company_info.get("52_week_low", "N/A") if company_info else "N/A"
            discount_pct = dip_safety.get("discount_from_high_pct", "N/A") if dip_safety else "N/A"
            timing_stance = dip_safety.get("timing_stance", "NEUTRAL") if dip_safety else "NEUTRAL"
            timing_headline = dip_safety.get("headline", "Standard assessment") if dip_safety else "Standard assessment"
            timing_action = dip_safety.get("action_plan", "Standard assessment") if dip_safety else "Standard assessment"

            prompt = f"""
You are a senior equity research analyst specializing in the Nigerian Stock Exchange (NGX).
Evaluate the investment thesis for {name} ({ticker}) in the {sector} sector:

Current Market Snapshot:
- Current Price: ₦{price}
- 24h Price Change: {change}%
- 52-Week Range: Low ₦{l52} — High ₦{h52} (Discount from 52-Week Peak: {discount_pct}%)

Technical Indicators (Technical Composite Score: {tech_score}/100):
- RSI (14): {rsi_value} ({rsi_signal})
- MACD Line: {macd_val} (Signal: {macd_signal})
- Moving Averages: SMA20={sma20}, SMA50={sma50} (Signal: {ma_signal})
- Bollinger Bands: Signal is {bollinger_signal}

Fundamental Indicators (Fundamental Health Score: {fund_score}/100):
- P/E Ratio: {pe_val} (Assessment: {pe_assessment})
- Trailing EPS: ₦{eps_val} (Trend: {eps_trend})
- Dividend Yield: {div_val}% (Assessment: {dividend_analysis})
- Market Cap Tier: {market_cap_category}

Execution Timing Context & Golden Rule Assessment:
- Timing State: {timing_stance}
- Market Context: {timing_headline}
- Execution Guidance: {timing_action}

IMPORTANT INSTRUCTIONS:
1. Reconcile valuation with entry timing. Do NOT issue an unhedged immediate "BUY" if the stock is extended at 52-week highs or resistance.
2. If the stock has great valuation but is moving sideways/consolidating in a value range (Timing State: ACCUMULATE_TRANCHES), choose "ACCUMULATE" and advise staged tranche buying.
3. If the stock is in an active quality pullback to support (Timing State: BUY_DIP), choose "BUY" and discuss the dip entry.
4. If the stock is experiencing a bullish momentum rally (Timing State: MOMENTUM_RUN), choose "BUY" and explain the momentum trend expansion and trailing stop risk management (do NOT claim the stock is dipping).
5. If the stock is near 52-week highs or overbought resistance (Timing State: WAIT_PULLBACK), choose "HOLD" (or advise waiting for support on watchlist).
6. If the stock has negative EPS or severe balance sheet distress (Timing State: AVOID_KNIFE), choose "SELL".

Respond ONLY with a valid JSON object matching this schema:
{{
  "verdict": "BUY" | "ACCUMULATE" | "HOLD" | "SELL",
  "confidence": <integer from 50 to 95>,
  "reasoning": "<concise 2-3 paragraph institutional analysis explaining valuation, price context, and exact execution approach in Nigerian Naira>",
  "key_points": [
    "<catalyst or core fundamental strength 1>",
    "<catalyst or core fundamental strength 2>",
    "<timing/valuation setup 3>"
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
                timeout=8.0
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
            return self._get_mock_analysis(ticker, price_data, technical_analysis, fundamental_analysis, company_info, dip_safety)

    def _get_mock_analysis(
        self,
        ticker: str,
        price_data: Dict[str, Any],
        tech: Dict[str, Any],
        fund: Dict[str, Any],
        company_info: Optional[Dict[str, Any]] = None,
        dip_safety: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        tech_score = tech.get("score", 50)
        fund_score = fund.get("score", 50)
        avg_score = (tech_score + fund_score) / 2
        timing_stance = dip_safety.get("timing_stance", "NEUTRAL") if dip_safety else "NEUTRAL"
        discount_pct = dip_safety.get("discount_from_high_pct", 15.0) if dip_safety else 15.0
        c_info = company_info or {}
        pe_str = f"P/E: {c_info.get('pe_ratio', 'N/A')}x"
        div_str = f"Yield: {c_info.get('dividend_yield', 'N/A')}%"
        change_val = float(price_data.get("change", 0) or 0)
        
        # 1. Falling Knife
        if timing_stance == "AVOID_KNIFE" or (fund_score < 42):
            verdict = "SELL"
            confidence = 88.0
            reasoning = (
                f"{ticker} presents elevated downside risk. Despite optical price discounts, fundamental health is compromised "
                f"({fund_score}/100 rating). The Golden Rule dictates capital preservation: avoid averaging down until audited earnings stabilize."
            )
        # 2. Extended at Resistance / 52W High
        elif timing_stance == "WAIT_PULLBACK":
            verdict = "HOLD"
            confidence = 68.0
            reasoning = (
                f"{ticker} maintains a solid business profile ({fund_score}/100), but is currently trading near overhead resistance / 52-week highs. "
                "Entering at current levels carries an unfavorable risk-to-reward ratio. Add to Watchlist and wait for a natural dip toward support before deploying capital."
            )
        # 3. Bullish Momentum Expansion (Rally in progress)
        elif timing_stance == "MOMENTUM_RUN":
            verdict = "BUY"
            confidence = 84.0
            reasoning = (
                f"{ticker} is experiencing bullish momentum expansion on the NGX (24h: {change_val:+.2f}%, {discount_pct:.1f}% below 52-week peak). "
                f"Supported by solid fundamental health ({fund_score}/100) and healthy trading velocity, the stock is breaking out to higher price levels. "
                "Momentum buyers can participate with disciplined trailing stop-loss orders on Bamboo, while long-term investors should hold existing positions to capture continued upside."
            )
        # 4. Active Quality Dip
        elif timing_stance == "BUY_DIP":
            verdict = "BUY"
            confidence = 84.0
            reasoning = (
                f"{ticker} is undergoing an approved Quality Dip. Proven balance sheet strength ({fund_score}/100) paired with temporary price softness "
                f"({discount_pct:.1f}% off 52-week highs) offers a high-probability entry for long-term compounding and dividend harvesting on Bamboo."
            )
        # 5. Value Consolidation (e.g. sideways in value range)
        elif timing_stance == "ACCUMULATE_TRANCHES":
            verdict = "ACCUMULATE"
            confidence = 78.0
            reasoning = (
                f"{ticker} offers an attractive fundamental valuation profile ({pe_str}, {div_str}, Score: {fund_score}/100). "
                f"With the stock consolidating sideways {discount_pct:.1f}% below its 52-week high, the market is presenting a favorable accumulation window. "
                "Rather than executing unhedged market orders, investors should scale into positions in staged tranches near support on Bamboo."
            )
        # 6. Speculative Dip
        elif timing_stance == "CAUTION_PULLBACK":
            verdict = "HOLD"
            confidence = 62.0
            reasoning = (
                f"{ticker} is pulling back ({discount_pct:.1f}% off 52-week highs), but fundamental metrics remain moderate ({fund_score}/100). "
                "While not an outright falling knife, the margin of safety is narrow. Investors are advised to wait for selling volume to dry up and a confirmed support bounce."
            )
        # Generic score-based fallbacks only when timing_stance is NEUTRAL / unassigned
        elif fund_score >= 68 and abs(change_val) <= 0.6:
            verdict = "ACCUMULATE"
            confidence = 78.0
            reasoning = (
                f"{ticker} offers an attractive fundamental valuation profile ({pe_str}, {div_str}, Score: {fund_score}/100). "
                f"With the stock consolidating sideways {discount_pct:.1f}% below its 52-week high, the market is presenting a favorable accumulation window. "
                "Rather than executing unhedged market orders, investors should scale into positions in staged tranches near support on Bamboo."
            )
        elif fund_score >= 68 and avg_score >= 62:
            verdict = "BUY"
            confidence = 82.0
            reasoning = (
                f"{ticker} is backed by solid fundamental quality ({fund_score}/100) and steady technical structure. "
                f"Trading {discount_pct:.1f}% off 52-week highs, long-term investors can establish positions on Bamboo."
            )
        else:
            verdict = "HOLD"
            confidence = 60.0
            reasoning = (
                f"{ticker} reflects balanced, sideways conditions. With technical indicators at {tech_score}/100 and fundamentals at {fund_score}/100, "
                "the stock lacks an immediate directional catalyst. Monitor price action near key moving averages before taking new positions."
            )
            
        return {
            "verdict": verdict,
            "confidence": confidence,
            "reasoning": reasoning,
            "key_points": [
                f"Fundamental Valuation: {fund_score}/100 ({fund.get('pe_assessment', 'Neutral')})",
                f"Technical Composite: {tech_score}/100 ({tech.get('macd', {}).get('signal', 'neutral')} MACD)",
                f"Timing Setup: {dip_safety.get('headline', 'Market consolidation') if dip_safety else 'Consolidation'}"
            ],
            "risks": [
                "Macroeconomic interest rate and inflation shifts in Nigeria",
                "Foreign exchange and banking sector regulatory adjustments",
                "Exchange liquidity and institutional order-book volatility"
            ]
        }
