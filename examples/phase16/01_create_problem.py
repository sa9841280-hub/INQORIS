"""Example 1: create a problem (project) through the SDK.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/01_create_problem.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402


def main() -> None:
    with demo_server() as env:
        client = env.connect()
        project = client.create_project(
            "Cache latency study",
            "Decide whether the cache lowers p95 latency under load.")
        print("created project:", project.id)
        print("name:", project.name)
        print("visibility:", project.visibility)
        fetched = client.get_project(project.id)
        print("read back:", fetched.id == project.id)
        page = client.list_projects(limit=10)
        print("projects visible to this user:", len(page.items),
              "total:", page.total)


if __name__ == "__main__":
    main()
