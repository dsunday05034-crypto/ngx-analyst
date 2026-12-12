import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests._test_env import ensure_test_dependencies, run_coro

ensure_test_dependencies()

from backend.api.routes.analysis import reconcile_recommendation
from backend.services import ngx_data
from backend.services.dip_safety import DipSafetyAnalyzer
from backend.services.investment_planner import InvestmentPlanner
from backend.services.ngx_data import NGXDataService
from backend.services.opportunity_scanner import OpportunityScanner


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
