# INQORIS design system (Cycle 2 foundation)

Design direction approved for INQORIS-CRISP-DESIGN-01: Linear for visual precision and layout,
Claude for navigation clarity, GitHub for project organisation, ChatGPT for simplicity of the
main action. All language and assets are original INQORIS work.

Files:

- `src/chaosmind/collab/static/tokens.css` - the only file that contains colour literals.
- `src/chaosmind/collab/static/styles.css` - shared component layer and shell layout, tokens only.
- `src/chaosmind/collab/static/theme.js` - theme class on `<html>`, no flash of wrong theme.
- `src/chaosmind/collab/static/shell.js` - sidebar, right details panel, toast, modal.
- `src/chaosmind/collab/static/settingsView.js` - Settings data loading and forms.

## Brand

- Wordmark: plain `INQORIS`, uppercase, interface font, slight letter spacing
  (`--tracking-wordmark: 0.08em`). No icon, no glyph decoration.
- One accent: light `#315BD6`, dark `#6B8AFD`, with hover, active and soft variations tuned for
  AA contrast. No second accent.
- Typography is local only: `"Segoe UI Variable Text", "Segoe UI", system-ui` for interface text
  and `"Cascadia Mono", Consolas` for technical output (ids, JSON, reports). No remote font
  request and no downloaded font file.

## Colour tokens

Light is the base in `:root, html.theme-light`; `html.theme-dark` overrides the same names;
`html.theme-system` follows `prefers-color-scheme`. Components never use colour literals.

| Token | Role |
| --- | --- |
| `--color-bg` | application background |
| `--color-surface` | cards, panels, inputs |
| `--color-surface-elevated` | menus, modals, details panel |
| `--color-surface-muted`, `--color-surface-sunken` | hover rows, subtle wells |
| `--color-text`, `--color-text-muted`, `--color-text-subtle` | text hierarchy |
| `--color-text-inverse`, `--color-on-accent` | text on dark or accent fills |
| `--color-border`, `--color-border-strong` | dividers, input borders |
| `--color-accent`, `--color-accent-hover`, `--color-accent-active`, `--color-accent-soft` | the single accent |
| `--color-focus`, `--color-focus-ring` | visible focus ring |
| `--color-selection` | text selection |
| `--color-success`, `--color-warning`, `--color-error`, `--color-info` (+ `-soft`, `-border`) | status and inline errors |
| `--color-overlay`, `--color-hover`, `--color-pressed` | scrims and state layers |
| `--color-sidebar-bg`, `--color-topbar-bg`, `--color-code-bg` | shell surfaces |

## Spacing, radii, shadow, motion

- Spacing scale: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 px (`--space-1` to `--space-16`).
  Use 4/8 inside a control, 12/16 between controls, 24 between groups, 32/40 between sections.
- Radii: `--radius-xs` (inputs, small controls), `--radius-sm` (buttons, badges), `--radius-md`
  (cards, panels), `--radius-lg` (modals), `--radius-full` (pills).
- Shadow: `--shadow-sm`, `--shadow-md`, `--shadow-lg` for elevated layers only.
- Motion: `--duration-fast`, `--duration-base`, `--duration-slow` with `--ease-standard`;
  all motion is removed under `prefers-reduced-motion: reduce`.
- Layout: `--sidebar-width: 260px`, `--sidebar-width-collapsed: 56px`, `--topbar-height: 52px`,
  `--content-max: 760px` for readable text; tables and workspaces use the full width.

## Type scale

| Token | Size | Use |
| --- | --- | --- |
| `--text-xs` | 11px | badges, table headers, overlines |
| `--text-sm` | 12px | metadata, captions |
| `--text-md` | 13px | dense table cells, nav items |
| `--text-base` | 14px | body and controls |
| `--text-lg` | 16px | card and panel headings |
| `--text-xl` | 20px | page section headings |
| `--text-2xl` | 24px | view titles |
| `--text-3xl` | 30px | auth hero headings |

Weights: 400, 500, 600, 700. Line height: 1.25 tight, 1.5 normal.

## Shell and navigation

