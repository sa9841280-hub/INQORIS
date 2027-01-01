# INQORIS DESIGN-03 reference specification

Visual specification taken from the six owner-provided reference images (Cycle 0).
The images themselves stay private outside the repo at
`C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Design-03-Private\reference\`
(`01-home.png` .. `06-appearance.png`). They must never enter the repo or get pushed.

Sample data in the references (Payments API, Checkout service, Mobile app, Austin Sakthivel,
fake timestamps, fake findings) is layout only. Never hardcode it; use real data from existing
APIs under the signed-in account's real name.

## Global frame (all six references)

- Light neutral application background `#F7F7F7`; left sidebar panel `#F0F0F0`; elevated surfaces and inputs `#FFFFFF`.
- Left sidebar, about 264px wide at 1366x768. Top: wordmark `INQORIS` in upper-case with a mark, collapse `«` button on the right.
- Sidebar rows: Search + `Ctrl K`; Home, Projects, Operations, Workflows, Reports, History; `Pinned` group label with project rows (folder icon); bottom Settings and an account row (initials avatar + name + chevron).
- Selected sidebar row is a soft grey rounded rectangle (`#E2E2E2`).
- Top bar: left breadcrumb (`Workspace / Home`, `Projects / Payments API`, `Reports / Project diagnostics`, `Settings / Appearance`). Right: laptop icon + `Local workspace`, overflow `...`.
- Main area has generous whitespace and a consistent left gutter; content lines up on one left edge.
- Thin 1px separators `#E3E3E3`; minimal or no shadows; corner radii about 6-8px.
- Icons: one thin-stroke outline set, single stroke weight, no fills, no emojis.
- Primary text `#252525`; secondary text `#646464`; one restrained accent `#4263EB` (links, focus, selected controls).
- Type: system font (Segoe UI on Windows), regular 400, medium 500, 600 only selectively. No heavy bold headings.

## 01-home.png - Home workspace

- Left-aligned page heading `Workspace` with an overlapping-diamond outline mark to its left.
- On the same row, right-aligned project selector: folder icon + project name + chevron.
- Wide single-line command bar below the heading: terminal icon `>_`, placeholder `Find an operation...`, small Enter/return symbol at the right edge. White fill, 1px border, small radius.
- Three inline quick actions under the bar with thin icons: `Project diagnostics`, `Review code`, `Analyze logs`.
- `Recent work` section: title on the left, `View all →` on the right; flat rows: icon, operation name, project name, result text, relative time. 1px separators between rows.
- No cards, no gradients, no coloured badges.

## 02-project.png - Project workspace

- Header row: folder icon + project title on the left, `...` button on the right.
- `...` opens a popover menu: `Open in split view`, `Pin project`, `Project settings`.
- Tabs under the title: `Overview`, `Files`, `Activity`, `Members`; selected tab has a dark underline, others are muted text. A 1px rule spans the tab row.
- `Recent runs` section: rows with icon, run name, project name, grey dot + state text (`Completed`), right-aligned time (`Today, 10:24 AM`, `Yesterday, 4:32 PM`).
- `Project files` table: columns `Name`, `Last updated`, `Size`; folder and file icons; row separators only.

## 03-operations.png - Operations catalogue

- `Operations` page heading.
- Full-width search field with magnifier icon, placeholder `Find an operation...`.
- Category tabs: `All`, `Diagnostics`, `Code`, `Logs`; selected tab underlined, 1px rule across.
- Flat rows: icon, operation name (medium), one-line description (secondary text), right-aligned `Run →`.
- No cards, no grid, no filter chips.

## 04-results.png - Results and diagnostics

- Large page title (`Project diagnostics`).
- Under it: folder icon + project name, a thin vertical divider, grey dot + `Completed · 2 findings`.
- Right side: bordered `Export` button with download icon.
- Tabs: `Findings`, `Evidence`, `Raw JSON`; selected underlined.
- Expanding finding cards: rounded white card with 1px border; chevron, outlined warning icon, finding title; expanded body is a small two-column key/value list: `Path`, `Evidence`, `Suggested correction` with 1px separators.
- Collapsed card: chevron, warning icon, title only.

## 05-split-view.png - Split-screen workspace

- Breadcrumb `Projects / Payments API / Split view`.
- Two panes side by side: left file pane, right diagnostics pane. Each has a tab: file tab with file icon, filename and close `×`; diagnostics tab with pulse icon, `Diagnostics` and close `×`. Active tab is a raised white tab; the other sits on a muted strip.
- Narrow resizable divider with a grip handle in the middle.
- Left pane: line-numbered source view in monospace with syntax colour; the problem line has a soft red highlight across the line.
- Right pane: red-tinted circular warning icon + bold-ish title `SyntaxError in checkout.py at line 4`; bordered code box with the raw error; plain-English explanation paragraph; 1px separator; `Suggested fix` label with a line-numbered suggested line in a bordered box.
- The suggestion is clearly a proposal, not an applied change.

