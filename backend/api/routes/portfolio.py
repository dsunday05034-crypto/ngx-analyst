from fastapi import APIRouter, HTTPException, Body, Request
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime
import json
import logging
import asyncio
from ...models.supabase_db import supabase_db
from ...services.ngx_data import NGXDataService
from ...services.ai_analyst import AIAnalyst
from ...config import settings
from ..auth import get_current_user_optional

logger = logging.getLogger(__name__)

router = APIRouter()
data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
ai_analyst = AIAnalyst()

class PortfolioItemCreate(BaseModel):
    ticker: str = Field(..., example="MTN")
    shares: float = Field(..., gt=0, example=500)
    buy_price: float = Field(..., gt=0, example=820.0)
    buy_date: Optional[str] = Field(default=None, example="2026-08-15")
    notes: Optional[str] = Field(default="", example="Long-term dividend hold via Bamboo")

def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    if auth and auth.startswith("Bearer "):
        return auth[7:].strip()
    return request.cookies.get("sb-access-token")

async def fetch_user_portfolio_holdings(user_id: str, token: Optional[str] = None) -> Dict[str, Any]:
    """
    Fetches raw transaction lots for a user, aggregates by ticker,
    enriches with live prices and fundamental analysis, and computes portfolio performance.
    """
    raw_items = await supabase_db.get_portfolio_items(user_id=user_id, user_token=token)
    
    # 1. Group raw transaction lots by company ticker
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for item in raw_items:
        t_key = (item.get("ticker") or "").strip().upper()
        if not t_key:
            continue
        if t_key not in grouped:
            grouped[t_key] = []
        grouped[t_key].append(item)

    enriched = []
    total_cost = 0.0
    total_value = 0.0

    # High-Performance Concurrency: Pre-fetch all tickers' quotes and profiles in parallel
    tickers = [t for t, lots in grouped.items() if sum(float(l.get("shares") or 0.0) for l in lots) > 0]
    
    async def _fetch_single_holding_meta(t: str):
        try:
            p_task = data_service.get_stock_price(t)
            c_task = data_service.get_company_info(t)
            price_res, info_res = await asyncio.gather(p_task, c_task, return_exceptions=True)
            p_val = price_res if isinstance(price_res, dict) else None
            c_val = info_res if isinstance(info_res, dict) else {}
            return t, p_val, c_val
        except Exception as err:
            logger.warning(f"Error fetching holding meta for {t}: {err}")
            return t, None, {}

    holding_metas = await asyncio.gather(*(_fetch_single_holding_meta(t) for t in tickers))
    meta_cache = {t: (p, c) for t, p, c in holding_metas}

    for ticker, lots in grouped.items():
        total_shares = sum(float(l.get("shares") or 0.0) for l in lots)
        if total_shares <= 0:
            continue

        company_cost = sum(float(l.get("shares") or 0.0) * float(l.get("buy_price") or 0.0) for l in lots)
        weighted_avg_price = (company_cost / total_shares) if total_shares > 0 else 0.0
        total_cost += company_cost

        # Retrieve pre-fetched live price & company metadata (0ms latency)
        live_info, comp_info = meta_cache.get(ticker, (None, {}))
        comp_info = comp_info or {}
        current_price = float(live_info["price"]) if live_info and live_info.get("price") else weighted_avg_price
        day_change = float(live_info.get("change", 0.0)) if live_info else 0.0

        val = total_shares * current_price
        total_value += val
        pnl = val - company_cost
        pnl_pct = (pnl / company_cost * 100.0) if company_cost > 0 else 0.0

        # Determine holding investment horizon & strategy
        div_y = float(comp_info.get("dividend_yield", 0.0) or 0.0)
        pe_v = float(comp_info.get("pe_ratio", 0.0) or 0.0)
        eps_v = float(comp_info.get("eps", 0.0) or 0.0)
        resolved_name = comp_info.get("name") or (live_info.get("name") if live_info else ticker) or lots[0].get("name") or ticker
        sector_str = (comp_info.get("sector") or (live_info.get("sector", "") if live_info else "") or "").lower()

        is_long_compounder = (div_y >= 5.0) or (("bank" in sector_str or "financial" in sector_str or "telecom" in sector_str or "industrial" in sector_str) and (0 < pe_v <= 22))

        # Golden Rule Dip / Falling Knife Assessment
        is_falling_knife = False
        dip_warning = ""
        knife_badge = ""

        if pnl_pct < -5.0 or day_change < -2.0:
            if eps_v < 0 or pe_v < 0:
                is_falling_knife = True
                knife_badge = "🛑 Falling Knife Alert"
                dip_warning = f"Falling knife risk: Negative earnings (EPS ₦{eps_v:.2f}). Avoid averaging down; consider stop-loss!"
            elif is_long_compounder or eps_v > 2.0:
                knife_badge = "💎 Quality Pullback"
                dip_warning = f"Quality dip: Profitable business (EPS ₦{eps_v:.2f}, Yield {div_y:.1f}%). Safe to hold or accumulate on dips."
            else:
                knife_badge = "⚠️ Watch Support"
                dip_warning = "Pullback in progress. Monitor support levels before deploying additional capital."

        if is_long_compounder:
            h_type = "LONG_TERM"
            h_label = "🏛️ Long-Term Core"
            h_strategy = "Core wealth compounder. Keep holding for dividend payouts and multi-year organic growth on Bamboo."
            h_badge_color = "bg-emerald-50 text-emerald-700 border-emerald-200"
        elif pnl_pct >= 25.0:
            h_type = "SHORT_TERM"
            h_label = "⚡ Short-Term Gain (Take Profit?)"
            h_strategy = f"Up {pnl_pct:+.1f}%. Consider taking partial profits or setting a trailing stop."
            h_badge_color = "bg-amber-50 text-amber-700 border-amber-200"
        elif abs(day_change) >= 2.0:
            h_type = "SHORT_TERM"
            h_label = "⚡ Tactical Swing / Volatile"
            h_strategy = "High volatility momentum position. Monitor resistance targets before adding fresh cash."
            h_badge_color = "bg-purple-50 text-purple-700 border-purple-200"
        else:
            h_type = "LONG_TERM"
            h_label = "🏛️ Long-Term Core Hold"
            h_strategy = "Stable core holding. Keep and compound on Bamboo."
            h_badge_color = "bg-slate-100 text-slate-700 border-slate-200"

        # Construct lots breakdown
        lots_list = [
            {
                "id": str(l["id"]),
                "shares": float(l.get("shares") or 0.0),
                "buy_price": float(l.get("buy_price") or 0.0),
                "cost": round(float(l.get("shares") or 0.0) * float(l.get("buy_price") or 0.0), 2),
                "buy_date": l.get("buy_date") or "",
                "notes": l.get("notes") or ""
            }
            for l in lots
        ]
        all_lot_ids = ",".join([str(l["id"]) for l in lots])

        enriched.append({
            "id": all_lot_ids,
            "primary_id": str(lots[0]["id"]),
            "lot_ids": [str(l["id"]) for l in lots],
            "lots_count": len(lots),
            "lots": lots_list,
            "ticker": ticker,
            "name": resolved_name,
            "sector": comp_info.get("sector") or (live_info.get("sector", "Unknown") if live_info else "Unknown"),
            "shares": total_shares,
            "buy_price": round(weighted_avg_price, 2),
            "current_price": round(current_price, 2),
            "day_change": day_change,
            "cost_basis": round(company_cost, 2),
            "current_value": round(val, 2),
            "pnl": round(pnl, 2),
            "pnl_percent": round(pnl_pct, 2),
            "pe_ratio": pe_v,
            "eps": eps_v,
            "dividend_yield": div_y,
            "buy_date": lots[0].get("buy_date"),
            "notes": lots[0].get("notes") or "",
            "horizon_type": h_type,
            "horizon_label": h_label,
            "horizon_strategy": h_strategy,
            "horizon_badge_color": h_badge_color,
            "is_falling_knife": is_falling_knife,
            "dip_warning": dip_warning,
            "knife_badge": knife_badge
        })

    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100.0) if total_cost > 0 else 0.0

    return {
        "summary": {
            "total_value": total_value,
            "total_cost": total_cost,
            "total_pnl": total_pnl,
            "total_pnl_percent": total_pnl_pct,
            "holdings_count": len(enriched)
        },
        "holdings": enriched
    }

