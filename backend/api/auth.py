import httpx
import logging
import hashlib
import time
from typing import Optional, Dict, Any, Tuple
from fastapi import Request, HTTPException, Security
from fastapi.security import HTTPBearer
from ..config import settings

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)

# In-memory token cache: { sha256(token): (user_dict_or_none, expiry_timestamp) }
_TOKEN_CACHE: Dict[str, Tuple[Optional[Dict[str, Any]], float]] = {}
_VALID_TTL = 60.0    # 60s cache for valid logins
_INVALID_TTL = 15.0  # 15s cache for invalid tokens to mitigate DoS / brute force

def _clean_token_cache():
    if len(_TOKEN_CACHE) > 1000:
        now = time.time()
        expired = [k for k, (_, exp) in _TOKEN_CACHE.items() if exp < now]
        for k in expired:
            _TOKEN_CACHE.pop(k, None)

async def verify_supabase_token(token: str) -> Optional[Dict[str, Any]]:
    """Verifies a Supabase JWT token via Supabase Auth API with memory-safe caching."""
    if not settings.HAS_SUPABASE or not token:
        return None

    now = time.time()
    token_hash = hashlib.sha256(token.encode()).hexdigest()

    # Check cache
    if token_hash in _TOKEN_CACHE:
        cached_user, exp = _TOKEN_CACHE[token_hash]
        if now < exp:
            return cached_user

    _clean_token_cache()

    url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user"
    headers = {
        "Authorization": f"Bearer {token}",
        "apikey": settings.SUPABASE_ANON_KEY
    }
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            res = await client.get(url, headers=headers)
            if res.status_code == 200:
                user = res.json()
                user_dict = {
                    "id": user.get("id"),
                    "email": user.get("email"),
                    "user_metadata": user.get("user_metadata", {})
                }
                _TOKEN_CACHE[token_hash] = (user_dict, now + _VALID_TTL)
                return user_dict
            else:
                # Cache failure briefly to mitigate repeated network storms
                _TOKEN_CACHE[token_hash] = (None, now + _INVALID_TTL)
    except Exception as e:
        logger.warning(f"Error validating Supabase token: {e}")
    return None

async def get_current_user_optional(request: Request) -> Optional[Dict[str, Any]]:
    """Extracts user from Authorization header or cookie, returning None if unauthenticated."""
    auth_header = request.headers.get("Authorization")
    token = None
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    elif "sb-access-token" in request.cookies:
        token = request.cookies.get("sb-access-token")

    if not token:
        return None

    token = token.strip().strip('"').strip("'")
    if not token or token in ("undefined", "null", "None"):
        return None

    return await verify_supabase_token(token)

async def get_current_user_required(request: Request) -> Dict[str, Any]:
    """Requires authentication. Raises 401 if unauthenticated."""
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return user
