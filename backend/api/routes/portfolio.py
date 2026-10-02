from fastapi import APIRouter, HTTPException, Body, Request
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime
import json
import logging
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

    raw_items = await supabase_db.get_portfolio_items(user_id=user_id, user_token=token)
    enriched = []
    
    total_cost = 0.0
    total_value = 0.0

    for item in raw_items:
        ticker = item["ticker"]
        shares = float(item["shares"])
        buy_price = float(item["buy_price"])
        cost = shares * buy_price
        total_cost += cost

        # Fetch live price
        live_info = await data_service.get_stock_price(ticker)
        current_price = float(live_info["price"]) if live_info and live_info.get("price") else buy_price
        day_change = float(live_info.get("change", 0.0)) if live_info else 0.0

        val = shares * current_price
        total_value += val
        pnl = val - cost
        pnl_pct = (pnl / cost * 100.0) if cost > 0 else 0.0

        # Determine holding investment horizon & strategy
        comp_info = await data_service.get_company_info(ticker) or {}
        div_y = float(comp_info.get("dividend_yield", 0.0) or 0.0)
        pe_v = float(comp_info.get("pe_ratio", 0.0) or 0.0)
        eps_v = float(comp_info.get("eps", 0.0) or 0.0)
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

        enriched.append({
            "id": str(item["id"]),
            "ticker": ticker,
            "name": item.get("name") or (live_info.get("name") if live_info else ticker),
            "sector": live_info.get("sector", "Unknown") if live_info else "Unknown",
            "shares": shares,
            "buy_price": buy_price,
            "current_price": current_price,
            "day_change": day_change,
            "cost_basis": cost,
            "current_value": val,
            "pnl": pnl,
            "pnl_percent": pnl_pct,
            "buy_date": item.get("buy_date"),
            "notes": item.get("notes") or "",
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

    summary = {
        "total_value": total_value,
        "total_cost": total_cost,
        "total_pnl": total_pnl,
        "total_pnl_percent": total_pnl_pct,
        "holdings_count": len(enriched),
        "is_authenticated": user is not None,
        "user_email": user["email"] if user else None
    }

    return {
        "summary": summary,
        "holdings": enriched
    }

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
You are a senior investment strategist and portfolio manager advising a retail investor on the Nigerian Stock Exchange (NGX).
Evaluate the following portfolio snapshot:

Portfolio Total Value: ₦{summary['total_value']:,.2f}
Total Cost Basis: ₦{summary['total_cost']:,.2f}
Total Unrealized Profit/Loss: ₦{summary['total_pnl']:,.2f} ({summary['total_pnl_percent']:.2f}%)
Sector Allocation Breakdown (%): {json.dumps(sector_alloc)}

Holdings List:
{holdings_summary_str}

Respond ONLY with a valid JSON object matching this schema:
{{
  "risk_profile": "Conservative" | "Moderate" | "Aggressive" | "High Concentration",
  "diversification_score": <integer from 1 to 100>,
  "executive_summary": "<2-3 paragraph sharp portfolio evaluation in Nigerian macroeconomic context, addressing sector concentrations and P/L dynamics>",
  "top_recommendations": [
    "<actionable suggestion 1 regarding rebalancing or taking profit>",
    "<actionable suggestion 2 regarding risk hedge or dividend capture>",
    "<actionable suggestion 3 regarding sector opportunities on NGX>"
  ]
}}
Do not include markdown fences or text outside the JSON.
"""
            import asyncio
            res = await asyncio.wait_for(ai_analyst.model.generate_content_async(prompt), timeout=8.0)
            raw = res.text.strip()
            if raw.startswith("```"):
                import re
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            parsed = json.loads(raw)
            parsed["sector_allocation"] = sector_alloc
            return parsed
        except Exception as e:
            logger.warning(f"Portfolio AI brief failed: {e}")

    # Fallback AI Brief
    pnl_pct = summary.get("total_pnl_percent", 0.0)
    risk = "Moderate" if len(holdings) >= 3 else "High Concentration"
    div_score = min(90, len(holdings) * 22)

    return {
        "risk_profile": risk,
        "diversification_score": div_score,
        "executive_summary": f"Your NGX portfolio comprises {len(holdings)} position(s) with an aggregate value of ₦{summary['total_value']:,.2f} and an overall return of {pnl_pct:+.2f}%. {'You have good spread across market sectors.' if len(holdings) >= 3 else 'Your exposure is concentrated in few tickers, increasing specific company risk.'} Maintain strict risk management and watch quarterly earnings filings on NGX.",
        "top_recommendations": [
            "Consider rebalancing if any single holding accounts for more than 40% of total portfolio value.",
            "Utilize market pullbacks on dividend aristocrats (e.g., Tier-1 banks, MTNN) to dollar-cost average.",
            "Set price targets on speculative positions to lock in gains into market strength."
        ],
        "sector_allocation": sector_alloc
    }
