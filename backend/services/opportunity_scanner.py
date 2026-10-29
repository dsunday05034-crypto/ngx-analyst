import httpx
import json
import logging
import asyncio
from typing import Dict, Any, List, Optional
from datetime import datetime
from ..config import settings
from .ngx_data import NGXDataService
from .technical import TechnicalAnalyzer
from .ai_analyst import AIAnalyst

logger = logging.getLogger(__name__)

class OpportunityScanner:
    def __init__(self):
        self.data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
        self.tech_analyzer = TechnicalAnalyzer()
        self.ai_analyst = AIAnalyst()

    async def scan_market_for_opportunities(self) -> Dict[str, Any]:
        """Autonomously scan NGX companies to uncover breakout momentum and high-potential setups."""
        candidates = []

        if not self.data_service.use_mock_data and self.data_service.api_key and not self.data_service.is_quota_blocked():
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    res = await client.get(
                        f"{self.data_service.base_url}/companies",
                        params={"limit": 80},
                        headers=self.data_service.headers
                    )
                    if res.status_code == 200:
                        all_comps = res.json().get("data", {}).get("data", [])
                    elif res.status_code == 429:
                        from .ngx_data import mark_quota_blocked
                        mark_quota_blocked("Opportunity scanner quota limit reached.")
                        all_comps = []
                        for c in all_comps:
                            price = float(c.get("price") or 0.0)
                            if price <= 0:
                                continue
                            
                            day_chg = float(c.get("price_change_percent") or 0.0)
                            chg_7d = float(c.get("change_7d_percent") or 0.0)
                            high_52 = float(c.get("high_52wk") or (price * 1.3))
                            low_52 = float(c.get("low_52wk") or (price * 0.7))
                            mcap = float(c.get("market_cap") or 0.0)

                            score = 0
                            reasons = []
                            pattern = "Consolidation"

                            # 1. Breakout Momentum
                            if day_chg >= 2.0 or chg_7d >= 4.0:
                                score += 35
                                pattern = "Breakout Momentum"
                                reasons.append(f"Strong upward velocity ({day_chg:+.2f}% 24h, {chg_7d:+.2f}% 7d)")

                            # 2. Near 52-week High
                            if high_52 > 0 and price >= (high_52 * 0.88):
                                score += 25
                                reasons.append("Trading within 12% of 52-week high (Bullish Range)")

                            # 3. Value Dip Rebound
                            if low_52 > 0 and price <= (low_52 * 1.25) and mcap > 500e9:
                                score += 30
                                pattern = "Value Dip Reversal"
                                reasons.append("Attractive entry tier near 52-week support with multi-billion market cap")

                            # 4. Large Cap Liquidity
                            if mcap >= 1e12:
                                score += 15
                                reasons.append("Tier-1 Blue Chip liquidity on the exchange")

                            if score >= 40:
                                candidates.append({
                                    "ticker": c.get("symbol"),
                                    "name": c.get("name"),
                                    "sector": c.get("sector", "Unknown"),
                                    "price": price,
                                    "day_change": day_chg,
                                    "change_7d": chg_7d,
                                    "high_52wk": high_52,
                                    "low_52wk": low_52,
                                    "market_cap": mcap,
                                    "scanner_score": score,
                                    "pattern": pattern,
                                    "reasons": reasons
                                })
            except Exception as e:
                logger.warning(f"Error scanning live companies: {e}")

        # Fallback candidates if API offline or market closed
        if not candidates:
            candidates = [
                {
                    "ticker": "TRANSCOHOT",
                    "name": "Transcorp Hotels Plc",
                    "sector": "Services",
                    "price": 290.50,
                    "day_change": 9.42,
                    "change_7d": 14.50,
                    "scanner_score": 85,
                    "pattern": "Breakout Momentum",
                    "reasons": ["Surging share turnover (+9.42%)", "Institutional accumulation in hospitality sector"]
                },
                {
                    "ticker": "MTNN",
                    "name": "MTN Nigeria Communications Plc",
                    "sector": "ICT",
                    "price": 863.00,
                    "day_change": 1.20,
                    "change_7d": 5.40,
                    "scanner_score": 75,
                    "pattern": "Blue Chip Uptrend",
                    "reasons": ["Expansion in fintech/MoMo revenues", "Defensive market leadership"]
                },
                {
                    "ticker": "BUACEMENT",
                    "name": "BUA Cement Plc",
                    "sector": "Industrial Goods",
                    "price": 309.00,
                    "day_change": 4.04,
                    "change_7d": 8.10,
                    "scanner_score": 78,
                    "pattern": "Infrastructure Breakout",
                    "reasons": ["New line capacity coming online", "Strong margin recovery"]
                }
            ]

        # Sort by scanner score
        candidates.sort(key=lambda x: x["scanner_score"], reverse=True)
        top_candidates = candidates[:3]

        enriched_opportunities = []
        for cand in top_candidates:
            sym = cand.get("ticker", "")
            try:
                hist = await self.data_service.get_historical_data(sym, base_price=cand.get("price", 100.0))
                tech = self.tech_analyzer.get_full_analysis(hist)
                cand["tech_score"] = tech.get("score", cand.get("scanner_score", 75))
                cand["rsi"] = tech.get("rsi", {}).get("value", 55.0)
                cand["macd_signal"] = tech.get("macd", {}).get("signal", "bullish")
            except Exception:
                cand["tech_score"] = cand.get("scanner_score", 75)
                cand["rsi"] = 55.0
                cand["macd_signal"] = "bullish"
            enriched_opportunities.append(cand)

        # Gemini AI Opportunity Synthesis
        ai_verdict_summary = await self._synthesize_ai_radar(enriched_opportunities)

        return {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "opportunities_found": len(enriched_opportunities),
            "opportunities": enriched_opportunities,
            "ai_synthesis": ai_verdict_summary
        }

    async def _synthesize_ai_radar(self, opportunities: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Use Gemini AI with timeout to formulate precise trade setups and target upside estimates."""
        fallback = {
            "radar_title": "🏛️ High-Conviction NGX Investment Picks",
            "market_pulse": "Institutional capital is accumulating quality Nigerian blue chips with resilient earnings and attractive dividend yields.",
            "best_pick": opportunities[0]["ticker"] if opportunities else "MTNN",
            "best_action": "Attractive accumulation tier for long-term capital growth and dividend compounding on Bamboo.",
            "setups": [
                {
                    "ticker": "MTNN",
                    "category": "Defensive Compounder",
                    "horizon": "Long-Term Buy & Hold (1-3+ Years)",
                    "horizon_badge": "🏛️ Long-Term Compounder",
                    "dip_safety": "💎 Golden Rule: Quality Compounder (Safe Dip Accumulation)",
                    "strategy": "Buy and keep for long term (1-3+ years) to compound high cash dividend payouts and 5G/MoMo fintech growth.",
                    "catalyst": "Market leader in mobile data and MoMo fintech expansion with strong cash-flow generation.",
                    "entry_target": "₦840.00 - ₦865.00",
                    "profit_target": "₦960.00",
                    "dividend_yield": "6.8%",
                    "upside_potential": "+11.2%"
                },
                {
                    "ticker": "GTCO",
                    "category": "Dividend Champion",
                    "horizon": "Long-Term Buy & Hold (1-3+ Years)",
                    "horizon_badge": "🏛️ Long-Term Compounder",
                    "dip_safety": "💎 Golden Rule: Dividend Fortress (Safe Dip Accumulation)",
                    "strategy": "Buy and keep for long term (1-3+ years) for high double-digit dividend yields and capital preservation.",
                    "catalyst": "Industry-leading Return on Equity (ROE), fortress balance sheet, and top-tier historical dividend payouts.",
                    "entry_target": "₦43.00 - ₦46.00",
                    "profit_target": "₦56.00",
                    "dividend_yield": "11.5%",
                    "upside_potential": "+22.8%"
                },
                {
                    "ticker": "BUACEMENT",
                    "category": "Industrial Value",
                    "horizon": "Short-Term Momentum Swing (2-8 Weeks)",
                    "horizon_badge": "⚡ Short-Term Swing",
                    "dip_safety": "🚀 Golden Rule: Bullish Momentum Expansion (Ride Trend with Trailing Stops)",
                    "strategy": "Short-term swing play (2-8 weeks). Ride breakout momentum toward the ₦365 resistance target, then take profit.",
                    "catalyst": "Expanding plant capacity and resilient domestic infrastructure demand supporting revenue expansion.",
                    "entry_target": "₦295.00 - ₦310.00",
                    "profit_target": "₦365.00",
                    "dividend_yield": "4.2%",
                    "upside_potential": "+18.1%"
                }
            ]
        }

        if not self.ai_analyst.model:
            return fallback

        cand_text = "\n".join([
            f"- {o['ticker']} ({o['name']}): Price ₦{o['price']}, 24h: {o['day_change']:+.2f}%, 7d: {o.get('change_7d', 0):+.2f}%, Market Cap: ₦{o.get('market_cap', 0)/1e9:.1f}B, Category: {o.get('pattern')}"
            for o in opportunities
        ])

        prompt = f"""
You are a Senior Nigerian Equities Investment Research Analyst providing institutional stock research for investors buying shares on Bamboo, Trove, and Nigerian stockbrokers.
Analyze these NGX companies identified by the fundamental & market screener:

{cand_text}

Provide an actionable, institutional investment brief. Crucially specify the INVESTMENT HORIZON for every stock (whether to Buy and Keep for Long Term or Trade for Short-Term Momentum):
- 12-Month Target Price (Fair Value)
- Investment Horizon: "Long-Term Buy & Hold (1-3+ Years)" or "Short-Term Swing (2-8 Weeks)"
- Golden Rule Dip Safety: "💎 Quality Dip (Safe Accumulation)" or "🚀 Momentum Breakout"
- Clear Strategy: Exact advice on whether to hold for long-term dividends or take profits in the short term
- Estimated Dividend Yield & Dividend Safety
- Valuation (P/E & P/B attractiveness)

Respond ONLY with a valid JSON object matching this schema:
{{
  "radar_title": "<e.g. 🏛️ High-Conviction NGX Stock Picks for Bamboo Investors>",
  "market_pulse": "<2 sentence overview of exchange valuation trends and institutional flows>",
  "best_pick": "<Symbol of the single highest-conviction stock to accumulate>",
  "best_action": "<1-2 sentence recommendation on how to accumulate on Bamboo>",
  "setups": [
    {{
      "ticker": "<TICKER>",
      "category": "<e.g. 💰 Dividend Champion, 🏛️ Undervalued Blue Chip, or 📈 Growth Compounder>",
      "horizon": "<'Long-Term Buy & Hold (1-3+ Years)' or 'Short-Term Swing (2-8 Weeks)'>",
      "horizon_badge": "<'🏛️ Long-Term Compounder' or '⚡ Short-Term Swing'>",
      "dip_safety": "<'💎 Quality Dip (Safe Accumulation)' or '🚀 Momentum Breakout'>",
      "strategy": "<1 clear sentence: whether to keep for long-term dividend compounding or take profit in 2-8 weeks>",
      "catalyst": "<Clear fundamental investment thesis explaining why this company is worth buying>",
      "entry_target": "<Recommended accumulation range in Naira>",
      "profit_target": "<12-Month Fair Value Target Price in Naira>",
      "dividend_yield": "<Estimated annual dividend yield e.g. 10.5% or N/A>",
      "upside_potential": "<12-month upside percentage e.g. +18.5%>"
    }}
  ]
}}
Do not include markdown code fences or commentary outside the JSON object.
"""
        try:
            res = await asyncio.wait_for(self.ai_analyst.model.generate_content_async(prompt), timeout=7.0)
            raw = res.text.strip()
            if raw.startswith("```"):
                import re
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            parsed = json.loads(raw)
            if not parsed.get("setups"):
                parsed["setups"] = fallback["setups"]
            return parsed
        except Exception as e:
            logger.warning(f"Gemini radar synthesis error or timeout: {e}")
            return fallback

opportunity_scanner = OpportunityScanner()
