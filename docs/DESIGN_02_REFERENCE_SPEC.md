# INQORIS-CRISP-DESIGN-02 Reference Specification (Cycle 1, Round 182)

Authoritative visual and component specification for the approved INQORIS interface direction.

> **Reference image notice**: The attached reference image (`1672x941`) is owner-provided and is **not approved for a public repository**. It must stay outside the repo at all times and is never committed, copied into `docs/evidence/`, or referenced by URL from code or HTML.

## Baseline Repo State

- Working branch: `feature/professional-workspace` at `1db26b6` (`1db26b6686b11486397fd5ea9d8583cf95fa6c6e`).
- `main` and `origin/main`: `ad8ed35` (`ad8ed358b80c8771ab5f9511ad9e85aa51b13149`).
- Merge base (`main..HEAD`): `ad8ed35`. Zero commits on `main` are missing from `HEAD`.
- Carried fixes verified as ancestors of `HEAD` (`git merge-base --is-ancestor`):
  - `da7ed2f` (Round 173 Cycle 2: Settings 500 `om.id` fix, base tokens, shell) — ancestor confirmed (`exit 0`).
  - `6f497a4` (Round 174 Cycle 3/4 fixes including profile password verification 403) — ancestor confirmed (`exit 0`).
- Pre-existing uncommitted edits preserved untouched: `docs/evidence/round162/LAYOUT_CHECK.md`, `docs/evidence/round162/workspace-1200x800.png`, `docs/evidence/round162/workspace-800x600.png`, plus untracked `docs/`, `research/`, and `examples/` files.
- Merge into `main` remains **paused**. No publish, deploy, or release-remediation clone changes.

## Reference Image Measurements (`1672x941`, scaled to `1366` wide by `x0.817`)

Measured visually from the owner-provided `1672x941` image and mapped to production CSS pixels at `1366x768`:

| Element | Reference (`1672x941`) | Target at `1366x768` | Implementation Token / Value |
| --- | --- | --- | --- |
| Sidebar expanded width | ~323 px (19.3%) | 264 px | `--sidebar-width: 264px` (target 240 to 270 px) |
| Sidebar collapsed width | n/a | 60 px | `--sidebar-width-collapsed: 60px` (target 56 to 68 px) |
| Top header bar height | ~62 px | 52 px | `--topbar-height: 52px`, 1 px bottom border |
| Sidebar logo row height | ~88 px | 68 px | Geometric blue `I` mark (~28 px) + spaced `INQORIS` wordmark (~16 px, tracking `0.14em`) + `<<` collapse button |
| Sidebar search field | ~282x46 px, r=10 | Full width minus padding, 38 px tall, r=10 | `#191B20` fill, 1 px `#2A2D34` border, magnifier, `"Search"`, right bordered `"Ctrl K"` chip |
| Primary nav row | ~48 px tall | 40 px tall | 18 px outline icons (stroke `1.6`), 14.5 px label, active filled rounded rect (`#303544`) |
| Pinned group label | ~14 px muted | 12 px muted | `"Pinned projects"` above real pinned projects |
| Bottom profile block | Settings row + ~40 px avatar | Settings row + 34 px avatar | Accent blue circle with user initials (up to 2 letters), display name, chevron menu |
| Main breadcrumb | Left-aligned in header | `"Workspace / Home"` | Dynamic per view/project |
| Header right cluster | Dot + `"Local workspace"`, divider, bell | Same, live health-backed | Dot reflects real `GET /api/health` (`Checking...`, `Local workspace`, `Disconnected`) |
| Home heading | Centred, ~42 px | 34 px, weight 500 | Exact text: `"What would you like to run?"` |
| Central launcher | ~61.5% of main, ~137 px tall, r=14 | `max-width: 780px` (~62% of main at 1366), min 116 px tall, r=14 | Elevated flat `#202228` surface (no gradient, no glass), 1 px `#2A2D34` border |
| Launcher top row | Magnifier + `"Find an operation..."` | 58 px tall, 15.5 px text | Searchable combobox backed by real `GET /api/operations` catalogue |
| Launcher bottom row | Folder + project dropdown, v-divider, paperclip, accent arrow btn | 56 px tall | Project `<select>`, file attachment `<button>` + `<input type="file" multiple>`, `48x36` r=10 accent submit button |
| Quick actions row | Centred, 3 items, ~22 px icons, ~15 px labels | Centred, gap `36px`, 18 px icons, 14.5 px labels | `Project diagnostics` (stethoscope), `Review code` (code brackets), `Analyze logs` (document) |
| Recent work block | Left-aligned inside centred column | `max-width: 780px`, heading 22 px weight 550 | `"Recent work"` + `"View all ->"`, 64 px rows with 1 px subtle divider |
| Recent work row | 30 px icon, title+project, status+time+chevron | 22 px icon, 15 px title / 13 px project, right status + time + chevron | Live ring (`Running`), check `#62D993` (`Completed`), error (`Failed`), neutral (`Queued`/`Cancelled`/`Interrupted`/`Unknown`) |

