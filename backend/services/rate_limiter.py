import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Set, Optional
from fastapi import Request
from ..config import settings

logger = logging.getLogger(__name__)

# Nigeria WAT Timezone (UTC+1)
WAT = timezone(timedelta(hours=1))

class GuestRateLimiter:
    """
    Lightweight, thread-safe daily rate limiter for unauthenticated guest visitors.
    Tracks distinct stock AI analysis quota per client IP per calendar day (WAT / Lagos time).
    Re-visiting or refreshing an already analyzed stock on the same day does NOT consume extra quota.
    Authenticated Supabase users bypass this entirely.
    """
    def __init__(self):
        # Format: { "ip:YYYY-MM-DD": ["TICKER1", "TICKER2"] }
        self._analyzed_stocks: Dict[str, list] = {}

    def _today_str(self) -> str:
        return datetime.now(WAT).strftime("%Y-%m-%d")

    def get_client_ip(self, request: Request) -> str:
        # 1. Cloudflare header
        cf_ip = request.headers.get("CF-Connecting-IP")
        if cf_ip:
            return cf_ip.strip()

        # 2. X-Forwarded-For header (first IP in chain is original client)
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip

        # 3. X-Real-IP header
        x_real = request.headers.get("X-Real-IP")
        if x_real:
            return x_real.strip()

        # 4. Fallback to direct client host
        if request.client and request.client.host:
            return request.client.host.strip()

        return "unknown_guest"

    def _clean_old_records(self, current_day: str):
        """Removes entries older than 2 days to prevent memory buildup."""
        if len(self._analyzed_stocks) > 2000:
            keys_to_delete = [k for k in self._analyzed_stocks if not k.endswith(current_day)]
            for k in keys_to_delete:
                self._analyzed_stocks.pop(k, None)

    def consume_stock_quota(self, client_ip: str, ticker: str, limit: Optional[int] = None) -> Dict[str, Any]:
        """
        Consumes daily analysis quota for an unauthenticated guest.
        Guests receive up to `limit` total stock analyses per calendar day (WAT).
        Once `limit` (default 3) has been reached, ALL further analysis requests
        (including re-visiting already viewed stocks) are locked until the user signs in.
        """
        if limit is None:
            limit = settings.GUEST_DAILY_AI_LIMIT

        today = self._today_str()
        self._clean_old_records(today)
        key = f"{client_ip}:{today}"
        
        if key not in self._analyzed_stocks:
            self._analyzed_stocks[key] = []

        calls_list = self._analyzed_stocks[key]
        clean_ticker = ticker.strip().upper()

        # If guest already analyzed this specific stock today, allow viewing without consuming extra quota
        if clean_ticker in calls_list:
            used = len(calls_list)
            return {
                "allowed": True,
                "used": used,
                "remaining": max(0, limit - used),
                "limit": limit,
                "already_viewed": True
            }

        # If already at or over limit for new distinct stocks, lock down
        if len(calls_list) >= limit:
            return {
                "allowed": False,
                "used": len(calls_list),
                "remaining": 0,
                "limit": limit
            }

        # Consume 1 analysis credit for this distinct stock
        calls_list.append(clean_ticker)
        used = len(calls_list)

        return {
            "allowed": True,
            "used": used,
            "remaining": max(0, limit - used),
            "limit": limit,
            "already_viewed": False
        }

guest_rate_limiter = GuestRateLimiter()

