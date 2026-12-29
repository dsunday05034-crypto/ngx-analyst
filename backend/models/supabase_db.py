import httpx
import logging
import re
from typing import List, Dict, Any, Optional
from datetime import datetime
from ..config import settings

logger = logging.getLogger(__name__)

class SupabaseDB:
    def __init__(self):
        self.base_url = settings.SUPABASE_URL.rstrip('/') if settings.SUPABASE_URL else ""
        self.rest_url = f"{self.base_url}/rest/v1" if self.base_url else ""
        self.anon_key = settings.SUPABASE_ANON_KEY
        self.service_role_key = settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_ANON_KEY

    def _headers(self, user_token: Optional[str] = None) -> Dict[str, str]:
        auth_bearer = user_token if user_token else self.anon_key
        return {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {auth_bearer}",
            "Content-Type": "application/json",
            "Prefer": "return=representation"
        }

    def _admin_headers(self) -> Dict[str, str]:
        """Headers for backend administrative operations using service role key if configured."""
        key = self.service_role_key
        return {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation"
        }

    async def ping(self) -> bool:
        """
        Lightweight keep-alive ping to Supabase.
        Ensures the database receives activity periodically to prevent free-tier project pausing.
        """
        if not settings.HAS_SUPABASE:
            return False
        url = f"{self.rest_url}/email_subscribers"
        params = {"select": "id", "limit": "1"}
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                res = await client.get(url, params=params, headers=self._admin_headers())
                return res.status_code in (200, 206)
        except Exception as e:
            logger.warning(f"Supabase keep-alive ping error: {e}")
            return False

    # ==========================================
    # PRICE HISTORY (daily snapshot accumulation)
    # ==========================================
    _TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}$")
    _DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

    async def get_price_history(self, ticker: str, limit: int = 400) -> List[Dict[str, Any]]:
        """
        Returns stored daily bars for a ticker in chronological order.
        Empty list when the table has not been created yet or on any error.
        """
        if not settings.HAS_SUPABASE or not ticker:
            return []

        clean_ticker = str(ticker).strip().upper()
        if not self._TICKER_RE.fullmatch(clean_ticker):
            return []

        try:
            safe_limit = max(1, min(int(limit), 2000))
        except (TypeError, ValueError):
            safe_limit = 400

        url = f"{self.rest_url}/price_history"
        params = {
            "ticker": f"eq.{clean_ticker}",
            "select": "trade_date,open,high,low,close,volume",
            "order": "trade_date.desc",
            "limit": str(safe_limit),
        }
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                res = await client.get(url, params=params, headers=self._admin_headers())
                if res.status_code in (200, 206):
                    rows = res.json()
                    return list(reversed(rows)) if isinstance(rows, list) else []
                if res.status_code == 404:
                    logger.debug("Supabase price_history table is not available yet; run supabase/supabase_price_history.sql.")
                else:
                    logger.warning(f"Supabase get_price_history failed: {res.status_code} {res.text[:200]}")
        except Exception as e:
            logger.warning(f"Supabase get_price_history network error: {e}")
        return []

    async def upsert_price_history(self, rows: List[Dict[str, Any]]) -> int:
        """
        Idempotently stores daily bars keyed by (ticker, trade_date).
        Returns the number of rows accepted for upsert (0 on failure).
        """
        if not settings.HAS_SUPABASE or not rows:
            return 0

        clean_by_key: Dict[tuple, Dict[str, Any]] = {}

        def _num(value, fallback):
            try:
                parsed = float(value)
                return parsed if parsed > 0 else fallback
            except (TypeError, ValueError):
                return fallback

        for row in rows:
            if not isinstance(row, dict):
                continue

            ticker = str(row.get("ticker") or "").strip().upper()
            trade_date = str(row.get("trade_date") or "").strip()[:10]
            if not self._TICKER_RE.fullmatch(ticker) or not self._DATE_RE.fullmatch(trade_date):
                continue

            try:
                close = float(row.get("close"))
            except (TypeError, ValueError):
                continue
            if close <= 0:
                continue

            open_p = _num(row.get("open"), close)
            high_p = _num(row.get("high"), max(open_p, close))
            low_p = _num(row.get("low"), min(open_p, close))
            # Guard against inverted OHLC values from upstream feeds.
            high_p = max(high_p, open_p, close, low_p)
            low_p = min(low_p, open_p, close, high_p)

            try:
                volume = max(0, int(float(row.get("volume") or 0)))
            except (TypeError, ValueError):
                volume = 0

            clean_by_key[(ticker, trade_date)] = {
                "ticker": ticker,
                "trade_date": trade_date,
                "open": round(open_p, 4),
                "high": round(high_p, 4),
                "low": round(low_p, 4),
                "close": round(close, 4),
                "volume": volume,
                "source": "ngnmarket_snapshot",
            }

        if not clean_by_key:
            return 0

        url = f"{self.rest_url}/price_history"
        headers = self._admin_headers()
        headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
        payload = list(clean_by_key.values())
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                res = await client.post(
                    url,
                    params={"on_conflict": "ticker,trade_date"},
                    json=payload,
                    headers=headers,
                )
                if res.status_code in (200, 201, 204):
                    return len(payload)
                if res.status_code == 404:
                    logger.warning("Supabase price_history table missing; run supabase/supabase_price_history.sql.")
                else:
                    logger.warning(f"Supabase upsert_price_history failed: {res.status_code} {res.text[:300]}")
        except Exception as e:
            logger.error(f"Supabase upsert_price_history network error: {e}")
        return 0

    # ==========================================
    # PORTFOLIO
    # ==========================================
    async def get_portfolio_items(self, user_id: Optional[str] = None, user_token: Optional[str] = None) -> List[Dict[str, Any]]:
        if not settings.HAS_SUPABASE or not user_id:
            return []

        url = f"{self.rest_url}/portfolio_items"
        params = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    return res.json()
                logger.warning(f"Supabase get_portfolio_items failed: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"Supabase get_portfolio network error: {e}")
        return []

    async def add_portfolio_item(self, user_id: Optional[str], ticker: str, name: str, shares: float, buy_price: float, buy_date: Optional[str], notes: str = "", user_token: Optional[str] = None) -> Dict[str, Any]:
        if not settings.HAS_SUPABASE or not user_id:
            raise ValueError("Authentication required. Cloud storage is mandatory.")

        url = f"{self.rest_url}/portfolio_items"
        payload = {
            "user_id": user_id,
            "ticker": ticker.upper(),
            "shares": float(shares),
            "buy_price": float(buy_price),
            "buy_date": buy_date or datetime.now().strftime("%Y-%m-%d"),
            "notes": str(notes)[:300]
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=payload, headers=self._headers(user_token))
                if res.status_code in (200, 201):
                    data = res.json()
                    return data[0] if isinstance(data, list) and data else payload
                logger.error(f"Supabase add_portfolio_item error: {res.status_code} {res.text}")
                raise RuntimeError(f"Database write failed: {res.status_code}")
        except Exception as e:
            logger.error(f"Supabase add_portfolio exception: {e}")
            raise e

    async def delete_portfolio_item(self, item_id: str, user_id: Optional[str] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id or not item_id:
            return False

        raw_ids = [part.strip() for part in item_id.split(",") if part.strip()]
        if not raw_ids or any(not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in raw_ids):
            return False

        url = f"{self.rest_url}/portfolio_items"
        clean_ids = ",".join(raw_ids)
        if len(raw_ids) > 1:
            params = {"id": f"in.({clean_ids})", "user_id": f"eq.{user_id}"}
        else:
            params = {"id": f"eq.{clean_ids}", "user_id": f"eq.{user_id}"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.delete(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    data = res.json()
                    return isinstance(data, list) and len(data) > 0
                return res.status_code == 204
        except Exception as e:
            logger.error(f"Supabase delete_portfolio error: {e}")
            return False

    # ==========================================
    # WATCHLIST
    # ==========================================
    async def get_watchlist_items(self, user_id: Optional[str] = None, user_token: Optional[str] = None) -> List[Dict[str, Any]]:
        if not settings.HAS_SUPABASE or not user_id:
            return []

        url = f"{self.rest_url}/watchlist_items"
        params = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    return res.json()
                logger.warning(f"Supabase get_watchlist failed: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"Supabase get_watchlist error: {e}")
        return []

    async def add_watchlist_item(self, user_id: Optional[str], ticker: str, name: str, target_high: Optional[float] = None, target_low: Optional[float] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id:
            return False

        url = f"{self.rest_url}/watchlist_items"
        payload = {
            "user_id": user_id,
            "ticker": ticker.upper(),
            "name": name,
            "target_price_high": float(target_high) if target_high else None,
            "target_price_low": float(target_low) if target_low else None
        }
        headers = self._headers(user_token)
        headers["Prefer"] = "resolution=merge-duplicates"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=payload, headers=headers)
                return res.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"Supabase add_watchlist error: {e}")
            return False

    async def delete_watchlist_item(self, ticker: str, user_id: Optional[str] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id or not ticker:
            return False

        url = f"{self.rest_url}/watchlist_items"
        params = {"ticker": f"eq.{ticker.strip().upper()}", "user_id": f"eq.{user_id}"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.delete(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    data = res.json()
                    return isinstance(data, list) and len(data) > 0
                return res.status_code == 204
        except Exception as e:
            logger.error(f"Supabase delete_watchlist error: {e}")
            return False

    # ==========================================
    # EMAIL SUBSCRIBERS
    # ==========================================
    async def save_subscriber(self, email: str, frequency: Optional[str] = None, user_id: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE:
            return False

        clean_email = email.strip().lower()
        url = f"{self.rest_url}/email_subscribers"
        base_payload: Dict[str, Any] = {
            "email": clean_email,
            "is_active": True,
        }
        if frequency is not None:
            base_payload["frequency"] = frequency
        headers = self._admin_headers()
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                # Explicit upsert by email. PostgREST's merge-duplicates only
                # resolves on the primary key, so without a UNIQUE(email)
                # constraint a re-subscribe would insert a duplicate row. Look
                # the address up first to keep subscriber records unique and to
                # avoid depending on a DB constraint for correctness.
                existing = await client.get(
                    url,
                    params={"email": f"eq.{clean_email}", "select": "id", "limit": "1"},
                    headers=headers,
                )
                if existing.status_code == 200 and existing.json():
                    # Only update the owner/frequency when we actually have a
                    # value. A guest re-subscribing an existing address must not
                    # null out the link to the registered account or reset a
                    # weekly subscriber back to the daily default.
                    patch_payload = dict(base_payload)
                    if user_id is not None:
                        patch_payload["user_id"] = user_id
                    res = await client.patch(
                        url,
                        params={"email": f"eq.{clean_email}"},
                        json=patch_payload,
                        headers=headers,
                    )
                else:
                    insert_payload = dict(base_payload)
                    insert_payload.setdefault("frequency", "daily")
                    insert_payload["user_id"] = user_id
                    res = await client.post(url, json=insert_payload, headers=headers)
                return res.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"Supabase save_subscriber error: {e}")
            return False

    async def unsubscribe(self, email: str) -> bool:
        """Deactivates a subscriber email."""
        if not settings.HAS_SUPABASE:
            return False

        clean_email = email.strip().lower()
        url = f"{self.rest_url}/email_subscribers"
        params = {"email": f"eq.{clean_email}"}
        payload = {"is_active": False}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.patch(url, params=params, json=payload, headers=self._admin_headers())
                return res.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Supabase unsubscribe error: {e}")
            return False

    async def is_subscriber(self, email: Optional[str] = None, user_id: Optional[str] = None) -> bool:
        """Checks if a given user_id or email is an active subscriber."""
        if not settings.HAS_SUPABASE:
            return False

        url = f"{self.rest_url}/email_subscribers"
        headers = self._admin_headers()
        
        # Check by user_id first if available
        if user_id:
            try:
                async with httpx.AsyncClient(timeout=6.0) as client:
                    params = {"user_id": f"eq.{user_id}", "is_active": "neq.false", "limit": "1"}
                    res = await client.get(url, params=params, headers=headers)
                    if res.status_code == 200 and len(res.json()) > 0:
                        return True
            except Exception as e:
                logger.error(f"Supabase is_subscriber user_id error: {e}")

        # Check by email
        if email:
            clean_email = email.strip().lower()
            try:
                async with httpx.AsyncClient(timeout=6.0) as client:
                    params = {"email": f"eq.{clean_email}", "is_active": "neq.false", "limit": "1"}
                    res = await client.get(url, params=params, headers=headers)
                    if res.status_code == 200 and len(res.json()) > 0:
                        return True
            except Exception as e:
                logger.error(f"Supabase is_subscriber email error: {e}")

        return False

    async def get_subscribers(self) -> List[Dict[str, Any]]:
        """Admin function to fetch active subscribers for dispatch."""
        if not settings.HAS_SUPABASE:
            return []

        url = f"{self.rest_url}/email_subscribers"
        params = {"is_active": "neq.false"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, params=params, headers=self._admin_headers())
                if res.status_code == 200:
                    return res.json()
        except Exception as e:
            logger.error(f"Supabase get_subscribers error: {e}")
        return []

    async def update_subscriber_last_sent(self, email: str, date_str: Optional[str] = None) -> None:
        if not settings.HAS_SUPABASE:
            return

        clean_email = email.strip().lower()
        url = f"{self.rest_url}/email_subscribers"
        params = {"email": f"eq.{clean_email}"}
        payload = {
            "last_sent_at": datetime.utcnow().isoformat(),
            "last_sent_date": date_str or datetime.utcnow().strftime("%Y-%m-%d")
        }
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.patch(url, params=params, json=payload, headers=self._admin_headers())
        except Exception as e:
            logger.warning(f"Supabase update_subscriber_last_sent error: {e}")

    # ==========================================
    # ACCOUNT LIFECYCLE & 30-DAY GRACE PERIOD
    # ==========================================
    async def schedule_account_deletion(self, user_id: str, user_token: Optional[str] = None) -> bool:
        """Schedules an account for deletion with a 30-day grace period by updating user_metadata."""
        if not settings.HAS_SUPABASE or not user_id:
            return False

        auth_url = f"{self.base_url}/auth/v1/user"
        headers = self._headers(user_token)
        payload = {
            "data": {
                "deletion_status": "pending_deletion",
                "deletion_scheduled_at": datetime.utcnow().isoformat()
            }
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.put(auth_url, json=payload, headers=headers)
                if res.status_code == 200:
                    await self.unsubscribe_by_user_id(user_id)
                    return True
        except Exception as e:
            logger.error(f"Error scheduling account deletion for user {user_id}: {e}")

        # Admin fallback
        admin_url = f"{self.base_url}/auth/v1/admin/users/{user_id}"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                admin_res = await client.put(
                    admin_url,
                    json={"user_metadata": payload["data"]},
                    headers=self._admin_headers()
                )
                if admin_res.status_code == 200:
                    await self.unsubscribe_by_user_id(user_id)
                    return True
        except Exception as e:
            logger.error(f"Admin error scheduling deletion: {e}")
            return False
        return False

    async def restore_account(self, user_id: str, user_token: Optional[str] = None) -> bool:
        """Restores an account during the 30-day grace period, clearing pending deletion flags."""
        if not settings.HAS_SUPABASE or not user_id:
            return False

        auth_url = f"{self.base_url}/auth/v1/user"
        headers = self._headers(user_token)
        payload = {
            "data": {
                "deletion_status": None,
                "deletion_scheduled_at": None
            }
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.put(auth_url, json=payload, headers=headers)
                if res.status_code == 200:
                    return True
        except Exception as e:
            logger.error(f"Error restoring account for user {user_id}: {e}")

        # Admin fallback
        admin_url = f"{self.base_url}/auth/v1/admin/users/{user_id}"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                admin_res = await client.put(
                    admin_url,
                    json={"user_metadata": {"deletion_status": None, "deletion_scheduled_at": None}},
                    headers=self._admin_headers()
                )
                return admin_res.status_code == 200
        except Exception as e:
            logger.error(f"Admin error restoring account: {e}")
            return False

    async def unsubscribe_by_user_id(self, user_id: str) -> bool:
        if not settings.HAS_SUPABASE or not user_id:
            return False
        url = f"{self.rest_url}/email_subscribers"
        params = {"user_id": f"eq.{user_id}"}
        payload = {"is_active": False}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.patch(url, params=params, json=payload, headers=self._admin_headers())
                return res.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Error unlinking email subscriber for user {user_id}: {e}")
            return False

    async def purge_expired_accounts(self) -> int:
        """Finds and permanently deletes accounts whose 30-day grace period has passed."""
        if not settings.HAS_SUPABASE:
            return 0

        admin_list_url = f"{self.base_url}/auth/v1/admin/users?per_page=100"
        purged_count = 0
        now = datetime.utcnow()

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(admin_list_url, headers=self._admin_headers())
                if res.status_code != 200:
                    return 0
                users_data = res.json().get("users", [])

                for u in users_data:
                    meta = u.get("user_metadata", {}) or {}
                    if meta.get("deletion_status") == "pending_deletion":
                        sched_str = meta.get("deletion_scheduled_at")
                        if sched_str:
                            try:
                                clean_dt = sched_str.replace("Z", "+00:00").split(".")[0]
                                sched_dt = datetime.fromisoformat(clean_dt)
                                days_elapsed = (now - sched_dt.replace(tzinfo=None)).total_seconds() / 86400
                                if days_elapsed >= 30:
                                    uid = u.get("id")
                                    await client.delete(f"{self.rest_url}/portfolio_items", params={"user_id": f"eq.{uid}"}, headers=self._admin_headers())
                                    await client.delete(f"{self.rest_url}/watchlist_items", params={"user_id": f"eq.{uid}"}, headers=self._admin_headers())
                                    await client.delete(f"{self.rest_url}/email_subscribers", params={"user_id": f"eq.{uid}"}, headers=self._admin_headers())
                                    del_res = await client.delete(f"{self.base_url}/auth/v1/admin/users/{uid}", headers=self._admin_headers())
                                    if del_res.status_code in (200, 204):
                                        purged_count += 1
                                        logger.info(f"Purged expired account {uid} after 30-day grace period.")
                            except Exception as parse_err:
                                logger.warning(f"Failed to check deletion date for user: {parse_err}")
        except Exception as e:
            logger.error(f"Error purging expired deleted accounts: {e}")

        return purged_count

supabase_db = SupabaseDB()
