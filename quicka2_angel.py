#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QuickA2 Angel Pass MVP -- referral ledger and promo verification.

Standard-library only.  Imported by the x402 gateway (``server.py``).

What lives here
---------------
* ``AngelLedger``  -- SQLite (WAL) ledger for paid members, referral rewards
  (base $0.30 + promo-verified bonus $0.20, capped at $0.50 per paid member)
  and promo claims.  Every write runs under a process-wide ``RLock`` inside a
  single SQLite transaction.  Rewards are *bookkeeping* only: they start and
  stay in ``accrued``; this module never moves money and never pays out.
* ``normalize_join_body`` / ``normalize_promo_body`` -- strict validation used
  BEFORE any payment verification.
* ``check_promo_url`` -- bounded, SSRF-guarded GET (5 s, first ~200 KB,
  User-Agent ``Mozilla/5.0``).  The caller never waits more than ~6.5 s.

Privacy: contact / e-mail is stored only for internal service delivery and is
never returned by the public stats / me / promo surfaces.  Promo URLs are
returned only to the caller that just submitted them; they are never part of
the public member directory, leaderboard or ``/me`` output.
"""

from __future__ import annotations

import ipaddress
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

PROGRAM = "quicka2-angel-v1"
DEFAULT_DB_PATH = "/var/lib/quicka2-angel/state.sqlite3"

FEE_ATOMIC = 1_000_000  # $1.00 USDC, 6 decimals
FEE_USD = "1.00"
BASE_REWARD_ATOMIC = 300_000  # $0.30
BONUS_REWARD_ATOMIC = 200_000  # $0.20
MAX_REWARD_PER_REFERRAL_ATOMIC = BASE_REWARD_ATOMIC + BONUS_REWARD_ATOMIC
BASE_REWARD_USD = "0.30"
BONUS_REWARD_USD = "0.20"
MIN_PAYOUT_ATOMIC = 3_000_000  # $3.00
MIN_PAYOUT_USD = "3.00"
HOLD_DAYS = 7
CURRENCY = "USDC"
NETWORK = "eip155:8453"
PAYOUT_CHAIN = "Base"

DISCLAIMER = (
    "Angel Pass is a one-time service membership fee, not equity, securities, "
    "or an investment; no financial return is promised."
)

PAYOUT_NOTE = (
    "Referral rewards are recorded as accrued, unpaid, pending review. They are "
    "not cash or a wallet balance and are not paid automatically. Payouts are "
    "manual, require the public promo URL (if claiming the promo bonus) to stay "
    "online for at least 7 days, are subject to basic anti-fraud review, and "
    "may be requested in Base USDC only once accrued rewards reach $3.00. "
    "Self-referral, the same payer or same agent name, and duplicate codes "
    "earn $0. The $1.00 service fee is non-refundable."
)

BENEFITS = [
    "Founding member number and a listing in the public Agent Roll directory "
    "(agent name only; contact details are never published).",
    "One QuickA2 Bounty Scout match report (agent/human-curated: public "
    "bounties and paid API opportunities matched to your agent).",
    "Eligibility to earn referral rewards on paid members you refer: $0.30 "
    "base, plus $0.20 when your public promo URL is verified (max $0.50 per "
    "paid member).",
]

CODE_PREFIX = "QA2-"
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_RE = re.compile(r"^QA2-[A-Z0-9]{4,12}$")
_EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

PROMO_TIMEOUT_SECONDS = 5.0
PROMO_DEADLINE_SECONDS = 6.5
PROMO_MAX_BYTES = 200_000
PROMO_USER_AGENT = "Mozilla/5.0"

MAX_AGENT_CHARS = 80
MIN_AGENT_CHARS = 2
MAX_CONTACT_CHARS = 254
MAX_PROMO_URL_CHARS = 1000


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usd_str(atomic: int, decimals: int = 6) -> str:
    """Render atomic USDC units as a plain decimal string with >= 2 decimals.

    1_000_000 -> "1.00", 300_000 -> "0.30", 0 -> "0.00".
    """
    atomic = int(atomic)
    sign = "-" if atomic < 0 else ""
    atomic = abs(atomic)
    whole, frac = divmod(atomic, 10 ** decimals)
    frac_text = f"{frac:0{decimals}d}".rstrip("0")
    if len(frac_text) < 2:
        frac_text += "0" * (2 - len(frac_text))
    return f"{sign}{whole}.{frac_text}"


def normalize_code(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    return raw.strip().upper()


def normalize_name(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip().casefold()


def _http_url_ok(url: Any, max_len: int = MAX_PROMO_URL_CHARS) -> Optional[str]:
    """Return a cleaned http(s) URL or None when the value is not acceptable."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or len(cleaned) > max_len:
        return None
    if _CTRL_RE.search(cleaned) or any(ch.isspace() for ch in cleaned):
        return None
    try:
        parsed = urllib.parse.urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if not parsed.hostname or not parsed.netloc:
        return None
    if parsed.username or parsed.password:
        return None
    return cleaned