- Left sidebar (260px, 56px collapsed): wordmark, workspace switcher at the top, `New operation`
  primary button, grouped navigation (Home; Work: Projects, Operations, Workflows, Investigations,
  Reports; Knowledge; Execution history, Notifications), Settings and the user profile at the
  bottom. Collapsed items keep a tooltip (`title`) and icon only.
- Top bar: sidebar toggle, breadcrumb, current project or operation context, workspace search,
  active operation indicator, notifications, page actions.
- Main region: full width for tables and workspaces; `--content-max` for readable text.
- Project tabs are one strip (`#executions-tab-strip` / `#project-tab-strip`); inside a project,
  its views open in a second strip (`#project-tabs`). Two tab layers maximum.
- Right details panel: opened by execution detail (`#details-panel`), resizable by dragging the
  separator or with the keyboard, remembered in `localStorage` (`inqoris-details-width`), closed
  with the close button or `Escape`.
- Settings and Security are real routes inside the shell (`/settings`, `/settings.html`,
  `/security`); the sidebar stays visible. Security is a section of Settings with its permission
  gate intact. The old duplicate top-level Security and API keys buttons are gone.

## Components

`button`/`.btn` (`.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.btn-danger`, `.btn-sm`,
`.icon-btn`), input/select/textarea, `.search-field`, `.table`, `.badge` (`badge-success`,
`badge-warning`, `badge-error`, `badge-info`, `badge-neutral`), `.tabs`/`.tab-strip` (one tab style
for both layers), `.card`/`.panel`, tooltips (`[data-tip]`), `.modal-root` modal, `.details-panel`
side panel, `.toast-region` toast, `.empty-state`, `.skeleton` loader, `.error-box` inline error,
`.sr-only` helper. Existing views keep their markup and reuse these classes where touched.

## Accessibility

- Theme classes set on `<html>` before first paint, so there is no flash of the wrong theme.
- Visible focus ring (`:focus-visible`) on every focusable control using `--color-focus-ring`.
- Sidebar toggle and Settings route link expose `aria-expanded`/`aria-current`; the details panel
  and modals move focus into the panel and return it on close; `Escape` closes the top layer.
- Toasts use `aria-live="polite"`; inline errors use `role="alert"`; loading uses `role="status"`.
- All inputs have a label or `aria-label`; icon-only buttons have `aria-label` and `title`.
- Contrast: text and accent pairs meet WCAG AA in light and dark; status colours are paired with
  text labels, never colour alone.
- Reduced motion: transitions are disabled under `prefers-reduced-motion: reduce`.

## Keyboard map

| Keys | Action |
| --- | --- |
| `Tab` / `Shift+Tab` | move focus forward or back |
| `Enter` / `Space` | activate the focused control |
| `Ctrl+B` (or `Cmd+B`) | collapse or expand the sidebar |
| `Ctrl+K` / `Cmd+K` | command palette (reserved for Cycle 5) |
| `Escape` | close the top layer: modal, then details panel |
| Arrow keys on details separator | resize the details panel by 16 px |
| Arrow keys in select / radio groups | change selection |
| `Enter` in the top bar search | run workspace search |

## Cycle 3 patterns

- Page header (`.page-header`): title block plus `.page-actions`; used on Settings and the
  returning Home. One primary action per header.
- Home launcher (`.home-welcome`, `.launcher`, `.launcher-grid`, `.picker`, `.picker-item`): heading
  "What would you like to work on?", project select, searchable operation picker that reads
  `/api/operations` (plain label plus technical name), file attach field shown only for operations
  that accept `files`, Run operation and Open a sample project. One plain meta line states that
  there is no free-text AI execution.
- Returning Home (`.home-grid`, `.home-card`, `.home-list`, `.home-row`): compact lists for
  Continue your last work, Active operations, Needs attention, Recent projects and Recent reports
  and results. Public project discovery lives on Projects, not on Home.
- Project workspace header (`.project-header`, `.project-title-row`, `.project-actions`,
  `.overflow-menu`, `.project-details`, `.details-list`): one header with project name, one
  visibility/status badge, one primary `Run operation` action and a `More actions` menu (Project
  details, Copy project ID, visibility change, Archive or Restore). Slug, owner, role and project
  ID live in the collapsible Project details disclosure, not in the page body.
