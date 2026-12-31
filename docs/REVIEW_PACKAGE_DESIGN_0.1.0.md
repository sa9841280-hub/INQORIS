# INQORIS Design Review Package (0.1.0rc9, Round 181)

Independent reviewer starting point for the INQORIS-CRISP-DESIGN-01 redesign on branch `feature/professional-workspace`.

## Commit Range

- Baseline (`main` / `origin/main`): `ad8ed35`
- Branch HEAD: see `git rev-parse --short HEAD` on `feature/professional-workspace` (exact range `ad8ed35..HEAD`).
- Do not merge, tag, publish, or rewrite history from this package.

## Files Worth Reviewing First

1. **Design tokens and shell**: `src/chaosmind/collab/static/tokens.css`, `src/chaosmind/collab/static/styles.css`, `src/chaosmind/collab/static/theme.js`, `src/chaosmind/collab/static/shell.js`.
2. **Auth surfaces (Cycle 9)**: `src/chaosmind/collab/static/index.html` (`#auth-screen`, `#auth-panel`, `#first-run-panel`) and auth handlers in `src/chaosmind/collab/static/app.js`.
3. **Operations, results, reports (Cycle 4/8/9)**: `src/chaosmind/collab/operation_catalogue.py`, `src/chaosmind/collab/static/opsView.js`.
4. **Palette, shortcuts, settings**: `src/chaosmind/collab/static/palette.js`, `src/chaosmind/collab/static/settingsView.js`, `src/chaosmind/collab/settings_handlers.py`.
5. **Public website and token sync**: `scripts/sync_site_tokens.py`, `site/assets/tokens.css`, `site/assets/style.css`, and the 7 pages under `site/`.
6. **Evidence and reports**: `docs/evidence/design01/gallery.html`, `docs/FINAL_DESIGN_REPORT_0.1.0.md`, `docs/DESIGN_DELTA_0.1.0.md`, `docs/DESKTOP_PREVIEW_0.1.0.md`, `docs/USABILITY_JOURNEY_0.1.0.md`, `docs/DESIGN_PERFORMANCE_0.1.0.md`.

## Reproduce Captures, Journey, Performance and Gates

Run from the repository root (`AR TOOLS GLOBAL/CHAOSMIND`) on Windows with Python 3.12 and Playwright Chromium installed:

```powershell
# Full regression gate (one process)
$env:CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS = "0"
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -t .

# Token sync and release consistency checkers
python scripts/sync_site_tokens.py --check
python scripts/check_release_consistency.py --allow-missing-local-artifacts

# Auth redesign captures (Cycle 9)
$env:PYTHONPATH = "src"; python scripts/round181_auth_capture.py

# After-state 26-surface + mobile site captures (Cycle 7/8)
$env:PYTHONPATH = "src"; python scripts/round178_after_capture.py

# Cold-browser usability journey timing
$env:PYTHONPATH = "src"; python scripts/round180_journey.py --mode after

# 3-trial median performance comparison (ad8ed35 vs HEAD)
$env:PYTHONPATH = "src"; python scripts/round180_perf.py

# Rebuild Founder Gallery (fails if any referenced PNG is missing)
python scripts/round181_build_gallery.py
```

Note: `scripts/round181_desktop_preview.py` extracts `dist/INQORIS-0.1.0rc9-design-preview-x64-portable.zip` to `%TEMP%\inqoris-cycle9-preview\app`, launches the real `INQORIS.exe` pywebview window, and captures it with `scripts/capture_printwindow.ps1`.

## The 11 Verdicts to Check

Verify each verdict independently in `docs/FINAL_DESIGN_REPORT_0.1.0.md`:
1. Owner requirements delivered.
2. Design system (colour, type, spacing, icons, components).
3. Application shell (sidebar, top bar, workspace, right panel).
4. Home and project workspace.
5. Operation experience (catalogue, workspace, live states, results, reports).
6. Multitasking (tabs, overflow, restore).
7. Command palette, keyboard shortcuts and settings.
8. Public website.
9. Visual verification (folders, counts, sizes, human-inspected images).
10. Usability journey and performance (real numbers and trade-offs).
11. Security, regression and the release gate.

## Questions the Independent Reviewer Must Answer

1. Do all five auth states (sign in, create account, reset password, verify email, verify with code) share the exact design system tokens in both light and dark themes and at 390 px width without breaking existing auth or MFA flows?
2. Does the portable preview build stay clearly labelled as local, unsigned and unpublished, without overwriting the `v0.1.0rc9` manifest zip or claiming an installer rebuild without `ISCC.exe`?
3. Does the Start-a-run optimization (`renderLive(created, [])` plus parallel `Promise.all`) display only real server data with no invented state?
4. Are the slower shell load and Home FMP trade-offs honestly recorded and acceptable for a local workspace?
5. Are any raw identifiers, underscore tokens, duplicate tabs, clipped edges, or unsupported claims still visible anywhere in `docs/evidence/design01/gallery.html` or `site/`?
6. Does every assertion in `tests/test_round181_cycle9.py` and prior Cycle 2-8 tests verify real behaviour without weakening backend security controls?
