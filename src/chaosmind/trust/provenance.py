"""Authenticated observation channels.

The old design trusted a string prefix (``host:``) inside the observation. A
string is data, so the guest could not be stopped from producing one.

This module replaces that with channel objects. The verifier creates exactly
one host channel and one guest channel per verification run. An observation is
authenticated only when it carries the exact channel object that the verifier
handed to that side. A guest channel object can never satisfy a host check,
because the verifier compares object identity, not a label.

Limits, stated plainly:

- This is a process-level capability, not hardware attestation. A process that
  can run code inside the verifier can obtain both channel objects.
- Real separation needs the host collector in a separate privileged process
  and the guest collector over a channel the guest cannot write to (see the
  architecture report). This module gives the shape of that boundary and
  refuses unauthenticated provenance in the meantime.
"""

from __future__ import annotations

from typing import Optional

KINDS = ("host", "guest")
_TOKEN = object()


class ProvenanceError(ValueError):
    """Raised when a channel is constructed or used outside its issuer."""


class Channel:
    """A channel object. Object identity is a programming safeguard only.

    The module token is importable by any code in the process, so direct
    construction is possible. This is not a security boundary. The
    ``synthetic`` flag records whether the channel came from a fixture or a
    production collector; synthetic channels never authorize execution.
    """

    __slots__ = ("kind", "_token", "synthetic")

    def __init__(self, kind: str, token: object, synthetic: bool = True):
        if token is not _TOKEN:
            raise ProvenanceError(
                "channels are issued by ProvenanceIssuer; direct construction "
                "is not allowed")
        if kind not in KINDS:
            raise ProvenanceError(f"unknown channel kind: {kind!r}")
        if synthetic is not True:
            raise ProvenanceError(
                "non-synthetic provenance is disabled: no independent "
                "authenticated channel exists")
        self.kind = kind
        self._token = token
        # Always true: no production channel can be established.
        self.synthetic = True

    def __repr__(self) -> str:
        return f"Channel({self.kind!r})"

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return id(self)


class ProvenanceIssuer:
    """Issues the two channel objects used by one verifier instance.

    ``synthetic`` must be True because no independent production collector
    or trust anchor exists.  Requests for a non-synthetic issuer are refused
    until a real external anchor is implemented.
    """

    def __init__(self, synthetic: bool = True) -> None:
        if synthetic is not True:
            raise ProvenanceError(
                "non-synthetic provenance issuers are disabled: no "
                "independent authenticated collector exists")
        self.synthetic = True
        self._host = Channel("host", _TOKEN, synthetic=True)
        self._guest = Channel("guest", _TOKEN, synthetic=True)

    def host_channel(self) -> Channel:
        return self._host

    def guest_channel(self) -> Channel:
        return self._guest

    def channel_for(self, kind: str) -> Channel:
        if kind == "host":
            return self._host
        if kind == "guest":
            return self._guest
        raise ProvenanceError(f"no channel for kind {kind!r}")

    def authentic(self, kind: str, channel: Optional[object]) -> bool:
        """True only when ``channel`` is the issuer's object for ``kind``."""
        if kind not in KINDS:
            return False
        expected = self._host if kind == "host" else self._guest
        return channel is expected
