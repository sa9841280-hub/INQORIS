"""Example 1: execute a registered external_service extension.

Starts a loopback INQORIS server and a loopback echo service, registers an
external_service extension pointing at it, activates it, executes it through the
supervisor and prints the result.
"""

from __future__ import annotations

import http.server
import json
import os
import tempfile
import threading
import time

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _support import demo_server


def main() -> int:
    with demo_server() as (base_url, service):
        from inqoris.sdk import InqorisClient

        client = InqorisClient(base_url)
        client.register("demouser", "demouser@example.com", "password123")
        user_id = client.me()["user"]["id"]
        org = service.create_organization(user_id, "Demo Labs")
        org_slug = org["slug"]

        # Loopback echo service.
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"service":"echo","ok":true}')
            def log_message(self, *args):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.3)
        port = httpd.server_address[1]

        manifest = {
            "manifest_version": "1",
            "name": "demo.latency",
            "version": "1.0.0",
            "kind": "external",
            "description": "Reads a loopback echo service.",
            "capabilities": ["external_service"],
            "permissions": ["read_context"],
            "config_schema": {
                "endpoint": {"type": "string", "required": True},
                "timeout_ms": {"type": "integer"},
            },
            "config": {
                "endpoint": "http://127.0.0.1:%d/" % port,
                "timeout_ms": 5000,
            },
            "integration": {"base_url": "http://127.0.0.1:%d" % port},
            "metadata": {"publisher": "demo"},
        }
        ext = client.register_extension(org_slug, manifest)
        client.activate_extension(ext.id)
        result = client.execute_extension(
            ext.id, "external_service", "read_context",
            inputs={"method": "GET"})
        print("status:", result["status"])
        print("result:", json.dumps(result.get("result"), indent=2))
        assert result["status"] == "success"
        assert result["result"]["body"]["ok"] is True
        httpd.shutdown()
    print("example 1 passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