@router.get("")
@router.get("/")
async def get_portfolio(request: Request) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        return {
            "summary": {
                "total_value": 0.0,
                "total_cost": 0.0,
                "total_pnl": 0.0,
                "total_pnl_percent": 0.0,
                "holdings_count": 0,
                "is_authenticated": False,
                "user_email": None
            },
            "holdings": []
        }

    user_id = user["id"]
    token = _extract_token(request)

    res = await fetch_user_portfolio_holdings(user_id=user_id, token=token)
    res["summary"]["is_authenticated"] = True
    res["summary"]["user_email"] = user["email"] if user else None
    return res

@router.post("")
@router.post("/")
async def add_holding(request: Request, payload: PortfolioItemCreate) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in to save holdings to your private cloud portfolio."
        )

    user_id = user["id"]
    token = _extract_token(request)

    ticker_clean = payload.ticker.strip().upper()
    buy_date = payload.buy_date or datetime.now().strftime("%Y-%m-%d")
    
    # Try resolving name
    company_info = await data_service.get_company_info(ticker_clean)
    name = company_info.get("name", ticker_clean) if company_info else ticker_clean
    ticker_resolved = company_info.get("ticker", ticker_clean) if company_info else ticker_clean

    res = await supabase_db.add_portfolio_item(
        user_id=user_id,
        ticker=ticker_resolved,
        name=name,
        shares=payload.shares,
        buy_price=payload.buy_price,
        buy_date=buy_date,
        notes=payload.notes or "",
        user_token=token
    )

    return {"success": True, "id": str(res.get("id", "")), "ticker": ticker_resolved, "name": name}

