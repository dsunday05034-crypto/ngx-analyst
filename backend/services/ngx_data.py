import pandas as pd
import numpy as np
import httpx
import logging
import time
import asyncio
import os
import json
from datetime import datetime, timedelta, timezone, date
from typing import Dict, List, Any, Optional
from ..config import settings

logger = logging.getLogger(__name__)

# Map common shorthand/aliases to actual NGX tickers
# NGX Trading Session is Monday-Friday 10:00 - 14:30 WAT (UTC+1)
WAT = timezone(timedelta(hours=1))

def is_ngx_market_open() -> bool:
    """Check whether Nigerian Exchange (NGX) is in active session (Mon-Fri 10:00 - 14:30 WAT)."""
    now_wat = datetime.now(WAT)
    if now_wat.weekday() >= 5:  # Saturday or Sunday
        return False
    hour = now_wat.hour
    minute = now_wat.minute
    if (hour > 10 or (hour == 10 and minute >= 0)) and (hour < 14 or (hour == 14 and minute <= 30)):
        return True
    return False

def get_cache_ttl() -> float:
    """
    Dynamic cache TTL to aggressively conserve external API quota:
    - Active trading session: 1,800s (30 minutes)
    - Outside trading hours (evenings, nights, weekends): 43,200s (12 hours)
    """
    if is_ngx_market_open():
        return 1800.0
    return 43200.0

# Circuit breaker state when monthly provider limit (HTTP 429) is encountered
_QUOTA_BLOCKED_UNTIL: float = 0.0
_QUOTA_NOTICE: str = ""

def is_quota_blocked() -> bool:
    global _QUOTA_BLOCKED_UNTIL
    return time.time() < _QUOTA_BLOCKED_UNTIL

def mark_quota_blocked(notice: str = ""):
    global _QUOTA_BLOCKED_UNTIL, _QUOTA_NOTICE
    _QUOTA_BLOCKED_UNTIL = time.time() + 3600.0  # Pause external calls for 1 hour
    _QUOTA_NOTICE = notice or "Live NGX market feed temporarily paused (Monthly API limit reached — resets Nov 1st)."
    logger.warning(f"NGX API Quota Exceeded. Circuit breaker active until {datetime.fromtimestamp(_QUOTA_BLOCKED_UNTIL).isoformat()}: {_QUOTA_NOTICE}")

def get_quota_notice() -> str:
    global _QUOTA_NOTICE
    return _QUOTA_NOTICE or "Live NGX market feed temporarily paused (Monthly API limit reached — resets Nov 1st)."

# The historical chart endpoint is plan-gated on the free NGN Market tier and
# returns HTTP 403 PLAN_REQUIRED. Remember that for a day so we stop spending
# quota on a call that cannot succeed.
_CHART_GATED_UNTIL: float = 0.0

def is_chart_gated() -> bool:
    return time.time() < _CHART_GATED_UNTIL

def mark_chart_gated(notice: str = ""):
    global _CHART_GATED_UNTIL
    _CHART_GATED_UNTIL = time.time() + 86400.0  # Re-check once per day
    notice = notice or (
        "Historical chart endpoint requires a paid NGN Market plan; "
        "using accumulated daily price history instead."
    )
    logger.warning(
        f"NGN Market chart endpoint is plan-gated until "
        f"{datetime.fromtimestamp(_CHART_GATED_UNTIL).isoformat()}: {notice}"
    )

def _safe_float(value: Any, fallback: float) -> float:
    try:
        parsed = float(value)
        return parsed if parsed > 0 else fallback
    except (TypeError, ValueError):
        return fallback

def _wat_date_from_timestamp(value: Any) -> Optional[date]:
    """Normalises an ISO timestamp from the feed to its West Africa Time trade date."""
    if not value:
        return None
    try:
        raw = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(WAT).date()
    except (TypeError, ValueError):
        return None

TICKER_ALIASES = {
    "MTN": "MTNN",
    "DANGOTE": "DANGCEM",
    "ZENITH": "ZENITHBANK",
    "GTB": "GTCO",
    "GUARANTY": "GTCO",
    "ACCESS": "ACCESSCORP",
    "AIRTEL": "AIRTELAFRI",
    "BUA": "BUACEMENT",
}

# Shared module-level in-memory cache with TTL to eliminate redundant external API hits
_GLOBAL_COMPANY_CACHE: Dict[str, tuple[Dict[str, Any], float]] = {}
_GLOBAL_CHART_CACHE: Dict[str, tuple[pd.DataFrame, float]] = {}
_LAST_KNOWN_PRICES: Dict[str, Dict[str, Any]] = {}
_LAST_KNOWN_COMPANIES: Dict[str, Dict[str, Any]] = {}
_IN_FLIGHT_FETCHES: Dict[str, asyncio.Future] = {}

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "price_cache.json")