- Project tabs: one `.tabs` strip (`Overview`, `Artifacts`, `Operations`, `Tasks`,
  `Investigations`, `Members`, `Activity`), panels `#ptab-<name>`, and URL hash routing
  `#project-<tab>` (`showProjectTab`).
- Overview (`.overview-grid`, `.overview-card`): About (description, status, visibility, last
  updated), Active work, Open tasks, Recent results, Recent activity.
- Activity feed (`.activity-feed`, `.activity-item`, `.activity-line`, `.activity-text`,
  `.activity-when`): who did what and when in plain words; `<time>` shows "2 minutes ago" with
  the exact time in `title`; raw event fields sit behind a `Technical details` disclosure
  (`.details-disclosure`, `.technical-text`).
- Plain-language rules: statuses are labelled Succeeded, Running, Queued, Failed, Cancelled or
  Unknown with a status badge; failure codes show a human label with the raw code in `title`;
  ids are shortened in lists and full raw values stay in tooltips, details disclosures or the
  right details panel; relative times everywhere with the exact time in a tooltip.
- Settings sections: the strip sets exactly one `.settings-section` visible at a time and updates
  the URL hash (`/settings#security`, `/settings#plan`, `/settings#api-keys`); `.form-grid` lays
  out two-column form rows and `.settings-layout` uses `--content-wide` (1180px).

Updated keyboard map additions: Enter or Space on a project tab switches panels and updates the
hash; the operation picker is reached with Tab and closed with Escape; Project details is
expanded from the More actions menu.
## Cycle 4 patterns

- Document tabs (`.doc-tabs`, `.doc-tab`, `.doc-tab-btn`, `.doc-tab-close`, `.doc-tab.active`):
  a strip under the top bar with Home plus one tab per open project workspace, operation,
  result and report. Each tab is a `role="tab"` button with a close button (Home stays open);
  the open tabs and the active tab are stored in `localStorage` under `inqoris_document_tabs`
  and the last active tab is restored on reload. Sidebar views are not document tabs and clear
  the active tab mark.
- Operations catalogue (`.ops-catalogue`, `.ops-group`, `.ops-group-title`, `.ops-grid`,
  `.op-card`, `.op-card-name`, `.op-card-description`, `.op-card-action`, `.search-field`,
  `.search-input`): every registered operation from `GET /api/operations`, grouped by purpose
  (`Code review`, `Project analysis`, `Workflows`), each card with a plain-language name and a
  one-sentence description, plus a search box. Cards carry the raw operation name only in
  `data-operation`; the visible text never shows a raw identifier. Clicking a card opens the
  focused operation workspace.
- Operation workspace (`.ops-workspace-grid`, `.stack-form`, `.field-block`, `.field-label`,
  `.field-help`, `.ops-live`, `.live-status-row`, `.live-elapsed`, `.summary-grid`,
  `.summary-item`, `.summary-label`, `.summary-value`, `.error-box`): header with Back to
  operations, plain name and description; a Run this operation card built from the real field
  metadata of `GET /api/operations` (path, text, integer, number, comma-separated paths, JSON
  object); and a Run status card with a status badge, live elapsed time, project, started and
  finished times, a real error box on failure, a Steps table and Open result on success.
  The status is polled from `GET /api/executions/<id>` while the run is active; Cancel is shown
  only when the operation metadata says the backend supports it (no operation does today, so
  the note says so instead of a dead button).
- Results and reports (`.list`, `.result-card`, `.result-main`, `.result-title`, `.result-meta`,
  `.result-body`, `.report-output`, `.report-body`, `.report-list`, `.code-block`): Results mixes
  the existing `.card` with a title line, a metadata line (operation, status badge, time) and
  one secondary Open result action; the result page renders Markdown-style report text with
  headings, lists, inline code and fenced or indented code blocks (`.code-block` plus `.mono`,
  `--font-mono`) and a technical block for the raw output. Reports lists autonomous
  investigations as cards and opens the report body in the same `.report-body` renderer; the
  old raw-id input is gone.
