"""Example 7: handle authentication and permission errors from the SDK.

Every failure is an exception with a status, a code and a message. The SDK does
not turn a failure into an empty result.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/07_error_handling.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402

from inqoris.sdk import (  # noqa: E402
    AuthenticationError,
    InqorisClient,
    NotFoundError,
    ValidationError,
)


def main() -> None:
    with demo_server() as env:
        client = env.connect()

        anonymous = InqorisClient(env.base_url)
        try:
            anonymous.list_projects()
        except AuthenticationError as exc:
            print("no token ->", exc.status, exc.code)

        try:
            anonymous.login("demouser", "wrong-password")
        except AuthenticationError as exc:
            print("bad password ->", exc.status, exc.code)

        try:
            client.create_project("")
        except ValidationError as exc:
            print("empty name ->", exc.status, exc.code, exc.message)

        try:
            client.get_project("no-such-project")
        except NotFoundError as exc:
            print("missing project ->", exc.status, exc.code)


if __name__ == "__main__":
    main()
