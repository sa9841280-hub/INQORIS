"""Software debugging domain adapter for the universal core."""

from .adapter import SoftwareDebuggingDomain
from .generic import GenericDebuggingDomain

__all__ = ["SoftwareDebuggingDomain", "GenericDebuggingDomain"]