- Plain names (`.humanizeText`, `humanize`, `plainInvestigationTitle`): operation names map to
  plain labels (`workflow.execution` becomes Workflow run); underscore tokens in server text
  such as `software_debugging` become readable labels at render time; investigation titles fall
  back to `<domain> investigation`; raw ids and fields stay in Technical details.
- Settings form actions (`.form-actions` inside `.settings-section` / `.settings-layout`):
  action rows sit outside `.form-grid` on their own full-width row (`grid-column: 1 / -1`,
  `width: 100%`, top border and spacing), aligned to the panel left edge in every section.
- Two-factor panel state: exactly one of `#mfa-security-panel` (Enable two-factor) and
  `#mfa-disable-form` (Disable two-factor) is visible. Both start `hidden`; `renderTwoFactorState`
  in `app.js` sets the visible one from the real `two_factor_enabled` value returned by
  `GET /api/settings` (which reflects an active confirmed MFA secret or the stored preference)
  and from the state after a successful enable or disable. Visibility is set with the `.hidden`
  class from JS state, never by a CSS-only rule.

## Cycle 5 patterns

- Sidebar integrity: each `<nav>` item inside `#sidebar` is a `<button class="nav-item">` with
  one 16x16 inline `<svg>` icon and one `.nav-label` span; no stray `<svg>` may sit outside a
  `<button>` or `<a>`. Footer links and profile controls live inside `.sidebar-footer`.
- Document tab overflow (`.doc-tabs`, `.doc-tab-scroll`, `.doc-tab-fade`, `.doc-tabs-more`,
  `.doc-tabs-menu`, `.doc-tabs-menu-item`): when only the Home tab is open, `#doc-tab-strip` is
  hidden consistently on every page (including Settings). When multiple tabs are open, opening
  or switching to a tab scrolls it into view inside `.doc-tab-scroll`. When tabs overflow the
  strip width, a right-edge gradient fade (`.doc-tab-fade`) indicates hidden tabs to the right
  and a `More (N)` menu (`.doc-tabs-more`) lists every open tab so users can jump to any hidden
  tab.
- Distinguishable results rows (`.result-run-ref`, `timeWithSecondsEl`): each Results card shows
  a short real run reference (`Run <first 6 chars of id>`) alongside the timestamp formatted
  with seconds so repeated runs of the same operation can be told apart.
- Plain cancel copy: when an operation has no cancel action, the note uses plain product copy
  ("This operation runs to completion. You cannot cancel it.") rather than mentioning the
  backend.
- Command palette (`.palette-overlay`, `.palette`, `.palette-input-row`, `.palette-results`,
  `.palette-group`, `.palette-group-title`, `.palette-item`, `.palette-item.active`,
  `.palette-status`): opened with `Ctrl/Cmd+K`, searches real operations, projects, results,
  reports, all eight settings sections, and real app commands (New operation, Toggle sidebar,
  Switch theme, Open settings, Keyboard shortcuts). Full keyboard control: `ArrowDown` and
  `ArrowUp` move selection, `Enter` executes, `Escape` closes. Every entry maps to an existing
  action.
- Keyboard shortcuts sheet (`#shortcuts-dialog`, `.shortcuts-sheet`, `.shortcut-list`,
  `.shortcut-name`, `.shortcut-keys`, `kbd`): reachable from the command palette and the
  profile menu (`.profile-menu`). Lists only working shortcuts (`Ctrl+K` palette, `Ctrl+W`
  close active tab, `Ctrl+Shift+O` new operation, `Ctrl+,` open settings, `Ctrl+B` toggle
  sidebar; `Cmd` on macOS).
- Feedback, loading and motion: Settings sections use consistent `.form-grid` and full-width
  `.form-actions` rows with Save and Cancel buttons (Cancel reverts/clears without calling the
  API), `setButtonBusy` loading states (`disabled`, `aria-busy="true"`, descriptive `title` and
  label) during in-flight requests, and toasts for both success and failure. `#security h3`
  headings after the first get a top margin, padding and border separator so Active sessions
  has clear breathing room below Change password. All added transitions respect
  `@media (prefers-reduced-motion: reduce)`.
