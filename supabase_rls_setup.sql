-- =========================================================================
-- NGX Analyst Supabase Row-Level Security (RLS) & Table Hardening Migration
-- Execute this script directly in your Supabase Project SQL Editor:
-- https://supabase.com/dashboard/project/vobiwfjfzouwsmacoazl/sql
-- =========================================================================

-- 1. PORTFOLIO ITEMS TABLE
ALTER TABLE IF EXISTS public.portfolio_items ENABLE ROW LEVEL SECURITY;

-- Drop existing loose policies if any
DROP POLICY IF EXISTS "Users can view their own portfolio items" ON public.portfolio_items;
DROP POLICY IF EXISTS "Users can insert their own portfolio items" ON public.portfolio_items;
DROP POLICY IF EXISTS "Users can update their own portfolio items" ON public.portfolio_items;
DROP POLICY IF EXISTS "Users can delete their own portfolio items" ON public.portfolio_items;
DROP POLICY IF EXISTS "Enable read access for all users" ON public.portfolio_items;

-- Strictly enforce that users can only select, insert, update, or delete rows where user_id matches their auth UID
CREATE POLICY "Users can view their own portfolio items"
ON public.portfolio_items FOR SELECT
USING (auth.uid() = user_id);

CREATE POLICY "Users can insert their own portfolio items"
ON public.portfolio_items FOR INSERT
WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can update their own portfolio items"
ON public.portfolio_items FOR UPDATE
USING (auth.uid() = user_id)
WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete their own portfolio items"
ON public.portfolio_items FOR DELETE
USING (auth.uid() = user_id);


-- 2. WATCHLIST ITEMS TABLE
ALTER TABLE IF EXISTS public.watchlist_items ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can view their own watchlist items" ON public.watchlist_items;
DROP POLICY IF EXISTS "Users can insert their own watchlist items" ON public.watchlist_items;
DROP POLICY IF EXISTS "Users can delete their own watchlist items" ON public.watchlist_items;
DROP POLICY IF EXISTS "Enable read access for all users" ON public.watchlist_items;

CREATE POLICY "Users can view their own watchlist items"
ON public.watchlist_items FOR SELECT
USING (auth.uid() = user_id);

CREATE POLICY "Users can insert their own watchlist items"
ON public.watchlist_items FOR INSERT
WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete their own watchlist items"
ON public.watchlist_items FOR DELETE
USING (auth.uid() = user_id);


-- 3. EMAIL SUBSCRIBERS TABLE (PREVENTS PUBLIC DATA DUMP OF EMAILS)
ALTER TABLE IF EXISTS public.email_subscribers ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow anon insertion of email subscribers" ON public.email_subscribers;
DROP POLICY IF EXISTS "Allow service role full access to email subscribers" ON public.email_subscribers;
DROP POLICY IF EXISTS "Enable read access for all users" ON public.email_subscribers;

-- Allow public / anon to subscribe (INSERT only with valid email format)
CREATE POLICY "Allow anon insertion of email subscribers"
ON public.email_subscribers FOR INSERT
WITH CHECK (
    email IS NOT NULL AND 
    length(email) <= 120 AND 
    email ~* '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
);

-- CRITICAL: Anon / public is NOT granted SELECT access.
-- Only authenticated users (or the service_role) can view or manage rows.
CREATE POLICY "Allow service role full access to email subscribers"
ON public.email_subscribers FOR ALL
USING (auth.role() = 'service_role');

-- Ensure columns exist
ALTER TABLE public.email_subscribers ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;
ALTER TABLE public.email_subscribers ADD COLUMN IF NOT EXISTS last_sent_date TEXT;

-- Verify RLS is enabled on all tables
SELECT tablename, rowsecurity 
FROM pg_tables 
WHERE schemaname = 'public' 
  AND tablename IN ('portfolio_items', 'watchlist_items', 'email_subscribers');
