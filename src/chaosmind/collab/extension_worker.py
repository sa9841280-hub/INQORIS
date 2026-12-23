"""Worker process for INQORIS extension execution.

This module is launched as a separate process by ExtensionSupervisor. It reads
one JSON request from stdin, performs the authorized work, and writes one JSON
response to stdout. It has no database handle and no access to the host
application's internals beyond the explicitly provided inputs.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


PROTOCOL_VERSION = "1"
ALLOWED_METHODS = ("GET", "POST")
MAX_RESPONSE_BYTES = 262144


def _read_request() -> dict:
    data = sys.stdin.read()
    if not data.strip():
        raise ValueError("empty request")
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("request must be an object")
    return obj


def _write_response(response: dict) -> None:
    sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _is_allowed_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return True
    return False


def _external_service(req: dict) -> dict:
    ext = req.get("extension") or {}
    config = ext.get("config") or {}
    inputs = req.get("inputs") or {}
    limits = req.get("limits") or {}
    timeout = int(limits.get("timeout_seconds", 10))
    max_bytes = int(limits.get("max_output_bytes", MAX_RESPONSE_BYTES))

    endpoint = config.get("endpoint")
    if not isinstance(endpoint, str) or not endpoint.strip():
        # Fall back to integration base_url only if no endpoint configured.
        endpoint = (ext.get("integration") or {}).get("base_url")
    if not isinstance(endpoint, str) or not endpoint.strip():
        return {"status": "failure",
                "error": {"code": "invalid_config",
                          "message": "no endpoint configured"},
                "result": None, "metrics": {}}
    endpoint = endpoint.strip()
    if not _is_allowed_url(endpoint):
        return {"status": "failure",
                "error": {"code": "network_denied",
                          "message": "endpoint URL is not allowed"},
                "result": None, "metrics": {}}

    method = str(inputs.get("method", "GET")).upper()
    if method not in ALLOWED_METHODS:
        return {"status": "failure",
                "error": {"code": "invalid_input",
                          "message": "method not allowed"},
                "result": None, "metrics": {}}

    # Strict allowlist: only the configured endpoint is reachable. Inputs may
    # not override the URL.
    url = endpoint
    headers = {"Accept": "application/json, text/plain, */*"}
    raw_headers = inputs.get("headers") or {}
    if isinstance(raw_headers, dict):
        for key, value in raw_headers.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue
            low = key.lower()
            if low in ("authorization", "cookie", "proxy-authorization",
                       "x-api-key", "x-auth-token"):
                continue
            headers[key] = value
    if "Content-Type" not in headers and method == "POST":
        headers["Content-Type"] = "application/json"

    data = None
    if method == "POST":
        payload = inputs.get("payload")
        if payload is not None:
            try:
                data = json.dumps(payload).encode("utf-8")
            except (TypeError, ValueError):
                return {"status": "failure",
                        "error": {"code": "invalid_input",
                                  "message": "payload is not JSON-serializable"},
                        "result": None, "metrics": {}}
            if len(data) > 65536:
                return {"status": "failure",
                        "error": {"code": "invalid_input",
                                  "message": "payload too large"},
                        "result": None, "metrics": {}}

    started = time.time()
    try:
        request = urllib.request.Request(url, data=data, headers=headers,
                                       method=method)
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return {"status": "failure",
                        "error": {"code": "oversized_output",
                                  "message": "response exceeded size limit"},
                        "result": None, "metrics": {}}
            content_type = resp.headers.get("Content-Type", "")
            status_code = resp.getcode()
            text = raw.decode("utf-8", "replace")
            try:
                body = json.loads(text) if text.strip() else None
            except (ValueError, json.JSONDecodeError):
                body = text[:max_bytes]
            result = {
                "status_code": status_code,
                "content_type": content_type,
                "body": body,
                "url": url,
            }
    except urllib.error.HTTPError as exc:
        raw = exc.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raw = raw[:max_bytes]
        text = raw.decode("utf-8", "replace")
        try:
            body = json.loads(text) if text.strip() else None
        except (ValueError, json.JSONDecodeError):
            body = text[:max_bytes]
        result = {
            "status_code": exc.code,
            "content_type": exc.headers.get("Content-Type", ""),
            "body": body,
            "url": url,
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "failure",
                "error": {"code": "network_error",
                          "message": str(exc)},
                "result": None,
                "metrics": {"duration_ms": int((time.time() - started) * 1000)}}

    duration_ms = int((time.time() - started) * 1000)
    output_bytes = len(json.dumps(result).encode("utf-8"))
    return {"status": "success",
            "error": None,
            "result": result,
            "metrics": {"duration_ms": duration_ms,
                        "output_bytes": output_bytes}}


def _evidence_processor(req: dict) -> dict:
    ext = req.get("extension") or {}
    inputs = req.get("inputs") or {}
    limits = req.get("limits") or {}
    max_bytes = int(limits.get("max_output_bytes", MAX_RESPONSE_BYTES))

    evidence = inputs.get("evidence", [])
    if not isinstance(evidence, list):
        return {"status": "failure",
                "error": {"code": "invalid_input",
                          "message": "evidence must be a list"},
                "result": None, "metrics": {}}

    started = time.time()
    findings = []
    for item in evidence:
        if not isinstance(item, dict):
            continue
        eid = item.get("id") or item.get("evidence_id")
        findings.append({
            "finding_type": "extension_generated",
            "summary": "Extension %s processed evidence %s"
            % (ext.get("name", "extension"), eid),
            "evidence_ids": [str(eid)] if eid is not None else [],
            "confidence": 0.5,
        })
    # Preserve provenance: mark source extension + execution.
    for f in findings:
        f["source_extension"] = ext.get("name")
        f["source_version"] = ext.get("version")
    result = {"findings": findings,
              "processed_count": len(findings)}
    try:
        output_bytes = len(json.dumps(result).encode("utf-8"))
    except (TypeError, ValueError):
        output_bytes = 0
    if output_bytes > max_bytes:
        return {"status": "failure",
                "error": {"code": "oversized_output",
                          "message": "output exceeded size limit"},
                "result": None, "metrics": {}}
    duration_ms = int((time.time() - started) * 1000)
    return {"status": "success",
            "error": None,
            "result": result,
            "metrics": {"duration_ms": duration_ms,
                        "output_bytes": output_bytes}}


def main() -> int:
    try:
        req = _read_request()
    except Exception as exc:  # noqa: BLE001
        _write_response({"status": "failure",
                        "error": {"code": "invalid_request",
                                  "message": str(exc)},
                        "result": None, "metrics": {}})
        return 0
    execution_id = req.get("execution_id")
    capability = req.get("capability")
    protocol = req.get("protocol_version")
    if protocol != PROTOCOL_VERSION:
        _write_response({"status": "failure",
                        "error": {"code": "protocol_mismatch",
                                  "message": "unsupported protocol %r" % protocol},
                        "result": None, "metrics": {}})
        return 0
    if capability == "external_service":
        resp = _external_service(req)
    elif capability == "evidence_processor":
        resp = _evidence_processor(req)
    else:
        resp = {"status": "failure",
                "error": {"code": "unsupported_capability",
                          "message": "capability %r is not executable" % capability},
                "result": None, "metrics": {}}
    resp["execution_id"] = execution_id
    resp["protocol_version"] = PROTOCOL_VERSION
    _write_response(resp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
