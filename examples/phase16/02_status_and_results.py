"""Example 2: read the status and the results of an investigation.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/02_status_and_results.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402


def main() -> None:
    with demo_server() as env:
        client = env.connect()
        project = client.create_project("Status example")
        investigation = client.create_investigation(project.id, seed=0)
        print("investigation:", investigation.id)
        print("status:", investigation.status)
        print("validation_status:", investigation.validation_status)
        print("artifact:", investigation.artifact_id)

        detail = client.get_investigation(investigation.id)
        print("recorded domain:", detail.domain)
        print("result keys:", sorted(detail.raw.get("result", {}).keys()))

        bundle = client.list_evidence(investigation.id)
        print("evidence sections:", sorted(bundle.evidence.keys()))
        print("best candidate:",
              json.dumps(bundle.final.get("best", {}), sort_keys=True))


if __name__ == "__main__":
    main()
