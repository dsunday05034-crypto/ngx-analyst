from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field
from datetime import datetime
from ...models.supabase_db import supabase_db
from ...services.email_notifier import email_notifier
from ...services.opportunity_scanner import opportunity_scanner
from ...services.turnstile import verify_turnstile_token
from ...config import settings
from ..auth import get_current_user_optional
import hashlib
import hmac
import re

router = APIRouter()

def validate_email_format(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))

def get_client_ip(request: Request) -> Optional[str]:
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()
    x_forwarded = request.headers.get("x-forwarded-for")
    if x_forwarded:
        return x_forwarded.split(",")[0].strip()
    return request.client.host if request.client else None

def _verify_cron_secret(request: Request, key: Optional[str] = None) -> bool:
    provided = key or request.headers.get("X-Cron-Key") or request.headers.get("X-Cron-Secret")
    return bool(settings.CRON_SECRET and provided and hmac.compare_digest(provided, settings.CRON_SECRET))

async def _enforce_guest_turnstile(user: Optional[Dict[str, Any]], token: Optional[str], request: Request) -> None:
    if not user:
        is_human = await verify_turnstile_token(token, remote_ip=get_client_ip(request))
        if not is_human:
            raise HTTPException(
                status_code=403,
                detail="Cloudflare bot verification failed. Please complete the verification challenge or sign in."
            )

class SubscribePayload(BaseModel):
    email: str = Field(..., example="investor@gmail.com")
    frequency: Optional[str] = Field(default="daily", example="daily")
    turnstile_token: Optional[str] = Field(default=None, description="Cloudflare Turnstile verification response token")

class SendBriefPayload(BaseModel):
    email: str = Field(..., example="investor@gmail.com")
    turnstile_token: Optional[str] = Field(default=None, description="Cloudflare Turnstile verification response token")

class OpportunityAlertPayload(BaseModel):
    email: str = Field(..., example="investor@gmail.com")
    turnstile_token: Optional[str] = Field(default=None, description="Cloudflare Turnstile verification response token")

class FeedbackPayload(BaseModel):
    email: str = Field(..., example="investor@gmail.com")
    category: str = Field(default="general", example="bug")
    message: str = Field(..., min_length=5, max_length=5000)
    page_url: Optional[str] = Field(default=None)
    turnstile_token: Optional[str] = Field(default=None)

@router.post("/subscribe")
async def subscribe_user(request: Request, payload: SubscribePayload) -> Dict[str, Any]:
    if not validate_email_format(payload.email):
        raise HTTPException(status_code=400, detail="Invalid email format")

    user = await get_current_user_optional(request)
    user_id = user["id"] if user else None

    # Cloudflare Turnstile Bot Verification for guests / unauthenticated users
    await _enforce_guest_turnstile(user, payload.turnstile_token, request)

    await supabase_db.save_subscriber(payload.email, payload.frequency, user_id=user_id)
    return {
        "success": True,
        "message": f"Successfully subscribed {payload.email} to NGX AI investment briefs & breakout alerts!",
        "email": payload.email,
        "frequency": payload.frequency
    }

@router.get("/status")
async def get_subscription_status(request: Request, email: Optional[str] = None) -> Dict[str, Any]:
    """Checks if the authenticated user or email is subscribed in Supabase."""
    user = await get_current_user_optional(request)
    user_id = user["id"] if user else None
    target_email = user.get("email") if user else (email.strip().lower() if email and validate_email_format(email) else None)

    if not user_id and not target_email:
        return {"is_subscribed": False}

    subscribed = await supabase_db.is_subscriber(email=target_email, user_id=user_id)
    return {"is_subscribed": subscribed, "email": target_email}

@router.get("/subscribers")
async def get_subscribers_list(request: Request, key: Optional[str] = None) -> Dict[str, Any]:
    if not _verify_cron_secret(request, key):
        raise HTTPException(status_code=403, detail="Unauthorized access to subscriber list.")
    subscribers = await supabase_db.get_subscribers()
    return {"subscribers": subscribers, "count": len(subscribers)}

@router.post("/send-brief")
async def send_brief(request: Request, payload: SendBriefPayload) -> Dict[str, Any]:
    if not validate_email_format(payload.email):
        raise HTTPException(status_code=400, detail="Invalid email format")

    user = await get_current_user_optional(request)
    user_id = user["id"] if user else None

    # Cloudflare Turnstile Bot Verification for guests / unauthenticated users
    await _enforce_guest_turnstile(user, payload.turnstile_token, request)

    await supabase_db.save_subscriber(payload.email, user_id=user_id)
    result = await email_notifier.send_investment_brief(payload.email)
    await supabase_db.update_subscriber_last_sent(payload.email)
    return result

@router.get("/radar-opportunities")
async def get_radar_opportunities() -> Dict[str, Any]:
    """Scan the entire NGX market for trending/breakout opportunities with near-term upside potential."""
    return await opportunity_scanner.scan_market_for_opportunities()

