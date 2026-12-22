"""Legacy entry point for ``python -m chaosmind``.

The active command is ``python -m inqoris``. This module remains available for
compatibility.
"""

from __future__ import annotations

from chaosmind.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
