"""Phase 16 extension contract, manifest validation and tenant-scoped registry.

Three rules shape this module:

* A manifest is data, never code. Registering an extension stores its
  declaration. Nothing is imported, executed or called at registration time.
* A capability is a promise with a fixed permission budget. An extension can
  claim only the permissions that its declared capabilities allow. An
  undeclared capability, an unknown permission or an extra manifest key is
  rejected.
* Every registry row belongs to one organization. A caller from another
  organization gets ``not_found`` and cannot tell whether the extension exists.

The registry is not a marketplace and it is not a remote execution platform.
ADR-016 records the scope and the security model.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    SignatureError,
    ValidationError,
)
from .extension_schema import ensure_extension_schema, extension_schema_version
from .security import clean_text
from . import extension_signatures

MANIFEST_VERSION = "1"
MAX_MANIFEST_BYTES = 16 * 1024
MAX_CONFIG_BYTES = 64 * 1024
MAX_METADATA_BYTES = 4 * 1024
MAX_DESCRIPTION_CHARS = 500
MAX_CAPABILITIES = 8
MAX_CONFIG_PROPERTIES = 40

NAME_RE = re.compile(r"^[a-z][a-z0-9]*(?:[-_.][a-z0-9]+)*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
MODULE_RE = re.compile(r"^[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*$")

KINDS: Tuple[str, ...] = ("in_process", "external")

# capability -> permissions that the capability may grant
CAPABILITY_PERMISSIONS: Dict[str, Tuple[str, ...]] = {
    "domain_module": ("read_context",),
    "workflow_step": ("read_context", "create_findings"),
    "agent_adapter": ("read_evidence", "read_context", "create_findings"),
    "evidence_processor": ("read_evidence",),
    "external_service": ("read_context",),
}

ALLOWED_EXTENSION_PERMISSIONS: Tuple[str, ...] = tuple(sorted(
    {permission for permissions in CAPABILITY_PERMISSIONS.values()
     for permission in permissions}
))

MANIFEST_KEYS: Tuple[str, ...] = (
    "manifest_version", "name", "version", "kind", "description",
    "capabilities", "permissions", "config", "config_schema", "integration",
    "metadata", "signature",
)

CONFIG_TYPES: Tuple[str, ...] = (
    "string", "integer", "number", "boolean", "object", "array",
)

_STATUSES: Tuple[str, ...] = ("registered", "active", "inactive")

_TYPE_CHECKS = {
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float))
    and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
}


def canonical_manifest(manifest: Any) -> str:
    try:
        return json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                          allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "extension manifest must be finite JSON data") from exc


def _string_list(value: Any, field: str) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError(field + " must be a list of strings")
    cleaned: List[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValidationError(field + " must be strings")
        text = item.strip()
        if not text:
            raise ValidationError(field + " must not contain empty entries")
        if len(text) > 64:
            raise ValidationError(field + " entries must be 64 characters or less")
        if text in cleaned:
            raise ValidationError(field + " must not contain duplicates")
        cleaned.append(text)
    return cleaned


def _validate_config_schema(schema: Any) -> Dict[str, Dict[str, Any]]:
    if schema is None:
        return {}
    if not isinstance(schema, dict):
        raise ValidationError("config_schema must be a JSON object")
    if len(schema) > MAX_CONFIG_PROPERTIES:
        raise ValidationError("config_schema has too many properties")
    cleaned: Dict[str, Dict[str, Any]] = {}
    for key, spec in schema.items():
        if not isinstance(key, str) or not NAME_RE.match(key):
            raise ValidationError("config_schema property name is invalid: "
                                  + str(key)[:40])
        if not isinstance(spec, dict):
            raise ValidationError("config_schema property %s must be an object"
                                  % key)
        unknown = set(spec) - {"type", "required", "description"}
        if unknown:
            raise ValidationError("config_schema property %s has unknown keys: %s"
                                  % (key, ", ".join(sorted(unknown))))
        spec_type = spec.get("type")
        if spec_type not in CONFIG_TYPES:
            raise ValidationError(
                "config_schema property %s needs a supported type: %s"
                % (key, ", ".join(CONFIG_TYPES)))
        required = spec.get("required", False)
        if not isinstance(required, bool):
            raise ValidationError(
                "config_schema property %s 'required' must be a boolean" % key)
        entry: Dict[str, Any] = {"type": spec_type, "required": required}
        if "description" in spec:
            entry["description"] = clean_text(
                spec["description"], "description", max_length=200,
                allow_empty=True)
        cleaned[key] = entry
    return cleaned


def _validate_config(config: Any,
                     schema: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ValidationError("config must be a JSON object")
    unknown = sorted(set(config) - set(schema))
    if unknown:
        raise ValidationError("config has undeclared keys: "
                              + ", ".join(unknown[:10]))
    for key, spec in schema.items():
        if spec["required"] and key not in config:
            raise ValidationError("config is missing required key: " + key)
        if key in config:
            value = config[key]
            check = _TYPE_CHECKS[spec["type"]]
            if not check(value):
                raise ValidationError(
                    "config key %s must be of type %s" % (key, spec["type"]))
    encoded = canonical_manifest(config)
    if len(encoded.encode("utf-8")) > MAX_CONFIG_BYTES:
        raise ValidationError("config is too large")
    return json.loads(encoded)


def _validate_integration(kind: str, integration: Any) -> Dict[str, Any]:
    if integration is None:
        integration = {}
    if not isinstance(integration, dict):
        raise ValidationError("integration must be a JSON object")
    if kind == "in_process":
        allowed = {"module", "factory", "adapter_id"}
    else:
        allowed = {"base_url", "adapter_id"}
    unknown = sorted(set(integration) - allowed)
    if unknown:
        raise ValidationError("integration has keys that kind %s does not "
                              "allow: %s" % (kind, ", ".join(unknown)))
    cleaned: Dict[str, Any] = {}
    if kind == "in_process":
        module = integration.get("module")
        factory = integration.get("factory")
        if not isinstance(module, str) or not MODULE_RE.match(module.strip()):
            raise ValidationError(
                "in_process integration needs a valid module name")
        if not isinstance(factory, str) or not NAME_RE.match(factory.strip()):
            raise ValidationError(
                "in_process integration needs a valid factory name")
        cleaned["module"] = module.strip()
        cleaned["factory"] = factory.strip()
    else:
        base_url = integration.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValidationError("external integration needs a base_url")
        base_url = base_url.strip()
        loopback = re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?(/.*)?$",
                            base_url)
        if not base_url.startswith("https://") and loopback is None:
            raise ValidationError(
                "external integration base_url must use https, or http on "
                "loopback for local development")
        if len(base_url) > 500:
            raise ValidationError("external integration base_url is too long")
        cleaned["base_url"] = base_url
    adapter_id = integration.get("adapter_id")
    if adapter_id is not None:
        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise ValidationError("integration adapter_id must be a string")
        cleaned["adapter_id"] = adapter_id.strip()
    return cleaned


def validate_manifest(manifest: Any) -> Dict[str, Any]:
    """Validate one extension manifest and return its normalised form.

    No code is imported and no module is executed here. The result is data
    that the registry can store and that a caller can inspect.
    """
    if not isinstance(manifest, dict):
        raise ValidationError("extension manifest must be a JSON object")
    encoded = canonical_manifest(manifest)
    if len(encoded.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise ValidationError("extension manifest is too large")
    unknown = sorted(set(manifest) - set(MANIFEST_KEYS))
    if unknown:
        raise ValidationError("extension manifest has unknown keys: "
                              + ", ".join(unknown[:10]))
    manifest_version = manifest.get("manifest_version")
    if str(manifest_version) != MANIFEST_VERSION:
        raise ValidationError(
            "manifest_version must be \"%s\"" % MANIFEST_VERSION)
    name = manifest.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name.strip()):
        raise ValidationError(
            "name must be lowercase letters, digits and single separators")
    name = name.strip()
    if len(name) > 64:
        raise ValidationError("name must be 64 characters or less")
    version = manifest.get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version.strip()):
        raise ValidationError("version must be a MAJOR.MINOR.PATCH string")
    version = version.strip()
    kind = manifest.get("kind")
    if kind not in KINDS:
        raise ValidationError("kind must be one of: " + ", ".join(KINDS))
    description = manifest.get("description", "")
    if description is None:
        description = ""
    description = clean_text(description, "description",
                             max_length=MAX_DESCRIPTION_CHARS,
                             allow_empty=True)
    capabilities = _string_list(manifest.get("capabilities"), "capabilities")
    if not capabilities:
        raise ValidationError("an extension must declare at least one capability")
    if len(capabilities) > MAX_CAPABILITIES:
        raise ValidationError("too many capabilities")
    undeclared = [item for item in capabilities
                  if item not in CAPABILITY_PERMISSIONS]
    if undeclared:
        raise ValidationError("undeclared capability: " + ", ".join(undeclared))
    budget = set()
    for capability in capabilities:
        budget.update(CAPABILITY_PERMISSIONS[capability])
    permissions = _string_list(manifest.get("permissions"), "permissions")
    rejected = [item for item in permissions
                if item not in ALLOWED_EXTENSION_PERMISSIONS
                or item not in budget]
    if rejected:
        raise ValidationError(
            "declared capabilities do not grant these permissions: "
            + ", ".join(rejected))
    config_schema = _validate_config_schema(manifest.get("config_schema"))
    config = _validate_config(manifest.get("config"), config_schema)
    integration = _validate_integration(kind, manifest.get("integration"))
    metadata = manifest.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise ValidationError("metadata must be a JSON object")
    if len(canonical_manifest(metadata).encode("utf-8")) > MAX_METADATA_BYTES:
        raise ValidationError("metadata is too large")
    signature = manifest.get("signature")
    if signature is not None:
        try:
            extension_signatures._clean_signature(signature)
        except Exception as exc:  # noqa: BLE001
            raise ValidationError("invalid manifest signature: " + str(exc))
    normalised = {
        "manifest_version": MANIFEST_VERSION,
        "name": name,
        "version": version,
        "kind": kind,
        "description": description,
        "capabilities": sorted(capabilities),
        "permissions": sorted(permissions),
        "config": config,
        "config_schema": config_schema,
        "integration": integration,
        "metadata": metadata,
        "signature": signature,
    }
    return normalised


def manifest_digest(manifest: Dict[str, Any]) -> str:
    encoded = canonical_manifest(manifest)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _execution_disclosure(kind: str) -> Dict[str, Any]:
    return {
        "kind": kind,
        "code_execution": "not_performed",
        "reason": ("Registration stores the manifest only. INQORIS imports no "
                   "extension module and calls no extension code in this "
                   "phase."),
    }


class ExtensionMixin:
    """Tenant-scoped extension registry with manifest validation."""

    # ------------------------------------------------------------------
    # Serializers
    # ------------------------------------------------------------------
    def extension_schema_version(self) -> int:
        return extension_schema_version(self.db)

    @staticmethod
    def _json_value(text: Any, default: Any) -> Any:
        try:
            return json.loads(text) if text else default
        except (TypeError, ValueError):
            return default

    def _extension_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "organization_id": row["org_id"],
            "name": row["name"],
            "version": row["version"],
            "manifest_version": row["manifest_version"],
            "kind": row["kind"],
            "trust_level": row["trust_level"],
            "description": row["description"],
            "capabilities": self._json_value(row["capabilities_json"], []),
            "permissions": self._json_value(row["permissions_json"], []),
            "config": self._json_value(row["config_json"], {}),
            "config_schema": self._json_value(row["config_schema_json"], {}),
            "integration": self._json_value(row["integration_json"], {}),
            "manifest": self._json_value(row["manifest_json"], {}),
            "manifest_digest": row["manifest_digest"],
            "trust_state": (row["trust_state"] if "trust_state" in row.keys()
                           else "unsigned"),
            "signer_key_id": (row["signer_key_id"] if "signer_key_id" in row.keys()
                             else None),
            "status": row["status"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "activated_at": row["activated_at"],
            "deactivated_at": row["deactivated_at"],
            "execution": _execution_disclosure(row["kind"]),
        }

    def _extension_row(self, conn: Any, extension_id: str) -> Any:
        if not isinstance(extension_id, str) or not extension_id:
            raise ValidationError("extension_id is required")
        return conn.execute("SELECT * FROM extensions WHERE id = ?",
                            (extension_id,)).fetchone()

    def _require_extension(self, conn: Any, actor_id: Optional[str],
                           extension_id: str,
                           minimum: str) -> Tuple[Any, Any]:
        row = self._extension_row(conn, extension_id)
        if row is None:
            raise NotFoundError("extension not found")
        try:
            org = self._require_org_role(conn, row["org_id"], actor_id, minimum)
        except PlatformError:
            # Do not reveal that an extension exists in another tenant.
            raise NotFoundError("extension not found")
        return row, org

    # ------------------------------------------------------------------
    # Registry operations
    # ------------------------------------------------------------------
    def register_extension(self, actor_id: Optional[str],
                           org_reference: str,
                           manifest: Any,
                           trusted_keys: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        normalised = validate_manifest(manifest)
        # Signature verification (fail-closed in production).
        if trusted_keys is None:
            # Merge DB-backed trusted signers with env-provided keys.
            try:
                trusted_keys = self._trusted_keys_map()
            except Exception:  # noqa: BLE001
                trusted_keys = extension_signatures.trusted_keys_from_env()
        ok, trust_state, reason = extension_signatures.verify_manifest_signature(
            manifest, trusted_keys)
        signer_key_id = None
        if normalised.get("signature"):
            signer_key_id = normalised["signature"].get("key_id")
        if extension_signatures.require_signed() or extension_signatures.is_production_mode():
            if trust_state != "signed-trusted":
                raise SignatureError(
                    "extension manifest must be signed by a trusted signer in "
                    "production: " + reason)
        adapter_id = normalised["integration"].get("adapter_id")
        if adapter_id is not None:
            if "agent_adapter" not in normalised["capabilities"]:
                raise ValidationError(
                    "integration.adapter_id requires the agent_adapter "
                    "capability")
            from .agent_adapters import get_agent_adapter
            adapter = get_agent_adapter(adapter_id)
            if not adapter.available():
                raise ValidationError(
                    "adapter %s is not available; an extension cannot claim an "
                    "unavailable adapter" % adapter_id)
        ensure_extension_schema(self.db)
        digest = manifest_digest(normalised)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            org = self._require_org_role(conn, org_reference, actor["id"],
                                         "admin")
            existing = conn.execute(
                "SELECT id FROM extensions WHERE org_id = ? AND name = ? "
                "AND version = ?",
                (org["id"], normalised["name"], normalised["version"]),
            ).fetchone()
            if existing is not None:
                raise ConflictError(
                    "this extension name and version is already registered")
            extension_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO extensions (id, org_id, name, version, "
                "manifest_version, kind, trust_level, description, "
                "capabilities_json, permissions_json, config_json, "
                "config_schema_json, integration_json, manifest_json, "
                "manifest_digest, status, created_by, created_at, updated_at, "
                "activated_at, deactivated_at, trust_state, signer_key_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "'registered', ?, ?, ?, NULL, NULL, ?, ?)",
                (
                    extension_id, org["id"], normalised["name"],
                    normalised["version"], normalised["manifest_version"],
                    normalised["kind"],
                    "in_process_declared" if normalised["kind"] == "in_process"
                    else "external_declared",
                    normalised["description"],
                    json.dumps(normalised["capabilities"], sort_keys=True),
                    json.dumps(normalised["permissions"], sort_keys=True),
                    json.dumps(normalised["config"], sort_keys=True),
                    json.dumps(normalised["config_schema"], sort_keys=True),
                    json.dumps(normalised["integration"], sort_keys=True),
                    json.dumps(normalised, sort_keys=True),
                    digest, actor["id"], now, now,
                    trust_state, signer_key_id,
                ),
            )
            self._activity(
                conn, actor["id"], "extension.registered",
                org_id=org["id"], target_type="extension",
                target_id=extension_id,
                summary="registered extension " + normalised["name"],
                metadata={"version": normalised["version"],
                          "kind": normalised["kind"],
                          "capabilities": normalised["capabilities"],
                          "permissions": normalised["permissions"],
                          "manifest_digest": digest},
            )
            row = self._extension_row(conn, extension_id)
            return {"extension": self._extension_dict(row),
                    "executed": False}

    def list_extensions(self, actor_id: Optional[str], org_reference: str,
                        capability: Optional[str] = None,
                        status: Optional[str] = None) -> Dict[str, Any]:
        if capability is not None and capability not in CAPABILITY_PERMISSIONS:
            raise ValidationError("unknown capability filter")
        if status is not None and status not in _STATUSES:
            raise ValidationError("status must be one of: "
                                  + ", ".join(_STATUSES))
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id,
                                         "viewer")
            clauses = ["org_id = ?"]
            params: List[Any] = [org["id"]]
            if status:
                clauses.append("status = ?")
                params.append(status)
            rows = conn.execute(
                "SELECT * FROM extensions WHERE " + " AND ".join(clauses)
                + " ORDER BY name, version", params,
            ).fetchall()
            items = [self._extension_dict(row) for row in rows]
        if capability:
            items = [item for item in items
                     if capability in item["capabilities"]]
        return {"extensions": items, "count": len(items)}

    def get_extension(self, actor_id: Optional[str],
                      extension_id: str) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            row, _org = self._require_extension(conn, actor_id, extension_id,
                                               "viewer")
            return {"extension": self._extension_dict(row)}

    def set_extension_status(self, actor_id: Optional[str],
                             extension_id: str, status: str) -> Dict[str, Any]:
        if status not in _STATUSES:
            raise ValidationError("status must be one of: "
                                  + ", ".join(_STATUSES))
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            row, org = self._require_extension(conn, actor_id, extension_id,
                                              "admin")
            # Activation records state only. It never imports the declared
            # module and never calls extension code.
            if row["status"] == status:
                return {"extension": self._extension_dict(row),
                        "changed": False}
            now = self.now_iso()
            conn.execute(
                "UPDATE extensions SET status = ?, updated_at = ?, "
                "activated_at = ?, deactivated_at = ? WHERE id = ?",
                (status, now,
                 now if status == "active" else row["activated_at"],
                 now if status == "inactive" else row["deactivated_at"],
                 row["id"]),
            )
            self._activity(
                conn, actor_id,
                "extension.activated" if status == "active"
                else "extension.deactivated",
                org_id=org["id"], target_type="extension",
                target_id=row["id"],
                summary="set extension status to " + status,
                metadata={"name": row["name"], "version": row["version"]},
            )
            return {"extension": self._extension_dict(
                self._extension_row(conn, row["id"])), "changed": True}

    def activate_extension(self, actor_id: Optional[str],
                           extension_id: str) -> Dict[str, Any]:
        return self.set_extension_status(actor_id, extension_id, "active")

    def deactivate_extension(self, actor_id: Optional[str],
                             extension_id: str) -> Dict[str, Any]:
        return self.set_extension_status(actor_id, extension_id, "inactive")

    # ------------------------------------------------------------------
    # Enforcement point for future callers
    # ------------------------------------------------------------------
    def authorize_extension_operation(self, actor_id: Optional[str],
                                      extension_id: str, capability: str,
                                      permission: str) -> Dict[str, Any]:
        """Allow a capability and permission only if the manifest declared them.

        This is the boundary that any future extension invoker must call. It
        checks tenant membership, declared capability, declared permission and
        active status. It returns a decision record and never executes code.
        """
        if capability not in CAPABILITY_PERMISSIONS:
            raise ValidationError("undeclared capability: " + str(capability))
        if permission not in ALLOWED_EXTENSION_PERMISSIONS:
            raise ValidationError("unsupported permission: " + str(permission))
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            row, org = self._require_extension(conn, actor_id, extension_id,
                                              "viewer")
            capabilities = self._json_value(row["capabilities_json"], [])
            permissions = self._json_value(row["permissions_json"], [])
            if capability not in capabilities:
                raise ForbiddenError(
                    "extension did not declare capability " + capability)
            if permission not in permissions:
                raise ForbiddenError(
                    "extension did not declare permission " + permission)
            if row["status"] != "active":
                raise ConflictError(
                    "extension is not active; its status is " + row["status"])
            self._activity(
                conn, actor_id, "extension.authorized",
                org_id=org["id"], target_type="extension",
                target_id=row["id"],
                summary="authorized %s:%s" % (capability, permission),
                metadata={"capability": capability,
                          "permission": permission},
            )
            return {"allowed": True, "extension_id": row["id"],
                    "organization_id": org["id"], "capability": capability,
                    "permission": permission,
                    "kind": row["kind"],
                    "code_execution": "not_performed"}
