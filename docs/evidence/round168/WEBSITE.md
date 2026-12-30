# Round 168 website evidence (Workstream 9)

Date: 2026-12-30

Base commit before Round 168: `e8699b7` (`Round 167: fix settings design, recapture restore, preserve research`).

The website stays **local only**. No host, no domain, no deployment, no publishing, no analytics, no tracking, no external fonts, and no external scripts were added.

## Copied app screenshots (`site/assets/`)

All five images are byte-identical copies of committed evidence files from `HEAD` (`e8699b7`). The three older round 134/138 site images were replaced.

| Site file | Committed source path (`HEAD`) | Screen shown | Size (bytes) | SHA-256 | Match `HEAD` |
| --- | --- | --- | ---: | --- | --- |
| `site/assets/screenshot-sign-in.png` | `docs/evidence/round162/signin-1200x800.png` | Sign-in screen with Sign in, Create account, and Reset password forms | 63996 | `f3ec48d9d562e6273b0798b4e337cb1a2df309b454d125cca41dac3ab84b7993` | Yes |
| `site/assets/screenshot-dashboard.png` | `docs/evidence/round162/workspace-1200x800.png` | Dashboard (Discover) screen showing navigation tabs, Next step, Plan, and Usage panels | 99975 | `244258a8942d57770a0165914cbb0d1ccb1395e2fd2fa22c8dc8c7a9b144e168` | Yes |
| `site/assets/screenshot-workspace-tabs-executions.png` | `docs/evidence/round166/action-tab-a-selected.png` | Workspace with project tabs (`Round166 Tab A` active, `Round166 Tab B`) and Executions view with one succeeded `workflow.execution` row | 93818 | `fd472201b587fb7a9c368bd6967fcf8670b6e73daa8fffb663a51562940b8cb6` | Yes |
| `site/assets/screenshot-execution-detail.png` | `docs/evidence/round166/action-tab-a-detail.png` | Execution detail panel for succeeded `workflow.execution` `44ff1e1e-c1ca-436d-a51f-b5792851fd14` | 84623 | `0cf80adcbb57c5d32ff5561d4c9bf3a0ebbccbda10ec9ba6c48d40d702c32edf` | Yes |
| `site/assets/screenshot-settings.png` | `docs/evidence/round166/action-concurrency-setting.png` | Settings screen (re-captured in Round 167 at `e8699b7`) showing Members and seats, Data storage location, Worker concurrency saved at `4`, and Appearance options | 85798 | `7b5971e659ef6c37065bb9d65fff7f433fee0944f8d9ea02d1a194da8f11098f` | Yes |

Note: the dirty working-tree copy of `docs/evidence/round162/workspace-1200x800.png` was left untouched; `site/assets/screenshot-dashboard.png` was copied from the committed `HEAD` blob.

## Local preview captures (`docs/evidence/round168/`)

Served locally from `site/` on `http://127.0.0.1:50065` (loopback only, stopped after capture). All 14 full-page screenshots were captured with headless Chromium via Playwright.

| Capture file | Page | Viewport | Scroll / Client width | Scroll height | Overflow | Size (bytes) | SHA-256 |
| --- | --- | --- | --- | ---: | --- | ---: | --- |
| `index-1280.png` | `index.html` | `1280x720` | `1280 / 1280` | 2312 | No | 215763 | `65a6235f7ace6a399ac1c7572eed1e991bdcecf2387c7611fbbd0266278dff00` |
| `download-1280.png` | `download.html` | `1280x720` | `1280 / 1280` | 1727 | No | 138443 | `cd7d53651f05172b27fe06c044036a5f9ebb778b4260f9db86a25383a125c059` |
| `install-1280.png` | `install.html` | `1280x720` | `1280 / 1280` | 1874 | No | 159941 | `83e77757d8890e2b051761ea031f08ac796ce8de9706717ad9555427bd67ee1e` |
| `docs-1280.png` | `docs.html` | `1280x720` | `1280 / 1280` | 1804 | No | 119430 | `c9dab64803d848e39e8331d7bcf0f9c1dea56094d4945192b6a587debea5f6d1` |
| `security-1280.png` | `security.html` | `1280x720` | `1280 / 1280` | 1355 | No | 89846 | `c8a030a03fc4d64d0a3decbf54f067de47307695532442d3bb6911424e2dabc8` |
| `privacy-1280.png` | `privacy.html` | `1280x720` | `1280 / 1280` | 1041 | No | 62920 | `4dc6ad823a9be891892a34dd5b9b9f51ec97e31c9be4962607a5b1d376cd56b1` |
| `feedback-1280.png` | `feedback.html` | `1280x720` | `1280 / 1280` | 759 | No | 44828 | `fb58008ec3ab0e6b5905e6dafedb533efc231f740a94e36ea3d636e9719151f7` |
| `index-390.png` | `index.html` | `390x844` | `390 / 390` | 4372 | No | 215957 | `494793eb25d88baf28c7bd6f1c384819537477ad42a2be794967e43581682db8` |
| `download-390.png` | `download.html` | `390x844` | `390 / 390` | 2990 | No | 138116 | `698910edf66773fdfb4e55c2eb66db4d6c21903a189c4c600417452d44ebd1f8` |
| `install-390.png` | `install.html` | `390x844` | `390 / 390` | 3433 | No | 157423 | `c74d7367775076cae45458bf2a481cf60cc1750601089c7ad50a7e66207f0d74` |
| `docs-390.png` | `docs.html` | `390x844` | `390 / 390` | 2735 | No | 114177 | `90718a2ed486f6fea00a3975864c7e40638f844a1db7362684723ef46ef42f30` |
| `security-390.png` | `security.html` | `390x844` | `390 / 390` | 2006 | No | 83222 | `e9a323eaf0ba9faaa0ad273a520ceb84137de86683b81c5d324fe7d4c3ec2ec9` |
| `privacy-390.png` | `privacy.html` | `390x844` | `390 / 390` | 1595 | No | 62145 | `e9e35ed7285843630d5c2bd571a40eec08a5e004a2218e6775562b2d5221ee57` |
| `feedback-390.png` | `feedback.html` | `390x844` | `390 / 390` | 1246 | No | 44552 | `b63a2cd32639425201a51708036d56a55a5eb064b3b248c23b8c648a4f60340b` |