@router.post("/send-opportunity-alert")
async def send_opportunity_alert(request: Request, payload: OpportunityAlertPayload) -> Dict[str, Any]:
    """Scan the market and email trending/breakout opportunities to the specified user email via Resend."""
    if not validate_email_format(payload.email):
        raise HTTPException(status_code=400, detail="Invalid email format")

    user = await get_current_user_optional(request)
    user_id = user["id"] if user else None

    # Cloudflare Turnstile Bot Verification for guests / unauthenticated users
    await _enforce_guest_turnstile(user, payload.turnstile_token, request)

    await supabase_db.save_subscriber(payload.email, user_id=user_id)
    result = await email_notifier.send_opportunity_radar_alert(payload.email)
    await supabase_db.update_subscriber_last_sent(payload.email)
    return result

@router.post("/cron-scan-and-alert")
@router.get("/cron-scan-and-alert")
async def cron_scan_and_alert(request: Request, key: Optional[str] = None) -> Dict[str, Any]:
    """Autonomous 24/7 Cloud Trigger: Scans NGX and dispatches breakout alerts to all active subscribers."""
    if not _verify_cron_secret(request, key):
        raise HTTPException(status_code=403, detail="Unauthorized cron trigger. Provide valid X-Cron-Key.")

    # 1. Scan market
    radar_data = await opportunity_scanner.scan_market_for_opportunities()
    
    # 2. Fetch all subscribers from Supabase/database
    subscribers = await supabase_db.get_subscribers()
    dispatched = []
    skipped = []
    now = datetime.utcnow()

    for sub in subscribers:
        target_email = sub.get("email")
        if not target_email:
            continue

        # Prevent duplicate sends: strictly enforce at most 1 email every 20 hours
        last_sent = sub.get("last_sent_at")
        if last_sent:
            try:
                if isinstance(last_sent, str):
                    clean_dt = last_sent.replace("Z", "+00:00").split(".")[0]
                    last_dt = datetime.fromisoformat(clean_dt)
                else:
                    last_dt = last_sent
                hours_since = (now - last_dt.replace(tzinfo=None)).total_seconds() / 3600
                if hours_since < 20:
                    skipped.append({"email": target_email, "reason": f"Already sent {hours_since:.1f}h ago (daily cap)"})
                    continue
            except Exception:
                pass

        res = await email_notifier.send_opportunity_radar_alert(target_email)
        dispatched.append({
            "email": target_email,
            "provider": res.get("provider"),
            "success": res.get("success")
        })
        await supabase_db.update_subscriber_last_sent(target_email)

    return {
        "success": True,
        "timestamp": datetime.now().isoformat(),
        "radar_title": radar_data.get("ai_synthesis", {}).get("radar_title"),
        "opportunities_count": radar_data.get("opportunities_found", 0),
        "subscribers_alerted": len(dispatched),
        "dispatched": dispatched
    }

@router.delete("/unsubscribe")
async def unsubscribe_user(request: Request, email: Optional[str] = None, token: Optional[str] = None) -> Dict[str, Any]:
    clean_email = email.strip().lower() if email else None
    if token and clean_email:
        expected_token = hmac.new(
            settings.SECRET_KEY.encode(),
            clean_email.encode(),
            hashlib.sha256
        ).hexdigest()[:16]
        if not hmac.compare_digest(token.strip(), expected_token):
            raise HTTPException(status_code=403, detail="Invalid unsubscribe token")
        target_email = clean_email
    else:
        user = await get_current_user_optional(request)
        if not user or not user.get("email"):
            raise HTTPException(status_code=401, detail="Authentication or valid unsubscribe token required.")
        user_email = user["email"].strip().lower()
        if clean_email and clean_email != user_email:
            raise HTTPException(status_code=403, detail="Cannot unsubscribe a different email address.")
        target_email = user_email

    deleted = await supabase_db.unsubscribe(target_email)
    return {"success": deleted, "email": target_email}

@router.post("/feedback")
async def submit_user_feedback(request: Request, payload: FeedbackPayload) -> Dict[str, Any]:
    """Receives in-app feedback from modal and dispatches directly to admin inbox via Resend."""
    if not validate_email_format(payload.email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address so we can reply to you.")

    if not payload.message or len(payload.message.strip()) < 5:
        raise HTTPException(status_code=400, detail="Message is too short. Please provide a brief explanation (at least 5 characters).")

    user = await get_current_user_optional(request)
    client_ip = get_client_ip(request)

    # Cloudflare Turnstile Bot Verification for all unauthenticated users
    await _enforce_guest_turnstile(user, payload.turnstile_token, request)

    meta = {
        "page_url": payload.page_url or request.headers.get("referer", "App Terminal"),
        "user_ip": client_ip,
        "is_authenticated": bool(user),
        "user_id": user.get("id") if user else None
    }

    result = await email_notifier.send_feedback(
        user_email=payload.email,
        category=payload.category,
        message=payload.message,
        metadata=meta
    )

    return {
        "success": True,
        "message": "Thank you! Your feedback has been sent directly to the development team. We will review and reply to your email shortly.",
        "provider": result.get("provider")
    }

