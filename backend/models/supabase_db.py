import httpx
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime
from ..config import settings
from . import database as local_db

logger = logging.getLogger(__name__)

class SupabaseDB:
    def __init__(self):
        self.base_url = settings.SUPABASE_URL.rstrip('/') if settings.SUPABASE_URL else ""
        self.rest_url = f"{self.base_url}/rest/v1" if self.base_url else ""
        self.anon_key = settings.SUPABASE_ANON_KEY

    def _headers(self, user_token: Optional[str] = None) -> Dict[str, str]:
        auth_bearer = user_token if user_token else self.anon_key
        return {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {auth_bearer}",
            "Content-Type": "application/json",
            "Prefer": "return=representation"
        }

    # ==========================================
    # PORTFOLIO
    # ==========================================
    async def get_portfolio_items(self, user_id: Optional[str] = None, user_token: Optional[str] = None) -> List[Dict[str, Any]]:
        if not settings.HAS_SUPABASE or not user_id:
            return local_db.get_portfolio_items()

        url = f"{self.rest_url}/portfolio_items"
        params = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    return res.json()
                logger.warning(f"Supabase get_portfolio_items error: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"Supabase get_portfolio error: {e}")
        return local_db.get_portfolio_items()

    async def add_portfolio_item(self, user_id: Optional[str], ticker: str, name: str, shares: float, buy_price: float, buy_date: Optional[str], notes: str = "", user_token: Optional[str] = None) -> Dict[str, Any]:
        if not settings.HAS_SUPABASE or not user_id:
            new_id = local_db.add_portfolio_item(ticker, name, shares, buy_price, buy_date or "", notes)
            return {"id": new_id, "ticker": ticker, "name": name, "shares": shares, "buy_price": buy_price}

        url = f"{self.rest_url}/portfolio_items"
        payload = {
            "user_id": user_id,
            "ticker": ticker.upper(),
            "shares": shares,
            "buy_price": buy_price,
            "buy_date": buy_date or datetime.now().strftime("%Y-%m-%d"),
            "notes": notes
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=payload, headers=self._headers(user_token))
                if res.status_code in (200, 201):
                    data = res.json()
                    return data[0] if isinstance(data, list) and data else payload
                logger.warning(f"Supabase add_portfolio_item error: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"Supabase add_portfolio error: {e}")
        
        # Fallback
        new_id = local_db.add_portfolio_item(ticker, name, shares, buy_price, buy_date or "", notes)
        return {"id": new_id, "ticker": ticker, "name": name, "shares": shares, "buy_price": buy_price}

    async def delete_portfolio_item(self, item_id: str, user_id: Optional[str] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id:
            try:
                return local_db.delete_portfolio_item(int(item_id))
            except Exception:
                return False

        url = f"{self.rest_url}/portfolio_items"
        params = {"id": f"eq.{item_id}", "user_id": f"eq.{user_id}"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.delete(url, params=params, headers=self._headers(user_token))
                return res.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Supabase delete_portfolio error: {e}")
            return False

    # ==========================================
    # WATCHLIST
    # ==========================================
    async def get_watchlist_items(self, user_id: Optional[str] = None, user_token: Optional[str] = None) -> List[Dict[str, Any]]:
        if not settings.HAS_SUPABASE or not user_id:
            return local_db.get_watchlist_items()

        url = f"{self.rest_url}/watchlist_items"
        params = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, params=params, headers=self._headers(user_token))
                if res.status_code == 200:
                    return res.json()
                logger.warning(f"Supabase get_watchlist error: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"Supabase get_watchlist error: {e}")
        return local_db.get_watchlist_items()

    async def add_watchlist_item(self, user_id: Optional[str], ticker: str, name: str, target_high: Optional[float] = None, target_low: Optional[float] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id:
            return local_db.add_watchlist_item(ticker, name, target_high, target_low)

        url = f"{self.rest_url}/watchlist_items"
        payload = {
            "user_id": user_id,
            "ticker": ticker.upper(),
            "name": name,
            "target_price_high": target_high,
            "target_price_low": target_low
        }
        headers = self._headers(user_token)
        headers["Prefer"] = "resolution=merge-duplicates"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=payload, headers=headers)
                return res.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"Supabase add_watchlist error: {e}")
            return local_db.add_watchlist_item(ticker, name, target_high, target_low)

    async def delete_watchlist_item(self, ticker: str, user_id: Optional[str] = None, user_token: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE or not user_id:
            return local_db.delete_watchlist_item(ticker)

        url = f"{self.rest_url}/watchlist_items"
        params = {"ticker": f"eq.{ticker.upper()}", "user_id": f"eq.{user_id}"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.delete(url, params=params, headers=self._headers(user_token))
                return res.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Supabase delete_watchlist error: {e}")
            return local_db.delete_watchlist_item(ticker)

    # ==========================================
    # EMAIL SUBSCRIBERS
    # ==========================================
    async def save_subscriber(self, email: str, frequency: str = "daily", user_id: Optional[str] = None) -> bool:
        if not settings.HAS_SUPABASE:
            return local_db.save_subscriber(email, frequency)

        url = f"{self.rest_url}/email_subscribers"
        payload = {
            "email": email.strip().lower(),
            "frequency": frequency,
            "user_id": user_id
        }
        headers = self._headers()
        headers["Prefer"] = "resolution=merge-duplicates"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=payload, headers=headers)
                return res.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"Supabase save_subscriber error: {e}")
            return local_db.save_subscriber(email, frequency)

    async def get_subscribers(self) -> List[Dict[str, Any]]:
        if not settings.HAS_SUPABASE:
            return local_db.get_subscribers()

        url = f"{self.rest_url}/email_subscribers"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(url, headers=self._headers())
                if res.status_code == 200:
                    return res.json()
        except Exception as e:
            logger.error(f"Supabase get_subscribers error: {e}")
        return local_db.get_subscribers()

    async def update_subscriber_last_sent(self, email: str) -> None:
        local_db.update_subscriber_last_sent(email)
        if not settings.HAS_SUPABASE:
            return

        url = f"{self.rest_url}/email_subscribers"
        params = {"email": f"eq.{email.strip().lower()}"}
        payload = {"last_sent_at": datetime.utcnow().isoformat()}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.patch(url, params=params, json=payload, headers=self._headers())
        except Exception as e:
            logger.warning(f"Supabase update_subscriber_last_sent error: {e}")

supabase_db = SupabaseDB()
