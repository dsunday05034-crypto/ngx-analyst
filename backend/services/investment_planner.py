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
            info, price_res = await asyncio.gather(
                self.data_service.get_company_info(ticker),
                self.data_service.get_stock_price(ticker)
            )
            info = info or {}
            price_res = price_res or {}
            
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
                    "TRANSCOHOT": 2.5,
                    "NESTLE": 4.0,
                    "BUAFOODS": 3.5,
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

    @staticmethod
    def _normalize_sector(sector: str) -> str:
        """Canonicalize NGX sector names so portfolio holdings and candidate pools match reliably."""
        s = (sector or "Other").strip().lower()
        if any(k in s for k in ("ict", "telecom")):
            return "ICT / Telecommunications"
        if any(k in s for k in ("bank", "financial", "insurance")):
            return "Financial Services"
        if any(k in s for k in ("industrial", "cement", "building")):
            return "Industrial Goods"
        if any(k in s for k in ("oil", "gas", "petroleum", "energy")):
            return "Oil & Gas"
        if any(k in s for k in ("consumer", "food", "beverage")):
            return "Consumer Goods"
        if any(k in s for k in ("service", "hospitality", "hotel")):
            return "Services"
        return (sector or "Other").strip() or "Other"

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

    async def generate_plan(
        self,
        amount: float,
        strategy: str = "balanced",
        risk_tolerance: str = "moderate",
        existing_holdings: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Executes real-time mathematical allocation, share count calculation,
        and generates tailored AI executive insights.
        If existing_holdings is provided and non-empty, creates a portfolio-aware reinvestment plan.
        """
        if amount <= 0:
            amount = 100000.0

        if existing_holdings and len(existing_holdings) > 0:
            return await self._generate_reinvestment_plan(
                amount=amount,
                strategy=strategy,
                risk_tolerance=risk_tolerance,
                existing_holdings=existing_holdings
            )
        else:
            return await self._generate_standard_plan(
                amount=amount,
                strategy=strategy,
                risk_tolerance=risk_tolerance
            )

    async def _generate_standard_plan(
        self,
        amount: float,
        strategy: str = "balanced",
        risk_tolerance: str = "moderate"
    ) -> Dict[str, Any]:
        """Standard greenfield portfolio generation for new investors."""
        candidates = self._select_portfolio_candidates(amount, strategy)
        
        allocations = []
        total_spent = 0.0
        weighted_yield_sum = 0.0

        # Parallelize fetching of candidate stock data
        tickers = [item["ticker"] for item in candidates]
        stock_data_list = await asyncio.gather(*(self._get_live_stock_data(t) for t in tickers))
        stock_data_map = dict(zip(tickers, stock_data_list))

        for item in candidates:
            ticker = item["ticker"]
            target_pct = item["weight"]
            role = item["role"]
            
            stock_data = stock_data_map.get(ticker) or await self._get_live_stock_data(ticker)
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
                "role": role,
                "action_type": "fresh_buy",
                "action_badge": "✨ New Position",
                "strategic_reason": f"Starter foundation pick for {strategy.title()} objective."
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

        strategy_labels = {
            "dividend": "Dividend Income & Cash Flow",
            "balanced": "Balanced Wealth Builder",
            "growth": "High Growth & Capital Velocity"
        }
        strat_label = strategy_labels.get(strategy.lower(), "Balanced Wealth Builder")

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
            "is_portfolio_aware": False,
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

    async def _generate_reinvestment_plan(
        self,
        amount: float,
        strategy: str,
        risk_tolerance: str,
        existing_holdings: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Smart Reinvestment Engine:
        Evaluates user's existing holdings to decide whether to:
        1. Add volume to existing stocks (average down on quality pullbacks or accumulate high-dividend anchors)
        2. Buy fresh stocks (diversify into missing sectors to cure over-concentration)
        """
        existing_total_value = sum(float(h.get("current_value") or 0.0) for h in existing_holdings)
        combined_wealth = existing_total_value + amount

        # 1. Existing Sector Breakdown (normalized so e.g. 'ICT' matches 'Telecommunications')
        existing_sectors: Dict[str, float] = {}
        for h in existing_holdings:
            sec = self._normalize_sector(h.get("sector") or "Other")
            val = float(h.get("current_value") or 0.0)
            existing_sectors[sec] = existing_sectors.get(sec, 0.0) + val

        # 2. Evaluate each existing holding for "Add Volume" (Accumulation)
        accumulate_candidates: List[Dict[str, Any]] = []
        for h in existing_holdings:
            ticker = (h.get("ticker") or "").strip().upper()
            if not ticker:
                continue

            shares = float(h.get("shares") or 0.0)
            buy_price = float(h.get("buy_price") or 0.0)
            curr_price = float(h.get("current_price") or 0.0)
            pnl_pct = float(h.get("pnl_percent") or 0.0)
            is_falling_knife = bool(h.get("is_falling_knife"))
            eps = float(h.get("eps") or 0.0)
            div_yield = float(h.get("dividend_yield") or 0.0)
            val = float(h.get("current_value") or 0.0)
            sector = self._normalize_sector(h.get("sector") or "Other")

            stock_weight_pct = (val / existing_total_value * 100.0) if existing_total_value > 0 else 0.0
            sector_weight_pct = (existing_sectors.get(sector, 0.0) / existing_total_value * 100.0) if existing_total_value > 0 else 0.0

            # Disqualify from accumulation:
            # - Falling knife (negative earnings on a drop)
            # - Single stock already over 35% of total wealth
            # - Sector already over 45% of total wealth
            if is_falling_knife or (eps < 0 and pnl_pct < 0):
                continue
            if stock_weight_pct > 35.0 or sector_weight_pct > 45.0:
                continue

            # Calculate accumulation suitability score
            score = 50.0
            # Pullback bonus (Quality dip: averaging down saves money!)
            if pnl_pct < 0:
                score += min(abs(pnl_pct) * 2.0, 35.0)
            elif pnl_pct <= 5.0:
                score += 10.0
            else:
                score -= min(pnl_pct * 0.5, 20.0) # Down-prioritize chasing highs

            # Dividend strategy bonus
            if strategy.lower() == "dividend":
                score += (div_yield * 2.5)
            elif strategy.lower() == "growth":
                if eps > 3.0:
                    score += 15.0
            else: # Balanced
                score += (div_yield * 1.5)

            # Room to grow headroom
            score += (35.0 - stock_weight_pct) * 0.5

            accumulate_candidates.append({
                "ticker": ticker,
                "holding": h,
                "score": score,
                "pnl_pct": pnl_pct,
                "div_yield": div_yield,
                "sector": sector,
                "is_pullback": pnl_pct < 0
            })

        accumulate_candidates.sort(key=lambda x: x["score"], reverse=True)

        # 3. Evaluate candidate universe for "Fresh Buy" (Sector Diversification)
        # Universe of premier blue-chip picks across core NGX sectors
        sector_bluechips = {
            "ICT / Telecommunications": [
                {"ticker": "MTNN", "role": "Defensive Telecom & 5G Cash Engine"}
            ],
            "Financial Services": [
                {"ticker": "GTCO", "role": "Tier-1 Premier Institutional Bank"},
                {"ticker": "ZENITHBANK", "role": "High Dividend Yield Anchor"},
                {"ticker": "UBA", "role": "Pan-African High Growth Bank"}
            ],
            "Industrial Goods": [
                {"ticker": "DANGCEM", "role": "Sub-Saharan Infrastructure Anchor"},
                {"ticker": "BUACEMENT", "role": "High-Efficiency Cement Manufacturer"},
                {"ticker": "WAPCO", "role": "High Dividend Building Materials"}
            ],
            "Oil & Gas": [
                {"ticker": "SEPLAT", "role": "Offshore Energy Transition Leader"}
            ],
            "Consumer Goods": [
                {"ticker": "BUAFOODS", "role": "Leading Packaged Food & Sugar Producer"},
                {"ticker": "NESTLE", "role": "Defensive Consumer Staples Franchise"}
            ],
            "Services": [
                {"ticker": "TRANSCOHOT", "role": "Premier Nigerian Hospitality & Tourism Leader"}
            ]
        }

        existing_tickers = set()
        for h in existing_holdings:
            raw_t = (h.get("ticker") or "").strip().upper()
            if raw_t:
                existing_tickers.add(raw_t)
                existing_tickers.add(self.data_service._resolve_ticker(raw_t))

        fresh_candidates: List[Dict[str, Any]] = []
        for sec_name, candidates in sector_bluechips.items():
            # Check how much exposure user currently has in this sector
            sec_val = existing_sectors.get(sec_name, 0.0)
            sec_pct = (sec_val / existing_total_value * 100.0) if existing_total_value > 0 else 0.0

            # If sector is missing or under-weighted (< 15%)
            if sec_pct < 15.0:
                for c in candidates:
                    if c["ticker"] not in existing_tickers:
                        fresh_candidates.append({
                            "ticker": c["ticker"],
                            "role": c["role"],
                            "target_sector": sec_name,
                            "sector_gap": 15.0 - sec_pct
                        })

        # 4. Formulate the capital allocation blueprint
        planned_allocations: List[Dict[str, Any]] = []

        has_accumulate = len(accumulate_candidates) > 0
        has_fresh = len(fresh_candidates) > 0

        if has_accumulate and has_fresh:
            # Both options available: smart hybrid allocation
            if amount < 50000:
                # Small budget: concentrate on single best decision
                top_acc = accumulate_candidates[0]
                if top_acc["is_pullback"]:
                    # Prime dip to average down!
                    planned_allocations.append({
                        "ticker": top_acc["ticker"],
                        "target_pct": 100.0,
                        "action_type": "add_volume",
                        "role": f"Average Down on Quality Pullback ({top_acc['sector']})",
                        "existing_h": top_acc["holding"]
                    })
                else:
                    # Diversify with single fresh pick
                    top_fresh = fresh_candidates[0]
                    planned_allocations.append({
                        "ticker": top_fresh["ticker"],
                        "target_pct": 100.0,
                        "action_type": "fresh_buy",
                        "role": top_fresh["role"],
                        "existing_h": None
                    })
            elif amount <= 300000:
                # Mid budget: 40% Accumulate, 60% Fresh Buy
                top_acc = accumulate_candidates[0]
                top_fresh = fresh_candidates[0]
                planned_allocations.append({
                    "ticker": top_acc["ticker"],
                    "target_pct": 40.0,
                    "action_type": "add_volume",
                    "role": f"Cost-Averaging Accumulation ({top_acc['sector']})",
                    "existing_h": top_acc["holding"]
                })
                planned_allocations.append({
                    "ticker": top_fresh["ticker"],
                    "target_pct": 60.0,
                    "action_type": "fresh_buy",
                    "role": top_fresh["role"],
                    "existing_h": None
                })
            else:
                # Large budget: 2 Accumulate (40%), 2 Fresh (60%)
                acc_slice = accumulate_candidates[:2]
                fresh_slice = fresh_candidates[:2]
                acc_weight_each = round(40.0 / len(acc_slice), 1)
                fresh_weight_each = round(60.0 / len(fresh_slice), 1)

                for item in acc_slice:
                    planned_allocations.append({
                        "ticker": item["ticker"],
                        "target_pct": acc_weight_each,
                        "action_type": "add_volume",
                        "role": f"Accumulate Core Holding ({item['sector']})",
                        "existing_h": item["holding"]
                    })
                for item in fresh_slice:
                    planned_allocations.append({
                        "ticker": item["ticker"],
                        "target_pct": fresh_weight_each,
                        "action_type": "fresh_buy",
                        "role": item["role"],
                        "existing_h": None
                    })

        elif has_fresh and not has_accumulate:
            # User's existing holdings are all over-concentrated or falling knives -> 100% Fresh Diversification!
            fresh_slice = fresh_candidates[:2] if amount >= 100000 else fresh_candidates[:1]
            w_each = round(100.0 / len(fresh_slice), 1)
            for item in fresh_slice:
                planned_allocations.append({
                    "ticker": item["ticker"],
                    "target_pct": w_each,
                    "action_type": "fresh_buy",
                    "role": item["role"],
                    "existing_h": None
                })

        elif has_accumulate and not has_fresh:
            # User already holds all major sectors well-diversified -> Allocate to best accumulation picks!
            acc_slice = accumulate_candidates[:2] if amount >= 100000 else accumulate_candidates[:1]
            w_each = round(100.0 / len(acc_slice), 1)
            for item in acc_slice:
                planned_allocations.append({
                    "ticker": item["ticker"],
                    "target_pct": w_each,
                    "action_type": "add_volume",
                    "role": f"Compound Existing Pillar ({item['sector']})",
                    "existing_h": item["holding"]
                })
        else:
            # Fallback to standard candidates
            fallback_cands = self._select_portfolio_candidates(amount, strategy)
            for item in fallback_cands:
                planned_allocations.append({
                    "ticker": item["ticker"],
                    "target_pct": item["weight"],
                    "action_type": "fresh_buy",
                    "role": item["role"],
                    "existing_h": None
                })

        # 5. Compute whole shares, cost-basis reduction, and naira outlays
        allocations = []
        total_spent = 0.0
        weighted_yield_sum = 0.0

        # Parallelize fetching of all planned allocations
        tickers = [item["ticker"] for item in planned_allocations]
        stock_data_list = await asyncio.gather(*(self._get_live_stock_data(t) for t in tickers))
        stock_data_map = dict(zip(tickers, stock_data_list))

        for item in planned_allocations:
            ticker = item["ticker"]
            target_pct = item["target_pct"]
            action_type = item["action_type"]
            role = item["role"]
            eh = item["existing_h"]

            stock_data = stock_data_map.get(ticker) or await self._get_live_stock_data(ticker)
            price = max(stock_data["price"], 0.1)
            target_naira = amount * (target_pct / 100.0)

            shares = math.floor(target_naira / price)
            if shares < 1 and amount >= price:
                shares = 1

            actual_naira = round(shares * price, 2)
            total_spent += actual_naira

            div_yield = stock_data["dividend_yield"]
            est_annual_div = round(actual_naira * (div_yield / 100.0), 2)
            weighted_yield_sum += (actual_naira * div_yield)

            # Cost basis & averaging calculation for existing holdings
            cost_reduction = 0.0
            new_avg_cost = price
            old_shares = 0.0
            old_avg_price = 0.0
            strategic_reason = ""

            if action_type == "add_volume" and eh:
                old_shares = float(eh.get("shares") or 0.0)
                old_avg_price = float(eh.get("buy_price") or 0.0)
                new_total_shares = old_shares + shares
                if new_total_shares > 0:
                    new_avg_cost = ((old_shares * old_avg_price) + actual_naira) / new_total_shares
                else:
                    new_avg_cost = price
                cost_reduction = round(old_avg_price - new_avg_cost, 2)

                if cost_reduction > 0.05:
                    strategic_reason = f"Averages down your buy price from ₦{old_avg_price:.2f} to ₦{new_avg_cost:.2f} (-₦{cost_reduction:.2f}/sh) on a quality dip."
                else:
                    pct_expand = round((shares / old_shares * 100)) if old_shares > 0 else 100
                    strategic_reason = f"Adds {shares:,.0f} shares (+{pct_expand}%) to compound your position and boost annual dividend cash flow."
                action_badge = "🔄 Add Volume"
            else:
                action_badge = "✨ Fresh Buy"
                strategic_reason = f"Establishes a new position in {stock_data['sector']} to reduce portfolio concentration risk."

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
                "role": role,
                "action_type": action_type,
                "action_badge": action_badge,
                "existing_shares": old_shares,
                "existing_avg_price": round(old_avg_price, 2),
                "new_avg_cost": round(new_avg_cost, 2),
                "cost_reduction": cost_reduction,
                "strategic_reason": strategic_reason
            })

        # Calculate actual percentages based on spent capital
        actual_total = total_spent if total_spent > 0 else amount
        for a in allocations:
            a["actual_percent"] = round((a["total_value"] / actual_total) * 100, 1)

        cash_reserve = round(max(amount - total_spent, 0.0), 2)
        portfolio_div_yield = round(weighted_yield_sum / actual_total, 2) if actual_total > 0 else 6.0
        total_est_annual_dividend = round(sum(a["est_annual_dividend"] for a in allocations), 2)

        add_vol_count = sum(1 for a in allocations if a["action_type"] == "add_volume")
        fresh_buy_count = sum(1 for a in allocations if a["action_type"] == "fresh_buy")

        div_model = "Portfolio-Aware Reinvestment Blueprint"
        div_verdict = f"With ₦{amount:,.0f}, this blueprint balances {add_vol_count} volume addition(s) to lower entry cost with {fresh_buy_count} fresh sector-balancing asset(s)."

        strategy_labels = {
            "dividend": "Dividend Income & Cash Flow",
            "balanced": "Balanced Wealth Builder",
            "growth": "High Growth & Capital Velocity"
        }
        strat_label = strategy_labels.get(strategy.lower(), "Balanced Wealth Builder")

        # Generate Gemini AI Rationale with portfolio awareness
        ai_rationale = await self._generate_ai_rationale(
            amount=amount,
            strategy_label=strat_label,
            allocations=allocations,
            portfolio_div_yield=portfolio_div_yield,
            div_model=div_model,
            existing_holdings=existing_holdings
        )

        return {
            "amount": amount,
            "strategy": strategy,
            "strategy_label": strat_label,
            "risk_tolerance": risk_tolerance,
            "is_portfolio_aware": True,
            "existing_portfolio_value": round(existing_total_value, 2),
            "projected_portfolio_value": round(existing_total_value + total_spent, 2),
            "existing_holdings_count": len(existing_holdings),
            "actions_summary": {
                "add_volume_count": add_vol_count,
                "fresh_buy_count": fresh_buy_count
            },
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
        div_model: str,
        existing_holdings: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """Call Gemini to produce structured executive allocation reasoning with graceful fallback."""
        holdings_summary = ", ".join([f"{a['ticker']} ({a.get('action_badge', 'Buy')} - {a['shares']} shs @ ₦{a['price']})" for a in allocations])
        
        is_reinvestment = existing_holdings is not None and len(existing_holdings) > 0
        existing_summary = ""
        if is_reinvestment:
            existing_summary = ", ".join([
                f"{h.get('ticker')} ({h.get('shares')} shs, avg ₦{h.get('buy_price', 0):.2f}, {h.get('sector')})"
                for h in existing_holdings[:5]
            ])

        fallback = {
            "executive_summary": (
                f"This reinvestment plan deploys your ₦{amount:,.0f} by balancing volume additions into existing quality holdings with fresh sector diversification. "
                f"The target equities offer an estimated {portfolio_div_yield}% annual dividend yield to accelerate compounding cash returns on Bamboo."
                if is_reinvestment else
                f"This plan puts your ₦{amount:,.0f} into {len(allocations)} carefully chosen Nigerian blue-chip stocks using the '{strategy_label}' approach. "
                f"These companies are among the most trusted on the NGX, with an estimated {portfolio_div_yield}% annual dividend payout."
            ),
            "diversification_logic": (
                f"By analyzing what you already own ({existing_summary or 'current holdings'}), this deployment prevents over-concentration and introduces fresh sector balance while lowering your cost basis where beneficial."
                if is_reinvestment else
                f"Your money is spread across {len(allocations)} different companies instead of going all-in on one, protecting your capital balance if one sector slows down."
            ),
            "catalysts_to_watch": [
                "Dividend record dates — accumulating quality shares before the qualification dates secures upcoming cash dividend payouts.",
                "Central Bank (CBN) monetary policy updates — lower interest rate signals usually trigger liquidity inflows into Nigerian equities.",
                "Audited full-year earnings reports — corporate earnings beats typically provide positive price momentum."
            ],
            "key_risks": [
                "Single-sector concentration risk — maintaining balance across banking, telecoms, and industrials guards against policy headwinds.",
                "Inflation and foreign exchange volatility — quality market leaders with pricing power remain the best hedge over a multi-year horizon.",
                "Daily market fluctuations — avoid panic-selling on short-term price pullbacks; stick to long-term wealth compounding."
            ]
        }

        if not self.ai_analyst.model:
            return fallback

        if is_reinvestment:
            prompt = f"""
You are an expert Nigerian wealth advisor helping an investor deploy fresh capital into their existing stock portfolio on Bamboo.

CONTEXT:
- Fresh Cash to Invest: ₦{amount:,.2f}
- Goal / Strategy: {strategy_label}
- Current Holdings: {existing_summary}
- Blueprint Actions: {holdings_summary}
- Target Portfolio Yield: {portfolio_div_yield}%

CRITICAL INSTRUCTIONS FOR TONE:
- Write for a real person building long-term wealth in Nigeria.
- Use clear, encouraging, plain English. Avoid complicated financial jargon.
- Specifically mention why we are ADDING VOLUME to certain stocks (e.g. lowering average cost on quality pullbacks) vs BUYING FRESH ones (e.g. adding missing sectors like Telecoms or Industrials to avoid banking over-concentration).

Return a valid JSON object (and nothing else) with these exact keys:
{{
  "executive_summary": "2 simple sentences explaining WHY this fresh capital was allocated between adding volume to existing stocks and buying fresh ones.",
  "diversification_logic": "2 simple sentences explaining how this deployment improves the overall balance of their existing portfolio.",
  "catalysts_to_watch": [
    "A specific upcoming catalyst (e.g. dividend payout season, earnings release)",
    "A macro factor to watch (e.g. CBN interest rates, inflation)",
    "A sector or company growth driver"
  ],
  "key_risks": [
    "A sector concentration risk in plain English",
    "A market or FX risk",
    "A behavioral risk (e.g. avoiding panic-selling on red days)"
  ]
}}
"""
        else:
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
- DO NOT use unexplained Wall Street jargon.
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
            response = await asyncio.wait_for(
                self.ai_analyst.model.generate_content_async(prompt),
                timeout=15.0
            )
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