- Secondary views: Organizations, Invitations, Notifications, Knowledge, Templates,
  Relationships, Reviews, Network, Federation, Search, AI assistance, Diagnostics and API keys
  use the shared `.page-header`, `.card`, `.form-grid`, `.form-actions`, `.list-card`,
  `.list-row`, `.badge`, and `.empty-state` components. Empty states name the next real action.
  All visible status, role, category, domain and review labels are humanized at render time so
  no raw underscore tokens appear in customer-facing text.

## Cycle 6 patterns

- Shared tokens for the public site: `site/assets/tokens.css` is generated from
  `src/chaosmind/collab/static/tokens.css` by `python scripts/sync_site_tokens.py` (never edited
  by hand). Verify sync in CI or tests with `python scripts/sync_site_tokens.py --check`.
- Public static site (`site/`): `site/assets/style.css` imports `tokens.css` and uses only
  semantic tokens with the same accent, local system font stack, spacing scale, radii, borders,
  focus-visible ring, and `prefers-reduced-motion` handling as the app. `site/assets/theme.js`
  provides local light/dark switching without network calls.
- Command palette scrolling (`.palette-results-wrap`, `.palette-results`,
  `.palette-results-fade`): the results list scrolls in its own container with bottom padding,
  `scroll-padding-bottom`, a bottom gradient fade above `.palette-status`, and
  `scrollIntoView({ block: "nearest" })` on keyboard selection so no row is clipped sharply
  behind the footer.
- Plan summary formatting: `formatPlanLimits` deduplicates synonym limit keys (`api_keys` /
  `max_api_keys`, `seats` / `max_seats`, `operations_per_month` / `max_operations_per_month`)
  into one readable entry per limit (`5 API keys, 5 seats, 50 operations per month`),
  `formatPlanPrice` renders USD amounts as `$0 per month`, and billing copy states "Billing is
  not enabled in this release. No payment is taken."
- JSON operation inputs: `textarea.mono` uses `--font-mono` for pasted JSON with a
  plain-language placeholder instead of raw JSON syntax.

## Cycle 7 refinements

- Mobile website header (`<= 640px`): brand wordmark and spaced header actions (`gap: var(--space-2)`, bordered ghost toggle button) share the first row; `.site-nav` sits on its own single horizontally scrollable row with a top border divider so no nav link wraps onto an orphan line and no horizontal page overflow occurs at 390 px.
- Document tab fade clearance: `.doc-tab-scroll` reserves `padding-right: 48px` (`scroll-padding-right: 52px`) and `scrollActiveDocTabIntoView` clears `48px` on the right so the active tab is never overlapped by `.doc-tab-fade`.
- Consistent secondary/primary views: Projects, Autonomous investigations, and Executions create forms use `.page-header`, `.form-grid`, `.field-block`, and `.form-actions`; Investigations domain and status labels use `humanizeText` and `statusBadge` with the raw ID inside `Technical details`; Execution history operation dropdown displays plain labels via `operationLabel(name)`.

## Cycle 8 refinements

- Execution history context sync: `loadProjectSelects()` and `openNavIntent("executions")` prefer `state.project.id` over stale dropdown state or first-project fallback, keeping filter and Start a run selects aligned with the active project context.
- Left-edge tab strip fade: `.doc-tab-fade-left` mirrors `.doc-tab-fade` on the left edge whenever the overflowing tab strip is scrolled right (`scroll.scrollLeft > 2`).
- Single visible project tab: `#project-tab-strip` is hidden on `#view-project` (retained in DOM for `ChaosmindTabs` hooks) so each project appears once as a tab in the top document tab strip.
- Execution history labels: table headers use Title Case (`ID`, `Operation`, `Status`, `Attempt`, `Created`, `Failure code`, `Action`) and status options use plain Title Case labels (`All`, `Queued`, `Running`, `Succeeded`, `Failed`, `Unknown`, `Cancelled`).
- Distinct run tabs: `docTabId("operation", ref)` includes `ref.executionId` and `opsView.js` appends `· <first 6 chars of run id>` so multiple runs of the same operation never share identical tab titles.


## INQORIS-CRISP-DESIGN-02 Cycle 1 (Round 182)

Authoritative visual spec: `docs/DESIGN_02_REFERENCE_SPEC.md` (owner-provided reference image stays outside the repo).