def _load_disk_cache():
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data.get("prices"), dict):
                    _LAST_KNOWN_PRICES.update(data["prices"])
                if isinstance(data.get("companies"), dict):
                    _LAST_KNOWN_COMPANIES.update(data["companies"])
    except Exception as e:
        logger.warning(f"Could not load disk price cache: {e}")

def _save_disk_cache():
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "prices": _LAST_KNOWN_PRICES,
                "companies": _LAST_KNOWN_COMPANIES
            }, f, indent=2)
    except Exception as e:
        logger.warning(f"Could not save disk price cache: {e}")

_load_disk_cache()

class NGXDataService:
    def __init__(self, api_key: str = "", use_mock_data: bool = False):
        self.api_key = api_key or settings.NGN_MARKET_API_KEY
        self.use_mock_data = use_mock_data
        self.base_url = settings.NGN_MARKET_BASE_URL
        self.headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        
        self.mock_stocks = {
            "MTNN": {"name": "MTN Nigeria Communications Plc", "sector": "ICT", "price": 863.00, "change": 1.2, "market_cap": 18119168368889, "high_52wk": 915.0, "low_52wk": 422.0},
            "MTN": {"name": "MTN Nigeria Communications Plc", "sector": "ICT", "price": 863.00, "change": 1.2, "market_cap": 18119168368889, "high_52wk": 915.0, "low_52wk": 422.0},
            "DANGCEM": {"name": "Dangote Cement Plc", "sector": "Industrial Goods", "price": 1066.70, "change": -0.5, "market_cap": 17999025653041, "high_52wk": 1189.0, "low_52wk": 527.0},
            "GTCO": {"name": "Guaranty Trust Holding Company Plc", "sector": "Financial Services", "price": 133.50, "change": 0.75, "market_cap": 3930000000000, "high_52wk": 145.0, "low_52wk": 35.0},
            "ZENITHBANK": {"name": "Zenith Bank Plc", "sector": "Financial Services", "price": 134.00, "change": 0.07, "market_cap": 4200000000000, "high_52wk": 148.0, "low_52wk": 34.0},
            "AIRTELAFRI": {"name": "Airtel Africa Plc", "sector": "ICT", "price": 6300.00, "change": 0.0, "market_cap": 23676354475200, "high_52wk": 6300.0, "low_52wk": 2497.0},
            "BUACEMENT": {"name": "BUA Cement Plc", "sector": "Industrial Goods", "price": 309.00, "change": 4.04, "market_cap": 10464085404540, "high_52wk": 460.0, "low_52wk": 151.2},
            "SEPLAT": {"name": "Seplat Energy Plc", "sector": "Oil and Gas", "price": 3850.00, "change": 0.5, "market_cap": 2260000000000, "high_52wk": 4100.0, "low_52wk": 1700.0},
            "NESTLE": {"name": "Nestle Nigeria Plc", "sector": "Consumer Goods", "price": 1100.00, "change": -2.0, "market_cap": 871000000000, "high_52wk": 1400.0, "low_52wk": 800.0},
            "ACCESSCORP": {"name": "Access Holdings Plc", "sector": "Financial Services", "price": 24.20, "change": 3.4, "market_cap": 860000000000, "high_52wk": 30.0, "low_52wk": 16.0},
            "UBA": {"name": "United Bank for Africa Plc", "sector": "Financial Services", "price": 32.50, "change": 1.8, "market_cap": 1110000000000, "high_52wk": 38.0, "low_52wk": 19.0},
        }

        # Only seed initial prices if running in mock test mode so we do not pollute live cache
        if self.use_mock_data:
            for k, v in self.mock_stocks.items():
                if k not in _LAST_KNOWN_PRICES:
                    _LAST_KNOWN_PRICES[k] = {
                        "name": v["name"],
                        "sector": v["sector"],
                        "price": float(v["price"]),
                        "change": float(v.get("change", 0.0))
                    }

    def is_quota_blocked(self) -> bool:
        return is_quota_blocked()

    def get_quota_notice(self) -> str:
        return get_quota_notice()

    def _resolve_ticker(self, ticker: str) -> str:
        clean = ticker.strip().upper()
        return TICKER_ALIASES.get(clean, clean)

    async def _fetch_company_from_api(self, ticker: str) -> Optional[Dict[str, Any]]:
        if self.use_mock_data or not self.api_key:
            return None

        resolved = self._resolve_ticker(ticker)

        if is_quota_blocked():
            if resolved in _LAST_KNOWN_COMPANIES:
                return _LAST_KNOWN_COMPANIES[resolved]
            return None

        now = time.time()
        ttl = get_cache_ttl()
        
        # 1. Fresh cache hit (< dynamic market-hours TTL)
        if resolved in _GLOBAL_COMPANY_CACHE:
            cached_data, cached_time = _GLOBAL_COMPANY_CACHE[resolved]
            if now - cached_time < ttl:
                return cached_data

        # 2. De-duplicate concurrent in-flight requests for the exact same ticker
        if resolved in _IN_FLIGHT_FETCHES:
            try:
                res = await _IN_FLIGHT_FETCHES[resolved]
                if res:
                    return res
            except Exception:
                pass

        # 3. Create a future so concurrent calls share the exact same network request
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        _IN_FLIGHT_FETCHES[resolved] = fut

        try:
            matched = await self._do_network_fetch_company(resolved, ticker)
            if not fut.done():
                fut.set_result(matched)
            return matched
        except Exception as e:
            if not fut.done():
                fut.set_result(None)
            logger.warning(f"Error fetching {ticker} from NGN Market API: {e}")
            if resolved in _LAST_KNOWN_COMPANIES:
                return _LAST_KNOWN_COMPANIES[resolved]
            return None
        finally:
            _IN_FLIGHT_FETCHES.pop(resolved, None)

    async def _do_network_fetch_company(self, resolved: str, ticker: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        try:
            timeout_cfg = httpx.Timeout(8.0, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                response = await client.get(
                    f"{self.base_url}/companies",
                    params={"search": resolved},
                    headers=self.headers
                )
                if response.status_code == 200:
                    result = response.json()
                    if result.get("success") and result.get("data", {}).get("data"):
                        companies = result["data"]["data"]
                        matched = None
                        # Match exact symbol first, then prefix/contains
                        for c in companies:
                            if c.get("symbol", "").upper() in [resolved, ticker.upper()]:
                                matched = c
                                break
                        # If no exact match, return first search result
                        if not matched and companies:
                            matched = companies[0]

                        if matched:
                            _GLOBAL_COMPANY_CACHE[resolved] = (matched, now)
                            _LAST_KNOWN_COMPANIES[resolved] = matched
                            if matched.get("price") is not None:
                                p_val = float(matched.get("price", 0.0))
                                chg_val = float(matched.get("price_change_percent", matched.get("change", 0.0)))
                                _LAST_KNOWN_PRICES[resolved] = {
                                    "name": matched.get("name"),
                                    "sector": matched.get("sector"),
                                    "price": p_val,
                                    "change": chg_val
                                }
                            _save_disk_cache()
                            return matched
                elif response.status_code == 429:
                    try:
                        err_body = response.json()
                        err_msg = err_body.get("message", "Monthly call limit reached.")
                    except Exception:
                        err_msg = "Monthly call limit reached."
                    mark_quota_blocked(f"Live NGX market feed temporarily paused ({err_msg})")
                    if resolved in _LAST_KNOWN_COMPANIES:
                        return _LAST_KNOWN_COMPANIES[resolved]
                    return None
        except Exception as e:
            logger.warning(f"Failed to fetch {ticker} from NGN Market API: {e}")

        # Fallback to last known company data if network stuttered or timed out
        if resolved in _LAST_KNOWN_COMPANIES:
            logger.info(f"Using last known company data for {resolved} after API failure/timeout")
            return _LAST_KNOWN_COMPANIES[resolved]

        return None

    async def fetch_portfolio_quotes(self, tickers: List[str]) -> tuple[Dict[str, Dict[str, Any]], bool]:
        """
        Batch fetches live prices for portfolio tickers in 1 single external call.
        Returns:
            (quotes_dict, is_feed_live)
            quotes_dict maps ticker -> {"price": float, "change": float, "name": str, "sector": str}
        """
        if self.use_mock_data or not self.api_key:
            return {}, False

        if is_quota_blocked():
            return {}, False

        resolved_map = {t: self._resolve_ticker(t) for t in tickers}
        all_resolved = list(set(resolved_map.values()))
        now = time.time()
        ttl = get_cache_ttl()

        # Check if all tickers are already fresh in memory cache
        cached_quotes = {}
        all_cached = True
        for sym in all_resolved:
            if sym in _GLOBAL_COMPANY_CACHE:
                c_data, c_time = _GLOBAL_COMPANY_CACHE[sym]
                if now - c_time < ttl and c_data.get("price"):
                    cached_quotes[sym] = {
                        "price": float(c_data["price"]),
                        "change": float(c_data.get("price_change_percent", c_data.get("change", 0.0))),
                        "name": c_data.get("name", sym),
                        "sector": c_data.get("sector", "Unknown")
                    }
                    continue
            all_cached = False
            break

        if all_cached and len(cached_quotes) == len(all_resolved):
            return cached_quotes, True

        # Perform 1 single batch request (limit=100) to retrieve all major active companies at once
        try:
            timeout_cfg = httpx.Timeout(10.0, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                res = await client.get(
                    f"{self.base_url}/companies",
                    params={"limit": 100},
                    headers=self.headers
                )
                if res.status_code == 200:
                    data = res.json().get("data", {}).get("data", [])
                    for item in data:
                        sym = (item.get("symbol") or "").upper()
                        if sym:
                            _GLOBAL_COMPANY_CACHE[sym] = (item, now)
                            _LAST_KNOWN_COMPANIES[sym] = item
                            if item.get("price") is not None:
                                _LAST_KNOWN_PRICES[sym] = {
                                    "name": item.get("name"),
                                    "sector": item.get("sector"),
                                    "price": float(item.get("price", 0.0)),
                                    "change": float(item.get("price_change_percent", item.get("change", 0.0)))
                                }
                    _save_disk_cache()

                    quotes = {}
                    for orig, sym in resolved_map.items():
                        c_entry = _GLOBAL_COMPANY_CACHE.get(sym) or _GLOBAL_COMPANY_CACHE.get(orig)
                        if c_entry and c_entry[0].get("price"):
                            c_data = c_entry[0]
                            quotes[orig] = {
                                "price": float(c_data["price"]),
                                "change": float(c_data.get("price_change_percent", c_data.get("change", 0.0))),
                                "name": c_data.get("name", orig),
                                "sector": c_data.get("sector", "Unknown")
                            }
                            quotes[sym] = quotes[orig]
                    return quotes, True
                elif res.status_code == 429:
                    try:
                        err_body = res.json()
                        err_msg = err_body.get("message", "Monthly quota exceeded.")
                    except Exception:
                        err_msg = "Monthly call limit reached."
                    mark_quota_blocked(f"Live NGX market feed temporarily paused ({err_msg})")
                    return {}, False
        except Exception as e:
            logger.warning(f"Batch portfolio quote fetch error: {e}")

        return {}, False

    async def search_stocks(self, query: str) -> List[Dict[str, Any]]:
        query_upper = query.strip().upper()
        if not self.use_mock_data and self.api_key and not is_quota_blocked():
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.get(
                        f"{self.base_url}/companies",
                        params={"search": query.strip()},
                        headers=self.headers
                    )
                    if response.status_code == 200:
                        data = response.json()
                        if data.get("success") and data.get("data", {}).get("data"):
                            return [
                                {
                                    "ticker": item.get("symbol"),
                                    "name": item.get("name"),
                                    "price": item.get("price"),
                                    "sector": item.get("sector")
                                }
                                for item in data["data"]["data"]
                            ]
            except Exception as e:
                logger.warning(f"API search failed: {e}. Falling back to mock data.")

        # Fallback to mock search
        results = []
        for ticker, data in self.mock_stocks.items():
            if query_upper in ticker or query_upper in data["name"].upper():
                results.append({"ticker": ticker, "name": data["name"]})
        return results

    async def get_stock_price(self, ticker: str) -> Optional[Dict[str, Any]]:
        resolved = self._resolve_ticker(ticker)
        company_data = await self._fetch_company_from_api(ticker)
        if company_data:
            p_val = float(company_data.get("price", 0.0))
            chg_val = float(company_data.get("price_change_percent", company_data.get("change", 0.0)))
            p_dict = {
                "name": company_data.get("name"),
                "sector": company_data.get("sector"),
                "price": p_val,
                "change": chg_val
            }
            if p_val > 0:
                _LAST_KNOWN_PRICES[resolved] = p_dict
            return p_dict

        # Fallback 1: Last known recorded price from previous successful API calls
        if resolved in _LAST_KNOWN_PRICES:
            return _LAST_KNOWN_PRICES[resolved]
        if ticker.upper() in _LAST_KNOWN_PRICES:
            return _LAST_KNOWN_PRICES[ticker.upper()]

        # Fallback 2: Mock stocks
        if resolved in self.mock_stocks:
            return self.mock_stocks[resolved]
        if ticker.upper() in self.mock_stocks:
            return self.mock_stocks[ticker.upper()]
        return None

    def get_last_known_price(self, ticker: str) -> Optional[Dict[str, Any]]:
        resolved = self._resolve_ticker(ticker)
        if resolved in _LAST_KNOWN_PRICES:
            return _LAST_KNOWN_PRICES[resolved]
        if ticker.upper() in _LAST_KNOWN_PRICES:
            return _LAST_KNOWN_PRICES[ticker.upper()]
        if resolved in self.mock_stocks:
            return self.mock_stocks[resolved]
        if ticker.upper() in self.mock_stocks:
            return self.mock_stocks[ticker.upper()]
        return None

    async def get_company_info(self, ticker: str) -> Optional[Dict[str, Any]]:
        company_data = await self._fetch_company_from_api(ticker)
        resolved = self._resolve_ticker(ticker)
        
        if company_data:
            price = float(company_data.get("price", 0.0))
            shares = company_data.get("shares_outstanding")
            market_cap = company_data.get("market_cap")
            if not market_cap and shares and price:
                market_cap = float(shares) * price
            elif not market_cap:
                market_cap = 500e9

            # Sector-based median multiples on NGX (deterministic, no random jitter)
            sector_lower = str(company_data.get("sector") or "").lower()
            if "bank" in sector_lower or "financial" in sector_lower:
                base_pe, base_yield = 4.8, 6.5
            elif "telecom" in sector_lower or "ict" in sector_lower:
                base_pe, base_yield = 13.5, 5.2
            elif "industrial" in sector_lower or "cement" in sector_lower:
                base_pe, base_yield = 14.0, 4.0
            elif "consumer" in sector_lower or "food" in sector_lower:
                base_pe, base_yield = 18.0, 3.5
            elif "oil" in sector_lower or "petroleum" in sector_lower:
                base_pe, base_yield = 6.2, 7.0
            else:
                base_pe, base_yield = 9.5, 5.0

            pe_raw = company_data.get("pe_ratio")
            eps_raw = company_data.get("eps")
            div_raw = company_data.get("dividend_yield")
            is_estimated = not (pe_raw is not None and eps_raw is not None)

            pe_ratio = float(pe_raw or base_pe)
            eps = float(eps_raw or round(price / pe_ratio if pe_ratio > 0 else 5.0, 2))
            dividend_yield = float(div_raw or base_yield)

            return {
                "ticker": company_data.get("symbol", resolved),
                "name": company_data.get("name"),
                "sector": company_data.get("sector", "Unknown"),
                "sub_sector": company_data.get("sub_sector", ""),
                "pe_ratio": float(pe_ratio),
                "eps": float(eps),
                "dividend_yield": float(dividend_yield),
                "is_estimated_fundamentals": is_estimated,
                "market_cap": float(market_cap),
                "52_week_high": float(company_data.get("high_52wk", price * 1.25)),
                "52_week_low": float(company_data.get("low_52wk", price * 0.75)),
                "price": price,
                "change": float(company_data.get("price_change_percent", company_data.get("change", 0.0)))
            }

        if resolved in _LAST_KNOWN_COMPANIES:
            cached_c = _LAST_KNOWN_COMPANIES[resolved]
            c_price = float(cached_c.get("price", 0.0))
            is_estimated = not (cached_c.get("pe_ratio") is not None and cached_c.get("eps") is not None)
            return {
                "ticker": cached_c.get("symbol", resolved),
                "name": cached_c.get("name"),
                "sector": cached_c.get("sector", "Unknown"),
                "sub_sector": cached_c.get("sub_sector", ""),
                "pe_ratio": float(cached_c.get("pe_ratio", 8.5)),
                "eps": float(cached_c.get("eps", round(c_price / 8.5 if c_price > 0 else 5.0, 2))),
                "dividend_yield": float(cached_c.get("dividend_yield", 5.0)),
                "is_estimated_fundamentals": is_estimated,
                "market_cap": float(cached_c.get("market_cap", 500e9)),
                "52_week_high": float(cached_c.get("high_52wk", c_price * 1.25)),
                "52_week_low": float(cached_c.get("low_52wk", c_price * 0.75)),
                "price": c_price,
                "change": float(cached_c.get("price_change_percent", cached_c.get("change", 0.0)))
            }

        if resolved in self.mock_stocks:
            data = self.mock_stocks[resolved]
            price = data["price"]
            return {
                "ticker": resolved,
                "name": data["name"],
                "sector": data["sector"],
                "pe_ratio": 8.5,
                "eps": round(price / 8.5, 2),
                "dividend_yield": 6.2,
                "is_estimated_fundamentals": True,
                "market_cap": float(data.get("market_cap", 500e9)),
                "52_week_high": float(data.get("high_52wk", price * 1.2)),
                "52_week_low": float(data.get("low_52wk", price * 0.8)),
                "price": price,
                "change": float(data.get("change", 0.0))
            }
        return None

    async def get_historical_data(self, ticker: str, period_days: int = 200, base_price: Optional[float] = None) -> pd.DataFrame:
        resolved = self._resolve_ticker(ticker)
        now = time.time()
        ttl = get_cache_ttl()
        if resolved in _GLOBAL_CHART_CACHE:
            cached_df, cached_time = _GLOBAL_CHART_CACHE[resolved]
            if now - cached_time < ttl:
                return cached_df.tail(period_days)

        # 1. Attempt to fetch real OHLCV chart from NGN Market API
        if (
            not self.use_mock_data
            and self.api_key
            and not is_quota_blocked()
            and not is_chart_gated()
        ):
            try:
                url = f"{self.base_url}/companies/{resolved}/chart"
                timeout_cfg = httpx.Timeout(8.0, connect=5.0)
                async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                    res = await client.get(url, params={"period": "1y"}, headers=self.headers)
                    if res.status_code == 200:
                        body = res.json()
                        candles = body.get("data", [])
                        if isinstance(candles, list) and len(candles) >= 15:
                            records = []
                            for c in candles:
                                try:
                                    close_val = float(c.get("close", 0.0) or 0.0)
                                except (TypeError, ValueError):
                                    continue
                                if close_val <= 0:
                                    continue  # Drop missing/zero candles to prevent RSI/MACD corruption
                                try:
                                    records.append({
                                        "date": pd.to_datetime(c.get("date") or c.get("timestamp")),
                                        "open": _safe_float(c.get("open"), close_val),
                                        "high": _safe_float(c.get("high"), close_val),
                                        "low": _safe_float(c.get("low"), close_val),
                                        "close": close_val,
                                        "volume": _safe_float(c.get("volume"), 0.0)
                                    })
                                except (TypeError, ValueError):
                                    continue
                            if len(records) >= 15:
                                df = pd.DataFrame(records).sort_values("date")
                                df.set_index("date", inplace=True)
                                df.attrs["is_simulated"] = False
                                df.attrs["source"] = "live_api"
                                _GLOBAL_CHART_CACHE[resolved] = (df, now)
                                return df.tail(period_days)
                    elif res.status_code == 403:
                        notice = "Historical chart endpoint requires a paid NGN Market plan."
                        try:
                            err = res.json()
                            code = str((err.get("error") or {}).get("code") or err.get("code") or "")
                            if code:
                                notice = f"{notice} ({code})"
                        except Exception:
                            pass
                        mark_chart_gated(notice)
                    elif res.status_code == 429:
                        mark_quota_blocked("Historical chart request hit the monthly API limit.")
            except Exception as e:
                logger.info(f"API chart fetch for {resolved} skipped ({e}). Using stored/simulated history.")

        # 2. Real history accumulated by our own daily snapshot job
        if not self.use_mock_data and settings.HAS_SUPABASE:
            try:
                from ..models.supabase_db import supabase_db

                min_bars = max(5, int(getattr(settings, "PRICE_HISTORY_MIN_BARS", 30) or 30))
                limit = max(period_days, min_bars)
                stored_rows = await supabase_db.get_price_history(resolved, limit=limit)
                if len(stored_rows) >= min_bars:
                    records = []
                    for bar in stored_rows:
                        try:
                            close_val = float(bar.get("close") or 0.0)
                        except (TypeError, ValueError):
                            continue
                        if close_val <= 0:
                            continue
                        open_val = _safe_float(bar.get("open"), close_val)
                        high_val = _safe_float(bar.get("high"), max(open_val, close_val))
                        low_val = _safe_float(bar.get("low"), min(open_val, close_val))
                        records.append({
                            "date": pd.to_datetime(bar.get("trade_date")),
                            "open": open_val,
                            "high": max(high_val, open_val, close_val),
                            "low": min(low_val, open_val, close_val),
                            "close": close_val,
                            "volume": _safe_float(bar.get("volume"), 0.0)
                        })
                    if len(records) >= min_bars:
                        df = pd.DataFrame(records).sort_values("date")
                        df.set_index("date", inplace=True)
                        df.attrs["is_simulated"] = False
                        df.attrs["source"] = "snapshot_history"
                        _GLOBAL_CHART_CACHE[resolved] = (df, now)
                        logger.info(
                            f"Using {len(df)} accumulated daily bars for {resolved} "
                            f"(chart API {'gated' if is_chart_gated() else 'unavailable'})."
                        )
                        return df.tail(period_days)
            except Exception as e:
                logger.warning(f"Stored price history lookup for {resolved} skipped: {e}")

        # 3. Deterministic anchor using real live metrics (Zero random shuffling across restarts)
        if base_price is None:
            price_info = await self.get_stock_price(ticker)
            base_price = price_info["price"] if price_info else 100.0

        dates = [datetime.now() - timedelta(days=i) for i in range(period_days)]
        dates.reverse()

        # Deterministic seed based on ticker MD5 (stable across Python restarts)
        import hashlib
        seed = int(hashlib.md5(resolved.encode()).hexdigest()[:8], 16)
        rng = np.random.RandomState(seed)

        returns = rng.normal(0.0006, 0.016, period_days)
        prices = [base_price * 0.85]
        for r in returns[1:]:
            prices.append(prices[-1] * (1 + r))

        factor = base_price / prices[-1] if prices[-1] != 0 else 1.0
        prices = [max(1.0, round(p * factor, 2)) for p in prices]

        highs = [round(p * (1 + abs(float(rng.normal(0, 0.01)))), 2) for p in prices]
        lows = [round(p * (1 - abs(float(rng.normal(0, 0.01)))), 2) for p in prices]
        opens = [round(p * (1 + float(rng.normal(0, 0.005))), 2) for p in prices]
        volumes = [int(v) for v in rng.lognormal(12.5, 0.8, period_days)]

        df = pd.DataFrame({
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": prices,
            "volume": volumes
        })
        df.set_index("date", inplace=True)
        df.attrs["is_simulated"] = True
        df.attrs["source"] = "simulated"
        return df

    async def fetch_daily_snapshot_rows(self, limit: int = 500) -> List[Dict[str, Any]]:
        """
        One-call market-wide snapshot mapped to daily OHLCV rows for price_history.
        The trade date comes from the feed's last_updated timestamp so a stale
        afternoon feed is stored under the session it actually belongs to.
        """
        if self.use_mock_data or not self.api_key or is_quota_blocked():
            return []

        try:
            timeout_cfg = httpx.Timeout(12.0, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                res = await client.get(
                    f"{self.base_url}/companies",
                    params={"limit": limit},
                    headers=self.headers,
                )
        except Exception as e:
            logger.warning(f"Daily price snapshot fetch failed: {e}")
            return []

        if res.status_code == 429:
            mark_quota_blocked("Daily price snapshot hit the monthly API limit.")
            return []
        if res.status_code != 200:
            logger.warning(f"Daily price snapshot returned HTTP {res.status_code}")
            return []

        try:
            items = res.json().get("data", {}).get("data", []) or []
        except Exception as e:
            logger.warning(f"Daily price snapshot returned invalid JSON: {e}")
            return []

        today_wat = datetime.now(WAT).date()
        rows: List[Dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol") or "").strip().upper()
            if not symbol:
                continue
            close = _safe_float(item.get("price"), 0.0)
            if close <= 0:
                continue

            trade_date = _wat_date_from_timestamp(item.get("last_updated")) or today_wat
            if trade_date > today_wat:
                trade_date = today_wat

            open_p = _safe_float(item.get("prev_close"), close)
            high_p = _safe_float(item.get("day_high"), max(open_p, close))
            low_p = _safe_float(item.get("day_low"), min(open_p, close))
            rows.append({
                "ticker": symbol,
                "trade_date": trade_date.isoformat(),
                "open": round(open_p, 4),
                "high": round(max(high_p, open_p, close), 4),
                "low": round(min(low_p, open_p, close), 4),
                "close": round(close, 4),
                "volume": max(0, int(_safe_float(item.get("volume"), 0.0))),
            })

        return rows

    async def get_market_overview(self) -> Dict[str, Any]:
        """Fetch NGX daily snapshot, top gainers, top losers, and top market cap stocks."""
        now = time.time()
        ttl = get_cache_ttl()
        if hasattr(self, "_market_overview_cache"):
            cached_res, cached_t = self._market_overview_cache
            if now - cached_t < ttl:
                return cached_res

        if is_quota_blocked() and hasattr(self, "_market_overview_cache"):
            return self._market_overview_cache[0]

        snapshot = {
            "asi": 252971.56,
            "asi_change": 404.72,
            "asi_change_percent": 0.13,
            "volume": 59183384,
            "value_traded": 2329771588.65,
            "market_cap": 223637520850590.0,
            "deals": 13139,
            "advancers": 11,
            "decliners": 13
        }

        gainers = []
        losers = []
        top_caps = []
        popular_stocks = {}

        if not self.use_mock_data and self.api_key and not is_quota_blocked():
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    # 1. Snapshot
                    snap_res = await client.get(f"{self.base_url}/market/snapshot", headers=self.headers)
                    if snap_res.status_code == 200:
                        s_data = snap_res.json().get("data", {})
                        breadth = s_data.get("breadth", {})
                        mcap = s_data.get("market_cap", {})
                        total_mcap = mcap.get("total") if isinstance(mcap, dict) else mcap
                        snapshot = {
                            "asi": s_data.get("asi", snapshot["asi"]),
                            "asi_change": s_data.get("asi_change", snapshot["asi_change"]),
                            "asi_change_percent": s_data.get("asi_change_percent", snapshot["asi_change_percent"]),
                            "ytd_asi_change_percent": float(s_data.get("ytd_asi_change_percent", 61.0)),
                            "volume": s_data.get("volume", snapshot["volume"]),
                            "value_traded": s_data.get("value_traded", snapshot["value_traded"]),
                            "market_cap": total_mcap or snapshot["market_cap"],
                            "deals": s_data.get("deals", snapshot["deals"]),
                            "advancers": breadth.get("advancers", snapshot["advancers"]),
                            "decliners": breadth.get("decliners", snapshot["decliners"])
                        }

                    # 2. Companies for gainers, losers, and top caps
                    comp_res = await client.get(f"{self.base_url}/companies", params={"limit": 80}, headers=self.headers)
                    if comp_res.status_code == 200:
                        all_comps = comp_res.json().get("data", {}).get("data", [])
                        valid_comps = [c for c in all_comps if c.get("price")]

                        # Popular stocks real-time price map
                        popular_targets = {"MTNN", "MTN", "DANGCEM", "GTCO", "ZENITHBANK"}
                        popular_stocks = {}
                        for c in valid_comps:
                            sym = c.get("symbol")
                            if sym in popular_targets:
                                popular_stocks[sym] = {
                                    "price": float(c.get("price", 0)),
                                    "change": float(c.get("price_change_percent", 0))
                                }

                        # Sort by price_change_percent
                        with_change = [c for c in valid_comps if c.get("price_change_percent") is not None]
                        sorted_gainers = sorted(with_change, key=lambda x: float(x.get("price_change_percent", 0)), reverse=True)
                        sorted_losers = sorted(with_change, key=lambda x: float(x.get("price_change_percent", 0)))
                        sorted_caps = sorted(valid_comps, key=lambda x: float(x.get("market_cap") or 0), reverse=True)

                        gainers = [
                            {
                                "ticker": c.get("symbol"),
                                "name": c.get("name"),
                                "price": c.get("price"),
                                "change": c.get("price_change_percent", 0),
                                "sector": c.get("sector")
                            }
                            for c in sorted_gainers[:5] if float(c.get("price_change_percent", 0)) > 0
                        ]

                        losers = [
                            {
                                "ticker": c.get("symbol"),
                                "name": c.get("name"),
                                "price": c.get("price"),
                                "change": c.get("price_change_percent", 0),
                                "sector": c.get("sector")
                            }
                            for c in sorted_losers[:5] if float(c.get("price_change_percent", 0)) < 0
                        ]

                        top_caps = [
                            {
                                "ticker": c.get("symbol"),
                                "name": c.get("name"),
                                "price": c.get("price"),
                                "change": c.get("price_change_percent", 0),
                                "market_cap": c.get("market_cap"),
                                "sector": c.get("sector")
                            }
                            for c in sorted_caps[:6]
                        ]
            except Exception as e:
                logger.warning(f"Error fetching market overview: {e}")

        # Fallback if empty
        if not popular_stocks:
            popular_stocks = {
                "MTNN": {"price": 863.00, "change": 1.2},
                "MTN": {"price": 863.00, "change": 1.2},
                "DANGCEM": {"price": 1066.70, "change": -0.5},
                "GTCO": {"price": 133.50, "change": 0.75},
                "ZENITHBANK": {"price": 134.00, "change": 0.07},
            }
        if not gainers:
            gainers = [
                {"ticker": "TRANSCOHOT", "name": "Transcorp Hotels Plc", "price": 105.0, "change": 9.42, "sector": "Services"},
                {"ticker": "BUACEMENT", "name": "BUA Cement Plc", "price": 309.0, "change": 4.04, "sector": "Industrial Goods"},
                {"ticker": "ACCESSCORP", "name": "Access Holdings Plc", "price": 24.2, "change": 3.40, "sector": "Financial Services"},
                {"ticker": "GTCO", "name": "Guaranty Trust Holding Company Plc", "price": 133.5, "change": 0.75, "sector": "Financial Services"},
            ]
        if not losers:
            losers = [
                {"ticker": "FIDELITYBK", "name": "Fidelity Bank Plc", "price": 14.6, "change": -4.57, "sector": "Financial Services"},
                {"ticker": "NESTLE", "name": "Nestle Nigeria Plc", "price": 1100.0, "change": -2.00, "sector": "Consumer Goods"},
                {"ticker": "DANGCEM", "name": "Dangote Cement Plc", "price": 1066.7, "change": -0.50, "sector": "Industrial Goods"},
            ]
        if not top_caps:
            top_caps = [
                {"ticker": "AIRTELAFRI", "name": "Airtel Africa Plc", "price": 6300.0, "change": 0.0, "market_cap": 23676354475200, "sector": "ICT"},
                {"ticker": "MTNN", "name": "MTN Nigeria Communications Plc", "price": 863.0, "change": 1.2, "market_cap": 18119168368889, "sector": "ICT"},
                {"ticker": "DANGCEM", "name": "Dangote Cement Plc", "price": 1066.7, "change": -0.5, "market_cap": 17999025653041, "sector": "Industrial Goods"},
                {"ticker": "BUAFOODS", "name": "BUA Foods Plc", "price": 760.6, "change": 0.0, "market_cap": 13690800000000, "sector": "Consumer Goods"},
            ]

        result = {
            "snapshot": snapshot,
            "top_gainers": gainers,
            "top_losers": losers,
            "top_market_cap": top_caps,
            "popular_stocks": popular_stocks
        }
        self._market_overview_cache = (result, now)
        return result

