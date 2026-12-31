"""Round 181 Part 4: Build the self-contained Founder Gallery at docs/evidence/design01/gallery.html.

Groups every cycle from the Cycle 1 before audit through Cycle 9, shows before/after pairs
where both exist, lists the viewport under each image, includes the real pywebview desktop
preview shots and the public website shots, uses zero external scripts/fonts, and verifies
every referenced image exists on disk.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs" / "evidence" / "design01"
OUT = BASE / "gallery.html"

SECTIONS = [
    ("Auth and First-Run (Cycle 9 Final Fix)", [
        ("Sign in (dark)", [("before/login-1366x768.png", "Before (baseline)", "1366x768"),
                            ("cycle9/auth/auth-signin-1366x768-dark.png", "After (Cycle 9, dark)", "1366x768")]),
        ("Sign in (light & 390px)", [("cycle9/auth/auth-signin-1366x768-light.png", "Cycle 9 light", "1366x768"),
                                     ("cycle9/auth/auth-signin-390x844-dark.png", "Cycle 9 narrow", "390x844")]),
        ("Create account", [("before/registration-1366x768.png", "Before (baseline)", "1366x768"),
                            ("cycle9/auth/auth-register-1366x768-dark.png", "After (Cycle 9, dark)", "1366x768")]),
        ("Reset password & Sign-in error", [("cycle9/auth/auth-reset-1366x768-dark.png", "Reset password (dark)", "1366x768"),
                                            ("cycle9/auth/auth-signin-error-1366x768-dark.png", "Inline sign-in error (dark)", "1366x768")]),
        ("Verify email & Verify with code", [("cycle8/journey/before-01b-verify-deadend.png", "Before (Cycle 8 baseline)", "1366x768"),
                                              ("cycle9/auth/auth-verify-after-register-1366x768-dark.png", "After signup (Cycle 9, dark)", "1366x768")]),
        ("Verify email with a code (no pending session)", [("cycle9/auth/auth-verify-code-1366x768-light.png", "Cycle 9 light", "1366x768"),
                                                           ("cycle9/auth/auth-verify-code-390x844-dark.png", "Cycle 9 narrow", "390x844")]),
        ("First-run setup", [("before/first-run-onboarding-1366x768.png", "Before (baseline)", "1366x768"),
                             ("cycle9/auth/auth-first-run-1366x768-dark.png", "After (Cycle 9, dark)", "1366x768")]),
    ]),
    ("Real Portable Desktop Preview (Cycle 9, pywebview Window)", [
        ("Sign in and Home", [("cycle9/desktop/desktop-signin.png", "INQORIS.exe Sign in", "Native window"),
                              ("cycle9/desktop/desktop-home.png", "INQORIS.exe Home", "Native window")]),
        ("Project and Operation", [("cycle9/desktop/desktop-project.png", "INQORIS.exe Project open", "Native window"),
                                   ("cycle9/desktop/desktop-operation.png", "INQORIS.exe Operation open", "Native window")]),
    ]),
    ("Home and Product Shell (Cycles 2, 3, 7)", [
        ("Home for a new user", [("before/first-run-onboarding-1366x768.png", "Before", "1366x768"),
                                 ("after/home-new-1366x768-dark.png", "After (dark)", "1366x768")]),
        ("Home for a returning user", [("before/home-1366x768.png", "Before", "1366x768"),
                                       ("after/home-returning-1366x768-dark.png", "After (dark)", "1366x768")]),
        ("Home returning (light & 2560px)", [("after/home-returning-1366x768-light.png", "After (light)", "1366x768"),
                                             ("after/home-returning-2560x1440-dark.png", "After (ultrawide)", "2560x1440")]),
        ("Sidebar expanded & collapsed (Cycle 2)", [("cycle2/sidebar-expanded-1366x768-dark.png", "Expanded 260px (Cycle 2)", "1366x768"),
                                                    ("cycle2/sidebar-collapsed-1366x768-dark.png", "Collapsed 56px (Cycle 2)", "1366x768")]),
    ]),
    ("Projects and Project Workspace (Cycles 3, 7, 8)", [
        ("Projects list", [("after/projects-list-1366x768-dark.png", "After (dark)", "1366x768"),
                           ("after/projects-list-1024x768-dark.png", "After (narrow desktop)", "1024x768")]),
        ("Project overview", [("before/project-workspace-1366x768.png", "Before", "1366x768"),
                              ("after/project-overview-1366x768-dark.png", "After (single tab, Cycle 8)", "1366x768")]),
        ("Project activity", [("after/project-activity-1366x768-dark.png", "After (dark)", "1366x768"),
                              ("after/project-activity-1366x768-light.png", "After (light)", "1366x768")]),
    ]),
    ("Operations, Results and Reports (Cycles 4, 5, 7, 8)", [
        ("Operations catalogue", [("after/operations-catalogue-1366x768-dark.png", "After (dark)", "1366x768"),
                                  ("after/operations-catalogue-2560x1440-dark.png", "After (ultrawide)", "2560x1440")]),
        ("Operation workspace before run", [("after/operation-before-run-1366x768-dark.png", "Before run (dark)", "1366x768"),
                                            ("after/operation-before-run-1366x768-light.png", "Before run (light)", "1366x768")]),
        ("Live execution states", [("before/active-execution-1366x768.png", "Before active run", "1366x768"),
                                   ("after/operation-running-1366x768-dark.png", "After running (dark)", "1366x768")]),
        ("Succeeded & failed runs", [("after/operation-succeeded-1366x768-dark.png", "Succeeded (dark)", "1366x768"),
                                     ("after/operation-failed-1366x768-dark.png", "Failed (dark)", "1366x768")]),
        ("Execution history (synced project, Title Case, plain labels)", [("before/completed-execution-1366x768.png", "Before", "1366x768"),
                                                                          ("after/execution-history-1366x768-dark.png", "After (Cycle 8)", "1366x768")]),
        ("Results list & Result detail", [("after/results-list-1366x768-dark.png", "Results list (dark)", "1366x768"),
                                          ("after/result-detail-1366x768-dark.png", "Result detail (dark)", "1366x768")]),
        ("Reports list & Report view", [("before/diagnostics-report-1366x768.png", "Before diagnostics report", "1366x768"),
                                        ("after/report-view-1366x768-dark.png", "After report view (dark)", "1366x768")]),
    ]),
    ("Investigations, Knowledge, Search and Notifications (Cycles 5, 7)", [
        ("Investigations list & detail", [("before/investigation-1366x768.png", "Before investigation", "1366x768"),
                                          ("after/investigation-detail-1366x768-dark.png", "After detail (dark)", "1366x768")]),
        ("Knowledge & Search", [("after/knowledge-1366x768-dark.png", "Knowledge (dark)", "1366x768"),
                                ("after/search-results-1366x768-dark.png", "Global search (dark)", "1366x768")]),
        ("Notifications", [("after/notifications-1366x768-dark.png", "Notifications (dark)", "1366x768"),
                           ("after/notifications-1366x768-light.png", "Notifications (light)", "1366x768")]),
    ]),
    ("Multitasking, Command Palette and Shortcuts (Cycles 5, 7, 8)", [
        ("Tab strip overflow (left & right fade)", [("before/multiple-tabs-1366x768.png", "Before", "1366x768"),
                                                    ("after/tab-overflow-1366x768-dark.png", "After overflow (Cycle 8)", "1366x768")]),
        ("Duplicate run tabs & left fade proof", [("cycle8/defect5-duplicate-run-tabs-1366x768-dark.png", "Full 6-char run refs (300px tab)", "1366x768"),
                                                  ("cycle8/defect2-tab-strip-left-fade-1366x768-dark.png", "Left fade scroll affordance", "1366x768")]),
        ("Command palette & Shortcuts sheet", [("after/command-palette-1366x768-dark.png", "Command palette (Ctrl+K)", "1366x768"),
                                               ("after/shortcuts-sheet-1366x768-dark.png", "Keyboard shortcuts sheet", "1366x768")]),
    ]),
    ("Settings (Cycles 2, 3, 5, 6, 7)", [
        ("Account & Security", [("after/settings-account-1366x768-dark.png", "Account (dark)", "1366x768"),
                                ("after/settings-security-1366x768-dark.png", "Security (dark)", "1366x768")]),
        ("Plan and usage (deduplicated limits)", [("after/settings-plan-1366x768-dark.png", "Plan and usage (dark)", "1366x768"),
                                                  ("after/settings-plan-1366x768-light.png", "Plan and usage (light)", "1366x768")]),
        ("API keys & Members (Cycle 5)", [("cycle5/settings-api-keys-1366x768-dark.png", "API keys (Cycle 5)", "1366x768"),
                                          ("cycle5/settings-members-1366x768-dark.png", "Members and seats (Cycle 5)", "1366x768")]),
    ]),
    ("Usability Journey Proofs (Cycle 8 Part 2)", [
        ("Signup dead end removed", [("cycle8/journey/before-01b-verify-deadend.png", "Before: forced re-sign-in", "1366x768"),
                                     ("cycle8/journey/after-01b-verify-continue.png", "After: Continue to workspace", "1366x768")]),
        ("Active project auto-preselected", [("cycle8/journey/before-03-operation-filled.png", "Before: blank project select", "1366x768"),
                                             ("cycle8/journey/after-03-operation-filled.png", "After: active project preselected", "1366x768")]),
    ]),
    ("Public Website (Cycles 6 and 7)", [
        ("Home page (desktop)", [("cycle6/site-index-1366x768-light.png", "Light theme", "1366x768"),
                                 ("cycle6/site-index-1366x768-dark.png", "Dark theme", "1366x768")]),
        ("Download & Docs", [("cycle6/site-download-1366x768-dark.png", "Download page", "1366x768"),
                             ("cycle6/site-docs-1366x768-dark.png", "Docs page", "1366x768")]),
        ("Mobile 390px header fix (Cycle 7)", [("after/site-390/site-index-390x844-light.png", "Home", "390x844"),
                                               ("after/site-390/site-download-390x844-light.png", "Download", "390x844"),
                                               ("after/site-390/site-docs-390x844-light.png", "Docs", "390x844"),
                                               ("after/site-390/site-feedback-390x844-light.png", "Feedback", "390x844")]),
    ]),
]


def count_pngs(rel: str) -> int:
    p = BASE / rel
    return len(list(p.glob("*.png"))) if p.is_dir() else 0


def main() -> None:
    missing: list[str] = []
    parts: list[str] = []
    total_links = 0

    folder_counts = [
        ("before/", count_pngs("before")),
        ("cycle2/", count_pngs("cycle2")),
        ("cycle3/", count_pngs("cycle3")),
        ("cycle4/", count_pngs("cycle4")),
        ("cycle5/", count_pngs("cycle5")),
        ("cycle6/", count_pngs("cycle6")),
        ("after/", count_pngs("after")),
        ("after/site-390/", count_pngs("after/site-390")),
        ("cycle8/", count_pngs("cycle8")),
        ("cycle8/journey/", count_pngs("cycle8/journey")),
        ("cycle9/auth/", count_pngs("cycle9/auth")),
        ("cycle9/desktop/", count_pngs("cycle9/desktop")),
    ]
    summary_cells = "".join(
        f"<li><strong>{html.escape(label)}</strong>: {cnt} PNGs</li>" for label, cnt in folder_counts
    )
    total_repo_pngs = sum(c for _, c in folder_counts)

    for section_title, rows in SECTIONS:
        parts.append(f'<section class="group"><h2>{html.escape(section_title)}</h2>')
        for row_title, items in rows:
            cols = "mobile-grid" if len(items) > 2 else "pair"
            parts.append(f'<div class="surface-card"><h3>{html.escape(row_title)}</h3><div class="{cols}">')
            for rel, caption, vp in items:
                full = BASE / rel
                total_links += 1
                if not full.is_file():
                    missing.append(rel)
                parts.append(
                    f'<figure><img src="{html.escape(rel)}" alt="{html.escape(row_title + " - " + caption)}">'
                    f'<figcaption>{html.escape(caption)} <span class="vp">{html.escape(vp)}</span></figcaption></figure>'
                )
            parts.append("</div></div>")
        parts.append("</section>")

    if missing:
        raise RuntimeError(f"Gallery references missing images: {missing}")

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>INQORIS Founder Design Gallery (Cycles 1 to 9)</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f6f7f9;
      --surface: #ffffff;
      --text: #171a20;
      --muted: #5b6270;
      --border: #d9dde5;
      --accent: #315BD6;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f1115;
        --surface: #161920;
        --text: #e8ebf0;
        --muted: #9aa3b2;
        --border: #2a2f3a;
        --accent: #6B8AFD;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px;
      font-family: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    header, main {{ max-width: 1440px; margin: 0 auto; }}
    header {{ margin-bottom: 24px; border-bottom: 1px solid var(--border); padding-bottom: 16px; }}
    h1 {{ margin: 0 0 6px; font-size: 26px; }}
    h2 {{ margin: 32px 0 12px; font-size: 20px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }}
    h3 {{ margin: 0 0 10px; font-size: 15px; font-weight: 600; color: var(--text); }}
    p {{ margin: 0 0 10px; color: var(--muted); }}
    .counts {{ list-style: none; padding: 0; margin: 12px 0 0; display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; color: var(--muted); }}
    .surface-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px;
      margin: 14px 0;
    }}
    .pair {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }}
    .mobile-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }}
    figure {{ margin: 0; border: 1px solid var(--border); border-radius: 6px; padding: 8px; background: var(--bg); }}
    img {{ width: 100%; height: auto; display: block; border-radius: 4px; }}
    figcaption {{ margin-top: 6px; font-size: 12px; color: var(--muted); display: flex; justify-content: space-between; gap: 8px; }}
    .vp {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 11px; }}
    @media (max-width: 900px) {{ .pair {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <header>
    <h1>INQORIS Founder Design Gallery (Cycles 1 to 9)</h1>
    <p>Self-contained local gallery covering baseline audit through Cycle 9 auth redesign, real pywebview desktop preview, usability journey proofs and public website. Zero server, zero JavaScript, zero external assets. Showing {total_links} verified captures out of {total_repo_pngs} PNGs stored in <code>docs/evidence/design01/</code>.</p>
    <ul class="counts">{summary_cells}</ul>
  </header>
  <main>
    {"".join(parts)}
  </main>
</body>
</html>
"""
    OUT.write_text(doc, encoding="utf-8")
    print(f"Wrote {OUT} with {total_links} verified embedded images (total repo PNGs: {total_repo_pngs})")


if __name__ == "__main__":
    main()
