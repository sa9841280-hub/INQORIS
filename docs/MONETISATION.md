# Monetisation

## Decision

- First paid plan: `starter`.
- Segment: independent developers, solo founders and small software teams using AI coding agents.
- Introductory price: 19 USD per month. The price is configurable; see `docs/OPERATIONS.md` section "Plans and pricing".
- The price and limits live in one place: the `plans` row in the SQLite database. Change them with `inqoris plan set`.

## Enforced limits

- `max_api_keys` / `api_keys`: 10 API keys per user. Enforced in `create_api_key`. A test proves the 11th key is refused.

## Limits not yet enforced

- Number of users or seats.
- Number of operations per month.
- Storage size.

These are not advertised because the product does not enforce them yet.

## Still to come

- Landing page and lead capture.
- Entitlement enforcement for the paid plan.
- Payment test mode (no payment provider is wired yet).

## Public page and lead capture

- Public page: `/pricing` (served by the app, no key needed).
- The page reads the plan from `GET /api/plans`; the price is not hard-coded.
- Email sign-up posts to `POST /api/leads` with one email field and consent version `v1`.
- The page lists what is not yet proven: Docker, PostgreSQL, S3, live AI provider, real email delivery, public TLS, KMS, multi-host operation and the external sandbox.
- Leads are read with `inqoris leads list` (table of email, time and consent version, plus count).
