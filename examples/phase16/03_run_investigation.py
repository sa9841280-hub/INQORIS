"""Example 3: run a supported investigation operation and read its evidence.

The deterministic software-debugging domain is the operation this build
supports. It is a rule-based domain run, not a language-model investigation.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/03_run_investigation.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402


def main() -> None:
    with demo_server() as env:
        client = env.connect()
        project = client.create_project("Investigation example")
        first = client.create_investigation(project.id, seed=7)
        print("first:", first.id, first.status)
        print("validation:", first.validation_status)
        bundle = client.list_evidence(first.id)
        print("n_evaluated:", bundle.evidence.get("uncertainty", {}).get(
            "n_evaluated"))
        print("reference_agreement:", bundle.evidence.get(
            "uncertainty", {}).get("reference_agreement"))

        client.create_investigation(project.id, seed=8)
        page = client.list_investigations(project.id, limit=1)
        print("investigations on the first page:", len(page.items),
              "total:", page.total, "next_cursor:", page.next_cursor)
        if page.next_cursor is not None:
            next_page = client.list_investigations(
                project.id, limit=1, offset=int(page.next_cursor))
            print("second page:", [item.id for item in next_page.items])


if __name__ == "__main__":
    main()
