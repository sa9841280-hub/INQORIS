"""Example 4: register and use a custom agent adapter.

The adapter is a subclass of the deterministic specialist adapter. It keeps the
same contract, declares its own identity and stays deterministic. A registered
agent that uses it is selected ahead of the built-in agent for the same role,
and the run reports the custom provider name.

Run from the repository root::

    PYTHONPATH=src python examples/phase16/04_custom_agent_adapter.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server  # noqa: E402

from chaosmind.collab.agent_adapters import (  # noqa: E402
    DeterministicSpecialistAdapter,
    register_agent_adapter,
)


class TeamResearcherAdapter(DeterministicSpecialistAdapter):
    """A team adapter. Same contract, own identity, still deterministic."""

    adapter_id = "acme_team_researcher"
    adapter_version = "1.0.0"
    provider = "acme-internal-deterministic"
    deterministic = True


def main() -> None:
    register_agent_adapter(TeamResearcherAdapter(), replace=True)
    with demo_server() as env:
        client = env.connect()
        agent = client.register_agent(
            "acme-researcher", "researcher",
            adapter_id="acme_team_researcher",
            description="Team researcher adapter registered by a developer.")
        print("registered agent:", agent.name, "provider:", agent.provider)

        project = client.create_project("Custom adapter example")
        run = client.create_orchestration(
            project.id,
            "Check whether the recorded evidence supports the cache claim.",
            claims=[{"id": "claim-1",
                     "statement": "The cache lowers latency.",
                     "evidence": [{"id": "ev-1",
                                   "summary": "benchmark shows lower latency",
                                   "direction": "supports"}]}],
            seed=0)
        finished = client.run_orchestration(run.id)
        result = client.get_orchestration_result(run.id)
        print("run status:", finished.status)
        print("provider note:", result["result"].get("provider_note"))
        assert "acme-internal-deterministic" in result["result"].get(
            "provider_note", ""), "the custom adapter was not used"


if __name__ == "__main__":
    main()
