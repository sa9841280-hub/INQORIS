# INQORIS Python SDK guide

The SDK is `src/inqoris/sdk`. It uses the Python standard library only, imports
no platform module and talks to a running INQORIS server over `/api/v1`.

## Install

```bash
pip install -e .          # installs the inqoris package
```

Without an install, put `src` on the path:

```bash
PYTHONPATH=src python your_script.py
```

## Create a client

```python
from inqoris.sdk import InqorisClient

client = InqorisClient(
    base_url="http://127.0.0.1:8000",
    token=None,            # optional, when you already have a session token
    timeout=30.0,          # seconds per request
    max_retries=2,         # retries for transport faults and retryable status
    retry_backoff=0.5,     # seconds, doubled on each retry
    api_version="v1",
    transport=None,        # replace HTTPTransport for tests
)
```

`InqorisClient` is a context manager. `close()` drops the token; the client
holds no open socket.

## Authentication

```python
client.register("devuser", "devuser@example.com", "password123")
# or
client.login("devuser", "password123")
print(client.me()["user"]["username"])
client.logout()
```

`register` and `login` store the returned token on the client and send it as a
bearer token on later calls. `health`, `version` and `openapi` never send a
token.

## Methods

| Method | Route | Returns |
| --- | --- | --- |
| `health()` | `GET /health` | `dict` |
| `version()` | `GET /version` | `dict` |
| `openapi()` | `GET /openapi.json` | `dict` |
| `register(username, email, password, display_name=None)` | `POST /auth/register` | `dict` |
| `login(identifier, password)` | `POST /auth/login` | `dict` |
| `logout()` | `POST /auth/logout` | `dict` |
| `me()` | `GET /auth/me` | `dict` |
| `create_project(name, description="", visibility="private", org=None, team_id=None)` | `POST /projects` | `Project` |
| `get_project(project)` | `GET /projects/{id}` | `Project` |
| `list_projects(limit=50, offset=0, scope="accessible", include_archived=False)` | `GET /projects` | `Page` |
| `iter_projects(page_size=50)` | paged list | `Iterator[Project]` |
| `create_investigation(project, domain="software_debugging", seed=0, title=None, adaptive=False)` | `POST /projects/{id}/investigations` | `Investigation` |
| `get_investigation(id)` | `GET /investigations/{id}` | `Investigation` |
| `list_investigations(project, limit=50, offset=0)` | `GET /investigations?project=` | `Page` |
| `list_evidence(id)` | `GET /investigations/{id}/evidence` | `EvidenceBundle` |
| `list_agent_adapters()` | `GET /agents/adapters` | `list[dict]` |
| `register_agent(name, role, adapter_id="deterministic_specialist", version="1.0.0", description=None, capabilities=None, task_types=None, permissions=None)` | `POST /agents` | `Agent` |
| `list_agents(role=None)` | `GET /agents` | `list[Agent]` |
| `create_orchestration(project, objective, claims=None, evidence=None, seed=0, domain=None)` | `POST /projects/{id}/orchestrations` | `Orchestration` |
| `run_orchestration(run_id, max_steps=None)` | `POST /orchestrations/{id}/run` | `Orchestration` |
| `get_orchestration_result(run_id)` | `GET /orchestrations/{id}/result` | `dict` |
| `orchestration_report(run_id)` | `GET /orchestrations/{id}/report` | `dict` |
| `register_extension(org, manifest)` | `POST /organizations/{org}/extensions` | `Extension` |
| `list_extensions(org, capability=None, status=None)` | `GET /organizations/{org}/extensions` | `list[Extension]` |
| `get_extension(id)` | `GET /extensions/{id}` | `Extension` |
| `activate_extension(id)` | `POST /extensions/{id}/activate` | `Extension` |
| `deactivate_extension(id)` | `POST /extensions/{id}/deactivate` | `Extension` |

`request(method, path, body=None, params=None, auth=True)` is available for a
route that the SDK does not wrap. It uses the same version prefix, headers,
retries and error mapping.

## Models

`Project`, `Investigation`, `EvidenceBundle`, `Orchestration`, `Agent`,
`Extension` and `Page` are dataclasses. Each has `from_dict`, named fields for
the common values and `raw` holding the reply exactly as it arrived. A field
that the server did not send is `None` or empty; the model never invents a
value.

## Pagination

`list_projects` and `list_investigations` return a `Page` with `items`,
`next_cursor` and `total`. `next_cursor` is the offset of the next page, or
`None` when the collection has no more pages for this query.

```python
page = client.list_projects(limit=20)
while page.next_cursor is not None:
    page = client.list_projects(limit=20, offset=int(page.next_cursor))
```

`iter_projects(page_size=...)` does that loop for you and stops on an empty
page.

## Errors

Every failure is an exception. None is turned into an empty result.

| Exception | When |
| --- | --- |
| `TransportError` | The request did not reach the server, or the reply was not JSON |
| `InqorisTimeout` | The request exceeded `timeout` |
| `ValidationError` | 400, 413 or 422 |
| `AuthenticationError` | 401 |
| `ForbiddenError` | 403 |
| `NotFoundError` | 404 |
| `ConflictError` | 409 |
| `RateLimitError` | 429 after the retry budget is spent |
| `ServerError` | 5xx other than 503 |
| `APIError` | Any other error reply |

Each `APIError` carries `status`, `code`, `message`, `details` and
`api_version`.

## Retries

- A transport fault or timeout is retried for `GET` and `DELETE` up to
  `max_retries`. A `POST` is not retried on a transport fault, because the
  request may have reached the server.
- 429 and 502 to 504 are retried for every method, because the server did not
  perform the work.
- Other 4xx replies are never retried.
- Backoff is `retry_backoff * 2 ** (attempt - 1)`, with no jitter.

## Testing with a local server

`tests/phase16_support.py` shows the pattern: build a `PlatformService` on a
temporary database, wrap it in `PlatformAPI`, serve it with
`ThreadingHTTPServer` and `PlatformRequestHandler` on port 0, and point the
client at `http://127.0.0.1:<port>`. `tests/test_phase16_sdk.py` runs the whole
SDK against that server.

For a network fault, pass a `transport` object with the same `request` method as
`HTTPTransport` that raises or returns a fixed `Response`. The SDK's own failure
tests do exactly that.

## Version pinning

The SDK sends `/api/<api_version>/...`. Pin `api_version="v1"` in your code.
When this build adds `v2`, the SDK constructor takes the new value and nothing
else changes.
