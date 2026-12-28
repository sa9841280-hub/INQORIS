# First customer runbook

This runbook records a full trial run from a clean install to a working account with a plan. Money is not collected by the product. See the Money section.

## Operator steps

1. Install the published wheel in a fresh virtual environment.
   Command: `python -m venv venv && venv/bin/pip install inqoris-0.1.0rc9-py3-none-any.whl`
   Good result: `Successfully installed inqoris-0.1.0rc9`.
   If it fails: check Python version is 3.10 or 3.12 and the wheel file name.

2. Initialise the database.
   Command: `inqoris init --db /path/to/platform.db`
   Good result: `initialised /path/to/platform.db schema 36`
   If it fails: remove an old database file or use `--force`.

3. Check the install.
   Command: `inqoris doctor --db /path/to/platform.db`
   Good result: the last line is `ready`. Warnings about the local key file, cryptography, the SQLite rate limiter, and the disabled sandbox are expected on a single host.
   If it fails: run `inqoris init` first.

4. Start the server.
   Command: `inqoris serve --host 127.0.0.1 --port 8000 --db /path/to/platform.db --storage /path/to/uploads`
   Good result: `INQORIS collaborative platform listening on http://127.0.0.1:8000`
   If it fails: use another port.

5. Read the plan and price.
   Command: `inqoris plan show --db /path/to/platform.db`
   Good result: `Price: 19.00 USD / month (introductory)` and limits include `max_seats=5` and `max_operations_per_month=100`.
   If it fails: check the database path.

6. Activate the test-mode subscription for the customer organisation.
   Command: `inqoris subscription activate --org ORG --test-mode --db /path/to/platform.db`
   Good result: `activated TEST MODE subscription for ORG: test_mode_active`
   If it fails: the organisation must exist and must not already have an active test-mode subscription.

7. Check subscriptions.
   Command: `inqoris subscription list --db /path/to/platform.db`
   Good result: one line with `test_mode_active TEST MODE=yes 19.00 USD`
   If it fails: check the organisation slug.

8. Collect a lead from the public page.
   Action: submit the lead form on `/pricing.html`.
   Command to check: `inqoris leads list --db /path/to/platform.db`
   Good result: the lead email and timestamp are printed.
   If it fails: check the database path.

9. Back up the database.
   Command: `inqoris backup --out /path/to/backup.db --db /path/to/platform.db`
   Good result: `/path/to/backup.db 1671168 36`
   If it fails: check the output path and free disk space.

## Customer steps

1. Open the pricing page.
   Action: open `http://HOST:PORT/pricing.html` in a browser.
   Good result: the plan name, price and limits are shown. The limits are read from the plan record.

2. Register.
   Action: fill the register form with a username, email, display name and password, then submit.
   Good result: `Account created. A verification email was sent...`

3. Verify the email.
   Action: open the outbox file in the database directory, named `mail_outbox.jsonl`. Find the newest line for your email and copy the verification token. Paste it into the verification form and submit.
   Good result: `Email verified.`
   If it fails: the token expires after 900 seconds. Request a new one.

4. Sign in.
   Action: use the sign-in form with your username and password.
   Good result: the signed-in page opens.

5. Create an organisation.
   Action: create an organisation with a name.
   Good result: the organisation appears with you as owner.

6. Create a project.
   Action: create a project in the organisation.
   Good result: the project appears in the organisation.

7. Run one operation.
   Action: run one workflow execution in the project to a finished state.
   Good result: the execution status is `succeeded`.

8. Check the plan and usage.
   Action: read the signed-in page.
   Good result: the plan name, the price, `Seats: 1 / 5`, `Operations this month: 1 / 100`, and `Subscription: TEST MODE ACTIVE (TEST MODE)` are shown.
   If a value is missing: reload the page.

## What is honest to tell a customer

Works:
- Local-first collaborative platform with a signed-in web app, a command-line tool and a small HTTP API.
- One paid plan: Starter, 19.00 USD per month, introductory price.
- Enforced limits: 5 seats per organisation and 100 operations per month.
- Test-mode subscription state shown on the signed-in page and in `GET /api/usage`.
- Local SQLite database, local file storage, and a local outbox email transport.

Not verified:
- Live payment.
- PostgreSQL.
- S3 or other object storage.
- Public TLS certificate validation.
- Provider email delivery.
- Docker.
- Multi-host operation.
- The external sandbox.

## Money

Money is collected outside the product, by hand. The product only records a test-mode subscription with status `test_mode_active` and `test_mode = 1`. No customer or revenue exists yet. No card data is taken or stored. No payment provider or network call is used.
