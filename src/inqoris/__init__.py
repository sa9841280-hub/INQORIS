"""INQORIS — Collaborative Problem-Solving Infrastructure.

This is the active product identity. The ``chaosmind`` Python namespace is
retained as a legacy technical identifier so existing imports, stored data and
tooling continue to work.

``inqoris.sdk`` is the developer client. It is a separate package and imports
none of the platform modules above.
"""

from __future__ import annotations

from chaosmind import __version__

__all__ = ["__version__"]