- Master dark palette (`tokens.css`, synced to `site/assets/tokens.css` via `scripts/sync_site_tokens.py`): `--color-bg: #0C0D0F`, `--color-sidebar-bg: #111216`, `--color-topbar-bg: #0C0D0F`, `--color-surface: #14161B`, `--color-surface-input: #191B20`, `--color-surface-elevated: #202228`, `--color-surface-hover: #252830`, `--color-selected-nav: #303544`, `--color-text: #F3F4F6`, `--color-text-secondary: #A4A8B2`, `--color-text-muted: #858B96`, `--color-border: #2A2D34`, `--color-accent: #6C8BFF`, `--color-on-accent: #0B1020`, `--color-accent-icon-fg: #FFFFFF`, `--color-success: #62D993`. Matching light palette passes WCAG AA (`>= 4.5:1` for text pairs).
- Layout tokens: `--sidebar-width: 264px`, `--sidebar-width-collapsed: 60px`, `--topbar-height: 52px`, `--radius-input: 10px`, `--radius-launcher: 14px`.
- Typography: local stack preferring `"Inter", "Geist", "Segoe UI Variable Text", "Segoe UI", system-ui` (zero external font requests), home heading `--text-home: clamp(28px, 2.8vw, 35px)` weight `450`, page `--text-page: 26px`, section `--text-section: 20px`, nav `--text-nav: 14.5px`.
- Theme control (`theme.js`): exposes `getResolved()` and `labelFor()`, displays the true current setting (`Theme: System (Dark)`, `Theme: System (Light)`, `Theme: Dark`, `Theme: Light`), toggles from the resolved appearance, updates `[data-theme-choice]` active states, and reacts to `prefers-color-scheme` changes.
- Shell and sidebar (`index.html`, `shell.js`, `styles.css`, `app.js`): geometric blue `I` mark + `INQORIS` wordmark + double-chevron collapse button, sidebar search field opening `Ctrl+K` palette, 6 primary nav rows (`Home`, `Projects`, `Operations`, `Workflows`, `Reports`, `History`), `Pinned projects` with local persistence and right-click/keyboard pin/unpin context menu, collapsible `More` section preserving all specialized existing views (`Investigations`, `Results`, `Knowledge`, `Organizations`, `Invitations`, `Notifications`, `Diagnostics`, `Templates`, `Reviews`, `Relationships`, `Network`, `Federation`, `AI Assist`, `Workspace search`), footer `Settings` and 34 px initials avatar account menu (with `System`/`Light`/`Dark` theme choices). Responsive drawer under `900px` with backdrop scrim and Escape close.
- Home workspace (`#view-discover`): dynamic breadcrumb (`Workspace / Home`), live `/api/health` connection dot (`Checking...`, `Local workspace`, `Disconnected`), exact heading `"What would you like to run?"`, central launcher backed by `/api/operations` (`type="text"` combobox so `Escape` closes without clearing/re-opening, project select, file attachment pill, arrow submit button that opens validated configuration and never auto-executes), 3 quick actions (`Project diagnostics` -> `project.diagnostics`, `Review code` -> `code.review.static`, `Analyze logs` -> `project.diagnostics` with `log_file` focus note), and `Recent work` list from real persisted executions with live elapsed timer for running rows and honest empty state for new workspaces.


## INQORIS-CRISP-DESIGN-02 Cycle 2 (Round 183)

