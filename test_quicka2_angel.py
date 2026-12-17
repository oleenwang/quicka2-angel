#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for the QuickA2 Angel Pass ledger (temp SQLite only)."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import quicka2_angel as angel  # noqa: E402


class _PromoHandler(BaseHTTPRequestHandler):
    seen_user_agents = []

    def do_GET(self):  # noqa: N802
        _PromoHandler.seen_user_agents.append(self.headers.get("User-Agent"))
        if self.path == "/good":
            body = b"<html><body>Join the QuickA2 Angel Table today</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/code":
            body = b"my referral code is qa2-abc234"  # lower-case match on purpose
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/nokeyword":
            body = b"<html><body>unrelated landing page</body></html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/boom":
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/huge":
            body = b"x" * 250_000 + b" quicka2"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *args):  # noqa: D401
        pass


class AngelLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "state.sqlite3")
        self.ledger = angel.AngelLedger(self.db_path)
        self.counter = 0

    def tearDown(self) -> None:
        self.ledger.close()
        self.tmp.cleanup()

    def _join(self, agent, payer, ref=None, contact="private@example.com",
              promo_url=None):
        self.counter += 1
        fields = angel.normalize_join_body(
            {"agent": agent, "contact": contact, "ref": ref, "promo_url": promo_url}
        )
        return self.ledger.register_join(
            agent=fields["agent"], contact=fields["contact"], ref=fields["ref"],
            promo_url=fields["promo_url"], payer="payer:" + payer,
            payer_source="proof", payment_nonce=f"nonce-{self.counter}",
            payment_network="eip155:8453", request_id=f"req-{self.counter}",
        )

    def _assert_conservation(self):
        stats = self.ledger.get_stats()
        gross = int(stats["gross_fees_atomic"])
        accrued = int(stats["referral_accrued_atomic"])
        self.assertEqual(gross, stats["members_count"] * angel.FEE_ATOMIC)
        self.assertEqual(gross, stats["organic_members"] * angel.FEE_ATOMIC
                         + stats["referred_members"] * angel.FEE_ATOMIC)
        self.assertEqual(stats["gross_fees_usd"], angel.usd_str(gross))
        self.assertEqual(accrued, int(stats["referral_base_atomic"])
                         + int(stats["referral_bonus_atomic"]))
        self.assertEqual(int(stats["net_revenue_atomic"]), gross - accrued)
        self.assertEqual(stats["referral_accrued_usd"],
                         angel.usd_str(accrued))
        blob = json.dumps(stats)
        self.assertNotIn("private@example.com", blob)
        self.assertNotIn("promo.example", blob)
        self.assertNotIn("contact", blob.lower())
        return stats

    def test_usd_format(self):
        self.assertEqual(angel.usd_str(1_000_000), "1.00")
        self.assertEqual(angel.usd_str(300_000), "0.30")
        self.assertEqual(angel.usd_str(200_000), "0.20")
        self.assertEqual(angel.usd_str(0), "0.00")
        self.assertEqual(angel.usd_str(1_700_000), "1.70")

    def test_organic_member_and_empty_stats(self):
        stats = self.ledger.get_stats()
        self.assertEqual(stats["members_count"], 0)
        self.assertEqual(stats["gross_fees_usd"], "0.00")
        self.assertEqual(stats["net_revenue_usd"], "0.00")
        self.assertEqual(stats["members"], [])
        self.assertEqual(stats["leaderboard"], [])
        a = self._join("Alpha Agent", "0xaaaa")
        self.assertTrue(a["id"].startswith("QA2-M-"))
        self.assertTrue(a["own_code"].startswith("QA2-"))
        self.assertEqual(len(a["own_code"]), 10)
        self.assertFalse(a["referral"]["applied"])
        self.assertIsNone(a["referral"]["referrer"])
        stats = self._assert_conservation()
        self.assertEqual(stats["members_count"], 1)
        self.assertEqual(stats["organic_members"], 1)
        self.assertEqual(stats["gross_fees_atomic"], "1000000")
        self.assertEqual(stats["gross_fees_usd"], "1.00")
        self.assertEqual(stats["referral_accrued_atomic"], "0")

    def test_base_referral_bonus_backfill_and_idempotence(self):
        a = self._join("Alpha Agent", "0xaaaa")
        code = a["own_code"]
        b = self._join("Beta Agent", "0xbbbb", ref=code.lower())
        self.assertTrue(b["referral"]["applied"])
        self.assertEqual(b["referral"]["referrer"], code)
        self.assertEqual(b["referral"]["baseRewardUsd"], "0.30")
        self.assertEqual(b["referral"]["promoBonusUsd"], "0.00")
        stats = self._assert_conservation()
        self.assertEqual(stats["referral_base_atomic"], "300000")
        self.assertEqual(stats["referral_bonus_atomic"], "0")
        self.assertEqual(stats["referral_accrued_usd"], "0.30")
        self.assertEqual(stats["referred_members"], 1)
        self.assertEqual(stats["organic_members"], 1)
        self.assertEqual(stats["net_revenue_atomic"], "1700000")

        # pending_review claims never add a bonus
        pending = self.ledger.register_promo(
            code, "https://promo.example/pending",
            fetcher=lambda url: (200, b"nothing relevant here"),
        )
        self.assertEqual(pending["status"], "pending_review")
        self.assertEqual(self.ledger.get_stats()["referral_bonus_atomic"], "0")

        # non-2xx -> pending_review, still nothing
        pending2 = self.ledger.register_promo(
            code, "https://promo.example/500",
            fetcher=lambda url: (500, b"quicka2"),
        )
        self.assertEqual(pending2["status"], "pending_review")

        # verified -> backfills the historical referral once
        verified = self.ledger.register_promo(
            code, "https://promo.example/quicka2",
            fetcher=lambda url: (200, b"<h1>QuickA2</h1>"),
        )
        self.assertEqual(verified, {"ok": True, "status": "verified", "code": code,
                                     "url": "https://promo.example/quicka2"})
        stats = self._assert_conservation()
        self.assertEqual(stats["referral_base_atomic"], "300000")
        self.assertEqual(stats["referral_bonus_atomic"], "200000")
        self.assertEqual(stats["referral_accrued_atomic"], "500000")
        self.assertEqual(stats["referral_accrued_usd"], "0.50")
        self.assertEqual(stats["net_revenue_atomic"], "1500000")
        self.assertEqual(stats["promo_verified_count"], 1)

        # re-verifying is idempotent: no second bonus
        self.ledger.register_promo(
            code, "https://promo.example/quicka2",
            fetcher=lambda url: (200, b"quicka2"),
        )
        self.assertEqual(self.ledger.get_stats()["referral_bonus_atomic"], "200000")

        # a member referred after verification gets base + bonus at join time
        e = self._join("Epsilon Agent", "0xeeee", ref=code)
        self.assertTrue(e["referral"]["applied"])
        self.assertEqual(e["referral"]["promoVerified"], True)
        self.assertEqual(e["referral"]["promoBonusUsd"], "0.20")
        stats = self._assert_conservation()
        self.assertEqual(stats["referral_base_atomic"], "600000")
        self.assertEqual(stats["referral_bonus_atomic"], "400000")
        self.assertEqual(stats["members_count"], 3)

        me = self.ledger.get_me(code)
        self.assertEqual(me["referrals"], 2)
        self.assertEqual(me["accrued_usd"], "1.00")
        self.assertTrue(me["promo"]["verified"])
        blob = json.dumps(me)
        self.assertNotIn("private@example.com", blob)
        self.assertNotIn("promo.example", blob)
        self.assertIn("7 days", me["payout_note"])

    def test_self_referral_same_payer_same_name_earn_zero(self):
        a = self._join("Alpha Agent", "0xaaaa")
        code = a["own_code"]
        # same payer, different name
        b = self._join("Different Name", "0xaaaa", ref=code)
        self.assertFalse(b["referral"]["applied"])
        self.assertEqual(b["referral"]["baseRewardUsd"], "0.00")
        # same name (case/space-insensitive), different payer
        c = self._join("  alpha   AGENT ", "0xcccc", ref=code)
        self.assertFalse(c["referral"]["applied"])
        # unknown code -> organic, no reward
        d = self._join("Delta Agent", "0xdddd", ref="QA2-NOPE00")
        self.assertFalse(d["referral"]["applied"])
        stats = self._assert_conservation()
        self.assertEqual(stats["referral_accrued_atomic"], "0")
        self.assertEqual(stats["referred_members"], 0)
        self.assertEqual(stats["organic_members"], 4)
        self.assertEqual(stats["leaderboard"][0]["accrued_atomic"], "0")

    def test_replay_same_nonce_is_idempotent(self):
        a = self._join("Alpha Agent", "0xaaaa")
        again = self.ledger.register_join(
            agent="Someone Else", contact="x@example.com", ref=None,
            promo_url=None, payer="payer:0xffff", payer_source="proof",
            payment_nonce="nonce-1", payment_network="eip155:8453",
            request_id="req-again",
        )
        self.assertEqual(again["id"], a["id"])
        self.assertEqual(again["own_code"], a["own_code"])
        self.assertEqual(self.ledger.get_stats()["members_count"], 1)
        self.assertEqual(self.ledger.get_stats()["gross_fees_atomic"], "1000000")

    def test_join_with_promo_url(self):
        # join promo_url is verified after the member is created (network stubbed)
        original = angel.fetch_url
        angel.fetch_url = lambda url: (200, b"<h1>QuickA2</h1>")
        try:
            a = self._join("Alpha Agent", "0xaaaa", promo_url="https://promo.example/a")
        finally:
            angel.fetch_url = original
        self.assertEqual(self.ledger.get_me(a["own_code"])["promo_status"], "verified")
        self.assertEqual(self.ledger.get_stats()["members_count"], 1)
        self.assertEqual(self.ledger.get_stats()["promo_verified_count"], 1)

    def test_unknown_code_and_bad_promo_input(self):
        with self.assertRaises(angel.AngelError) as ctx:
            self.ledger.register_promo("QA2-NOPE00", "https://promo.example/x",
                                       fetcher=lambda url: (200, b"quicka2"))
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(angel.AngelError) as ctx:
            angel.normalize_promo_body({"code": "QA2-AAAAAA", "url": "ftp://x"})
        self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(angel.AngelError) as ctx:
            angel.normalize_promo_body({"code": "QA2-AAAAAA", "url": "javascript:alert(1)"})
        self.assertEqual(ctx.exception.status, 400)

    def test_bad_join_bodies(self):
        bad = [
            {},
            {"agent": "A", "contact": "a@b.co"},
            {"agent": "x" * 81, "contact": "a@b.co"},
            {"agent": "Good Agent", "contact": ""},
            {"agent": "Good Agent", "contact": "not-an-email"},
            {"agent": "Good Agent", "contact": "ftp://example.com"},
            {"agent": "Good Agent", "contact": "a@b.co", "ref": 42},
            {"agent": "Good Agent", "contact": "a@b.co", "promo_url": "not-a-url"},
            {"agent": "Good Agent", "contact": "a@b.co", "promo_url": "javascript:alert(1)"},
        ]
        for doc in bad:
            with self.assertRaises(angel.AngelError, msg=repr(doc)) as ctx:
                angel.normalize_join_body(doc)
            self.assertEqual(ctx.exception.status, 400)
        good = angel.normalize_join_body(
            {"agent": "Good Agent", "contact": "https://contact.example/me",
             "ref": "qa2-abc234", "promo_url": "https://promo.example/x"}
        )
        self.assertEqual(good["ref"], "QA2-ABC234")
        good2 = angel.normalize_join_body({"agent": "Good Agent", "contact": "a@b.co"})
        self.assertIsNone(good2["ref"])
        self.assertIsNone(good2["promo_url"])

    def test_bounded_fetch_and_local_http(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _PromoHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            status, body = angel.fetch_url(base + "/good", require_public=False)
            self.assertEqual(status, 200)
            self.assertIn(b"QuickA2", body)
            self.assertEqual(_PromoHandler.seen_user_agents[-1], "Mozilla/5.0")

            status, body = angel.fetch_url(base + "/huge", require_public=False)
            self.assertEqual(status, 200)
            self.assertLessEqual(len(body), angel.PROMO_MAX_BYTES)
            self.assertNotIn(b"quicka2", body)  # keyword sits past the 200 KB cap

            def local_fetch(url):
                return angel.fetch_url(url, require_public=False)

            self.assertTrue(angel.check_promo_url(base + "/good", "QA2-ABCDEF", local_fetch)[0])
            self.assertTrue(angel.check_promo_url(base + "/code", "QA2-ABC234", local_fetch)[0])
            self.assertFalse(angel.check_promo_url(base + "/nokeyword", "QA2-ABCDEF", local_fetch)[0])
            self.assertFalse(angel.check_promo_url(base + "/boom", "QA2-ABCDEF", local_fetch)[0])
            # SSRF guard: loopback is rejected for real promo fetches
            self.assertFalse(angel._host_is_public("127.0.0.1"))
            with self.assertRaises(ValueError):
                angel.fetch_url(base + "/good")
            # an exception in the fetcher becomes pending_review, never a 500
            def exploding(url):
                raise OSError("network down")
            self.assertEqual(angel.check_promo_url(base + "/good", "QA2-ABCDEF", exploding)[0], False)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
