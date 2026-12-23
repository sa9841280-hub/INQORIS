# INQORIS developer getting started

This guide describes what this build does. Nothing here is a future promise.

## What you get

- A versioned HTTP API at `/api/v1`. The legacy `/api` prefix keeps working.
- A Python SDK in `src/inqoris/sdk`, standard library only.
- An extension registry that validates and stores manifests. It does not run
  extension code.
- Seven runnable examples in `examples/phase16`.

## Requirements

- Python 3.10 or newer.
- No third-party package. `pyproject.toml` declares no dependency.
- No provider credential. The platform makes no language-model call.

## Install

From the repository root:

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

If you do not want to install, run with `PYTHONPATH=src` instead.

## Start a server

```bash
inqoris serve --db /tmp/inqoris.db --storage /tmp/inqoris-uploads --port 8000
```

The legacy command name `chaosmind` runs the same program. The server listens
on `127.0.0.1:8000` by default. Check it:

```bash
curl -s http://127.0.0.1:8000/api/v1/version
```

## First calls with the SDK

```python
from inqoris.sdk import InqorisClient

client = InqorisClient("http://127.0.0.1:8000", timeout=10.0)
client.register("devuser", "devuser@example.com", "password123")

project = client.create_project("Cache latency study",
                                "Decide whether the cache lowers p95 latency.")
print(project.id, project.name)

investigation = client.create_investigation(project.id, domain="software_debugging",
                                            seed=0)
print(investigation.status, investigation.validation_status)

bundle = client.list_evidence(investigation.id)
print(bundle.provenance["source"], bundle.final.get("best"))
```

`register` and `login` store the session token on the client. Every later call
sends `Authorization: Bearer <token>`.

## Run the examples

Each example starts its own server on a loopback port with a temporary
database, so it needs no setup and leaves nothing behind:

```bash
PYTHONPATH=src python examples/phase16/01_create_problem.py
PYTHONPATH=src python examples/phase16/02_status_and_results.py
PYTHONPATH=src python examples/phase16/03_run_investigation.py
PYTHONPATH=src python examples/phase16/04_custom_agent_adapter.py
PYTHONPATH=src python examples/phase16/05_domain_extension.py
PYTHONPATH=src python examples/phase16/06_evidence_provenance.py
PYTHONPATH=src python examples/phase16/07_error_handling.py
```

## Where to read next

- `docs/PUBLIC_API_REFERENCE.md`: routes, auth, errors, pagination.
- `docs/SDK_GUIDE.md`: every SDK method, retries and testing.
- `docs/EXTENSION_DEVELOPMENT_GUIDE.md`: manifest fields and registration.
- `docs/EXTENSION_SECURITY_MODEL.md`: what an extension may and may not do.
- `architecture/ADR-015-PUBLIC-API-VERSIONING.md` and
  `architecture/ADR-016-EXTENSION-CONTRACT.md`: why the interfaces look like
  this.

## What this build does not do

- It does not run extension code. `extension.execution.code_execution` is
  `not_performed`.
- It does not call a language-model provider. `llm_interface` is registered and
  reports itself unavailable.
- It does not run arbitrary code in the sandbox without a Docker backend. The
  sandbox refuses to execute code when no backend is available.
