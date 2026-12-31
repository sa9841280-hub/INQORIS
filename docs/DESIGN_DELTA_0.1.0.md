# INQORIS Design Delta: `ad8ed35` to `feature/professional-workspace` (Round 181)

One-page summary of changes made across the 9 cycles of INQORIS-CRISP-DESIGN-01 compared with baseline commit `ad8ed35` (`main` and `origin/main` remain untouched at `ad8ed35`).

## Scope & File Counts (`ad8ed35..b822570`, before final Cycle 9 commit)

| Area | Files changed | Insertions | Deletions |
| --- | ---: | ---: | ---: |
| `src/` (product UI, tokens, backend settings & catalogue) | 14 | 6,444 | 930 |
| `site/` (public static website, generated tokens, local theme) | 10 | 1,127 | 275 |
| `tests/` (new Cycle 2 to 8 regression tests + 3 aligned Round 179 assertions) | 14 | 1,232 | 19 |
| `scripts/` (capture, gallery, token sync, journey, performance) | 11 | 4,575 | 0 |
| `docs/` (including 360 files under `docs/evidence/design01/`) | 367 | 7,795 | 0 |
| **Total through `b822570`** | **416** | **21,173** | **1,224** |

Cycle 9 (Round 181) adds redesigned auth surfaces in `index.html`, `styles.css`, and `app.js`, the Start-a-run optimization in `opsView.js`, `tests/test_round181_cycle9.py`, `scripts/round181_*.py`, 22 auth PNGs, 4 real pywebview desktop preview PNGs, the rebuilt Founder Gallery, and 4 final report documents.

## Commit List (`ad8ed35..b822570`)

| Commit | Cycle / Round | Summary |
| --- | --- | --- |
| `7e67833` | Cycle 1 (R172) | Design audit and 38-image baseline under `docs/evidence/design01/before/` |
| `da7ed2f` | Cycle 2 (R173) | Fix Settings HTTP 500 (`om.id`), add `tokens.css`, `theme.js`, `shell.js`, and product shell |
| `c586453` | Cycle 3 (R174) | Home launcher and dashboard, GitHub-like project workspace, single Settings section routing |
| `6f497a4` | Cycle 4 (R175) | A1-A4 fixes (2FA panel, profile password verify, plain names, action rows), Operations catalogue/workspace, Results/Reports, persistent doc tabs |
| `cc9da36` | Cycle 5 (R176) | Fix orphan sidebar SVG, tab strip overflow, short run refs, cancel copy; add `Ctrl+K` palette, shortcuts sheet, secondary view restyles |
| `0507060` | Cycle 6 (R177) | Fix doubled plan limits, billing wording, palette scroll fade, JSON placeholder; redesign 7 `site/` pages on synced tokens |
| `b19bb25` | Cycle 7 (R178) | Fix 390 px mobile site header; 26-surface after review, 99 PNGs, gallery, Investigations/Projects/History restyles |
| `b1865b7` | Cycle 8 pt 1 (R179) | Fix 5 Cycle 7 defects (project sync, left tab fade, single project tab, Title Case headers, run ref tab labels) and align 3 obsolete tests + `<title>` |
| `355a358` | Cycle 8 pt 1 (R179) | Record full regression, secret/dep/site scans, and clean-checkout proof screenshots |
| `d833383` | Cycle 8 pt 2 (R180) | Widen `.doc-tab` to 300 px, plain labels in Execution history/detail, remove duplicate `loadExecutions()`, add `#verify-email-continue` and active project fallback |
| `b822570` | Cycle 8 pt 2 (R180) | Refresh gallery and 99 `after/` PNGs, add journey and performance docs, record 2,395-test OK release gate |

*(Followed by the Cycle 9 / Round 181 commits pushed on top of `b822570`.)*

## Key Architectural & Security Changes

- **Zero new runtime dependencies**: `pyproject.toml` retains `dependencies = []`.
- **Tokens-only component CSS**: colours exist only in `src/chaosmind/collab/static/tokens.css`; `site/assets/tokens.css` is generated from it via `scripts/sync_site_tokens.py` and checked with `--check`.
- **Backend hardening preserved and improved**: Settings `GET /api/settings` fixed for org owners (Round 173); `_h_settings_profile` verifies `current_password` in constant time before any write (Round 175); `GET /api/operations` adds metadata catalogue validated against real operation fields (Round 175); no auth, MFA, or permission boundary was weakened.
- **No external requests**: no CDN, analytics, or remote font in the app or in `site/`.
