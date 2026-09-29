import httpx
import logging
from typing import Optional, Dict, Any
from fastapi import Request, HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from ..config import settings

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)

async def verify_supabase_token(token: str) -> Optional[Dict[str, Any]]:
    """Verifies a Supabase JWT token via Supabase Auth API."""
    if not settings.HAS_SUPABASE or not token:
        return None

    url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user"
    headers = {
        "Authorization": f"Bearer {token}",
        "apikey": settings.SUPABASE_ANON_KEY
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.get(url, headers=headers)
            if res.status_code == 200:
                user = res.json()
                return {
                    "id": user.get("id"),
                    "email": user.get("email"),
                    "user_metadata": user.get("user_metadata", {})
                }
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

    return await verify_supabase_token(token)

async def get_current_user_required(request: Request) -> Dict[str, Any]:
    """Requires authentication. Raises 401 if unauthenticated."""
    user = await get_current_user_optional(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return user