## 06-appearance.png - Appearance and settings

- Top row of settings tabs: `General`, `Appearance`, `Account`, `Security`, `Notifications`, `Shortcuts`; selected tab is a grey pill (`#E2E2E2`), 1px rule below.
- `Appearance` page heading.
- `Theme` row: label on the left; three preview tiles (Light, Dark, System) each drawn as a mini window with sidebar and text lines; radio button under each tile with its label. Selected radio is filled dark.
- `Text size` select (`Standard`).
- `Interface density` select (`Comfortable`).
- `Reduce motion` switch (off state shown as a grey pill with white thumb).
- Thin 1px separators between rows; label column and control column aligned across rows.

## Tokens, type and spacing implemented in Cycle 1

| Token | Value |
| --- | --- |
| `--color-bg` | `#F7F7F7` |
| `--color-sidebar-bg` | `#F0F0F0` |
| `--color-surface` / `--color-surface-elevated` | `#FFFFFF` |
| `--color-text` | `#252525` |
| `--color-text-secondary` / `--color-text-muted` | `#646464` |
| `--color-border` | `#E3E3E3` |
| `--color-surface-hover` | `#EAEAEA` |
| `--color-selected-nav` | `#E2E2E2` |
| `--color-accent` | `#4263EB` |
| Spacing | 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 px |
| Radii | 4 / 6 / 8 px for new components (DESIGN-02 tokens `--radius-input: 10px`, `--radius-launcher: 14px` are kept for the existing contract test) |
| Type | base 14px, nav 14px, secondary 12-13px, section 18px, page 26px, home 28px |
| Weights | 400 / 500 / 600 |
| Font stack | `"Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif` (local only) |

Themes: light grey is the default for new installs; `light`, `dark` and `system` are all kept in the token layer; existing saved preferences are kept. Reduced motion is supported in tokens by `@media (prefers-reduced-motion: reduce)` and `html.reduce-motion` (all durations 0ms).

## Reference elements that existing INQORIS APIs cannot yet support

| Reference element | Reality in INQORIS | Honest build rule |
| --- | --- | --- |
| `Payments API`, `Checkout service`, `Mobile app` projects | No such projects exist. Projects come from `GET /api/projects?scope=accessible` under the signed-in account. | Render real project names; show an honest empty state when none exist. |
| `Austin Sakthivel` account name and `AS` avatar | Real account name from `GET /api/auth/me` / profile. | Use the signed-in user's real display name and initials. |
| `Recent work` / `Recent runs` sample rows | Real executions from `GET /api/projects/.../executions?limit=10` / executions API. | Render real persisted runs with real states and real relative times. |
| `Project files` table with sizes and timestamps | The DB stores artifacts and uploads, not a live filesystem browse of a project folder. | Show real project artifacts/files with their real metadata; show a real empty state when there are none. Do not invent files. |
| `Completed · 2 findings` and finding cards (Path/Evidence/Suggested correction) | Findings come from real result reports produced by operations such as `project.diagnostics` / `code.review.static`. | Render real finding count and fields from the real report; show `Completed · 0 findings` when the report has none. |
| `SyntaxError in checkout.py at line 4` diagnostic with suggested fix | Source view exists for files opened as results; diagnostics come from real analysis output. The registry has no standalone log-analysis operation (DESIGN-02 mapped `Analyze logs` to `project.diagnostics` with `log_file`). | Render real file content and real diagnostic messages; a suggested fix is only shown when a real suggestion exists and is labelled as a suggestion. |
| `Export` button | Existing report export works (Copy summary, Download Markdown, Download JSON). | Map `Export` to the existing real export actions; never a fake download. |
| `Local workspace` indicator | Backed by real `GET /api/health` (Checking... / Local workspace / Disconnected). | Keep the live health-backed state. |
| Appearance `Text size` and `Interface density` selects, `Reduce motion` switch | Theme is real today; reduced-motion tokens exist at CSS level. Text size and density options do not exist yet. | Wire each control to a real stored preference before showing it as active; reduced motion uses `html.reduce-motion`. Until then, show only controls that work, or implement the preference with local storage. |
| Sidebar `Pinned` projects | Real local pin state exists (`localStorage`) over real projects. | Use real pinned projects only. |
