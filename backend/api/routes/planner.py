from fastapi import APIRouter, HTTPException, Body, Request
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
import logging
from ...services.investment_planner import investment_planner
from ..auth import get_current_user_optional
from .portfolio import fetch_user_portfolio_holdings

logger = logging.getLogger(__name__)

router = APIRouter()

class AllocationRequest(BaseModel):
    amount: float = Field(..., gt=0, le=500000000, example=250000.0)
    strategy: str = Field(default="balanced", example="balanced")
    risk_tolerance: str = Field(default="moderate", example="moderate")
    include_portfolio: bool = Field(default=True, example=True)

def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    if auth and auth.startswith("Bearer "):
        return auth[7:].strip()
    return request.cookies.get("sb-access-token")

@router.get("/portfolio-status")
async def get_planner_portfolio_status(request: Request) -> Dict[str, Any]:
    """
    Checks if the user has logged portfolio holdings so the Planner
    can display the real-time synchronization badge.
    """
    user = await get_current_user_optional(request)
    if not user:
        return {"has_portfolio": False, "holdings_count": 0, "total_value": 0.0, "tickers": []}
    
    token = _extract_token(request)
    try:
        portfolio_res = await fetch_user_portfolio_holdings(user_id=user["id"], token=token)
        holdings = portfolio_res.get("holdings", [])
        return {
            "has_portfolio": len(holdings) > 0,
            "holdings_count": len(holdings),
            "total_value": portfolio_res.get("summary", {}).get("total_value", 0.0),
            "tickers": [h["ticker"] for h in holdings]
        }
    except Exception as e:
        logger.warning(f"Error checking portfolio status for planner: {e}")
        return {"has_portfolio": False, "holdings_count": 0, "total_value": 0.0, "tickers": []}

@router.post("/allocate")
async def generate_allocation(request: Request, payload: AllocationRequest) -> Dict[str, Any]:
    """
    Generates a real-time capital allocation blueprint for Nigerian equities.
    Member-only feature: requires a valid authenticated session.
    If include_portfolio is True and user has logged holdings, incorporates them
    for smart averaging down and sector de-risking.
    """
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in or create an account to generate personalized investment blueprints."
        )

    existing_holdings = None
    if payload.include_portfolio:
        token = _extract_token(request)
        try:
            portfolio_res = await fetch_user_portfolio_holdings(user_id=user["id"], token=token)
            holdings = portfolio_res.get("holdings", [])
            if len(holdings) > 0:
                existing_holdings = holdings
        except Exception as e:
            logger.warning(f"Failed to fetch portfolio holdings for reinvestment planner: {e}")

    try:
        plan = await investment_planner.generate_plan(
            amount=payload.amount,
            strategy=payload.strategy,
            risk_tolerance=payload.risk_tolerance,
            existing_holdings=existing_holdings
        )
        return {"success": True, "data": plan}
    except Exception as e:
        logger.error(f"Error in investment planner route: {e}")
        raise HTTPException(status_code=500, detail="Failed to calculate investment allocation")

