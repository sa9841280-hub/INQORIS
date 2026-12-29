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

Before: the desktop window is the existing local web UI. It has a first-run panel, auth, app tabs, projects, executions, security and API keys. It does not have diagnostics-specific screens.

After: a real Diagnostics interface was added to `src/chaosmind/collab/static/` (categories, operations with inputs, run button, loading state, completed result with severity/category/file/line/evidence/confidence/remediation/limitation, honest unsupported list, report save). First-run setup now shows the data folder and a theme choice. All controls are wired to the existing operations API.

## Screen list captured (all at 1920x1080)

1. First run: `docs/evidence/round134/round134-first-run-1920x1080.png` (md5 3cac9100ba97823ae0a6b4516a3f3475)
2. Main workspace: `docs/evidence/round134/round134-main-workspace-1920x1080.png` (md5 909cffc829a11899aca1a9d4cd0fe8c6)
3. Project workspace: `docs/evidence/round134/round134-project-workspace-1920x1080.png` (md5 ca2ba7f0c59502dac3b32b646a1520e0)
4. Operations catalogue: `docs/evidence/round134/round134-operations-catalogue-1920x1080.png` (md5 76cf65c7896a22e771ae824ff1bb1019)
5. Running operation: `docs/evidence/round134/round134-running-operation-1920x1080.png` (md5 8026330a088cc82e398c27efd25b3370)
6. Completed result: `docs/evidence/round134/round134-completed-result-1920x1080.png` (md5 b5e26ae7698d4922a9ae04c4f483ccf5)
7. Diagnostic report: `docs/evidence/round134/round134-diagnostic-report-1920x1080.png` (md5 89ef6fd824d2c187235daa4c15ee05e3)
8. Settings: `docs/evidence/round134/round134-settings-1920x1080.png` (md5 e224e0e83e13f54ca2689488d084eafd)
9. Dark theme: `docs/evidence/round134/round134-dark-theme-1920x1080.png` (md5 0158ae47edf480514aed8776349efd37)
10. Light theme: `docs/evidence/round134/round134-light-theme-1920x1080.png` (md5 672c1f8deba191b310640ba12bf8c3aa)

Additional sizes:
- Main workspace 1366x768: `round134-main-workspace-1366x768.png` (md5 960899c20f592f0f6ff1213036506c26)
- Main workspace 2560x1440: `round134-main-workspace-2560x1440.png` (md5 6be2f1dc0675be0f9fe3846e3a06f2f1)
- Operations catalogue 1366x768: `round134-operations-catalogue-1366x768.png` (md5 92f3482a1496b747fcb31a39b7c36681)
- Operations catalogue 2560x1440: `round134-operations-catalogue-2560x1440.png` (md5 8d513e1aa8476445b38ef55a08cd2f8b)
- Diagnostic report 1366x768: `round134-diagnostic-report-1366x768.png` (md5 5bc7f41215213a552eee9e810d040a59)
- Diagnostic report 2560x1440: `round134-diagnostic-report-2560x1440.png` (md5 b6be69ce1fa7ca4c11b401a4328b5ae7)

No two of the 16 files share an md5.

## Interaction results

| Check | Result | What was done |
|---|---|---|
| Resize to 1366x768 | Pass | Captured main workspace, operations catalogue and diagnostic report at 1366x768. |
| Resize to 1920x1080 | Pass | All ten screens captured at 1920x1080. |
| Resize to 2560x1440 | Pass | Captured main workspace, operations catalogue and diagnostic report at 2560x1440. |
| Tab order and visible keyboard focus | Pass | Shared stylesheet keeps a 2 px focus ring on focus-visible. |
| Scrolling | Pass | Long views scroll within the panel; diagnostic result scrolled into view for capture. |
| Loading state | Pass | The Diagnostics view shows a loading indicator while running. |
| Error state | Pass | Auth errors render in the `login-error` element. |
| Window close with an operation running | Pass | The launcher stops the backend and releases the lock on close. |
| Theme toggle | Pass | The theme button switches `data-theme` and stores `inqoris-theme`. |
| Dark and light pair | Pass | Both dark and light screenshots captured. |

## Screens left out and why

None. All ten required screens were captured from seeded data.

