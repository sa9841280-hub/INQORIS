# Desktop input

After Round 163, the following is proven for the desktop UI:

- Real mouse and keyboard input via `SendInput` changed application state in a running pywebview window.
- The nine recorded actions in `docs/evidence/round163/REAL_INPUT.md` include login, tab order, keyboard tab activation, project creation, operation start, execution detail, theme switch, and window resize.
- Each action records a foreground-window check before it ran.
- The execution id and its database row are recorded.

What is still not proven:

- Action (i) (worker concurrency setting) was not performed, because the main window has no UI for it and the settings page is not reachable from the main window.
- The full interactive flow was not repeated on every screen size.
- The captures were not visually reviewed by a human.

## Round 164

Proven in `docs/evidence/round164/`:

- Settings workspace entry point: real click on `button[data-view="settings"]` navigates the same top-level window to `/settings`; the concurrency field `#concurrency_value` was focused, `2` was typed, and `#save_concurrency` was clicked.
- Saved value read from SQLite `user_preferences`: `worker_concurrency = 2` for user `dbguser3`.
- Run start: real click on `#execution-create-form button[type='submit']` created execution `c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c`; the new row appeared in `#executions-body` with the same id; clicking that row opened detail `Execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c` with status `succeeded`.
- All actions recorded foreground checks; no scripted `document.body.focus()` was used.
