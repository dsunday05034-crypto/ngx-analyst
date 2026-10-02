import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    NGN_MARKET_API_KEY: str = os.getenv("NGN_MARKET_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "")
    RESEND_FROM_EMAIL: str = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")
    NGN_MARKET_BASE_URL: str = 'https://api.ngnmarket.com/v1'
    
    # Supabase Cloud Database & Auth
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")
    
    # Autonomous Cron Secret
    CRON_SECRET: str = os.getenv("CRON_SECRET", "")

    # Guest AI Quota Limit (Free tier analyses per day)
    GUEST_DAILY_AI_LIMIT: int = int(os.getenv("GUEST_DAILY_AI_LIMIT", "3"))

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
