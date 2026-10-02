from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from ...models.supabase_db import supabase_db
from ...services.ngx_data import NGXDataService
from ...config import settings
from ..auth import get_current_user_optional

router = APIRouter()
data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)

class WatchlistItemCreate(BaseModel):
    ticker: str = Field(..., example="MTN")
    target_high: Optional[float] = Field(default=None, example=950.0)
    target_low: Optional[float] = Field(default=None, example=800.0)

def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    if auth and auth.startswith("Bearer "):
        return auth[7:].strip()
    return request.cookies.get("sb-access-token")

@router.get("")
@router.get("/")
async def get_watchlist(request: Request) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        return {
            "watchlist": [],
            "count": 0,
            "is_authenticated": False,
            "user_email": None
        }

    user_id = user["id"]
    token = _extract_token(request)

    raw_items = await supabase_db.get_watchlist_items(user_id=user_id, user_token=token)
    enriched = []

    for item in raw_items:
        ticker = item["ticker"]
        live_info = await data_service.get_stock_price(ticker)
        price = float(live_info["price"]) if live_info and live_info.get("price") else 0.0
        change = float(live_info.get("change", 0.0)) if live_info else 0.0

        target_high = float(item["target_price_high"]) if item.get("target_price_high") else None
        target_low = float(item["target_price_low"]) if item.get("target_price_low") else None

        alert_status = "NORMAL"
        alert_msg = ""
        if target_high and price >= target_high:
            alert_status = "ALERT_HIGH"
            alert_msg = f"Price target ₦{target_high:,.2f} reached or exceeded!"
        elif target_low and price > 0 and price <= target_low:
            alert_status = "ALERT_LOW"
            alert_msg = f"Price dropped below dip buy target ₦{target_low:,.2f}!"

        enriched.append({
            "id": str(item.get("id", "")),
            "ticker": ticker,
            "name": item.get("name") or (live_info.get("name") if live_info else ticker),
            "sector": live_info.get("sector", "Unknown") if live_info else "Unknown",
            "price": price,
            "change": change,
            "target_price_high": target_high,
            "target_price_low": target_low,
            "alert_status": alert_status,
            "alert_message": alert_msg,
            "added_at": item.get("created_at") or item.get("added_at")
        })

    return {
        "watchlist": enriched,
        "count": len(enriched),
        "is_authenticated": True,
        "user_email": user.get("email")
    }

@router.post("")
@router.post("/")
async def add_to_watchlist(request: Request, payload: WatchlistItemCreate) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in to save stocks to your personal watchlist."
        )

    user_id = user["id"]
    token = _extract_token(request)

    ticker_clean = payload.ticker.strip().upper()
    company_info = await data_service.get_company_info(ticker_clean)
    name = company_info.get("name", ticker_clean) if company_info else ticker_clean
    ticker_resolved = company_info.get("ticker", ticker_clean) if company_info else ticker_clean

    await supabase_db.add_watchlist_item(
        user_id=user_id,
        ticker=ticker_resolved,
        name=name,
        target_high=payload.target_high,
        target_low=payload.target_low,
        user_token=token
    )

    return {"success": True, "ticker": ticker_resolved, "name": name}

@router.delete("/{ticker}")
async def remove_from_watchlist(request: Request, ticker: str) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in to manage your watchlist."
        )

    user_id = user["id"]
    token = _extract_token(request)

    deleted = await supabase_db.delete_watchlist_item(ticker=ticker, user_id=user_id, user_token=token)
    if not deleted:
        raise HTTPException(status_code=404, detail="Stock not in watchlist")
    return {"success": True, "ticker": ticker.upper()}

@router.get("/status/{ticker}")
async def check_status(request: Request, ticker: str) -> Dict[str, Any]:
    user = await get_current_user_optional(request)
    if not user:
        return {"ticker": ticker.upper(), "watched": False, "is_authenticated": False}

    user_id = user["id"]
    token = _extract_token(request)

    items = await supabase_db.get_watchlist_items(user_id=user_id, user_token=token)
    is_watched = any(item.get("ticker", "").upper() == ticker.upper() for item in items)
    return {"ticker": ticker.upper(), "watched": is_watched, "is_authenticated": True}
