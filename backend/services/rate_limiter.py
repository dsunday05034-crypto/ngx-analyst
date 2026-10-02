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
        # Format: { "ip:YYYY-MM-DD": {"TICKER1", "TICKER2"} }
        self._analyzed_stocks: Dict[str, Set[str]] = {}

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
        Consumes quota for a ticker if not already unlocked today.
        Returns:
            allowed: bool
            used: int (distinct stocks analyzed today)
            remaining: int
            limit: int
            already_unlocked: bool (True if this ticker was already viewed today)
        """
        if limit is None:
            limit = settings.GUEST_DAILY_AI_LIMIT

        today = self._today_str()
        self._clean_old_records(today)
        key = f"{client_ip}:{today}"
        
        if key not in self._analyzed_stocks:
            self._analyzed_stocks[key] = set()

        stocks_set = self._analyzed_stocks[key]
        clean_ticker = ticker.strip().upper()

        # If already analyzed today, grant free access
        if clean_ticker in stocks_set:
            used = len(stocks_set)
            return {
                "allowed": True,
                "used": used,
                "remaining": max(0, limit - used),
                "limit": limit,
                "already_unlocked": True
            }

        # Check if limit reached
        if len(stocks_set) >= limit:
            return {
                "allowed": False,
                "used": len(stocks_set),
                "remaining": 0,
                "limit": limit,
                "already_unlocked": False
            }

        # Consume quota for new ticker
        stocks_set.add(clean_ticker)
        used = len(stocks_set)
        return {
            "allowed": True,
            "used": used,
            "remaining": max(0, limit - used),
            "limit": limit,
            "already_unlocked": False
        }

guest_rate_limiter = GuestRateLimiter()