@router.delete("/{item_id}")
async def remove_holding(request: Request, item_id: str) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in to manage your portfolio."
        )

    user_id = user["id"]
    token = _extract_token(request)

    success = await supabase_db.delete_portfolio_item(item_id=item_id, user_id=user_id, user_token=token)
    if not success:
        raise HTTPException(status_code=404, detail="Holding not found")
    return {"success": True, "deleted_id": item_id}

@router.get("/ai-brief")
async def get_portfolio_ai_brief(request: Request) -> Dict[str, Any]:
    port_data = await get_portfolio(request)
    holdings = port_data.get("holdings", [])
    summary = port_data.get("summary", {})

    if not holdings:
        return {
            "risk_profile": "No Holdings",
            "diversification_score": 0,
            "executive_summary": "Your portfolio is currently empty. Add your Nigerian stock positions above to generate an automated AI portfolio diagnosis.",
            "top_recommendations": ["Log your current stock holdings to get customized advice."],
            "sector_allocation": {}
        }

    # Aggregate sector allocations
    sector_alloc = {}
    tot_val = summary.get("total_value", 1.0) or 1.0
    for h in holdings:
        sec = h.get("sector", "Other")
        sector_alloc[sec] = sector_alloc.get(sec, 0.0) + h.get("current_value", 0.0)

    for sec in sector_alloc:
        sector_alloc[sec] = round((sector_alloc[sec] / tot_val) * 100, 1)

    # Use Gemini if model is configured
    if ai_analyst.model:
        try:
            holdings_summary_str = "\n".join([
                f"- {h['ticker']} ({h['name']}): {h['shares']} shares @ avg ₦{h['buy_price']}, current price ₦{h['current_price']}, Value: ₦{h['current_value']:,.2f}, P/L: {h['pnl_percent']:.2f}%"
                for h in holdings
            ])

            prompt = f"""
You are an expert investment strategist advising an investor on the Nigerian Stock Exchange (NGX).
Evaluate the following portfolio snapshot:

Portfolio Total Value: ₦{summary['total_value']:,.2f}
Total Cost Basis: ₦{summary['total_cost']:,.2f}
Total Unrealized Profit/Loss: ₦{summary['total_pnl']:,.2f} ({summary['total_pnl_percent']:.2f}%)
Sector Allocation Breakdown (%): {json.dumps(sector_alloc)}

Holdings List:
{holdings_summary_str}

CRITICAL INSTRUCTIONS FOR TONE:
- Write in clear, direct, and actionable English that is practical and insightful for all investors.
- Avoid unnecessary Wall Street jargon, and keep all strategic advice direct and easy to execute.
- For recommendations, give 3 practical, step-by-step tips. Prefix each tip with an emoji:
  1) Risk & Spreading Capital (e.g. ⚖️ Spread your risk: Don't let 1 stock dominate the portfolio...)
  2) Dividends & Accumulation (e.g. 💰 Cash champions: How to accumulate solid dividend payers on pullbacks...)
  3) Profit-taking & Capital Protection (e.g. 🎯 Take your profit: Trimming fast-moving or volatile stocks...)

Respond ONLY with a valid JSON object matching this schema:
{{
  "risk_profile": "Conservative" | "Moderate" | "Aggressive" | "High Concentration",
  "diversification_score": <integer from 1 to 100>,
  "executive_summary": "<2 concise paragraphs in clear, objective English explaining the health of the portfolio, sector balance, and NGX market considerations>",
  "top_recommendations": [
    "⚖️ Spread your risk: <clear advice on not letting 1 company take over 40% of their money>",
    "💰 Buy the dip on cash champions: <clear advice on accumulating reliable dividend stocks on pullbacks>",
    "🎯 Take your profits: <clear advice on locking in gains when fast-rising stocks jump 15-25%>"
  ]
}}
Do not include markdown fences or text outside the JSON.
"""
            import asyncio
            res = await asyncio.wait_for(ai_analyst.model.generate_content_async(prompt), timeout=15.0)
            raw = res.text.strip()
            if raw.startswith("```"):
                import re
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            parsed = json.loads(raw)
            parsed["sector_allocation"] = sector_alloc
            return parsed
        except Exception as e:
            logger.warning(f"Portfolio AI brief failed or timed out: {e}")

    # Dynamic Algorithmic Fallback Brief (Derived directly from user holdings)
    pnl_pct = summary.get("total_pnl_percent", 0.0)
    risk = "Moderate" if len(holdings) >= 3 else "High Concentration"
    div_score = min(90, len(holdings) * 22)
    tot_val = summary.get("total_value", 1.0) or 1.0

    dynamic_recs = []

    # 1. Concentration Analysis
    sorted_holdings = sorted(holdings, key=lambda h: h.get("current_value", 0.0), reverse=True)
    top_pos = sorted_holdings[0] if sorted_holdings else None
    if top_pos:
        top_weight = (top_pos.get("current_value", 0.0) / tot_val) * 100
        if top_weight > 40.0:
            dynamic_recs.append(
                f"⚖️ Capital Concentration ({top_pos['ticker']}): {top_pos['name']} represents {top_weight:.1f}% of your total portfolio. Direct future capital into other sectors to prevent single-stock swings from dictating your returns."
            )
        else:
            dynamic_recs.append(
                f"⚖️ Balanced Sizing: Your largest position ({top_pos['ticker']}) sits at a healthy {top_weight:.1f}% allocation. Maintain this disciplined position sizing across future buys."
            )

    # 2. Performance & Tactical Action
    top_winner = max(holdings, key=lambda h: h.get("pnl_percent", 0.0))
    top_loser = min(holdings, key=lambda h: h.get("pnl_percent", 0.0))

    if top_winner.get("pnl_percent", 0.0) >= 15.0:
        dynamic_recs.append(
            f"🎯 Profit Harvest ({top_winner['ticker']}): {top_winner['name']} is up {top_winner['pnl_percent']:+.1f}%. Consider taking partial profits (e.g. 15–20%) to secure realized gains before potential volatility."
        )
    elif top_loser.get("pnl_percent", 0.0) <= -8.0:
        dynamic_recs.append(
            f"💰 Cost-Averaging ({top_loser['ticker']}): {top_loser['name']} is trading at {top_loser['pnl_percent']:.1f}% below your weighted entry. If its fundamentals and earnings remain solid, small incremental buys on dips can effectively lower your average cost."
        )
    else:
        dynamic_recs.append(
            f"💰 Steady Accumulation: Your positions are trading near cost basis ({top_pos['ticker'] if top_pos else 'Holdings'}). Continue holding for dividend eligibility and add shares selectively on pullback days."
        )

    # 3. Sector & Macro Cushion
    num_sectors = len(sector_alloc)
    if num_sectors < 3:
        dynamic_recs.append(
            f"🌐 Sector Diversification: You are currently active across {num_sectors} industry sector(s). Consider deploying fresh capital into uncorrelated sectors (e.g. Banking, Telecoms, or Consumer Goods) to smooth volatility."
        )
    else:
        dynamic_recs.append(
            f"🌐 Sector Coverage: Your assets are deployed across {num_sectors} different sectors. This industry spread protects your overall balance sheet against localized sector downturns."
        )

    return {
        "risk_profile": risk,
        "diversification_score": div_score,
        "executive_summary": (
            f"Your NGX portfolio currently holds {len(holdings)} company position(s) with a total value of ₦{summary['total_value']:,.2f} "
            f"and an overall return of {pnl_pct:+.2f}%. "
            f"{'Your capital is well-distributed across multiple sectors, providing structural defense against isolated pullbacks.' if len(holdings) >= 3 else 'Most of your capital is concentrated in just 1 or 2 companies. Broadening into complementary sectors will enhance portfolio resilience.'} "
            f"Continue tracking your weighted cost basis and upcoming corporate dividend record dates."
        ),
        "top_recommendations": dynamic_recs,
        "sector_allocation": sector_alloc
    }
