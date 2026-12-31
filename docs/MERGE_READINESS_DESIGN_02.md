# Merge-Readiness Checklist: `feature/professional-workspace` → `main`

Read-only decision checklist for Austin. **No merge, rebase, cherry-pick, tag, or push to `main` has been performed.**

## Branch & Diff Summary

- **Base (`main` / `origin/main`):** `ad8ed358b80c8771ab5f9511ad9e85aa51b13149`
- **Target snapshot (`feature/professional-workspace`):** `8feb15e098dfe1d81a1e0d73160a0dab70634624`
- **Merge-base:** `ad8ed358b80c8771ab5f9511ad9e85aa51b13149` (`0` behind, `24` ahead — strictly fast-forwardable; plus the Round 188 docs commit once pushed)
- **Diffstat (`ad8ed35..8feb15e`):** `555 files changed, 32805 insertions(+), 1352 deletions(-)` (`528` added, `27` modified, `0` deleted)

## Commits Between `main` (`ad8ed35`) and `8feb15e` (24 commits)

**INQORIS-CRISP-DESIGN-01 (13 commits):**
- `7e67833` Round 172: design audit and 38-image baseline for INQORIS-CRISP-DESIGN-01 Cycle 1
- `da7ed2f` Round 173 Cycle 2: fix Settings 500, add tokens and product shell
- `c586453` Round 174 Cycle 3: home launcher, GitHub-like project workspace, settings sections
- `6f497a4` Fix four Round 174 defects and build Cycle 4 operations, results, reports and document tabs
- `cc9da36` Fix Round 175 sidebar, tab strip, results and copy defects; complete Cycle 5 palette, shortcuts, settings and secondary views
- `0507060` Fix four Round 176 defects and redesign public website onto shared tokens
- `b19bb25` Fix 390px mobile site header, complete Cycle 7 after-review and gallery, fix reviewed defects
- `b1865b7` Fix five Cycle 7 defects and align outdated UI assertions after full regression
- `355a358` Record Cycle 8 full regression, scans and clean-checkout proof screenshots
- `d833383` Fix Round 179 tab width, execution labels, double fetch and journey friction
- `b822570` Record Cycle 8 part 2 gallery refresh, journey timings, performance medians and full-suite gate
- `3d3e711` Redesign auth surfaces, fix hidden shell override and speed up start-run state
- `1db26b6` Add Cycle 9 auth/desktop captures, Founder Gallery and final design reports

**INQORIS-CRISP-DESIGN-02 (11 commits):**
- `1e63c9a` Design 02 Cycle 1: master tokens, theme label fix, calm sidebar and approved Home
- `6ce133f` Round 182: add Design 02 Cycle 1 spec, tests, captures and gallery
- `879b433` Design 02 Cycle 2: Home fidelity, GitHub-like projects, catalogue, execution and 8-section results
- `835f691` Round 183: add Design 02 Cycle 2 tests, captures, gallery and docs
- `f76e0eb` Design 02 Cycle 3: native path pickers, split workspace and permission-aware search
- `19a0ac1` Design 02 Cycle 3: tests, evidence captures, gallery and docs
- `0141ff3` Design 02 Cycle 4: settings rail, centred auth, interaction polish and perf recovery
- `7853ea4` Design 02 Cycle 4: perf results, tests, captures, gallery and docs
- `b42096b` Design 02 Cycle 5: Home visual iterations, stateViews fix and website alignment
- `cb55636` Design 02 Cycle 5: 20 final captures, gallery, tests and docs
- `8feb15e` Design 02 Cycle 6: fix dialog_bridge startup import, FileDialog enum, final report and perf

## Files Changed by Area (`ad8ed35..8feb15e`)

| Area | Added | Modified | Deleted |
| --- | ---: | ---: | ---: |
| `src/chaosmind/collab` | 8 | 9 | 0 |
| `src/chaosmind/desktop` | 1 | 1 | 0 |
| `site` | 7 | 10 | 0 |
| `tests` | 14 | 6 | 0 |
| `scripts` | 20 | 0 | 0 |
| `docs` (non-evidence) | 12 | 1 | 0 |
| `docs/evidence/design01` | 388 | 0 | 0 |
| `docs/evidence/design02` | 78 | 0 | 0 |
| **Total** | **528** | **27** | **0** |

### Source Files (`19` total)
- **Added (9):** `src/chaosmind/collab/operation_catalogue.py`, `src/chaosmind/collab/path_validation.py`, `src/chaosmind/collab/search_service.py`, `src/chaosmind/collab/static/opsView.js`, `src/chaosmind/collab/static/palette.js`, `src/chaosmind/collab/static/settingsView.js`, `src/chaosmind/collab/static/shell.js`, `src/chaosmind/collab/static/tokens.css`, `src/chaosmind/desktop/dialog_bridge.py`
- **Modified (10):** `src/chaosmind/collab/api.py`, `src/chaosmind/collab/orgs.py`, `src/chaosmind/collab/server.py`, `src/chaosmind/collab/settings_handlers.py`, `src/chaosmind/collab/static/app.js`, `src/chaosmind/collab/static/index.html`, `src/chaosmind/collab/static/stateViews.js`, `src/chaosmind/collab/static/styles.css`, `src/chaosmind/collab/static/theme.js`, `src/chaosmind/desktop/launcher.py`

