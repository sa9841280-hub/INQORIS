"""Example 2: execute a registered evidence_processor extension."""

from __future__ import annotations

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

        manifest = {
            "manifest_version": "1",
            "name": "demo.evidence",
            "version": "1.0.0",
            "kind": "external",
            "description": "Processes supplied evidence.",
            "capabilities": ["evidence_processor"],
            "permissions": ["read_evidence"],
            "config_schema": {},
            "config": {},
            "integration": {"base_url": "https://example.test"},
            "metadata": {"publisher": "demo"},
        }
        ext = client.register_extension(org_slug, manifest)
        client.activate_extension(ext.id)
        result = client.execute_extension(
            ext.id, "evidence_processor", "read_evidence",
            inputs={"evidence": [{"id": "ev-1"}, {"id": "ev-2"}]})
        print("status:", result["status"])
        print("findings:", len(result.get("findings", [])))
        for finding in result.get("findings", []):
            print(" -", finding["summary"], "| authority:", finding["authority"],
                  "| verified:", finding["verified"])
        assert result["status"] == "success"
        assert len(result["findings"]) == 2
        assert all(f["verified"] is False for f in result["findings"])
        assert all(f["authority"] == "generated" for f in result["findings"])
    print("example 2 passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