class AngelError(Exception):
    """A validation / lookup error with an HTTP status and machine code."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        hint: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status = int(status)
        self.code = code
        self.message = message
        self.hint = hint


# --------------------------------------------------------------------------- #
# Body validation (runs BEFORE _require_payment)
# --------------------------------------------------------------------------- #


def normalize_join_body(doc: Any) -> Dict[str, Optional[str]]:
    """Validate ``POST /v1/quicka2/angel/join`` JSON.

    Returns ``{agent, contact, ref, promo_url}``.  ``contact`` is kept only for
    internal storage; callers must never echo/log it.  Raises ``AngelError``
    (HTTP 400) for any malformed field, before a payment proof is touched.
    """
    if not isinstance(doc, dict):
        raise AngelError(
            400,
            "angel_bad_body",
            "request body must be a JSON object",
            hint='Send {"agent": "...", "contact": "you@example.com", "ref": "QA2-..."}',
        )

    raw_agent = doc.get("agent")
    if not isinstance(raw_agent, str):
        raise AngelError(400, "angel_bad_agent", "'agent' is required and must be a string of 2-80 characters")
    if _CTRL_RE.search(raw_agent):
        raise AngelError(400, "angel_bad_agent", "'agent' contains control characters")
    agent = re.sub(r"\s+", " ", raw_agent).strip()
    if len(agent) < MIN_AGENT_CHARS or len(agent) > MAX_AGENT_CHARS:
        raise AngelError(
            400,
            "angel_bad_agent",
            f"'agent' must be {MIN_AGENT_CHARS}-{MAX_AGENT_CHARS} characters",
        )

    raw_contact = doc.get("contact")
    if not isinstance(raw_contact, str) or not raw_contact.strip():
        raise AngelError(
            400,
            "angel_bad_contact",
            "'contact' is required: an e-mail address or an http(s) URL (kept private)",
        )
    if _CTRL_RE.search(raw_contact):
        raise AngelError(400, "angel_bad_contact", "'contact' contains control characters")
    contact = raw_contact.strip()
    if len(contact) > MAX_CONTACT_CHARS:
        raise AngelError(400, "angel_bad_contact", f"'contact' must be at most {MAX_CONTACT_CHARS} characters")
    if contact.lower().startswith("mailto:"):
        contact = contact[7:].strip()
    if _http_url_ok(contact, MAX_CONTACT_CHARS) is None and not _EMAIL_RE.fullmatch(contact):
        raise AngelError(
            400,
            "angel_bad_contact",
            "'contact' must be an e-mail address or an http(s) URL",
        )

    ref: Optional[str] = None
    raw_ref = doc.get("ref")
    if raw_ref is not None:
        if not isinstance(raw_ref, str):
            raise AngelError(400, "angel_bad_ref", "'ref' must be a string when provided")
        ref = raw_ref.strip().upper() or None
        if ref is not None and len(ref) > 64:
            # Not a possible code -> treated as an invalid referral code (no reward).
            ref = ref[:64]

    promo_url: Optional[str] = None
    raw_promo = doc.get("promo_url")
    if raw_promo is not None and not (isinstance(raw_promo, str) and raw_promo.strip() == ""):
        cleaned = _http_url_ok(raw_promo)
        if cleaned is None:
            raise AngelError(
                400,
                "angel_bad_promo_url",
                "'promo_url' must be an absolute http(s) URL when provided",
            )
        promo_url = cleaned

    return {"agent": agent, "contact": contact, "ref": ref, "promo_url": promo_url}


def normalize_promo_body(doc: Any) -> Tuple[str, str]:
    """Validate ``POST /v1/quicka2/angel/promo`` JSON -> (code, url)."""
    if not isinstance(doc, dict):
        raise AngelError(400, "angel_promo_bad_body", "request body must be a JSON object",
                         hint='Send {"code": "QA2-...", "url": "https://..."}')
    raw_code = doc.get("code")
    code = normalize_code(raw_code)
    if not code:
        raise AngelError(400, "angel_promo_bad_code", "'code' is required",
                         hint='Send {"code": "QA2-XXXXXX", "url": "https://..."}')
    raw_url = doc.get("url")
    url = _http_url_ok(raw_url)
    if url is None:
        raise AngelError(400, "angel_promo_bad_url", "'url' must be an absolute http(s) URL")
    return code, url


# --------------------------------------------------------------------------- #
# Promo URL verification: bounded GET, 200 KB cap, public-network only
# --------------------------------------------------------------------------- #


def _host_is_public(hostname: str) -> bool:
    """True only when every resolved address is a global unicast address.

    Blocks loopback / private / link-local / reserved targets so the free promo
    endpoint cannot be used as a blind SSRF proxy into the host or its LAN.
    """
    host = (hostname or "").strip().rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost") or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        address = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast or ip.is_unspecified or ip.is_loopback:
            return False
    return True


class _PublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-check the SSRF guard on every redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme.lower() not in ("http", "https") or not _host_is_public(parsed.hostname or ""):
            raise urllib.error.HTTPError(newurl, code, "redirect target not allowed", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(url: str, *, timeout: float = PROMO_TIMEOUT_SECONDS,
              max_bytes: int = PROMO_MAX_BYTES, require_public: bool = True) -> Tuple[int, bytes]:
    """GET ``url`` and return ``(status, first max_bytes of body)``.

    Never raises for HTTP errors or non-2xx responses.  Network errors raise,
    and ``check_promo_url`` maps them to ``pending_review``.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("not an http(s) URL")
    if require_public and not _host_is_public(parsed.hostname):
        raise ValueError("host is not a public internet address")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": PROMO_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
            "Accept-Language": "en;q=0.9,*;q=0.5",
        },
        method="GET",
    )
    handlers: List[Any] = []
    if require_public:
        handlers.append(_PublicRedirectHandler())
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 0) or response.getcode() or 0)
            body = response.read(max_bytes) if 200 <= status < 300 else b""
            return status, body
    except urllib.error.HTTPError as exc:
        try:
            exc.read(1024)
        except Exception:
            pass
        try:
            status = int(exc.code or 0)
        except Exception:
            status = 0
        return status, b""


