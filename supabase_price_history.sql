-- =========================================================================
-- NGX Analyst — Daily Price History (free-plan chart fallback)
-- Execute this script once in the Supabase SQL Editor:
-- https://supabase.com/dashboard/project/vobiwfjfzouwsmacoazl/sql
--
-- Why: NGN Market's historical chart endpoint is plan-gated (HTTP 403
-- PLAN_REQUIRED) on the free tier. The app records one market-wide daily
-- snapshot after the close and reads it back as real (short) history.
--
-- Writes are performed by the backend with the service_role key, which
-- bypasses RLS. No INSERT/UPDATE/DELETE policy is granted to anon or
-- authenticated roles. Reads are public market data.
-- =========================================================================

CREATE TABLE IF NOT EXISTS public.price_history (
    ticker      TEXT        NOT NULL,
    trade_date  DATE        NOT NULL,
    open        NUMERIC(18, 4),
    high        NUMERIC(18, 4),
    low         NUMERIC(18, 4),
    close       NUMERIC(18, 4) NOT NULL,
    volume      BIGINT      DEFAULT 0,
    source      TEXT        DEFAULT 'ngnmarket_snapshot',
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (ticker, trade_date)
);

CREATE INDEX IF NOT EXISTS idx_price_history_ticker_date
    ON public.price_history (ticker, trade_date DESC);

ALTER TABLE public.price_history ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Price history is public market data" ON public.price_history;
CREATE POLICY "Price history is public market data"
    ON public.price_history
    FOR SELECT
    USING (true);

GRANT SELECT ON public.price_history TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.price_history TO service_role;

-- Sanity check after running:
-- SELECT ticker, COUNT(*) FROM public.price_history GROUP BY ticker ORDER BY 2 DESC LIMIT 10;
