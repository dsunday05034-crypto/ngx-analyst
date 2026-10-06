from fastapi import APIRouter, HTTPException, Request, Depends
from typing import Dict, Any, Optional
from datetime import datetime
from ...models.supabase_db import supabase_db
from ..auth import get_current_user_required, security

router = APIRouter()

def _extract_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.replace("Bearer ", "").strip()
    cookie_token = request.cookies.get("sb-access-token")
    if cookie_token:
        return cookie_token.strip()
    return None

@router.get("/status")
async def get_account_status(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user_required)
) -> Dict[str, Any]:
    """Retrieves account lifecycle and deletion status with remaining grace period days."""
    meta = current_user.get("user_metadata", {}) or {}
    status = meta.get("deletion_status")
    scheduled_at = meta.get("deletion_scheduled_at")
    
    if status == "pending_deletion" and scheduled_at:
        try:
            clean_dt = scheduled_at.replace("Z", "+00:00").split(".")[0]
            sched_dt = datetime.fromisoformat(clean_dt)
            now = datetime.utcnow()
            days_elapsed = (now - sched_dt.replace(tzinfo=None)).total_seconds() / 86400
            remaining_days = max(1, 30 - int(days_elapsed))
            return {
                "is_scheduled_for_deletion": True,
                "deletion_scheduled_at": scheduled_at,
                "remaining_days": remaining_days,
                "email": current_user.get("email")
            }
        except Exception:
            pass

    return {
        "is_scheduled_for_deletion": False,
        "deletion_scheduled_at": None,
        "remaining_days": None,
        "email": current_user.get("email")
    }

@router.post("/schedule-deletion")
async def schedule_account_deletion(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user_required)
) -> Dict[str, Any]:
    """Schedules account deletion with a 30-day grace period."""
    user_token = _extract_token_from_request(request)
    user_id = current_user.get("id")
    
    success = await supabase_db.schedule_account_deletion(user_id, user_token=user_token)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to schedule account deletion. Please try again.")

    return {
        "success": True,
        "message": "Your account has been scheduled for deletion. You have a 30-day grace period to log back in and restore it.",
        "remaining_days": 30
    }

@router.post("/restore")
async def restore_account(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user_required)
) -> Dict[str, Any]:
    """Restores an account scheduled for deletion within the 30-day grace period."""
    user_token = _extract_token_from_request(request)
    user_id = current_user.get("id")
    
    success = await supabase_db.restore_account(user_id, user_token=user_token)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to restore account. Please try again.")

    return {
        "success": True,
        "message": "Welcome back! Your account has been fully restored."
    }
