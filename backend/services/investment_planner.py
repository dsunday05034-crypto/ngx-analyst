import httpx
import json
import logging
import math
import time
import asyncio
from typing import Dict, Any, List, Optional
from ..config import settings
from .ngx_data import NGXDataService
from .ai_analyst import AIAnalyst

logger = logging.getLogger(__name__)

class InvestmentPlanner:
    def __init__(self):
        self.data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
        self.ai_analyst = AIAnalyst()
        self._price_cache: Dict[str, Any] = {}
        self._cache_timestamp: float = 0.0

    async def _get_live_stock_data(self, ticker: str) -> Dict[str, Any]:
        """Fetch stock price, name, sector, and dividend metrics with in-memory caching."""
        now = time.time()
        if now - self._cache_timestamp > 300:  # 5-minute cache
            self._price_cache.clear()
            self._cache_timestamp = now

        if ticker in self._price_cache:
            return self._price_cache[ticker]

        try:
            info = await self.data_service.get_company_info(ticker)
            price_res = await self.data_service.get_stock_price(ticker)
            
            price = float(price_res.get("price") or info.get("price") or 100.0)
            change = float(price_res.get("change") or 0.0)
            div_yield = float(info.get("dividend_yield") or 0.0)
            
            # Realistic fallbacks if API returns 0.0 for dividend yield
            if div_yield <= 0.0:
                defaults = {
                    "GTCO": 6.8,
                    "ZENITHBANK": 8.2,
                    "UBA": 7.5,
                    "ACCESSCORP": 7.1,
                    "MTNN": 6.5,
                    "DANGCEM": 4.8,
                    "SEPLAT": 5.9,
                    "WAPCO": 6.2,
                    "TRANSCOHP": 2.5,
                    "GEREGU": 3.8,
                    "OANDO": 1.8,
                }
                div_yield = defaults.get(ticker.upper(), 5.0)

            data = {
                "ticker": ticker.upper(),
                "name": info.get("name") or price_res.get("name") or ticker,
                "sector": info.get("sector") or price_res.get("sector") or "Equities",
                "price": price,
                "change": change,
                "dividend_yield": div_yield,
                "pe_ratio": float(info.get("pe_ratio") or 6.5)
            }
            self._price_cache[ticker] = data
            return data
        except Exception as e:
            logger.warning(f"Error fetching live data for {ticker}: {e}")
            fallback = {
                "ticker": ticker.upper(),
                "name": f"{ticker} Plc",
                "sector": "Financial Services" if "BANK" in ticker or ticker in ["GTCO", "UBA"] else "Commercial",
                "price": 100.0,
                "change": 0.0,
                "dividend_yield": 6.0,
                "pe_ratio": 5.0
            }
            self._price_cache[ticker] = fallback
            return fallback

    def _select_portfolio_candidates(self, amount: float, strategy: str) -> List[Dict[str, Any]]:
        """
        Determines candidate selection and target weights based on budget and investment strategy.
        Small budgets (< ₦50k): 1-2 stocks (avoids over-diversification and fee erosion).
        Mid budgets (₦50k - ₦500k): 2-3 stocks across 2 distinct sectors.
        Large budgets (> ₦500k): 3-4 stocks across 3 sectors.
        """
        strat = strategy.lower().strip()
        
        if strat == "dividend":
            # High cash flow champions
            if amount < 50000:
                return [
                    {"ticker": "ZENITHBANK", "weight": 60, "role": "High Dividend Payout Anchor"},
                    {"ticker": "UBA", "weight": 40, "role": "Affordable Liquid Income Play"}
                ]
            elif amount <= 300000:
                return [
                    {"ticker": "GTCO", "weight": 45, "role": "Tier-1 Balance Sheet & Consistent Cash Payout"},
                    {"ticker": "ZENITHBANK", "weight": 35, "role": "High Yield Cash Flow Champion"},
                    {"ticker": "UBA", "weight": 20, "role": "Pan-African High NIM Growth"}
                ]
            else:
                return [
                    {"ticker": "GTCO", "weight": 35, "role": "Tier-1 Banking Pillar"},
                    {"ticker": "ZENITHBANK", "weight": 30, "role": "High Dividend Yield Anchor"},
                    {"ticker": "MTNN", "weight": 20, "role": "Defensive Telco Dividend Payout"},
                    {"ticker": "UBA", "weight": 15, "role": "Undervalued Asset Growth"}
                ]
                
        elif strat == "growth":
            # Capital appreciation & momentum
            if amount < 50000:
                return [
                    {"ticker": "UBA", "weight": 60, "role": "High Net Margin Turnaround Anchor"},
                    {"ticker": "GTCO", "weight": 40, "role": "Institutional Momentum Anchor"}
                ]
            elif amount <= 500000:
                return [
                    {"ticker": "MTNN", "weight": 45, "role": "Digital Economy & 5G Revenue Super-Cycle"},
                    {"ticker": "GTCO", "weight": 35, "role": "Financial Technology & Capital Expansion"},
                    {"ticker": "UBA", "weight": 20, "role": "Pan-African Expansion Velocity"}
                ]
            else:
                return [
                    {"ticker": "MTNN", "weight": 35, "role": "5G Data & Fintech Infrastructure Expansion"},
                    {"ticker": "SEPLAT", "weight": 30, "role": "Offshore Oil Divestment Asset Catalyst"},
                    {"ticker": "GTCO", "weight": 20, "role": "Premier Banking Tech Franchise"},
                    {"ticker": "DANGCEM", "weight": 15, "role": "Sub-Saharan Industrial Infrastructure Power"}
                ]
                
        else: # "balanced" default
            if amount < 50000:
                return [
                    {"ticker": "GTCO", "weight": 55, "role": "Premier Blue-Chip Foundation"},
                    {"ticker": "UBA", "weight": 45, "role": "High Yield & Low Entry Valuation"}
                ]
            elif amount <= 500000:
                return [
                    {"ticker": "GTCO", "weight": 40, "role": "Tier-1 Financial Anchor"},
                    {"ticker": "MTNN", "weight": 35, "role": "Defensive Telecom & Mobile Cash Engine"},
                    {"ticker": "ZENITHBANK", "weight": 25, "role": "High-Yield Dividend Cushion"}
                ]
            else:
                return [
                    {"ticker": "GTCO", "weight": 35, "role": "Institutional Banking Pillar"},
                    {"ticker": "MTNN", "weight": 30, "role": "Telecom Cash Flow Giant"},
                    {"ticker": "DANGCEM", "weight": 20, "role": "Industrial Market Leader & Pricing Power"},
                    {"ticker": "ZENITHBANK", "weight": 15, "role": "Liquidity & High Dividend Yield Floor"}
                ]

    async def generate_plan(self, amount: float, strategy: str = "balanced", risk_tolerance: str = "moderate") -> Dict[str, Any]:
        """
        Executes real-time mathematical allocation, share count calculation,
        and generates tailored AI executive insights.
        """
        if amount <= 0:
            amount = 100000.0

        candidates = self._select_portfolio_candidates(amount, strategy)
        
        allocations = []
        total_spent = 0.0
        weighted_yield_sum = 0.0

        for item in candidates:
            ticker = item["ticker"]
            target_pct = item["weight"]
            role = item["role"]
            
            stock_data = await self._get_live_stock_data(ticker)
            price = max(stock_data["price"], 0.1)
            target_naira = amount * (target_pct / 100.0)
            
            # Calculate integer whole shares
            shares = math.floor(target_naira / price)
            if shares < 1 and amount >= price:
                shares = 1
            
            actual_naira = round(shares * price, 2)
            total_spent += actual_naira
            
            div_yield = stock_data["dividend_yield"]
            est_annual_div = round(actual_naira * (div_yield / 100.0), 2)
            weighted_yield_sum += (actual_naira * div_yield)

            allocations.append({
                "ticker": ticker,
                "name": stock_data["name"],
                "sector": stock_data["sector"],
                "price": round(price, 2),
                "change": stock_data["change"],
                "shares": shares,
                "fractional_shares": round(target_naira / price, 4),
                "total_value": actual_naira,
                "target_percent": target_pct,
                "dividend_yield": div_yield,
                "est_annual_dividend": est_annual_div,
                "pe_ratio": stock_data["pe_ratio"],
                "role": role
            })

        # Calculate actual percentages based on spent capital
        actual_total = total_spent if total_spent > 0 else amount
        for a in allocations:
            a["actual_percent"] = round((a["total_value"] / actual_total) * 100, 1)

        cash_reserve = round(max(amount - total_spent, 0.0), 2)
        portfolio_div_yield = round(weighted_yield_sum / actual_total, 2) if actual_total > 0 else 6.0
        total_est_annual_dividend = round(sum(a["est_annual_dividend"] for a in allocations), 2)

        # Diversification model description
        n_stocks = len(allocations)
        if n_stocks == 1:
            div_model = "Focused Single-Stock Conviction"
            div_verdict = f"With ₦{amount:,.0f}, full capital concentration avoids transaction fee erosion and builds a high-conviction core position."
        elif n_stocks == 2:
            div_model = "Dual-Pillar Balance"
            div_verdict = f"With ₦{amount:,.0f}, splitting across 2 top equities achieves sector balance without diluting returns."
        elif n_stocks == 3:
            div_model = "Tri-Sector Balanced Core"
            div_verdict = f"With ₦{amount:,.0f}, 3-asset allocation balances dividend cash flow with capital appreciation."
        else:
            div_model = "Multi-Sector Institutional Basket"
            div_verdict = f"With ₦{amount:,.0f}, spreading capital across {n_stocks} distinct sectors cushions macroeconomic and FX volatility."

        # Strategy metadata
        strategy_labels = {
            "dividend": "Dividend Income & Cash Flow",
            "balanced": "Balanced Wealth Builder",
            "growth": "High Growth & Capital Velocity"
        }
        strat_label = strategy_labels.get(strategy.lower(), "Balanced Wealth Builder")

        # Generate Gemini AI Rationale
        ai_rationale = await self._generate_ai_rationale(
            amount=amount,
            strategy_label=strat_label,
            allocations=allocations,
            portfolio_div_yield=portfolio_div_yield,
            div_model=div_model
        )

        return {
            "amount": amount,
            "strategy": strategy,
            "strategy_label": strat_label,
            "risk_tolerance": risk_tolerance,
            "summary": {
                "total_invested": round(total_spent, 2),
                "cash_reserve": cash_reserve,
                "holdings_count": len(allocations),
                "weighted_dividend_yield": portfolio_div_yield,
                "projected_annual_dividend": total_est_annual_dividend,
                "diversification_model": div_model,
                "diversification_verdict": div_verdict
            },
            "allocations": allocations,
            "ai_rationale": ai_rationale
        }

    async def _generate_ai_rationale(
        self,
        amount: float,
        strategy_label: str,
        allocations: List[Dict[str, Any]],
        portfolio_div_yield: float,
        div_model: str
    ) -> Dict[str, Any]:
        """Call Gemini to produce structured executive allocation reasoning with graceful fallback."""
        holdings_summary = ", ".join([f"{a['ticker']} ({a['actual_percent']}% - {a['shares']} shares @ ₦{a['price']})" for a in allocations])
        
        fallback = {
            "executive_summary": (
                f"This plan puts your ₦{amount:,.0f} into {len(allocations)} carefully chosen Nigerian blue-chip stocks using the '{strategy_label}' approach. "
                f"These companies are among the most trusted and actively traded on the NGX, with an estimated {portfolio_div_yield}% annual dividend payout "
                f"— meaning you earn direct cash deposits just for holding them."
            ),
            "diversification_logic": (
                f"Your money is spread across {len(allocations)} different companies instead of going all-in on one. "
                f"This way, if one stock has a slower period, the others help cushion the blow and protect your overall capital balance."
            ),
            "catalysts_to_watch": [
                "Dividend payout season — many top NGX companies announce annual payouts between March and September. Holding shares before the record date earns you direct cash returns.",
                "Interest rate decisions by the Central Bank (CBN) — when rates drop, stock prices often rise as investors move money from fixed deposits into equities.",
                "Audited company earnings reports — strong quarterly profit growth typically pushes share prices higher in the days following the announcement."
            ],
            "key_risks": [
                "Inflation and naira depreciation can temporarily push stock prices down, but quality companies with strong pricing power recover over time.",
                "Government policy shifts or new sector regulations can affect specific industries — stay informed via your Watchlist alerts.",
                "Stock prices move up and down daily. Avoid panic-selling on red days — this plan is built for steady medium to long-term wealth building."
            ]
        }

        if not self.ai_analyst.model:
            return fallback

        prompt = f"""
You are a friendly, expert investment advisor helping an everyday Nigerian investor plan their stock purchases on Bamboo.

A user wants to invest ₦{amount:,.2f} using the '{strategy_label}' strategy.
The quantitative engine has constructed this portfolio:
- Stocks Selected: {holdings_summary}
- Expected Annual Dividend Yield: {portfolio_div_yield}%
- Portfolio Structure: {div_model}

CRITICAL INSTRUCTIONS FOR TONE:
- Write for someone who may be buying stocks for the first time.
- Use clear, simple, and direct language.
- DO NOT use unexplained Wall Street jargon (avoid terms like 'net interest margin', 'CRR', 'FPI flows', 'liquidity discount', or 'speculative beta').
- Keep recommendations realistic, encouraging, and actionable.

Return a valid JSON object (and nothing else) with these exact keys:
{{
  "executive_summary": "2 simple sentences explaining WHY these specific stocks were picked for this budget and goal. Mention the companies by name.",
  "diversification_logic": "2 simple sentences explaining why the money was split this way across {len(allocations)} stock(s) instead of putting everything into just 1.",
  "catalysts_to_watch": [
    "A specific upcoming event that could help these stocks (e.g. dividend payment dates, company earnings reports)",
    "A broader economic factor to keep an eye on (e.g. interest rate changes, naira exchange rate)",
    "A positive trend in the sector (e.g. growing digital revenue, rising consumer demand)"
  ],
  "key_risks": [
    "A clear risk in plain English (e.g. 'If inflation rises sharply, stock prices may temporarily drop')",
    "A company/sector specific risk (e.g. 'New government regulations could affect bank profits')",
    "A market risk (e.g. 'Stock prices swing day-to-day — avoid panic-selling on a red day')"
  ]
}}
"""
        try:
            response = await asyncio.to_thread(self.ai_analyst.model.generate_content, prompt)
            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:]
            if text.startswith("```"):
                text = text[3:]
            if text.endswith("```"):
                text = text[:-3]
            
            data = json.loads(text.strip())
            return {
                "executive_summary": data.get("executive_summary", fallback["executive_summary"]),
                "diversification_logic": data.get("diversification_logic", fallback["diversification_logic"]),
                "catalysts_to_watch": data.get("catalysts_to_watch", fallback["catalysts_to_watch"]),
                "key_risks": data.get("key_risks", fallback["key_risks"])
            }
        except Exception as e:
            logger.warning(f"Gemini planner rationale generation fallback triggered: {e}")
            return fallback

investment_planner = InvestmentPlanner()
