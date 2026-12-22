"""Unified INQORIS application layer.

Separate from the universal core and domain implementations. Provides domain
discovery, execution orchestration and standardized reporting.
"""

from .registry import list_domains, get_domain
from .runner import run_domain
from .report import write_reports

__all__ = ["list_domains", "get_domain", "run_domain", "write_reports"]