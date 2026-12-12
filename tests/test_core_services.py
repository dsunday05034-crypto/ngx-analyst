import asyncio
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

from tests._test_env import ensure_test_dependencies, run_coro

ensure_test_dependencies()

from backend.api.routes.analysis import reconcile_recommendation
from backend.config import settings
from backend.models.supabase_db import SupabaseDB, supabase_db
from backend.services import ngx_data
from backend.services.dip_safety import DipSafetyAnalyzer
from backend.services.investment_planner import InvestmentPlanner
from backend.services.ngx_data import NGXDataService
from backend.services.opportunity_scanner import OpportunityScanner

try:
    import pandas as _pandas

    _HAS_REAL_PANDAS = getattr(_pandas, "__spec__", None) is not None and not isinstance(
        getattr(_pandas, "DataFrame", None), MagicMock
    )
except Exception:
    _HAS_REAL_PANDAS = False


class TestCoreServices(unittest.TestCase):
    def test_opportunity_scanner_scans_live_200_companies(self):
        ngx_data._QUOTA_BLOCKED_UNTIL = 0.0
        scanner = OpportunityScanner()
        scanner.data_service.use_mock_data = False
        scanner.data_service.api_key = "test_key"
        scanner.data_service.get_historical_data = AsyncMock(side_effect=RuntimeError("skip"))
        scanner.ai_analyst.model = None

        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {
            "data": {
                "data": [
                    {
                        "symbol": "FIDELITYBK",
                        "name": "Fidelity Bank Plc",
                        "sector": "Financial Services",
                        "price": 18.50,
                        "price_change_percent": 4.2,
                        "change_7d_percent": 9.1,
                        "high_52wk": 19.0,
                        "low_52wk": 10.0,
                        "market_cap": 600e9,
                    },
                    {"symbol": "", "price": 10.0},
                    {"symbol": "ZERO", "price": 0},
                ]
            }
        }

        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.get = AsyncMock(return_value=fake_resp)

        with patch("backend.services.opportunity_scanner.httpx.AsyncClient", return_value=fake_client):
            res = run_coro(scanner.scan_market_for_opportunities())

        self.assertEqual([o["ticker"] for o in res["opportunities"]], ["FIDELITYBK"])
        self.assertEqual(res["opportunities"][0]["pattern"], "Breakout Momentum")

    def test_opportunity_scanner_handles_429_and_500_cleanly(self):
        ngx_data._QUOTA_BLOCKED_UNTIL = 0.0
        scanner = OpportunityScanner()
        scanner.data_service.use_mock_data = False
        scanner.data_service.api_key = "test_key"
        scanner.data_service.get_historical_data = AsyncMock(side_effect=RuntimeError("skip"))
        scanner.ai_analyst.model = None

        for status, expected_blocked in ((429, True), (500, False)):
            ngx_data._QUOTA_BLOCKED_UNTIL = 0.0
            fake_resp = MagicMock(status_code=status)
            fake_client = MagicMock()
            fake_client.__aenter__ = AsyncMock(return_value=fake_client)
            fake_client.__aexit__ = AsyncMock(return_value=False)
            fake_client.get = AsyncMock(return_value=fake_resp)

            with patch("backend.services.opportunity_scanner.httpx.AsyncClient", return_value=fake_client):
                res = run_coro(scanner.scan_market_for_opportunities())

            self.assertEqual(ngx_data.is_quota_blocked(), expected_blocked)
            self.assertEqual([o["ticker"] for o in res["opportunities"]], ["TRANSCOHOT", "BUACEMENT", "MTNN"])

        ngx_data._QUOTA_BLOCKED_UNTIL = 0.0

    def test_planner_sector_normalization_and_alias_dedup(self):
        planner = InvestmentPlanner()
        self.assertEqual(planner._normalize_sector("ICT"), "ICT / Telecommunications")
        self.assertEqual(planner._normalize_sector("Telecommunications"), "ICT / Telecommunications")
        self.assertEqual(planner._normalize_sector("Banking"), "Financial Services")
        self.assertEqual(planner._normalize_sector("Oil and Gas"), "Oil & Gas")
        self.assertEqual(planner._normalize_sector("Services"), "Services")

        planner.ai_analyst.model = None

        async def fake_live(ticker):
            return {
                "ticker": ticker,
                "name": ticker,
                "sector": "Equities",
                "price": 100.0,
                "change": 0.0,
                "dividend_yield": 6.0,
                "pe_ratio": 8.0,
            }

        planner._get_live_stock_data = fake_live

        async def seq_gather(*coros):
            return [await c for c in coros]

        existing = [
            {
                "ticker": "MTN",
                "sector": "ICT",
                "shares": 100,
                "buy_price": 800.0,
                "current_price": 863.0,
                "current_value": 86300.0,
                "pnl_percent": 7.8,
                "is_falling_knife": False,
                "eps": 50.0,
                "dividend_yield": 6.5,
            }
        ]

        with patch("backend.services.investment_planner.asyncio.gather", side_effect=seq_gather):
            plan = run_coro(planner.generate_plan(amount=200000, strategy="balanced", existing_holdings=existing))

        fresh_tickers = [a["ticker"] for a in plan["allocations"] if a["action_type"] == "fresh_buy"]
        self.assertNotIn("MTNN", fresh_tickers)
        self.assertNotIn("TRANSCOHP", [a["ticker"] for a in plan["allocations"]])

    def test_planner_gemini_timeout_uses_15s_and_falls_back(self):
        planner = InvestmentPlanner()
        planner.ai_analyst.model = MagicMock()
        planner.ai_analyst.model.generate_content_async = MagicMock(return_value="coro_placeholder")
        captured = {}

        async def fake_wait_for(coro, timeout=None):
            captured["timeout"] = timeout
            raise asyncio.TimeoutError()

        with patch("backend.services.investment_planner.asyncio.wait_for", side_effect=fake_wait_for):
            res = run_coro(
                planner._generate_ai_rationale(
                    amount=100000,
                    strategy_label="Balanced",
                    allocations=[{"ticker": "GTCO", "shares": 100, "price": 133.5}],
                    portfolio_div_yield=6.0,
                    div_model="Test",
                )
            )

        self.assertEqual(captured.get("timeout"), 15.0)
        self.assertIn("executive_summary", res)

    def test_dip_safety_separates_falling_knife_from_value_consolidation(self):
        knife = DipSafetyAnalyzer.evaluate(
            {"eps": -2.5, "pe_ratio": -5.0, "dividend_yield": 0.0, "52_week_high": 50.0, "52_week_low": 20.0},
            {"price": 22.0, "change": -4.0},
            {"rsi": {"value": 32.0}},
            {"score": 30},
        )
        self.assertEqual(knife["timing_stance"], "AVOID_KNIFE")
        self.assertTrue(knife["is_falling_knife"])

        consol = DipSafetyAnalyzer.evaluate(
            {"eps": 9.27, "pe_ratio": 4.8, "dividend_yield": 6.5, "52_week_high": 55.2, "52_week_low": 25.0},
            {"price": 44.5, "change": 0.0},
            {"rsi": {"value": 51.0}},
            {"score": 80},
        )
        self.assertEqual(consol["timing_stance"], "ACCUMULATE_TRANCHES")
        self.assertFalse(consol["is_falling_knife"])

    def test_mock_company_info_marks_estimated_fundamentals(self):
        svc = NGXDataService(api_key="", use_mock_data=True)
        info = run_coro(svc.get_company_info("MTNN"))
        self.assertTrue(info["is_estimated_fundamentals"])

    def test_reconcile_recommendation_blocks_knife_and_demotes_extended_buy(self):
        knife_verdict = reconcile_recommendation(
            {"verdict": "BUY", "confidence": 85, "reasoning": "Cheap"},
            {"timing_stance": "AVOID_KNIFE", "status": "FALLING_KNIFE", "discount_from_high_pct": 40.0},
            {"name": "TestCo"},
            {"price": 10.0},
        )
        self.assertEqual(knife_verdict["verdict"], "AVOID / KNIFE")

        extended_verdict = reconcile_recommendation(
            {"verdict": "BUY", "confidence": 85, "reasoning": "Strong"},
            {"timing_stance": "WAIT_PULLBACK", "status": "EXTENDED_RESISTANCE", "discount_from_high_pct": 1.0, "52_week_high": 100.0},
            {"name": "TestCo"},
            {"price": 99.0},
        )
        self.assertEqual(extended_verdict["verdict"], "HOLD / WATCHLIST")

    @unittest.skipUnless(_HAS_REAL_PANDAS, "pandas is stubbed in this environment")
    def test_chart_403_opens_plan_gate_and_is_not_retried(self):
        ngx_data._QUOTA_BLOCKED_UNTIL = 0.0
        ngx_data._CHART_GATED_UNTIL = 0.0
        ngx_data._GLOBAL_CHART_CACHE.clear()
        self.addCleanup(setattr, ngx_data, "_CHART_GATED_UNTIL", 0.0)
        self.addCleanup(ngx_data._GLOBAL_CHART_CACHE.clear)

        svc = NGXDataService(api_key="test_key", use_mock_data=False)
        resp = MagicMock(status_code=403)
        resp.json.return_value = {"error": {"code": "PLAN_REQUIRED"}}

        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.get = AsyncMock(return_value=resp)

        with patch("backend.services.ngx_data.httpx.AsyncClient", return_value=fake_client), \
             patch.object(type(settings), "HAS_SUPABASE", new_callable=PropertyMock, return_value=False), \
             patch.object(svc, "get_stock_price", new=AsyncMock(return_value={"price": 100.0})):
            df_first = run_coro(svc.get_historical_data("DANGCEM"))
            df_second = run_coro(svc.get_historical_data("DANGCEM"))

        self.assertTrue(df_first.attrs["is_simulated"])
        self.assertEqual(df_first.attrs["source"], "simulated")
        self.assertTrue(ngx_data.is_chart_gated())
        self.assertEqual(fake_client.get.await_count, 1)
        self.assertTrue(df_second.attrs["is_simulated"])

    @unittest.skipUnless(_HAS_REAL_PANDAS, "pandas is stubbed in this environment")
    def test_stored_history_is_used_when_chart_api_is_unavailable(self):
        ngx_data._QUOTA_BLOCKED_UNTIL = 0.0
        ngx_data._CHART_GATED_UNTIL = time.time() + 3600
        ngx_data._GLOBAL_CHART_CACHE.clear()
        self.addCleanup(setattr, ngx_data, "_CHART_GATED_UNTIL", 0.0)
        self.addCleanup(ngx_data._GLOBAL_CHART_CACHE.clear)

        svc = NGXDataService(api_key="test_key", use_mock_data=False)
        stored = [
            {
                "trade_date": f"2026-11-{day:02d}",
                "open": 100.0 + day,
                "high": 102.0 + day,
                "low": 99.0 + day,
                "close": 101.0 + day,
                "volume": 1000 + day,
            }
            for day in range(1, 31)
        ]

        with patch.object(type(settings), "HAS_SUPABASE", new_callable=PropertyMock, return_value=True), \
             patch.object(supabase_db, "get_price_history", new=AsyncMock(return_value=stored)):
            df = run_coro(svc.get_historical_data("DANGCEM", period_days=200))

        self.assertFalse(df.attrs["is_simulated"])
        self.assertEqual(df.attrs["source"], "snapshot_history")
        self.assertEqual(len(df), 30)
        self.assertAlmostEqual(float(df["close"].iloc[-1]), 131.0)

    def test_snapshot_rows_follow_feed_trade_date_and_skip_bad_prices(self):
        svc = NGXDataService(api_key="test_key", use_mock_data=False)
        resp = MagicMock(status_code=200)
        resp.json.return_value = {
            "data": {
                "data": [
                    {
                        "symbol": "DANGCEM",
                        "price": 1190.7,
                        "prev_close": 1180.0,
                        "day_high": 1195.0,
                        "day_low": 1175.0,
                        "volume": 271102,
                        "last_updated": "2026-12-11T16:00:09.000Z",
                    },
                    {"symbol": "ZERO", "price": 0, "last_updated": "2026-12-11T16:00:09.000Z"},
                    {"symbol": "", "price": 5.0},
                ]
            }
        }
        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.get = AsyncMock(return_value=resp)

        with patch("backend.services.ngx_data.httpx.AsyncClient", return_value=fake_client):
            rows = run_coro(svc.fetch_daily_snapshot_rows())

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ticker"], "DANGCEM")
        self.assertEqual(rows[0]["trade_date"], "2026-12-11")
        self.assertGreaterEqual(rows[0]["high"], rows[0]["close"])
        self.assertLessEqual(rows[0]["low"], rows[0]["close"])

    def test_price_history_upsert_validates_and_dedupes(self):
        db = SupabaseDB()
        resp = MagicMock(status_code=201)
        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.post = AsyncMock(return_value=resp)

        rows = [
            {"ticker": "DANGCEM", "trade_date": "2026-12-11", "open": 1180, "high": 1195, "low": 1175, "close": 1190.7, "volume": 100},
            {"ticker": "DANGCEM", "trade_date": "2026-12-11", "close": 1191.0, "volume": 200},
            {"ticker": "BAD),x", "trade_date": "2026-12-11", "close": 10},
            {"ticker": "GTCO", "trade_date": "not-a-date", "close": 50},
            {"ticker": "ZERO", "trade_date": "2026-12-11", "close": 0},
        ]

        with patch.object(type(settings), "HAS_SUPABASE", new_callable=PropertyMock, return_value=True), \
             patch("backend.models.supabase_db.httpx.AsyncClient", return_value=fake_client):
            saved = run_coro(db.upsert_price_history(rows))

        self.assertEqual(saved, 1)
        payload = fake_client.post.await_args.kwargs["json"]
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["ticker"], "DANGCEM")
        self.assertEqual(payload[0]["close"], 1191.0)
        self.assertEqual(fake_client.post.await_args.kwargs["params"], {"on_conflict": "ticker,trade_date"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
