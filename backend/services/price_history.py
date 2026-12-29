import logging
from datetime import datetime
from typing import Any, Dict

from ..config import settings
from ..models.supabase_db import supabase_db
from .ngx_data import NGXDataService, WAT

logger = logging.getLogger(__name__)

data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)


async def record_daily_price_snapshot(trigger_source: str = "scheduler") -> Dict[str, Any]:
    """
    Records one market-wide daily close snapshot into public.price_history.

    This is the free-plan substitute for NGN Market's plan-gated historical
    chart endpoint. It runs after the NGX close, costs a single API call, and
    is idempotent: rows are upserted on (ticker, trade_date).
    """
    if not settings.ENABLE_PRICE_SNAPSHOTS:
        return {"status": "skipped", "reason": "disabled"}

    lagos_now = datetime.now(WAT)
    if lagos_now.weekday() >= 5:
        return {"status": "skipped", "reason": "market_closed_weekend", "source": trigger_source}
    if (lagos_now.hour, lagos_now.minute) < (15, 0):
        return {"status": "skipped", "reason": "market_not_closed", "source": trigger_source}
    if settings.USE_MOCK_DATA:
        return {"status": "skipped", "reason": "mock_data_mode", "source": trigger_source}

    rows = await data_service.fetch_daily_snapshot_rows()
    if not rows:
        logger.warning(f"[{trigger_source}] Daily price snapshot returned no rows.")
        return {"status": "empty", "rows": 0, "source": trigger_source}

    saved = await supabase_db.upsert_price_history(rows)
    if saved:
        logger.info(f"[{trigger_source}] Recorded {saved} daily price bars for {lagos_now.strftime('%Y-%m-%d')}.")
    else:
        logger.warning(
            f"[{trigger_source}] Fetched {len(rows)} bars but could not persist them. "
            "Confirm public.price_history exists (supabase/supabase_price_history.sql)."
        )

    return {
        "status": "completed" if saved else "write_failed",
        "rows": len(rows),
        "saved": saved,
        "date": lagos_now.strftime("%Y-%m-%d"),
        "source": trigger_source,
    }
