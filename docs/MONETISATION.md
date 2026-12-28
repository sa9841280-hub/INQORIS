# Monetisation

## Decision

- First paid plan: `starter`.
- Segment: independent developers, solo founders and small software teams using AI coding agents.
- Introductory price: 19 USD per month. The price is configurable; see `docs/OPERATIONS.md` section "Plans and pricing".
- The price and limits live in one place: the `plans` row in the SQLite database. Change them with `inqoris plan set`.

## Enforced limits

- `max_api_keys` / `api_keys`: 10 API keys per user. Enforced in `create_api_key`. A test proves the 11th key is refused.
- `max_seats` / `seats`: 5 seats per organisation. Enforced when an invitation is accepted; the owner is never locked out. A test proves the seat beyond the limit is refused.
- `max_operations_per_month` / `operations_per_month`: 100 operations per organisation per calendar month. Enforced in `create_execution`; the count resets in a new month. A test proves the operation beyond the limit is refused and that the count resets.

## Limits not yet enforced

- Storage size.

These are not advertised because the product does not enforce them yet.

## Still to come

- Landing page and lead capture.
- Payment test mode (no payment provider is wired yet).

## Public page and lead capture

- Public page: `/pricing` (served by the app, no key needed).
- The page reads the plan from `GET /api/plans`; the price is not hard-coded.
- Email sign-up posts to `POST /api/leads` with one email field and consent version `v1`.
- The page lists what is not yet proven: Docker, PostgreSQL, S3, live AI provider, real email delivery, public TLS, KMS, multi-host operation and the external sandbox.
- Leads are read with `inqoris leads list` (table of email, time and consent version, plus count).

## Payment state

| Item | State |
|---|---|
| Live payment | NOT AUTHORISED, NOT VERIFIED |
| Test-mode subscription | Proven (test mode only; no money moves) |

The only proven payment path is test mode. It creates a subscription record with status `test_mode_active` and `test_mode = 1`. No card data is taken or stored and no external service is called.

## Revenue status

Status words: IMPLEMENTED, TESTED, VERIFIED, NOT ACHIEVED.

- IMPLEMENTED: test-mode subscription records and limits enforcement.
- TESTED: full test suite and browser proof on a wheel.
- VERIFIED: test-mode payment path only.
- REVENUE-ACHIEVED: NOT ACHIEVED. There are no customers yet and no evidence of revenue.