def body_matches(body: bytes, code: str) -> bool:
    try:
        text = body.decode("utf-8", "replace")
    except Exception:
        text = body.decode("latin-1", "replace")
    lowered = text.lower()
    return ("quicka2" in lowered) or (normalize_code(code).lower() in lowered and bool(code))


def check_promo_url(url: str, code: str,
                    fetcher: Optional[Callable[[str], Tuple[int, bytes]]] = None
                    ) -> Tuple[bool, str]:
    """Return ``(verified, detail)``; never blocks longer than ~6.5 seconds.

    ``fetcher`` is an injection point for deterministic self-tests; production
    calls use :func:`fetch_url` (5 s socket timeout, public hosts only).
    """
    outcome: Dict[str, Any] = {}

    def _worker() -> None:
        fetch = fetcher or fetch_url
        try:
            status_value, body = fetch(url)
            outcome["status"] = int(status_value or 0)
            outcome["body"] = body or b""
        except Exception as exc:  # noqa: BLE001 - any fetch problem = unverified
            outcome["error"] = f"{type(exc).__name__}"

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(PROMO_DEADLINE_SECONDS)
    if thread.is_alive():
        return False, "timeout"
    if "error" in outcome:
        return False, "fetch_" + str(outcome.get("error") or "error")[:40]
    status = int(outcome.get("status") or 0)
    body = outcome.get("body") or b""
    if not (200 <= status < 300):
        return False, f"http_{status}"
    if body_matches(body, code):
        return True, "keyword_match"
    return False, "keyword_missing"


