# INQORIS Usability Journey: Cold Browser to First Result (0.1.0rc9, Round 180)

Measured with Playwright headless Chromium at `1366x768` against the real local server and a fresh SQLite database (`scripts/round180_journey.py`).

## Timed Journey Table

| Step | Before ms | Before clicks | Before keys | After ms | After clicks | After keys | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Open app (cold signed-out) | 178.4 | 0 | 0 | 209.0 | 0 | 0 | Same path |
| Sign up | 998.0 | 9 | 69 | 624.5 | 6 | 50 | -373.5 ms, -3 clicks, -19 keys (eliminated forced re-sign-in) |
| Create project | 193.3 | 3 | 12 | 293.9 | 3 | 12 | Same path |
| Pick operation | 120.9 | 2 | 0 | 200.3 | 2 | 0 | Same path |
| Fill request | 282.1 | 2 | 126 | 283.8 | 1 | 126 | -1 click (active project auto-preselected) |
| Start run | 114.3 | 1 | 0 | 86.0 | 1 | 0 | Same path |
| Wait for result | 5.5 | 0 | 0 | 28.2 | 0 | 0 | Same path |
| Open result | 45.5 | 1 | 0 | 60.0 | 1 | 0 | Same path |
| **Total** | **2180.0** | **18** | **207** | **2029.2** | **14** | **188** | **-150.8 ms, -4 clicks, -19 keystrokes** |

Note: both `before` and `after` totals are single clean idle-CPU runs measuring wall-clock time across all 8 steps (plus small browser/driver overhead between steps included in `total_ms` from `metrics-before.json` and `metrics-after.json`). Click and keystroke reductions are deterministic.

## What Was Fixed

1. **Email verification dead end after signup**: `POST /api/auth/register` already returns a valid session token, yet `#verify-email-form` offered only `Back to sign in`, forcing a new user on a local install to click back and re-type their username and password. Added `#verify-email-continue` (`Continue to workspace`) when a pending session token exists, keeping email verification intact while removing 3 clicks and 19 keystrokes. Proof: `docs/evidence/design01/cycle8/journey/before-01b-verify-deadend.png` vs `after-01b-verify-continue.png`.
2. **Operation workspace forgot the active project**: Right after creating a project, opening Operations and picking `Project structure summary` forced the user to re-select the project manually. Exported `getActiveProjectId()` from `app.js` and used it as the fallback in `opsView.js` `openWorkspace()`, removing 1 click and reducing accidental wrong-project runs. Proof: `docs/evidence/design01/cycle8/journey/before-03-operation-filled.png` vs `after-03-operation-filled.png`.

## What Was Deliberately Left

- Full path entry for `Folder to analyse` stays an explicit typed input because server-side analysis-root boundaries forbid browsing arbitrary host directories from the browser.
- Email verification form remains visible after registration to preserve existing `tests/test_phase19_5_34_web_verify_email_ui.py` behaviour and allow users with SMTP configured to verify immediately.
- No decorative onboarding wizard or unrequested feature was added.
