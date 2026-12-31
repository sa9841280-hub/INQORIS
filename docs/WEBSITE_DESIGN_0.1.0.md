# INQORIS Website Design (0.1.0rc9)

The static `site/` folder is a local-only, dependency-free website for INQORIS. It loads no analytics, no external fonts, no CDN assets, and no third-party scripts.

## Pages

| File | Purpose | What it says |
| --- | --- | --- |
| `site/index.html` | Home | Plain-language overview, what works today, Free edition limits and billing status, real desktop screenshots, and current download status. |
| `site/download.html` | Download | Published v0.1.0rc9 GitHub Python assets (wheel, source distribution, checksums), plus honest local-only records for the unsigned portable preview zip and unsigned installer. |
| `site/install.html` | Install | Setup steps for the local portable preview and local installer, WebView2 and Python 3.10+ requirements, data path, and uninstall behaviour. |
| `site/docs.html` | Documentation | Release status, wheel and source commands, desktop app flags, documented limitations (`#limitations`), and screenshot provenance. |
| `site/pricing.html` | Pricing | Honest Free edition limits (5 API keys, 5 seats, 50 operations per month) and explicit `"Billing is not enabled in this release. No payment is taken."` notice. |
| `site/security.html` | Security | Verified fail-closed boundaries, active Free edition and request limits (2 MiB default request body), unsigned build guidance, and reporting link. |
| `site/privacy.html` | Privacy | Local storage location, zero site tracking, no payment collection, no verified live external AI provider, and manual data deletion. |
| `site/feedback.html` | Feedback | Repository issue links and what details to include when reporting a problem (no web form or external service). |

## Design decisions

- Shared semantic tokens: `site/assets/tokens.css` is generated from `src/chaosmind/collab/static/tokens.css` by `scripts/sync_site_tokens.py` so the site keeps the exact same accent, system font stack, spacing, radii, borders, shadows, and motion tokens as the app without drifting.
- One shared stylesheet: `site/assets/style.css` imports `tokens.css` and uses only semantic custom properties with no hardcoded colours.
- Local light and dark themes: `site/assets/theme.js` applies `theme-light` or `theme-dark` on `<html>`, respects `prefers-color-scheme`, and saves user preference under `inqoris-site-theme` in `localStorage`.
- Consistent navigation and footer: every page shares the sticky header (wordmark, 7 page links, theme toggle, one primary action button) and footer (version `0.1.0rc9`, Apache-2.0 licence, limitations, security, privacy, and feedback links).
- Accessibility and motion: skip link, sequential heading levels, descriptive image alt text, exact app focus-visible ring (`outline` plus `--color-focus-ring`), WCAG AA contrast in both themes, `prefers-reduced-motion`, and responsive layout verified from 390 px mobile to 2560 px wide.

## What the site deliberately does not claim

- No customer names, logos, testimonials, or "trusted by" statements.
- No invented usage statistics, benchmarks, scale figures, or uptime numbers.
- No live payments or paid plan availability (billing is not enabled in this release).
- No claim that the Windows installer or portable preview zip is signed or published to a store or GitHub release.
- No claim that target code execution, external workload execution, production authorization, or a live external AI provider is enabled or verified.

## INQORIS-CRISP-DESIGN-02 Cycle 5 alignment (Round 186)

- Added the geometric blue `I` mark SVG beside the `INQORIS` wordmark across all 8 site pages (`index.html`, `download.html`, `install.html`, `docs.html`, `pricing.html`, `security.html`, `privacy.html`, `feedback.html`).
- Replaced older Design-01 app screenshots in `site/assets/` with 6 fresh Design-02 `0.1.0rc9` captures from isolated demo data (`screenshot-home-dark.png`, `screenshot-project-workspace.png`, `screenshot-operations-catalogue.png`, `screenshot-diagnostics-report.png`, `screenshot-settings.png`, `screenshot-sign-in.png`).
- Added practical use-case cards (Project diagnostics, Code review, Log analysis) and plain local-first security copy with explicit `"No live AI provider is connected"` wording.
- Verified `scripts/sync_site_tokens.py --check` exit `0`, `0` external requests, and `0px` horizontal overflow at both `1366x768` and `390x844` on Home and Download.