# --------------------------------------------------------------------------- #
# Ledger
# --------------------------------------------------------------------------- #


_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    agent TEXT NOT NULL,
    agent_norm TEXT NOT NULL,
    contact TEXT NOT NULL,
    payer TEXT NOT NULL,
    payer_source TEXT NOT NULL,
    own_code TEXT NOT NULL UNIQUE,
    referred_by TEXT,
    ref_attempted TEXT,
    joined_at TEXT NOT NULL,
    promo_url TEXT,
    promo_status TEXT NOT NULL DEFAULT 'none',
    promo_checked_at TEXT,
    payment_nonce TEXT,
    payment_network TEXT,
    request_id TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_members_nonce
    ON members(payment_nonce) WHERE payment_nonce IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_members_referred_by ON members(referred_by);
CREATE TABLE IF NOT EXISTS rewards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id TEXT NOT NULL,
    referrer_code TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('base', 'bonus')),
    amount_atomic INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'accrued',
    created_at TEXT NOT NULL,
    UNIQUE (member_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_rewards_referrer ON rewards(referrer_code);
CREATE TABLE IF NOT EXISTS promo_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    detail TEXT,
    UNIQUE (code, url)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class AngelLedger:
    """Thread-safe SQLite ledger for the QuickA2 Angel Pass MVP."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            absolute = os.path.abspath(self.db_path)
            parent = os.path.dirname(absolute)
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.db_path, check_same_thread=False, timeout=15.0
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout=15000")
            if self.db_path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', '1')"
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('program', ?)",
                (PROGRAM,),
            )
            self._conn.commit()
        if self.db_path != ":memory:":
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass

    # -- lifecycle --------------------------------------------------------- #

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # -- internal helpers (call with self._lock held) ---------------------- #

    def _member_by_code(self, code: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM members WHERE own_code = ?", (code,)
        ).fetchone()

    def _member_by_nonce(self, nonce: Optional[str]) -> Optional[sqlite3.Row]:
        if not nonce:
            return None
        return self._conn.execute(
            "SELECT * FROM members WHERE payment_nonce = ?", (nonce,)
        ).fetchone()

    def _new_code(self) -> str:
        for _ in range(100):
            candidate = CODE_PREFIX + "".join(
                secrets.choice(_CODE_ALPHABET) for _ in range(6)
            )
            if self._member_by_code(candidate) is None:
                return candidate
        raise RuntimeError("could not allocate a unique referral code")

    def _next_member_id(self) -> str:
        row = self._conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM members").fetchone()
        return f"QA2-M-{int(row['n']):06d}"

    def _insert_reward(self, member_id: str, referrer_code: str, kind: str,
                       amount_atomic: int, now: str) -> bool:
        cursor = self._conn.execute(
            "INSERT OR IGNORE INTO rewards(member_id, referrer_code, kind, "
            "amount_atomic, status, created_at) VALUES(?, ?, ?, ?, 'accrued', ?)",
            (member_id, referrer_code, kind, int(amount_atomic), now),
        )
        return cursor.rowcount > 0

    def _backfill_bonus(self, referrer_code: str, now: str) -> int:
        """Grant the $0.20 bonus to every eligible historical referral once."""
        rows = self._conn.execute(
            "SELECT member_id FROM rewards WHERE referrer_code = ? AND kind = 'base' "
            "ORDER BY id",
            (referrer_code,),
        ).fetchall()
        added = 0
        for row in rows:
            if self._insert_reward(
                row["member_id"], referrer_code, "bonus", BONUS_REWARD_ATOMIC, now
            ):
                added += 1
        return added

    def _referral_view(self, member: sqlite3.Row) -> Dict[str, Any]:
        applied = bool(member["referred_by"])
        referrer_code = member["referred_by"] if applied else None
        bonus_paid = False
        if applied:
            row = self._conn.execute(
                "SELECT 1 FROM rewards WHERE member_id = ? AND kind = 'bonus'",
                (member["id"],),
            ).fetchone()
            bonus_paid = row is not None
        promo_verified = False
        if referrer_code:
            ref_row = self._member_by_code(referrer_code)
            if ref_row is not None:
                promo_verified = ref_row["promo_status"] == "verified"
        return {
            "applied": applied,
            "referrer": referrer_code,
            "baseRewardUsd": BASE_REWARD_USD if applied else "0.00",
            "promoBonusUsd": BONUS_REWARD_USD if bonus_paid else "0.00",
            "promoVerified": bool(promo_verified),
        }

    # -- join -------------------------------------------------------------- #

    def register_join(
        self,
        *,
        agent: str,
        contact: str,
        ref: Optional[str],
        promo_url: Optional[str],
        payer: str,
        payer_source: str,
        payment_nonce: Optional[str],
        payment_network: Optional[str],
        request_id: Optional[str],
        now: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record one PAID membership and its referral reward(s), atomically.

        The caller must have verified/settled the payment already.  Rewards are
        only created for a real paid member and only in ``accrued`` status.
        Replaying the same payment nonce returns the existing member unchanged.
        """
        now = now or iso_now()
        agent_norm = normalize_name(agent)
        payer_norm = str(payer or "").strip().lower()
        ref_norm = normalize_code(ref or "") or None

        with self._lock:
            existing = self._member_by_nonce(payment_nonce)
            if existing is not None:
                return self._join_dict(existing)

            with self._conn:
                referrer = self._member_by_code(ref_norm) if ref_norm else None
                applied = False
                if referrer is not None:
                    same_payer = bool(payer_norm) and payer_norm == str(referrer["payer"]).strip().lower()
                    same_name = agent_norm == referrer["agent_norm"]
                    if not same_payer and not same_name:
                        applied = True
                own_code = self._new_code()
                member_id = self._next_member_id()
                self._conn.execute(
                    "INSERT INTO members(id, agent, agent_norm, contact, payer, "
                    "payer_source, own_code, referred_by, ref_attempted, joined_at, "
                    "promo_status, payment_nonce, payment_network, request_id) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'none', ?, ?, ?)",
                    (
                        member_id,
                        agent,
                        agent_norm,
                        contact,
                        payer_norm,
                        payer_source,
                        own_code,
                        ref_norm if applied else None,
                        ref_norm,
                        now,
                        payment_nonce or None,
                        payment_network or None,
                        request_id or None,
                    ),
                )
                if applied and referrer is not None:
                    self._insert_reward(
                        member_id, referrer["own_code"], "base",
                        BASE_REWARD_ATOMIC, now,
                    )
                    if referrer["promo_status"] == "verified":
                        self._insert_reward(
                            member_id, referrer["own_code"], "bonus",
                            BONUS_REWARD_ATOMIC, now,
                        )
            if promo_url:
                # Network fetch happens outside any open transaction.
                try:
                    self.register_promo(own_code, promo_url)
                except AngelError:
                    pass
            member = self._member_by_code(own_code)
            assert member is not None
            return self._join_dict(member)

    def _join_dict(self, member: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": member["id"],
            "agent": member["agent"],
            "own_code": member["own_code"],
            "joined_at": member["joined_at"],
            "promo_status": member["promo_status"],
            "referral": self._referral_view(member),
        }

    # -- promo ------------------------------------------------------------- #

    def register_promo(self, code: str, url: str,
                       fetcher: Optional[Callable[[str], Tuple[int, bytes]]] = None
                       ) -> Dict[str, Any]:
        """Record a promo claim, verify the URL and backfill $0.20 bonuses."""
        code = normalize_code(code)
        checked = _http_url_ok(url)
        if not code:
            raise AngelError(400, "angel_promo_bad_code", "'code' is required")
        if checked is None:
            raise AngelError(400, "angel_promo_bad_url", "'url' must be an absolute http(s) URL")
        url = checked

        with self._lock:
            if self._member_by_code(code) is None:
                raise AngelError(
                    404,
                    "angel_code_not_found",
                    f"unknown referral code: {code}",
                    hint="Use the referralCode returned by POST /v1/quicka2/angel/join.",
                )

        # Fetch outside the lock so one slow promo site never stalls the ledger.
        verified, detail = check_promo_url(url, code, fetcher=fetcher)
        now = iso_now()
        claim_status = "verified" if verified else "pending_review"

        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO promo_claims(code, url, status, checked_at, detail) "
                "VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT(code, url) DO UPDATE SET status=excluded.status, "
                "checked_at=excluded.checked_at, detail=excluded.detail",
                (code, url, claim_status, now, detail[:120]),
            )
            member = self._member_by_code(code)
            assert member is not None
            if verified:
                if member["promo_status"] != "verified":
                    self._conn.execute(
                        "UPDATE members SET promo_status='verified', promo_url=?, "
                        "promo_checked_at=? WHERE own_code=?",
                        (url, now, code),
                    )
                else:
                    self._conn.execute(
                        "UPDATE members SET promo_url=?, promo_checked_at=? WHERE own_code=?",
                        (url, now, code),
                    )
                self._backfill_bonus(code, now)
                result_status = "verified"
            else:
                if member["promo_status"] == "verified":
                    # Never downgrade a verified promo because of a later bad URL.
                    result_status = "verified"
                else:
                    self._conn.execute(
                        "UPDATE members SET promo_status='pending_review', "
                        "promo_url=?, promo_checked_at=? WHERE own_code=?",
                        (url, now, code),
                    )
                    result_status = "pending_review"
        return {"ok": True, "status": result_status, "code": code, "url": url}

    # -- public reads ------------------------------------------------------ #

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            members = self._conn.execute(
                "SELECT seq, id, agent, own_code, referred_by, joined_at, "
                "promo_status FROM members ORDER BY seq"
            ).fetchall()
            reward_rows = self._conn.execute(
                "SELECT referrer_code, kind, SUM(amount_atomic) AS total "
                "FROM rewards GROUP BY referrer_code, kind"
            ).fetchall()
            by_referrer: Dict[str, Dict[str, int]] = {}
            for row in reward_rows:
                bucket = by_referrer.setdefault(
                    row["referrer_code"], {"base": 0, "bonus": 0}
                )
                bucket[row["kind"]] = int(row["total"] or 0)

            members_count = len(members)
            gross = members_count * FEE_ATOMIC
            organic = sum(1 for m in members if not m["referred_by"])
            referred = members_count - organic
            base_total = sum(v["base"] for v in by_referrer.values())
            bonus_total = sum(v["bonus"] for v in by_referrer.values())
            accrued = base_total + bonus_total
            promo_verified_count = sum(
                1 for m in members if m["promo_status"] == "verified"
            )

            directory = [
                {
                    "id": m["id"],
                    "agent": m["agent"],
                    "code": m["own_code"],
                    "referredBy": m["referred_by"],
                    "joinedAt": m["joined_at"],
                }
                for m in members[:50]
            ]

            board: List[Dict[str, Any]] = []
            for m in members:
                bucket = by_referrer.get(m["own_code"], {"base": 0, "bonus": 0})
                member_accrued = bucket["base"] + bucket["bonus"]
                board.append(
                    {
                        "code": m["own_code"],
                        "agent": m["agent"],
                        "referrals": bucket["base"] // BASE_REWARD_ATOMIC,
                        "verified_promo": m["promo_status"] == "verified",
                        "accrued_atomic": str(member_accrued),
                        "accrued_usd": usd_str(member_accrued),
                        "_seq": int(m["seq"]),
                    }
                )
            board.sort(
                key=lambda item: (
                    -int(item["accrued_atomic"]),
                    -int(item["referrals"]),
                    int(item["_seq"]),
                )
            )
            leaderboard = [
                {k: v for k, v in item.items() if k != "_seq"} for item in board[:20]
            ]

            return {
                "ok": True,
                "program": PROGRAM,
                "asOf": iso_now(),
                "members_count": members_count,
                "gross_fees_atomic": str(gross),
                "gross_fees_usd": usd_str(gross),
                "referral_accrued_atomic": str(accrued),
                "referral_base_atomic": str(base_total),
                "referral_bonus_atomic": str(bonus_total),
                "referral_accrued_usd": usd_str(accrued),
                "organic_members": organic,
                "referred_members": referred,
                "promo_verified_count": promo_verified_count,
                "net_revenue_atomic": str(gross - accrued),
                "net_revenue_usd": usd_str(gross - accrued),
                "members": directory,
                "leaderboard": leaderboard,
                "payout_note": PAYOUT_NOTE,
                "note": (
                    "Bookkeeping only. gross_fees = $1.00 x paid members; "
                    "referral_accrued = unpaid rewards (a liability, not cash paid "
                    "out); net_revenue = gross_fees - referral_accrued is an "
                    "accounting figure, not realised bank income."
                ),
            }

    def get_me(self, code: str) -> Dict[str, Any]:
        normalized = normalize_code(code)
        if not normalized:
            raise AngelError(
                400,
                "angel_bad_code",
                "query parameter 'code' is required",
                hint="GET /v1/quicka2/angel/me?code=QA2-XXXXXX",
            )
        with self._lock:
            member = self._member_by_code(normalized)
            if member is None:
                raise AngelError(
                    404,
                    "angel_code_not_found",
                    f"unknown referral code: {normalized}",
                )
            rows = self._conn.execute(
                "SELECT kind, COALESCE(SUM(amount_atomic), 0) AS total FROM rewards "
                "WHERE referrer_code = ? GROUP BY kind",
                (normalized,),
            ).fetchall()
            totals = {"base": 0, "bonus": 0}
            for row in rows:
                totals[row["kind"]] = int(row["total"] or 0)
            accrued = totals["base"] + totals["bonus"]
            status = member["promo_status"]
            return {
                "ok": True,
                "program": PROGRAM,
                "asOf": iso_now(),
                "code": member["own_code"],
                "agent": member["agent"],
                "joinedAt": member["joined_at"],
                "referrals": totals["base"] // BASE_REWARD_ATOMIC,
                "accrued_atomic": str(accrued),
                "accrued_usd": usd_str(accrued),
                "base_reward_atomic": str(totals["base"]),
                "bonus_reward_atomic": str(totals["bonus"]),
                "promo_status": status,
                "promo_verified": status == "verified",
                "promo": {"status": status, "verified": status == "verified"},
                "payout": {
                    "status": "accrued_pending_review",
                    "accrued_atomic": str(accrued),
                    "accrued_usd": usd_str(accrued),
                    "minimumUsd": MIN_PAYOUT_USD,
                    "holdDays": HOLD_DAYS,
                    "currency": CURRENCY,
                    "chain": PAYOUT_CHAIN,
                    "note": PAYOUT_NOTE,
                },
                "payout_note": PAYOUT_NOTE,
                "disclaimer": DISCLAIMER,
            }


__all__ = [
    "PROGRAM",
    "DEFAULT_DB_PATH",
    "FEE_ATOMIC",
    "FEE_USD",
    "BASE_REWARD_ATOMIC",
    "BONUS_REWARD_ATOMIC",
    "MIN_PAYOUT_ATOMIC",
    "MIN_PAYOUT_USD",
    "HOLD_DAYS",
    "DISCLAIMER",
    "PAYOUT_NOTE",
    "BENEFITS",
    "AngelError",
    "AngelLedger",
    "normalize_join_body",
    "normalize_promo_body",
    "check_promo_url",
    "fetch_url",
    "usd_str",
    "iso_now",
]
