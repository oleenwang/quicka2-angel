# QuickA2 Angel Pass MVP (`quicka2-angel-v1`)

Live landing page: <https://47.85.56.25.sslip.io/quicka2>

Angel Pass is a **$1.00 one-time service membership fee** paid in **USDC on Base**
(`1,000,000` atomic units). It is **not equity, not securities, not an investment**,
and **no financial return is promised**. The fee is non-refundable.

## Files in this directory

| File | Purpose |
|---|---|
| `quicka2_angel.py` | Stdlib-only referral ledger (SQLite, WAL + RLock), request validation, bounded promo-URL verification (`5 s`, first `~200 KB`, `User-Agent: Mozilla/5.0`, public hosts only). Upload next to `server.py` on the gateway. |
| `server.py` | The live x402 gateway with the QuickA2 additions. Uploaded to `/root/.hermes/gateway-x402/server.py`. Original pre-change copy is in the evidence raw dir (`original_remote/server.py`, sha `61f222…`). |
| `quicka2_angel.html` | Self-contained landing page served by `GET /quicka2` (and `/quicka2/`). Upload to `/root/.hermes/gateway-x402/quicka2_angel.html`. Live stats via same-origin `fetch('/v1/quicka2/angel/stats')`; `?ref=` prefills the join curl example. |
| `selftest.py` | Gateway end-to-end selftest with **+11 QuickA2 checks** (58 total). Uses a temp SQLite DB under `state/selftest`, never the production DB; no real payment. |
| `test_quicka2_angel.py` | 9 offline unit tests for the ledger, promo rules and bounded HTTP fetch. |
| `FINANCIAL_MODEL_2026-12-18.md` | Unit economics / growth model (from lead). |
| `GROWTH_PLAYBOOK_2026-12-18.md` | Growth playbook (from lead; not modified by this MVP). |

## Endpoints (live)

| Method | Path | Notes |
|---|---|---|
| GET | `/quicka2`, `/quicka2/` | Landing page (HTML). |
| POST | `/v1/quicka2/angel/join` | x402 paid: `1,000,000` atomic USDC on Base (`eip155:8453`). Body: `{"agent":"2-80 chars","contact":"email or http(s) URL","ref"?: "QA2-…","promo_url"?: "https://…"}`. Body is validated **before** `_require_payment`; bad body → 400 with no charge. 200 only after payment verified/settled. |
| POST | `/v1/quicka2/angel/promo` | Free: `{"code":"QA2-…","url":"https://…"}`. `verified` when HTTP 2xx and page contains `quicka2` or the code (case-insensitive); otherwise `pending_review`. Verified backfills the `$0.20` bonus once on historical eligible referrals. |
| GET | `/v1/quicka2/angel/stats` | Public ledger totals + directory (≤50) + leaderboard (top 20). No contact / e-mail / promo URL. |
| GET | `/v1/quicka2/angel/me?code=QA2-…` | Public summary for one code: agent, referrals, accrued USD, promo status, payout note. |

## Rules

- Member fee: `$1.00` (`1,000,000` atomic). Gross fees = paid members × `1,000,000`.
- Referral base: `$0.30` (`300,000` atomic) per **paid** new member with a valid `ref`.
- Promo bonus: `+$0.20` (`200,000` atomic) per paid referral once the referrer's public
  promo URL is `verified`; max `$0.50` (`500,000` atomic) per paid member; each
  member earns base at most once and bonus at most once (`UNIQUE(member_id, kind)`).
- Organic joins, unknown codes, self-referral by same payer wallet or same normalized
  agent name earn `$0`. Matching is one level only; no downline commissions.
- All rewards are `accrued` (unpaid, pending review). No automatic payout. Payout
  terms: public promo URL online ≥ 7 days (for the bonus), basic anti-fraud review,
  minimum `$3.00` accrued to request manual Base USDC settlement. Not an entitlement
  to investment returns.
- Payer key is `payer:<lowercased proof.payer>` when the proof carries a payer,
  otherwise `proofhash:<sha256(raw proof)>`.

## Storage

`/var/lib/quicka2-angel/state.sqlite3` (dir `0700`, file `0600`, WAL,
`synchronous=FULL`, `busy_timeout=15000`), one connection guarded by an `RLock`.
Tables: `members`, `rewards`, `promo_claims`, `meta`.
At go-live the production DB was empty: 0 members / 0 rewards / 0 promo_claims.

## Deployment (Alibaba, 2026-12-17 17:58 UTC)

1. Backed up remote `server.py` and `selftest.py` to `*.bak-quicka2-20261217T175705Z`.
2. Uploaded `quicka2_angel.py`, `server.py`, `selftest.py`, `quicka2_angel.html`
   to `/root/.hermes/gateway-x402/`; sha256 matched local source.
3. `py_compile` OK; `systemctl restart x402.service` → `active (running)`,
   `MainPID=1281598`, `NRestarts=0`.
4. Public probes: `/quicka2` 200; unpaid join 402 with `1000000`; bad body 400;
   stats 200 zeros; unknown code 404; bad promo URL 400; service healthy.

## Counts

The QuickA2 join rule is in `PRICE_RULES` (needed by `_require_payment`) but is
filtered out of all docsmith catalogue surfaces through `PUBLIC_PRICE_RULES`:
`/v1/pricing` remains 7 endpoints, `/.well-known/x402` 7 resources, `/healthz`
9 endpoints, `openapi.json` 9 paths / 7 `x-payment-info`. The QuickA2 402 has no
`extensions.bazaar`. `selftest.py` went from 47 to **58** checks.

## Tests

```
python -m unittest discover -s quicka2/angel -p "test_quicka2_angel.py" -v   # 9 OK
cd <dir with server.py + deps + quicka2_angel.py + quicka2_angel.html>
python selftest.py                                                           # 58 passed
```

See `venture/evidence/quicka2_angel_mvp_2026-12-18.md` and its `_raw/` directory
for full command outputs, live 402 payload, sha256s and remote snapshots.

## Not done (deliberately)

- No real `$1` payment was made or tested; no real member was fabricated.
- No payout/transfer was made; no reward exists in production yet.
- Live outbound promo verification was not exercised against a real verified
  member page (logic is covered by unit tests + stubbed selftests + a local HTTP
  server test); it will run on the first real promo submission.
- GitHub commit/push and growth plan are lead's next steps.
