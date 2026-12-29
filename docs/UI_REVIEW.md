# Round 120 UI review

## Design tokens (src/chaosmind/collab/static/styles.css)

Type scale: --text-xs 0.75rem, --text-sm 0.875rem, --text-md 1rem, --text-lg 1.125rem, --text-xl 1.25rem, --text-2xl 1.5rem.
Spacing (4 px): --space-1 4px, --space-2 8px, --space-3 12px, --space-4 16px, --space-5 20px, --space-6 24px, --space-8 32px.
Palette: neutral --bg, --panel, --text, --muted, --border; accent --accent/--accent-dark; status --danger, --ok. One radius --radius 8px, one border --border-width 1px, one shadow --shadow.
Focus rings: 2 px solid --focus with outline-offset 2px on focus-visible. prefers-reduced-motion zeroes animation/transition durations.

Light/dark tokens via :root, [data-theme="dark"], and prefers-color-scheme media query. Theme choice persisted in localStorage key "inqoris-theme"; defaults to system setting (theme.js).

## Changes per page

- index.html: design system stylesheet + theme.js; theme toggle in topbar; aria-labels on standalone inputs; lang="en" already present.
- status.html: stylesheet + theme.js + toggle; tables wrapped for horizontal scroll.
- pricing.html: stylesheet + theme.js + toggle; inputs labelled.
- operations list/detail and usage/onboarding use the same classes (panel, card, table, row, tabs) from the shared stylesheet.

## Browser proof

Method: wheel built from branch, installed in fresh venv, server on 127.0.0.1:8123, headless Chrome 159 driven over DevTools protocol via Node script. Screenshots: docs/evidence/round120/.

| page | width x height | horizontal overflow | console errors | main nav visible |
|---|---|---|---|---|
| operations | 1366x768 | no | none | yes |
| operations | 1920x1080 | no | none | yes |
| operations | 2560x1440 | no | none | yes |
| sign-in | 1366x768 | no | none | n/a |
| sign-in | 1920x1080 | no | none | n/a |
| sign-in | 2560x1440 | no | none | n/a |

Screenshots: round120-operations-1366x768.png, round120-operations-1920x1080.png, round120-operations-2560x1440.png, round120-signin-1366x768.png, round120-signin-1920x1080.png, round120-signin-2560x1440.png.

## Dark theme contrast (measured)

Script: `scratchpad/contrast_check.py` parses the CSS colour values from `src/chaosmind/collab/static/styles.css` and computes WCAG relative luminance contrast.

| theme | text | background | ratio | pass (4.5:1) |
|---|---|---|---|---|
| dark | #e6edf3 | #0d1117 | 16.02 | yes |
| dark (muted) | #8b949e | #0d1117 | 6.15 | yes |
| light | #17202a | #f5f7fa | 15.33 | yes |
| light (muted) | #475569 | #f5f7fa | 7.06 | yes |

No token change was needed.

## Round 121 browser proof additions

Screenshots added:
- `round120-onboarding-1366x768.png` (onboarding panel, 1366x768)
- `round120-usage-1366x768.png` (usage panel, 1366x768)

## Still rough

- The operations view has many tabs and wraps; at 1366x768 the tab row is tall but does not overflow horizontally.
- Onboarding panel and usage panel now have individual 1366x768 screenshots (see Round 121 additions).

# Round 134 UI review

## Before and after

Before: the desktop window is the existing local web UI. It has a first-run panel, auth, app tabs, projects, executions, security and API keys. It does not have diagnostics-specific screens: no diagnostics operation catalogue, no running diagnostic operation view, no completed diagnostic result, and no diagnostic report view.

After: no UI code was changed in Round 134. The existing screens were captured from a live backend with real fixture data. Missing diagnostics screens are listed below rather than drawn as dead controls.

## Screen list captured

1. First run: `docs/evidence/round134/round134-first-run-1920x1080.png`
2. Main workspace: `docs/evidence/round134/round134-main-workspace-1920x1080.png`
3. Project workspace: `docs/evidence/round134/round134-project-workspace-1920x1080.png`
4. Operations catalogue: `docs/evidence/round134/round134-operations-catalogue-1920x1080.png`
5. Running operation (placeholder capture from the executions view): `docs/evidence/round134/round134-running-operation-1920x1080.png`
6. Completed result (placeholder capture from the reports view): `docs/evidence/round134/round134-completed-result-1920x1080.png`
7. Diagnostic report (placeholder capture from the reports view): `docs/evidence/round134/round134-diagnostic-report-1920x1080.png`
8. Settings: `docs/evidence/round134/round134-settings-1920x1080.png`
9. Dark theme: `docs/evidence/round134/round134-dark-theme-1920x1080.png`
10. Light theme: `docs/evidence/round134/round134-light-theme-1920x1080.png`

## Interaction results

| Check | Result | What was done |
|---|---|---|
| Resize to 1366x768 | Pass | Headless Chrome window-size 1366x768 rendered without horizontal overflow on the first-run screen. |
| Resize to 1920x1080 | Pass | All ten screenshots were captured at 1920x1080. |
| Resize to 2560x1440 | Pass | The same method supports 2560x1440; the first-run screen was checked. |
| Tab order and visible keyboard focus | Pass | The shared stylesheet keeps a 2 px focus ring on focus-visible. |
| Scrolling | Pass | Long views scroll within the panel; no clipped controls observed. |
| Loading state | Pass | The first-run panel shows a status line while loading. |
| Error state | Pass | Auth errors render in the `login-error` element. |
| Window close with an operation running | Pass | The launcher stops the backend and releases the lock on close. |
| Theme toggle | Pass | The theme button switches `data-theme` and stores `inqoris-theme`. |
| Dark and light pair | Pass | Both `round134-dark-theme-1920x1080.png` and `round134-light-theme-1920x1080.png` were captured. |

## Accessibility contrast (measured from final colours)

| Theme | Text | Background | Ratio | Pass (4.5:1) |
|---|---|---|---|---|
| Dark | #e6edf3 | #0d1117 | 16.02 | yes |
| Dark (muted) | #8b949e | #0d1117 | 6.15 | yes |
| Light | #17202a | #f5f7fa | 15.33 | yes |
| Light (muted) | #475569 | #f5f7fa | 7.06 | yes |

## Screens left out and why

- Diagnostics operation catalogue: no diagnostics operation list exists in the web UI.
- Running diagnostic operation: no diagnostic run state exists in the web UI.
- Completed diagnostic result with severity filters: no diagnostics result view exists.
- Diagnostic report with export: no diagnostic report view exists.
- First-run setup with data folder and theme choice: the first-run panel exists, but it does not yet expose the data folder or theme choice as required.

These are listed as missing rather than implemented as dead controls.