### Website Files (`17` total)
- **Added (7):** `site/pricing.html`, `site/assets/theme.js`, `site/assets/tokens.css`, `site/assets/screenshot-diagnostics-report.png`, `site/assets/screenshot-home-dark.png`, `site/assets/screenshot-operations-catalogue.png`, `site/assets/screenshot-project-workspace.png`
- **Modified (10):** `site/index.html`, `site/download.html`, `site/install.html`, `site/docs.html`, `site/security.html`, `site/privacy.html`, `site/feedback.html`, `site/assets/style.css`, `site/assets/screenshot-settings.png`, `site/assets/screenshot-sign-in.png`

### Tests Added (`14`) & Modified (`6`)
- **Added (14):** `test_round173_settings_org_owner.py`, `test_round174_cycle3.py`, `test_round175_cycle4.py`, `test_round176_cycle5.py`, `test_round177_cycle6.py`, `test_round178_cycle7.py`, `test_round179_cycle8.py`, `test_round180_cycle8_part2.py`, `test_round181_cycle9.py`, `test_round182_design02_cycle1.py`, `test_round183_design02_cycle2.py`, `test_round184_design02_cycle3.py`, `test_round185_design02_cycle4.py`, `test_round186_design02_cycle5.py`
- **Modified (6):** `test_phase120_ui_shell.py`, `test_phase19_5_10_workspace_operation_ui.py`, `test_phase19_5_4_workspace_executions_ui.py`, `test_phase19_7_landing_leads.py`, `test_round134_diagnostics_ui.py`, `test_round164_settings_entry.py`

### Docs Added (`12`) & Modified (`1`)
- **Added (12):** `DESIGN_02_REFERENCE_SPEC.md`, `DESIGN_AFTER_REVIEW_0.1.0.md`, `DESIGN_AUDIT_0.1.0.md`, `DESIGN_DELTA_0.1.0.md`, `DESIGN_PERFORMANCE_0.1.0.md`, `DESIGN_SYSTEM.md`, `DESKTOP_PREVIEW_0.1.0.md`, `FINAL_DESIGN_REPORT_0.1.0.md`, `FINAL_REPORT_DESIGN_02_0.1.0.md`, `REVIEW_PACKAGE_DESIGN_0.1.0.md`, `USABILITY_JOURNEY_0.1.0.md`, `WEBSITE_DESIGN_0.1.0.md` *(plus this `MERGE_READINESS_DESIGN_02.md`)*
- **Modified (1):** `docs/PROJECT_STATE.md`

### Evidence Folders Added (`17` entries)
- `docs/evidence/design01/`: `after`, `before`, `cycle2`, `cycle3`, `cycle4`, `cycle5`, `cycle6`, `cycle8`, `cycle9`, `gallery.html`
- `docs/evidence/design02/`: `cycle1`, `cycle2`, `cycle3`, `cycle4`, `cycle5`, `final`, `gallery.html`

### Scripts Added (`20`)
`round172_design_baseline.py` through `round186_design02_cycle5.py`, `round180_perf.py`, `round185_perf.py`, `sync_site_tokens.py` (see `git diff --name-only --diff-filter=A ad8ed35..8feb15e -- scripts/`).

## Release & Version Files Touched

- **None.** `pyproject.toml`, `src/chaosmind/__init__.py`, `packaging/`, and the `v0.1.0rc9` release manifest/checksums are **untouched** (`scripts/check_release_consistency.py` exits `0`). The only file matching `*manifest*` is `docs/evidence/design02/final/FINAL_MANIFEST.json`.
- Owner-provided reference image and `Founder-Gallery.html` remain strictly **outside Git**.

## Known Limitations Traveling With the Branch

- **Start-a-run performance (PARTIAL):** `78.9 ms` median / `94.3 ms` p95 in Playwright vs `< 60 ms` target (`13.4 ms` in-browser click→DOM badge).
- **Home first paint boundary:** `202.9 ms` median in Cycle 6 solo (`183.6 ms` in Cycle 4 solo) vs `< 200 ms` target.
- **No native Windows OS folder-dialog screenshot:** OS navigation pane showed personal entries; dialog bridge verified functionally only.
- **Unsigned portable preview & no installer:** `ISCC.exe` not installed (`BLOCKED`); no code-signing certificate.
- **Billing, live AI provider, and public website deploy:** deliberately disabled / local only for `0.1.0rc9`.
- **Search scope:** server-authorized metadata and records only (no full-text search across raw source contents).
- **Four-pane layout:** wide viewports (`>= 1800px`) only.

## Pre-Merge Decision Items for Austin

- [ ] Review local comparison gallery (`C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Design-02\Founder-Gallery.html`) and hands-on preview (`C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Design-02-Founder\launch-isolated.cmd`).
- [ ] Confirm acceptance of the documented limitations above (and whether to keep `docs/evidence/design01/` + `docs/evidence/design02/` screenshots on `main` or squash/trim).
- [x] Confirm Round 188 clean-clone full-suite result in `docs/FINAL_REPORT_DESIGN_02_0.1.0.md` Section 8 (`8feb15e`: `Ran 2424 tests in 1443.082s`, `OK (skipped=61)`, exit `0`).
- [ ] Decide if/when to fast-forward merge `feature/professional-workspace` into `main` (and leave tagging/publishing/installer signing as separate decisions).