- **Home fidelity**: `.content` uses `48px` horizontal gutters on desktop; `.home-recent` spans the full content width (`1006px`, `48px` left/right gutters at `1366x768`); `.home-launcher` measures `678px` (`61.5%` of the `1102px` main area); `.home-heading` is `34px` weight `450`. Added `#home-launcher-scope` (`"Searches supported registered operations only."`) and automated guard verifying `#view-discover` implies no free-text AI or natural-language execution. Added direct `Security` link inside `#sidebar-more`.
- **Projects & Project workspace**: Collapsible `New project` details form, live project filter (`#projects-filter-input`), pinned/recent chips strip (`#projects-pinned-strip`), flat GitHub-like rows with Pin/Unpin, clear project header with description + `Run an operation` + `More actions` (fixed missing `closeMenu()`, added Pin/Unpin), and calm 2-column Overview (`project-overview-layout`) with single Activity feed. Breadcrumb: `Workspace / Projects / <project>`.
- **Operations catalogue**: Search, category filter chips (`#ops-category-filters`), keyboard-reachable sort (`recommended`, `name`, `recent`, `favourites`), layout toggle (`List view` / `Grid view`), saved favourites (`inqoris-op-favourites`), recently used (`inqoris-op-recent`), plain requirements/output summaries, and availability badges (`Available`, `Needs settings`, `Unavailable`).
- **Execution workspace**: Required inputs visible first (`#operation-fields`), optional inputs collapsed inside `<details id="operation-advanced">` (`Advanced options (N)`), `View history` button, live current step indicator (`Current step: ...`), and strict `liveExecutionId` polling guard so multiple runs in separate tabs stay independent.
- **Structured 8-section Results**: Every result and report renders in exact order: `1` Executive summary (compact status badge, zero-findings caveat shown once), `2` Findings (search, severity filter, sort, expandable details, copy button), `3` Affected files (deduplicated, copy path), `4` Evidence (Markdown or snippets + history nav), `5` Recommended corrections, `6` Limitations (explicit non-guarantee), `7` Export options (`Copy summary`, `Download Markdown`, `Download JSON`), and `8` Technical details (collapsed raw JSON + `Copy JSON`). Text-node-only DOM rendering (zero `innerHTML` / `insertAdjacentHTML`).


## INQORIS-CRISP-DESIGN-02 Cycle 3 (Round 184)

- **Home inline scope note**: Moved `#home-launcher-scope` (`"Searches supported registered operations only."`) inside `.home-launcher-bottom` beside the project selector and attach button (also wired via `aria-describedby` and `title` on `#home-launcher-input`) so the launcher and quick actions read as one calm group.
- **Native file and folder selection** (`path_validation.py`, `dialog_bridge.py`, `launcher.py`, `api.py`, `opsView.js`): Exposed `DesktopDialogBridge` (`select_folder`, `select_file`, `select_files`) via PyWebView `js_api`. All selected paths are validated server-side against `CHAOSMIND_ANALYSIS_ROOT` with symlink/Windows reparse-point checks, protected-path blocking, file-size limits (`CHAOSMIND_MAX_FILE_BYTES`, default 5 MiB), and zero automatic root expansion. UI renders `Browse` / `Select files` buttons, selected-path chips with `Change` / `Remove`, per-user recent authorised folders (`inqoris-recent-folders:<uid>`), drag-and-drop hints, honest browser-only `webkitdirectory`/file-input fallback, and manual path entry only under collapsed `"Advanced: enter a path manually"`.
- **Multitasking and split workspace** (`index.html`, `app.js`, `opsView.js`, `styles.css`): Added tab rename (`dblclick`/context menu), pin/unpin (pinned left, non-closable), overflow menu with `Recently closed` restore (`inqoris_recently_closed_tabs`), background activity dot (`.doc-tab-activity-dot`), persisted layout (`inqoris_workspace_layout`), and safe reload restore (passes `{restored: true}` so interrupted active runs display as `Interrupted` and never auto-run). Added split workspace (side-by-side / stacked, draggable and keyboard-resizable `#split-divider`, bounded viewport height with independent scrolling, close split without cancelling runs), four-pane layout strictly gated to `>= 1800px` (`quad-only-wide`), and Focus mode (`Ctrl+Shift+F`, `Escape` / floating pill exit).
- **Permission-aware search (`Ctrl+K`)** (`search_service.py`, `api.py`, `palette.js`): Server endpoint `GET /api/search?q=...` strictly scoped to `service.list_projects(actor_id, scope="accessible")` across projects, operations, workflows, reports, investigations, evidence, and recent work. Zero client-side filtering of restricted records; full keyboard navigation (`ArrowDown`, `ArrowUp`, `Tab` group jump, `Enter`, `Escape`); grouped results; empty state; shortcuts sheet preserved.


## INQORIS-CRISP-DESIGN-02 Cycle 4 (Round 185)

