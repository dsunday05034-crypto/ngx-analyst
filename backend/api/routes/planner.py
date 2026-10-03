from fastapi import APIRouter, HTTPException, Body, Request
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
import logging
from ...services.investment_planner import investment_planner
from ..auth import get_current_user_optional

logger = logging.getLogger(__name__)

router = APIRouter()

class AllocationRequest(BaseModel):
    amount: float = Field(..., gt=0, le=500000000, example=250000.0)
    strategy: str = Field(default="balanced", example="balanced")
    risk_tolerance: str = Field(default="moderate", example="moderate")

@router.post("/allocate")
async def generate_allocation(request: Request, payload: AllocationRequest) -> Dict[str, Any]:
    """
    Generates a real-time capital allocation blueprint for Nigerian equities.
    Member-only feature: requires a valid authenticated session.
    """
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in or create an account to generate personalized investment blueprints."
        )

    try:
        plan = await investment_planner.generate_plan(
            amount=payload.amount,
            strategy=payload.strategy,
            risk_tolerance=payload.risk_tolerance
        )
        return {"success": True, "data": plan}
    except Exception as e:
        logger.error(f"Error in investment planner route: {e}")
        raise HTTPException(status_code=500, detail="Failed to calculate investment allocation")