Browser checks during local preview:

- External requests during page loads: `0` (only `127.0.0.1:50065` appeared in the request log; 13 unique local URLs requested).
- Failed requests: `0`.
- Broken images: `0` (all five `<img>` elements on `index.html` loaded with `complete === true` and `naturalWidth === 1200`, `naturalHeight === 800`).
- Console errors: `0`.
- Page errors: `0`.
- Horizontal overflow at 1280 and 390: `0`.

## Link check list

### Local links and assets (13 checked, all HTTP 200)

| Path | Method | Status |
| --- | --- | ---: |
| `index.html` | HEAD | 200 |
| `download.html` | HEAD | 200 |
| `install.html` | HEAD | 200 |
| `docs.html` | HEAD | 200 |
| `security.html` | HEAD | 200 |
| `privacy.html` | HEAD | 200 |
| `feedback.html` | HEAD | 200 |
| `assets/style.css` | HEAD | 200 |
| `assets/screenshot-sign-in.png` | HEAD | 200 |
| `assets/screenshot-dashboard.png` | HEAD | 200 |
| `assets/screenshot-workspace-tabs-executions.png` | HEAD | 200 |
| `assets/screenshot-execution-detail.png` | HEAD | 200 |
| `assets/screenshot-settings.png` | HEAD | 200 |

### External links (6 checked, all HTTP 200)

| URL | Method | Status |
| --- | --- | ---: |
| `https://github.com/sa9841280-hub/INQORIS` | HEAD | 200 |
| `https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9` | HEAD | 200 |
| `https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9/inqoris-0.1.0rc9-py3-none-any.whl` | HEAD | 200 |
| `https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9/inqoris-0.1.0rc9.tar.gz` | HEAD | 200 |
| `https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9/SHA256SUMS.txt` | HEAD | 200 |
| `https://developer.microsoft.com/microsoft-edge/webview2/` | HEAD | 200 |

GitHub API check on `https://api.github.com/repos/sa9841280-hub/INQORIS/releases/tags/v0.1.0rc9` confirmed `prerelease: true`, `draft: false`, and the exact three published assets:

- `inqoris-0.1.0rc9-py3-none-any.whl` (657939 bytes)
- `inqoris-0.1.0rc9.tar.gz` (865133 bytes)
- `SHA256SUMS.txt` (190 bytes)

## Version string check

| Page | Version strings found | Notes |
| --- | --- | --- |
| `index.html` | `0.1.0`, `0.1.0rc9` | `0.1.0` only in "Stable 0.1.0 is planned for 2 January 2027 and is not released." |
| `download.html` | `0.1.0`, `0.1.0rc9` | Same |
| `install.html` | `0.1.0`, `0.1.0rc9` | Same |
| `docs.html` | `0.1.0`, `0.1.0rc9` | Same |
| `security.html` | `0.1.0`, `0.1.0rc9` | Same |
| `privacy.html` | `0.1.0rc9` | Current pre-release only |
| `feedback.html` | `0.1.0`, `0.1.0rc9` | `0.1.0` only in planned / not released note |

No stale version strings were found.

## Release consistency checker and targeted tests

Added rules to `scripts/check_release_consistency.py`:

1. `_check_site_versions`: scans all `site/*.html` pages (text and link/asset attributes). Fails on any 3-part version string that is neither `current_candidate_version` nor `published_release_version`, allowing the un-suffixed base version (`0.1.0`) only in a sentence stating it is both `planned` and `not released`.
2. `_check_site_links`: fails when a GitHub `/releases/download/` link points to a wrong repository, wrong release tag, or an asset not in `manifest["artifacts"]["published"]`; fails on any missing local link/asset file; fails on any direct `.exe` installer download link.
3. `_check_site_installer_claims`: fails on any installer link ending in `.exe` or pointing to `/releases/download/`, and on any sentence mentioning the installer that claims it is published or available/ready/clickable for download without direct negation immediately before the claim.

Added `tests/test_round168_website_checker.py` (10 tests; no existing test edited):

- `test_clean_fixture_passes`
- `test_fails_on_stale_version_in_text`
- `test_fails_on_unreleased_stable_version_claimed_as_current`
- `test_fails_on_version_in_link_url`
- `test_fails_on_download_link_to_nonexistent_asset`
- `test_fails_on_download_link_to_wrong_tag`
- `test_fails_on_missing_local_asset`
- `test_fails_when_installer_claimed_published`
- `test_fails_when_installer_claimed_available_for_download`
- `test_fails_when_installer_linked_as_exe`

Targeted test run command:

```text
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_round168_website_checker tests.test_release_consistency_checker tests.test_release_consistency tests.test_round155_installer -v
```

Result: `Ran 28 tests in 4.284s`, `OK`.

`python scripts/check_release_consistency.py` printed:

```text
OK: release evidence is consistent (INQORIS-0.1.0rc9-x64-portable.zip, 17958898 bytes, 8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89)
```

## Hosting terms research

See `docs/HOSTING_TERMS_FREEBUFF_SITES.md` (read 2026-12-30 UTC, HTTP 200 verified on all four cited public URLs; `https://freebuff.com/sites` returned 404). Commercial use and bandwidth limits are not stated in the public text and remain open questions.
