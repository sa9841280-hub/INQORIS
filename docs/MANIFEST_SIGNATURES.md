# INQORIS manifest signatures

Manifests can carry an HMAC-SHA256 signature over their canonical JSON
representation.

## Algorithm

HMAC-SHA256 (RFC 2104). Trusted signer keys are stored in the database or
provided via `INQORIS_EXTENSION_TRUSTED_KEYS` (JSON object).

## Trust states

- `unsigned`: no signature present.
- `signed-trusted`: signature verifies against a trusted signer.
- `signed-untrusted`: signer not in the trusted set.
- `invalid`: malformed or non-matching signature.

## Production policy

Set `INQORIS_REQUIRE_SIGNED_EXTENSIONS=1` or `INQORIS_ENV=production` to
require signed, trusted manifests for registration and execution (fail-closed).

## Signing

```python
from chaosmind.collab.extension_signatures import sign_manifest
signed = sign_manifest(manifest, secret="...", key_id="k1")
```

A valid signature establishes provenance only. It does not make an extension
safe to run.
PYEOF
echo done