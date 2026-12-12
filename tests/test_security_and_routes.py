import hashlib
import hmac
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests._test_env import ensure_test_dependencies, run_coro

ensure_test_dependencies()

from fastapi import HTTPException
from backend.config import settings
import backend.main as main_mod
import backend.api.routes.email as email_route
from backend.models.supabase_db import SupabaseDB


def _make_request(headers=None):
    req = MagicMock()
    req.headers = headers or {}
    req.cookies = {}
    req.client = MagicMock(host="1.2.3.4")
    return req


class TestSecurityAndRoutes(unittest.TestCase):
    def setUp(self):
        self._orig_cron = settings.CRON_SECRET
        self._orig_secret = settings.SECRET_KEY
        self._orig_url = settings.SUPABASE_URL
        self._orig_anon = settings.SUPABASE_ANON_KEY
        settings.SECRET_KEY = "unit-test-secret-key"
        settings.CRON_SECRET = "unit-test-cron-secret"
        settings.SUPABASE_URL = "https://example.supabase.co"
        settings.SUPABASE_ANON_KEY = "anon-key"

    def tearDown(self):
        settings.CRON_SECRET = self._orig_cron
        settings.SECRET_KEY = self._orig_secret
        settings.SUPABASE_URL = self._orig_url
        settings.SUPABASE_ANON_KEY = self._orig_anon

    def test_cron_dispatch_fails_closed_when_secret_unset(self):
        settings.CRON_SECRET = ""
        req = _make_request({"X-Cron-Secret": ""})
        with self.assertRaises(HTTPException) as ctx:
            run_coro(main_mod.trigger_cron_digest(req, secret=None))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_cron_price_snapshot_requires_secret_and_dispatches(self):
        with self.assertRaises(HTTPException) as ctx:
            run_coro(main_mod.trigger_cron_price_snapshot(_make_request({}), secret=None))
        self.assertEqual(ctx.exception.status_code, 403)

        req_ok = _make_request({"X-Cron-Secret": "unit-test-cron-secret"})

        def consume_task(coro):
            coro.close()
            return MagicMock()

        with patch.object(main_mod, "record_daily_price_snapshot", new=AsyncMock(return_value={"status": "completed"})) as mock_snapshot, \
             patch.object(main_mod.asyncio, "create_task", side_effect=consume_task) as mock_task:
            res = run_coro(main_mod.trigger_cron_price_snapshot(req_ok, secret=None))

        self.assertEqual(res["status"], "accepted")
        mock_snapshot.assert_called_once_with(trigger_source="external_cron_endpoint")
        mock_task.assert_called_once()

    def test_unsubscribe_requires_valid_hmac_and_escapes_html(self):
        email = "user+<script>@example.com"
        with self.assertRaises(HTTPException) as ctx_missing:
            run_coro(main_mod.unsubscribe_page(email=email, token=None))
        self.assertEqual(ctx_missing.exception.status_code, 403)

        with self.assertRaises(HTTPException) as ctx_bad:
            run_coro(main_mod.unsubscribe_page(email=email, token="0000000000000000"))
        self.assertEqual(ctx_bad.exception.status_code, 403)

        valid_tok = hmac.new(settings.SECRET_KEY.encode(), email.encode(), hashlib.sha256).hexdigest()[:16]
        with patch.object(main_mod.supabase_db, "unsubscribe", new=AsyncMock(return_value=True)) as mock_unsub:
            body = run_coro(main_mod.unsubscribe_page(email=email, token=valid_tok))
            mock_unsub.assert_awaited_once_with(email)
            self.assertIn("&lt;script&gt;", body)
            self.assertNotIn("<script>", body)
            self.assertIn("/static/css/custom.css", body)

    def test_subscribers_endpoint_requires_cron_secret(self):
        with self.assertRaises(HTTPException) as ctx:
            run_coro(email_route.get_subscribers_list(_make_request({}), key=None))
        self.assertEqual(ctx.exception.status_code, 403)

        req_ok = _make_request({"X-Cron-Key": "unit-test-cron-secret"})
        with patch.object(email_route.supabase_db, "get_subscribers", new=AsyncMock(return_value=[{"email": "a@b.com"}])):
            res = run_coro(email_route.get_subscribers_list(req_ok, key=None))
            self.assertEqual(res["count"], 1)

    def test_delete_unsubscribe_auth_and_token_checks(self):
        with patch.object(email_route, "get_current_user_optional", new=AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as ctx_unauth:
                run_coro(email_route.unsubscribe_user(_make_request(), email="a@b.com", token=None))
            self.assertEqual(ctx_unauth.exception.status_code, 401)

        with patch.object(email_route, "get_current_user_optional", new=AsyncMock(return_value={"id": "u1", "email": "me@b.com"})):
            with self.assertRaises(HTTPException) as ctx_other:
                run_coro(email_route.unsubscribe_user(_make_request(), email="other@b.com", token=None))
            self.assertEqual(ctx_other.exception.status_code, 403)

            with patch.object(email_route.supabase_db, "unsubscribe", new=AsyncMock(return_value=True)) as mock_unsub:
                res = run_coro(email_route.unsubscribe_user(_make_request(), email="me@b.com", token=None))
                self.assertTrue(res["success"])
                mock_unsub.assert_awaited_with("me@b.com")

    def test_feedback_enforces_turnstile_even_without_token(self):
        payload = email_route.FeedbackPayload(
            email="guest@example.com",
            category="bug",
            message="Broken chart",
            page_url="/",
            turnstile_token=None,
        )
        with patch.object(email_route, "get_current_user_optional", new=AsyncMock(return_value=None)), \
             patch.object(email_route, "verify_turnstile_token", new=AsyncMock(return_value=False)) as mock_verify:
            with self.assertRaises(HTTPException) as ctx:
                run_coro(email_route.submit_user_feedback(_make_request(), payload))
            self.assertEqual(ctx.exception.status_code, 403)
            mock_verify.assert_awaited_once()

    def test_supabase_delete_verifies_rows_and_blocks_filter_injection(self):
        db = SupabaseDB()
        self.assertFalse(run_coro(db.delete_portfolio_item("1),id.neq.0", user_id="u1", user_token="tok")))

        resp_empty = MagicMock(status_code=200)
        resp_empty.json.return_value = []
        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.delete = AsyncMock(return_value=resp_empty)

        with patch("backend.models.supabase_db.httpx.AsyncClient", return_value=fake_client):
            self.assertFalse(run_coro(db.delete_portfolio_item("999", user_id="u1", user_token="tok")))
            self.assertFalse(run_coro(db.delete_watchlist_item("MTNN", user_id="u1", user_token="tok")))

            resp_hit = MagicMock(status_code=200)
            resp_hit.json.return_value = [{"id": "999"}]
            fake_client.delete = AsyncMock(return_value=resp_hit)
            self.assertTrue(run_coro(db.delete_portfolio_item("999", user_id="u1", user_token="tok")))
            self.assertTrue(run_coro(db.delete_watchlist_item("MTNN", user_id="u1", user_token="tok")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
