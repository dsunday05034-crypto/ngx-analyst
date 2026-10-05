import logging
import httpx
from typing import Optional
from ..config import settings

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

async def verify_turnstile_token(token: Optional[str], remote_ip: Optional[str] = None) -> bool:
    """
    Verifies a Cloudflare Turnstile token against Cloudflare's siteverify API.
    Returns True if valid or if Turnstile secret key is not configured (graceful dev bypass).
    Returns False if token is invalid, expired, or verification fails.
    """
    secret = settings.TURNSTILE_SECRET_KEY
    if not secret:
        logger.debug("Turnstile verification skipped: TURNSTILE_SECRET_KEY not set")
        return True

    if not token or not token.strip():
        logger.warning("Turnstile verification failed: Empty or missing token")
        return False

    # Cloudflare test secret key support
    if secret.startswith("1x00000000000000000000"):
        return True

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            payload = {
                "secret": secret,
                "response": token.strip(),
            }
            if remote_ip:
                payload["remoteip"] = remote_ip

            res = await client.post(TURNSTILE_VERIFY_URL, data=payload)
            if res.status_code != 200:
                logger.error(f"Turnstile API returned HTTP {res.status_code}: {res.text}")
                return False

            data = res.json()
            is_success = bool(data.get("success", False))
            if not is_success:
                logger.warning(f"Turnstile verification rejected: {data.get('error-codes', [])}")
            else:
                logger.info("Cloudflare Turnstile bot check passed successfully.")
            return is_success

    except Exception as e:
        logger.error(f"Error communicating with Cloudflare Turnstile: {e}")
        # In case of network glitch talking to Cloudflare, log and reject
        return False
