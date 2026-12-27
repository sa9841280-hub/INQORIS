# Untracked Files Inventory (Round 77)

- **Recorded at commit:** `c5d3342` (`main`, `0` ahead / `0` behind `origin/main`)
- **Total untracked files:** `428` (`git status --porcelain --untracked-files=normal` / `git ls-files --others --exclude-standard`)
- **Handling guarantee:** None of these `428` files is tracked, pushed, moved, opened, or deleted by release automation. All classification below is by path and file extension only; no file contents were read.

## By top-level folder

| Top-level folder | File count |
| --- | ---: |
| `research/` | `365` |
| `docs/` | `63` |
| **Total** | **`428`** |

## By file extension

| Extension | File count |
| --- | ---: |
| `.md` | `410` |
| `.json` | `15` |
| `.py` | `3` |
| **Total** | **`428`** |

## By filename-based group

| Group | Count | Example paths (up to 5) |
| --- | ---: | --- |
| Research notes | `365` | `research/APPROVAL_LOADER_SECURITY_REPORT.md`, `research/AUTHORIZATION_AND_SANDBOX_REVIEW.md`, `research/AUTHORIZATION_GATE_REVIEW.md`, `research/AUTHORIZATION_GRANT_REMEDIATION.md`, `research/AUTHORIZATION_LIFECYCLE_REMEDIATION.md` |
| Documentation drafts | `63` | `docs/AUTONOMOUS_INVESTIGATION.md`, `docs/COLLABORATIVE_PLATFORM.md`, `docs/CROSS_PROJECT_EVIDENCE_REVIEW.md`, `docs/CROSS_PROJECT_KNOWLEDGE_REUSE.md`, `docs/DATABASE_PRODUCTION.md` |
| Generated output or logs | `0` | — |
| Backups or archives | `0` | — |
| Model or binary files | `0` | — |
| Other | `0` | — |

## Owner decisions needed

For each folder (`research/` and `docs/`) — or individual subsets after owner review — choose one disposition:

- **Publish as research:** review for personal data or secrets, then commit and publish selected research notes or reports in a dedicated repository commit or supplement.
- **Keep private:** leave untracked locally (or move to a private repository outside this public repo).
- **Archive:** bundle outside the working tree in long-term offline storage with checksums.
- **Ignore:** add explicit path rules to `.gitignore` so future `git status` output stays clean without tracking or deleting the files.