- **Home scope note**: Moved `#home-launcher-scope` (`"Searches supported registered operations only."`) out of `.home-launcher-bottom` to sit directly under `#home-launcher` (`margin: var(--space-2) 0 var(--space-4)`), keeping the launcher bottom row calm and uncluttered.
- **Settings left-rail layout** (`settings_handlers.py`, `index.html`, `settingsView.js`, `styles.css`): All 8 existing sections (`Account`, `Security`, `Plan and usage`, `Appearance`, `API keys`, `Members and seats`, `Data`, `Worker concurrency`) now render in `.settings-shell-grid` (220 px left rail matching sidebar active styling + single content column, collapsing cleanly under `900px`). Added real package version readout (`#settings-app-version`, `0.1.0rc9`, from `chaosmind.__version__` via `GET /api/settings` and `GET /api/health`), inline saved/reverted confirmation pills (`.settings-inline-status`), live theme state label (`#settings-theme-resolved`), and `Retry` button on failed loads. Fixed `GET /api/settings` to return persisted `storage_location` and `worker_concurrency` (previously omitted or defaulted to DB dir). Removed dead duplicate JS listeners/helpers in `settingsView.js` (`#save_2fa`, `#create_key`, `#key_list` — owned by `app.js`).
- **Authentication** (`index.html`, `app.js`, `styles.css`): Redesigned Sign in, Registration, Password reset, TOTP, Email verification, and First run into a single calm centred card (`.auth-centered`, geometric blue `I` mark + `INQORIS` wordmark). Removed all `/pricing` links from the auth flow (pointing to `/status` and an inline `"Need help signing in?"` disclosure; `/pricing` stays reachable on its own). Fixed `#first-run-theme` so selecting `System` applies cleanly via `InqorisTheme.set`.
- **Interaction quality** (`styles.css`, `stateViews.js`, `app.js`): Purposeful 140–160 ms transitions on sidebar collapse, nav hover, buttons, tabs, palette, and split divider; contrast-safe `:focus-visible` outlines (`2px solid var(--color-accent)`) plus `.home-launcher:focus-within`; animated loading skeletons (`.skeleton`, `.skeleton-stack`) respecting `prefers-reduced-motion: reduce`; `Retry` recovery button on failed Home and Settings requests.
- **Performance recovery** (`server.py`, `app.js`, `opsView.js`): Added mtime/size-validated static asset caching with `ETag` / `304` in `server.py`; eliminated duplicate `GET /api/projects?scope=accessible` and eager Settings/onboarding/setup calls on boot (`12` -> `7` API requests); cached `/api/operations` in Home; unblocked `Recent work` from `/api/operations`; deferred `syncAccountTheme()`, `loadUnread()`, and `openDocTab()` so critical paint runs first. Solo 20-trial results (`scripts/round185_perf.py`): Shell `86.4 ms` median (target `<100 ms`), Home first paint `183.6 ms` median (target `<200 ms`), Start a run `75.9 ms` median (`87.9 ms` p95 — `15.9 ms` over `<60 ms` target).


## INQORIS-CRISP-DESIGN-02 Cycle 5 (Round 186)

- **Three Home visual iterations** (`styles.css`, `1366x768` dark):
  1. Launcher row heights (`62px` / `56px`), submit button (`46x36px`), scope note gap (`8px`), and quick-actions gap (`14px`) so launcher + note + quick actions read as one calm block.
  2. `Recent work` heading (`22px` weight `500`), balanced divider margins around `.launcher-vdiv`, larger geometric `I` mark (`28px`), and taller primary nav rows (`40px`).
  3. Flush right-gutter alignment on `View all` arrow, calmer `15.5px` row title, `24px` row icons, and `64px` row height.
- **Website alignment** (`site/`): Added `site/pricing.html`, synced the geometric `I` mark across all 8 pages, updated `site/assets/` with 6 current Design-02 captures, and verified `0` external requests and `0px` mobile overflow.
- **Bug fix in `stateViews.js`**: Guarded the Node.js mock fallback (`appendChild`/`removeChild`/`firstChild = null`) with `if (!doc)` so real Chromium DOM nodes never throw `Cannot set property firstChild of #<Node> which has only a getter` when rendering `skeleton-stack`.
