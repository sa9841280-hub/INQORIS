"""Two-process HTTP E2E for federated discovery."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

from chaosmind.collab.federation_transport import FederationTransport
from chaosmind.collab.federation_transport_client import FederationTransportClient
from chaosmind.collab.federation_transport_server import start_transport_server
from chaosmind.collab.service import PlatformService

PORT_A = 18765
PORT_B = 18766


def wait_for_port(port: int, timeout: float = 3.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"port {port} not ready")


def create_service(directory: str, mode: str):
    db_path = os.path.join(directory, f"{mode}.db")
    storage_dir = os.path.join(directory, f"{mode}_uploads")
    svc = PlatformService(db_path=db_path, storage_dir=storage_dir)
    reg = svc.register("user", f"{mode}@example.com", "password123")
    actor_id = reg["user"]["id"]
    identity = svc.get_federation_identity(actor_id)
    return svc, actor_id, identity


def child_main(mode: str, directory: str) -> None:
    svc, actor_id, identity = create_service(directory, mode)
    other_mode = "b" if mode == "a" else "a"
    other_port = PORT_B if mode == "a" else PORT_A
    identity_path = os.path.join(directory, f"{mode}.json")
    with open(identity_path, "w", encoding="utf-8") as stream:
        json.dump(identity, stream)
    other_identity_path = os.path.join(directory, f"{other_mode}.json")
    while not os.path.exists(other_identity_path):
        time.sleep(0.05)
    with open(other_identity_path, "r", encoding="utf-8") as stream:
        other_identity = json.load(stream)
    endpoint = f"http://127.0.0.1:{other_port}"
    peer = svc.register_federation_peer(
        actor_id,
        other_identity["installation_id"],
        other_identity["public_key"],
        endpoint=endpoint,
    )
    svc.approve_federation_peer(actor_id, peer["id"])
    if mode == "b":
        svc._discovery_items = [
            {"id": "i1", "title": "alpha", "summary": "s1", "tags": ["alpha"], "version": "1", "origin_installation": identity["installation_id"], "discoverable": True},
            {"id": "i2", "title": "beta", "summary": "s2", "tags": ["beta"], "version": "1", "origin_installation": identity["installation_id"], "discoverable": True},
        ]
    transport = FederationTransport(svc, allow_loopback=True)
    port = PORT_A if mode == "a" else PORT_B
    server = start_transport_server(transport, "127.0.0.1", port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    wait_for_port(port)
    wait_for_port(other_port)
    if mode == "a":
        client = FederationTransportClient(svc, allow_loopback=True)
        response = client.request(other_identity["installation_id"], "discover", {"query": "", "limit": 20})
        print(json.dumps(response["payload"]))
    server.shutdown()
    server.server_close()
    svc.close()


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] in ("a", "b"):
        child_main(sys.argv[1], sys.argv[2])
        return
    directory = tempfile.mkdtemp(prefix="chaosmind_10_7b_e2e_")
    processes = [
        subprocess.Popen([sys.executable, __file__, "a", directory]),
        subprocess.Popen([sys.executable, __file__, "b", directory]),
    ]
    for process in processes:
        if process.wait() != 0:
            raise SystemExit(f"child failed with exit code {process.returncode}")


if __name__ == "__main__":
    main()
