import logging
import os
from typing import List
from dotenv import load_dotenv

load_dotenv()

_DEFAULT_SECRET_KEY = "ngx-analyst-secure-token-secret-2026"
logger = logging.getLogger(__name__)

class Settings:
    NGN_MARKET_API_KEY: str = os.getenv("NGN_MARKET_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "")
    RESEND_FROM_EMAIL: str = os.getenv("RESEND_FROM_EMAIL", "alerts@danielsunday.name.ng")
    SUPPORT_EMAIL: str = os.getenv("SUPPORT_EMAIL", "support@danielsunday.name.ng")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "support@danielsunday.name.ng")
    NGN_MARKET_BASE_URL: str = 'https://api.ngnmarket.com/v1'
    
    # Supabase Cloud Database & Auth
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    
    # Security & Tokens
    SECRET_KEY: str = os.getenv("SECRET_KEY", _DEFAULT_SECRET_KEY)
    
    # Cloudflare Turnstile Bot Protection
    TURNSTILE_SITE_KEY: str = os.getenv("TURNSTILE_SITE_KEY", "0x4AAAAAAFOQdTKRfgecCPmA")
    TURNSTILE_SECRET_KEY: str = os.getenv("TURNSTILE_SECRET_KEY", "")
    
    # Autonomous Cron Secret
    CRON_SECRET: str = os.getenv("CRON_SECRET", "")

    # Guest AI Quota Limit (Free tier distinct stocks per day)
    GUEST_DAILY_AI_LIMIT: int = int(os.getenv("GUEST_DAILY_AI_LIMIT", "3"))

    # Historical price accumulation (free-plan substitute for gated chart API)
    ENABLE_PRICE_SNAPSHOTS: bool = os.getenv("ENABLE_PRICE_SNAPSHOTS", "true").strip().lower() not in ("0", "false", "no")
    PRICE_HISTORY_MIN_BARS: int = int(os.getenv("PRICE_HISTORY_MIN_BARS", "30"))

    # Allowed CORS Origins
    ALLOWED_ORIGINS: List[str] = [
        "https://analyst.danielsunday.name.ng",
        "http://localhost:8000",
        "http://127.0.0.1:8000"
    ]

    @property
    def USE_MOCK_DATA(self) -> bool:
        return not (
            self.NGN_MARKET_API_KEY and self.NGN_MARKET_API_KEY != 'your_ngn_market_api_key_here' and
            self.GEMINI_API_KEY and self.GEMINI_API_KEY != 'your_gemini_api_key_here'
        )

    @property
    def HAS_SUPABASE(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_ANON_KEY)

settings = Settings()

# Render sets RENDER_EXTERNAL_URL only on public web services, so this guard
# fails the app fast in production without affecting cron jobs or local dev.
_IS_HOSTED_WEB = bool(os.getenv("RENDER_EXTERNAL_URL")) or (
    os.getenv("ENVIRONMENT", "").strip().lower() == "production"
)
_INSECURE_SECRET = settings.SECRET_KEY in ("", _DEFAULT_SECRET_KEY) or len(settings.SECRET_KEY) < 32

if _INSECURE_SECRET:
    if _IS_HOSTED_WEB:
        raise RuntimeError(
            "SECRET_KEY must be set to a strong, unique value (>= 32 chars) in production; "
            "refusing to start with a missing, default, or weak SECRET_KEY."
        )
    logger.warning(
        "SECRET_KEY is using the built-in default or is too short; "
        "set a strong SECRET_KEY (>= 32 chars) in your environment."
    )
