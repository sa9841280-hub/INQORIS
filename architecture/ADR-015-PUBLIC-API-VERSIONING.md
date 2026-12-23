# ADR-015: Public API versioning and generated OpenAPI

Status: accepted, implemented in Phase 16.
Supersedes: nothing.
Related: `src/chaosmind/collab/api.py`, `src/chaosmind/collab/public_api.py`.

## Context

The platform HTTP API grew from Phase 4 to Phase 15 under one unversioned
prefix, `/api`. It has 321 registered routes, one shared error envelope and a
route table that is the only complete description of what the server serves.

External developers need a stable surface. Changing the existing paths would
break the web application, the existing tests and any client that already
speaks `/api`.

## Decision

1. Keep `/api/...` exactly as it is. It stays the legacy surface and keeps its
   bodies, headers and status codes.
2. Add `/api/v1/...` as the public surface. A resolver rewrites
   `/api/v1/<rest>` to `/api/<rest>` before routing, so both surfaces reach the
   same handler with the same arguments. The response carries
   `X-Inqoris-API-Version: v1`.
3. Reject an unknown version (`/api/v2/...`) with HTTP 404 and the error code
   `unsupported_api_version`, listing the supported versions. A client must not
   be able to confuse an unknown version with a missing resource.
4. Generate the OpenAPI 3.0.3 document from the live route table at
   `GET /api/openapi.json` and `GET /api/v1/openapi.json`. The document lists
   every route, its auth mode and the shared error responses. It is generated,
   so it cannot describe a route that the build does not serve.
5. Keep the error envelope `{"error": {"code", "message", "details"}}` and
   publish the code and status catalogue in `public_api.ERROR_CATALOGUE`.

## Consequences

- A version bump is a new prefix and a new resolver branch, not a rewrite of
  321 routes. A future `v2` can map a subset of routes and keep the rest on the
  shared handlers.
- The versioned surface cannot drift from the legacy surface, because it is the
  same code path. A test compares the two surfaces across every route.
- The OpenAPI document is coarse: request bodies are described as objects,
  because the platform validates request fields inside the service layer, not
  in the router. A per-route schema would need a second declaration that could
  disagree with the code. The developer guide documents the fields that the
  service layer accepts for the operations the SDK uses.
- Three inherited routes had handler names with no service method behind them
  (`add_evidence`, `add_finding`, `list_findings`). They returned HTTP 500 with
  an `AttributeError` message. They now return 501 `not_implemented` with a
  reason. The set is listed in `public_api.UNIMPLEMENTED_OPERATIONS` and a test
  keeps it honest.

## Alternatives considered

- **Rewrite every route to `/api/v1`.** Rejected: it breaks the web application
  and the existing tests for no functional gain.
- **Hand-write an OpenAPI file.** Rejected: it duplicates 321 routes and would
  drift from the router.
- **Content negotiation with an `Accept-Version` header.** Rejected: a path
  prefix is visible in logs, proxies and error messages, and is easier to test.