Corrections from visual inspection of the attached image:
- The launcher surface sits slightly lighter than `#191B20` inside the dark `#0C0D0F` canvas, matching `#181A1F`/`#191B20` for the input and `#1D1F25`/`#202228` for the elevated container with a crisp 1 px `#2A2D34` border. No drop shadow or blur is visible.
- The logo mark is a geometric notched/tilted blue `I` bar in `#6C8BFF` (not a filled square icon); rendered as a crisp single-path inline SVG.
- The top-right bell sits cleanly beside a subtle vertical divider to the right of the `"Local workspace"` dot+label cluster.
- The Recent work section shares the exact horizontal left/right bounds of the central launcher on the 1672 px reference (~102 px padding? Visually slightly wider than the launcher — around 780–820 px at 1366 px). Aligning Recent work at `max-width: 820px` and the launcher at `max-width: 780px` creates a balanced, calm column.

## Colour Roles and WCAG AA Contrast Verification

### Dark theme (`html.theme-dark` and `html.theme-system` under `prefers-color-scheme: dark`)

| Token | Hex | Role | Verified contrast |
| --- | --- | --- | --- |
| `--color-bg` | `#0C0D0F` | Main app canvas | base |
| `--color-sidebar-bg` | `#111216` | Sidebar surface | base |
| `--color-topbar-bg` | `#0C0D0F` | Header bar surface | seamless with main |
| `--color-surface` | `#14161B` | Flat cards/panels on secondary views | base |
| `--color-surface-input` | `#191B20` | Inputs, search bar | base |
| `--color-surface-elevated` | `#202228` | Launcher, dropdowns, modals, menus | base |
| `--color-surface-hover` | `#252830` | Hover state surface | base |
| `--color-selected-nav` | `#303544` | Active sidebar navigation row | base |
| `--color-text` | `#F3F4F6` | Primary text | `17.67:1` on bg, `17.01:1` on sidebar, `11.10:1` on selected nav |
| `--color-text-secondary` | `#A4A8B2` | Secondary text, placeholder | `8.17:1` on bg, `7.86:1` on sidebar, `6.68:1` on elevated |
| `--color-text-muted` | `#858B96` | Muted metadata, group labels | `5.68:1` on bg, `5.46:1` on sidebar, `4.64:1` on elevated |
| `--color-border` | `#2A2D34` | Hairline dividers & structural borders | subtle decorative line (`1.41:1` on bg) |
| `--color-border-strong` | `#3E434F` | Interactive control borders | crisp focus/hover affordance |
| `--color-accent` | `#6C8BFF` | Single brand accent, running ring | `6.27:1` on bg |
| `--color-on-accent` | `#0B1020` | Text inside filled accent buttons | `6.11:1` on `#6C8BFF` (PASS AA) |
| `--color-accent-icon-fg` | `#FFFFFF` | Non-text arrow/icon inside launcher submit button & avatar | `3.10:1` on `#6C8BFF` (PASS WCAG 1.4.11 non-text 3:1) |
| `--color-success` | `#62D993` | Completed status & local connected dot | `10.99:1` on bg |

### Light theme (`:root`, `html.theme-light`)

| Token | Hex | Role | Verified contrast |
| --- | --- | --- | --- |
| `--color-bg` | `#F7F8FA` | Main app canvas | base |
| `--color-sidebar-bg` | `#FFFFFF` | Sidebar surface | base |
| `--color-topbar-bg` | `#F7F8FA` | Header bar surface | seamless with main |
| `--color-surface` | `#FFFFFF` | Cards/panels | base |
| `--color-surface-input` | `#FFFFFF` | Inputs, search bar | base |
| `--color-surface-elevated` | `#FFFFFF` | Launcher, dropdowns, modals, menus | base |
| `--color-surface-hover` | `#ECEEF2` | Hover state surface | base |
| `--color-selected-nav` | `#E8ECF8` | Active sidebar navigation row | base |
| `--color-text` | `#14161A` | Primary text | `17.04:1` on bg, `18.11:1` on sidebar, `15.34:1` on selected nav |
| `--color-text-secondary` | `#4B5160` | Secondary text | `7.47:1` on bg, `7.94:1` on sidebar |
| `--color-text-muted` | `#5E6573` | Muted metadata, group labels | `5.51:1` on bg, `5.86:1` on sidebar |
| `--color-border` | `#DFE2E8` | Hairline dividers | subtle structural line |
| `--color-border-strong` | `#C4C9D4` | Interactive control borders | crisp affordance |
| `--color-accent` | `#2E54CC` | Single brand accent | `6.07:1` on bg |
| `--color-on-accent` | `#FFFFFF` | Text/icons on accent | `6.45:1` on `#2E54CC` |
| `--color-success` | `#187942` | Completed status & connected dot | `5.13:1` on bg |

