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
