"""Example 5: register a simple domain extension and use its permission boundary.

Registration stores a validated manifest. INQORIS imports no extension module
and calls no extension code. ``authorize_extension_operation`` is the boundary
that a future invoker must pass: it checks tenant membership, the declared
capability, the declared permission and the active status.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/05_domain_extension.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402

# The example calls the service boundary directly, so it catches the
# platform error class. A remote caller sees the same code in the HTTP error
# envelope, which the SDK raises as inqoris.sdk.ForbiddenError.
from chaosmind.collab.errors import ForbiddenError  # noqa: E402

MANIFEST = {
    "manifest_version": "1",
    "name": "demo.domain-note",
    "version": "0.1.0",
    "kind": "in_process",
    "description": "A declaration-only domain module for the demo.",
    "capabilities": ["domain_module"],
    "permissions": ["read_context"],
    "integration": {"module": "demo_domain_note", "factory": "build"},
}


def main() -> None:
    with demo_server() as env:
        client = env.connect()
        extension = client.register_extension(env.org_slug, MANIFEST)
        print("registered:", extension.name, extension.version)
        print("capabilities:", extension.capabilities)
        print("permissions:", extension.permissions)
        print("code execution:", extension.execution["code_execution"])

        active = client.activate_extension(extension.id)
        print("status:", active.status)

        allowed = env.service.authorize_extension_operation(
            env.user_id, extension.id, "domain_module", "read_context")
        print("authorized operation:", allowed["capability"],
              allowed["permission"], "allowed:", allowed["allowed"])

        try:
            env.service.authorize_extension_operation(
                env.user_id, extension.id, "agent_adapter", "read_context")
        except ForbiddenError as exc:
            print("undeclared capability refused:", exc.code)

        listed = client.list_extensions(env.org_slug, status="active")
        print("active extensions in the organization:", [item.name
                                                         for item in listed])


if __name__ == "__main__":
    main()
