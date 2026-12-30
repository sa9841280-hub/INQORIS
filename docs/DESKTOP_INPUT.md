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
