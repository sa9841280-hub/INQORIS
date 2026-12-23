# INQORIS API versioning policy

This policy covers the public HTTP surface at `/api/v1` and the Python SDK that
uses it.

## Current version

- Public version: `v1`, prefix `/api/v1`.
- Legacy version: none, prefix `/api`. It stays served.
- Response header: `X-Inqoris-API-Version: v1`.
- Version document: `GET /api/v1/version`.
- Specification: `GET /api/v1/openapi.json` (OpenAPI 3.0.3, generated).

## What counts as compatible

A change is compatible and needs no new version when:

- A route is added.
- An optional request field is added and the old field keeps working.
- A response field is added.
- An error message or an error `details` entry changes.
- A status code gains a more specific code from the existing catalogue, without
  changing the HTTP status.

## What counts as breaking

A change is breaking and needs `v2` when:

- A route is removed or its path changes inside the version prefix.
- A required request field is added.
- A response field is removed, renamed or changes type.
- An HTTP status for an existing success or error case changes.
- An authentication requirement is added to a route that did not have one.

## Deprecation

1. Mark the route in the generated OpenAPI document with `deprecated: true`.
2. Keep it served for at least one minor release of the platform.
3. Remove it only in a new major version prefix. The legacy `/api` prefix is not
   a deprecation channel; it is the backward compatibility surface and stays.

No route is deprecated in this build.

## Adding a version

1. Add the version to `public_api.SUPPORTED_VERSIONS`.
2. Add explicit handlers or rewrite rules for the routes that change.
3. Regenerate and review the OpenAPI document for the new version.
4. Keep the previous version in `SUPPORTED_VERSIONS` until its removal is
   approved.
5. Update the SDK default only after the new version is served and tested.

## SDK alignment

- The SDK sends `/api/<api_version>/...`. The default is `v1`.
- The SDK does not fall back to another version. A caller that needs an older
  version sets it explicitly.
- The SDK adds no field and removes none. A typed model exposes named fields and
  keeps the whole reply in `raw`.

## Verification

`tests/test_phase16_public_api.py` checks that every route in the router has a
versioned path, that the versioned and legacy surfaces return the same status
and body for every route, that an unknown version is rejected explicitly, and
that the OpenAPI document lists exactly the served routes.