## Typography Scale

No external CDN font requests are made. No licensed Inter/Geist `.woff2` files are bundled in the repo, so `--font-sans` prefers locally installed Inter or Geist and falls back cleanly to the native system stack:

- `--font-sans`: `"Inter", "Geist", "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif`
- `--font-mono`: `"Cascadia Mono", "JetBrains Mono", Consolas, "SFMono-Regular", Menlo, "Courier New", monospace`

| Role | Token | Size | Weight | Line height |
| --- | --- | --- | --- | --- |
| Home heading | `--text-home` | `34px` (`clamp(28px, 3vw, 36px)`) | `500` | `1.18` |
| Page heading | `--text-page` | `26px` | `500`–`600` | `1.22` |
| Section heading | `--text-section` | `20px` | `500`–`600` | `1.3` |
| Sidebar nav label | `--text-nav` | `14.5px` | `400`–`500` | `1.4` |
| Body / input | `--text-base` | `14px`–`15px` | `400` | `1.5` |
| Secondary / metadata | `--text-md` / `--text-sm` | `12px`–`13px` | `400` | `1.45` |
| Technical monospace | `--font-mono` | `12px`–`13px` | `400` | `1.5` |

## Spacing, Radii, and Icon System

- Spacing tokens: `4, 8, 12, 16, 20, 24, 32, 40, 48, 64` px (`--space-1`..`--space-16`).
- Radii: `--radius-xs: 4px`, `--radius-sm: 6px`, `--radius: 8px`, `--radius-input: 10px`, `--radius-md: 10px`, `--radius-launcher: 14px`, `--radius-lg: 14px`, `--radius-full: 999px`.
- Icons: One consistent inline outline SVG family (`viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.65"`, `stroke-linecap="round"`, `stroke-linejoin="round"`). Zero emojis.
- Anti-patterns excluded: zero gradients, zero neon glows, zero glassmorphism/backdrop blur, zero oversized pill cards, zero decorative shadows on flat surfaces, zero fake statistics.

## Quick Actions and Real Operation Mapping

| Quick Action Label | Icon | Mapped Registry Operation | Notes |
| --- | --- | --- | --- |
| Project diagnostics | Stethoscope | `project.diagnostics` | Exact match in `operation_catalogue.py` |
| Review code | Code brackets (`</>`) | `code.review.static` | Exact working Python static review operation in `operation_catalogue.py` |
| Analyze logs | Document | `project.diagnostics` | **No standalone log-analysis operation exists in the registry today.** Mapped honestly to `project.diagnostics`, which accepts an optional `log_file` ("Build log file") path. Tooltip and note state this clearly. |

Selecting an operation or clicking a quick action **never executes a consequential operation automatically**. Clicking the submit arrow opens the operation's validated configuration workspace (`InqorisOps.openWorkspace`) for the selected project, preserving confirmation, authorization, and multi-tab behavior.

## Documented Deviations from the Reference Image

1. **White arrow icon vs dark text on accent**: `#FFFFFF` on `#6C8BFF` is `3.10:1` (passes WCAG 1.4.11 non-text 3:1 for the arrow icon and initials inside the 34 px avatar), whereas text buttons use `#0B1020` on `#6C8BFF` (`6.11:1`, AA normal text).
2. **`Analyze logs` mapping**: Mapped to `project.diagnostics` (optional `log_file` input) because the registry has no standalone log analysis operation.
3. **Real connection status**: The header `"Local workspace"` dot reflects live `GET /api/health` responses (`Checking...`, green `Local workspace`, or error `Disconnected`), never hardcoded green.
4. **Access to specialized existing views**: Investigations, Results, Knowledge, Organizations, Invitations, Notifications, Diagnostics, Templates, Reviews, Relationships, Network, Federation, AI Assist, and Search stay accessible inside a calm collapsed `"More"` disclosure in the sidebar so zero existing capabilities are removed.
5. **Real user and project names**: Illustrative reference names (`Checkout Service`, `Payments API`, `Austin Sakthivel`) are never hardcoded; real user profiles, pinned projects, and persisted executions populate every slot.
