# Free-first local policy (2026-12-29)

## What changes for a local user

When the switch is on, the local desktop edition can do unlimited local work.
An operation run from the local desktop instance is still recorded in usage
history, but it does not count against the monthly operation quota.

## What does not change

- Seats stay at 5.
- API keys stay at 5.
- Concurrency limits stay the same.
- Request size stays at 2 MiB.
- Auth route limit stays at 64 KiB.
- JSON item and depth limits stay the same.
- Rate limiting stays the same.
- Account lockout stays the same.
- Audit trail stays the same.
- Project permissions stay the same.

## Why the monthly cap is removed for local work

Local work runs on the user's own machine and does not consume shared server
resources. The cap exists to protect shared infrastructure. It does not need to
apply to local work.

## How billing records stay correct

Every operation is still written to usage history. Each record stores whether
it counted against the quota (`progress_json` contains `quota_exempt`). A report
can still show real usage. Activating the switch later does not require a data
migration because the fact is on each record.

## How to switch it on and off

Set the environment variable `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` to `1`, `true`,
`yes`, or `on` before starting the app. Unset it (or set to `0`) to turn it off.
Default is off.

## How to roll back

Unset the environment variable and restart. All limits return to their current
values. No data migration is needed.

## Founder review

Recommendation: keep the switch off by default. Activate it only after Austin
approves. The switch is `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS`.

## Switch name

`CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS`
