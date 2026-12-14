"""Kleiner Fake der Home-Assistant-REST-API für Tests und lokale Entwicklung.

Start:  python tests/mock_ha.py 8123
Dann die App mit HA_URL=http://127.0.0.1:8123/api starten.
"""

from __future__ import annotations

import json
import os
import sys
import time
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BRING = "todo.sassi_und_lucas"
PICNIC = "todo.picnic_warenkorb"
UNKNOWN_PRODUCTS = {"heiße zitrone", "nougat bits"}


class FakeHA:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.bring = [
            {"summary": s, "uid": str(uuid.uuid4()), "status": "needs_action", "description": d}
            for s, d in [
                ("Agavendicksaft", ""),
                ("Aufschnitt", ""),
                ("Blumenkohl", ""),
                ("Getränke", ""),
                ("Hafermilch", "3x"),
                ("Heiße Zitrone", ""),
                ("Kokosmilch", "2 Dosen"),
                ("Kräuter", ""),
                ("Kürbiskerne", "200 g"),
                ("Nougat Bits", ""),
                ("Tomatenmark", ""),
                ("Toilettenpapier", ""),
            ]
        ]
        self.cart: list[str] = []
        self.notifications: list[dict] = []
        self.calls: list[tuple[str, dict]] = []
        self.picnic_unavailable = False

    def states(self):
        return [
            {
                "entity_id": BRING,
                "state": str(self.open_count()),
                "attributes": {"friendly_name": "Sassi Und Lucas"},
            },
            {
                "entity_id": PICNIC,
                "state": "unavailable" if self.picnic_unavailable else str(len(self.cart)),
                "attributes": {"friendly_name": "Picnic Warenkorb"},
            },
            {"entity_id": "todo.putzplan", "state": "0", "attributes": {"friendly_name": "Putzplan"}},
            {"entity_id": "light.kueche", "state": "on", "attributes": {}},
        ]

    def open_count(self):
        return sum(1 for i in self.bring if i["status"] == "needs_action")

    def service(self, domain: str, service: str, data: dict):
        with self.lock:
            self.calls.append((f"{domain}.{service}", data))
            if (domain, service) == ("todo", "get_items"):
                ent = data["entity_id"]
                statuses = data.get("status") or ["needs_action", "completed"]
                items = [i for i in self.bring if i["status"] in statuses] if ent == BRING else []
                return 200, {"changed_states": [], "service_response": {ent: {"items": items}}}
            if (domain, service) == ("todo", "add_item"):
                time.sleep(float(os.environ.get("MOCK_DELAY", "0")))
                if data["entity_id"] != PICNIC:
                    return 400, {"message": "unexpected entity"}
                if data["item"].strip().lower() in UNKNOWN_PRODUCTS:
                    return 400, {"message": "No product found or no product ID given"}
                self.cart.append(data["item"])
                return 200, []
            if (domain, service) == ("todo", "update_item"):
                for item in self.bring:
                    if item["uid"] == data["item"] or item["summary"] == data["item"]:
                        item["status"] = data["status"]
                        return 200, []
                return 400, {"message": f"Unable to find To-do item '{data['item']}'"}
            if (domain, service) == ("homeassistant", "reload_config_entry"):
                if data.get("entity_id") == PICNIC:
                    self.picnic_unavailable = False
                return 200, []
            if domain in ("persistent_notification", "notify"):
                self.notifications.append({"service": f"{domain}.{service}", **data})
                return 200, []
            return 400, {"message": f"Service {domain}.{service} not found"}


def make_server(fake: FakeHA, port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/states":
                return self._send(200, fake.states())
            if path.startswith("/api/states/"):
                ent = path.rsplit("/", 1)[1]
                for s in fake.states():
                    if s["entity_id"] == ent:
                        return self._send(200, s)
                return self._send(404, {"message": "Entity not found."})
            return self._send(404, {"message": "not found"})

        def do_POST(self):
            url = urlparse(self.path)
            parts = url.path.split("/")
            if len(parts) == 5 and parts[2] == "services":
                length = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(length) or b"{}")
                status, payload = fake.service(parts[3], parts[4], data)
                return self._send(status, payload)
            return self._send(404, {"message": "not found"})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8123
    print(f"Fake Home Assistant auf http://127.0.0.1:{port}/api")
    make_server(FakeHA(), port).serve_forever()
