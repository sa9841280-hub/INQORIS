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
