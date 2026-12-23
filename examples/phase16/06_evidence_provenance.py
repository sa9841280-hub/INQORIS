"""Example 6: retrieve evidence with its provenance record.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/06_evidence_provenance.py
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
        project = client.create_project("Provenance example")
        investigation = client.create_investigation(project.id, seed=0)
        bundle = client.list_evidence(investigation.id)
        provenance = bundle.provenance
        print("investigation:", bundle.investigation_id)
        print("source:", provenance["source"])
        print("execution id:", provenance["execution_id"])
        print("artifact:", provenance["artifact_id"])
        print("initiator:", provenance["initiator"]["username"])
        print("recorded at:", provenance["recorded_at"])
        print("run configuration:", json.dumps(provenance["config"],
                                               sort_keys=True))
        print("note:", provenance["note"])
        print("ranking entries:", len(bundle.evidence.get("ranking", [])))
        print("contradictions:", len(bundle.evidence.get("contradictions", [])))


if __name__ == "__main__":
    main()
