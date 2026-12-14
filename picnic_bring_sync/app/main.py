"""Picnic Bring Sync – Webserver für die Ingress-Oberfläche."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ha import HAError, HomeAssistant
from quantity import parse_quantity
from store import Store
from sync import SyncItem, SyncManager

_LOGGER = logging.getLogger("picnic_bring_sync")

WEB_DIR = Path(__file__).parent / "web"
INGRESS_IP = "172.30.32.2"
DEFAULT_OPTIONS = {
    "bring_entity": "todo.bring",
    "picnic_entity": "todo.picnic_warenkorb",
    "max_quantity": 10,
    "notification": True,
    "notify_service": None,
}


def load_options(path: str) -> dict:
    options = dict(DEFAULT_OPTIONS)
    try:
        with open(path, encoding="utf-8") as fh:
            options.update({k: v for k, v in json.load(fh).items() if v is not None})
    except FileNotFoundError:
        _LOGGER.warning("%s nicht gefunden, nutze Standardwerte", path)
    return options


class App:
    def __init__(self, ha: HomeAssistant, store: Store, options: dict) -> None:
        self.ha = ha
        self.store = store
        self.options = options
        self.sync = SyncManager(ha, store, options)

    def config(self) -> dict:
        return {
            "bring_entity": self.options["bring_entity"],
            "picnic_entity": self.options["picnic_entity"],
            "max_quantity": self.options["max_quantity"],
        }

    def items(self) -> dict:
        bring = self.options["bring_entity"]
        picnic = self.options["picnic_entity"]
        problems = []
        names = {}
        picnic_available = True
        for role, entity in (("Bring-Liste", bring), ("Picnic-Warenkorb", picnic)):
            state = self.ha.get_state(entity)
            if state is not None:
                names[entity] = state.get("attributes", {}).get("friendly_name") or entity
            if state is None:
                problems.append(f"{role} „{entity}“ gibt es in Home Assistant nicht.")
            elif state.get("state") == "unavailable":
                if entity == picnic:
                    # Liste trotzdem anzeigen, nur der Sync ist gesperrt
                    picnic_available = False
                else:
                    problems.append(f"{role} „{entity}“ ist gerade nicht verfügbar.")
        if problems:
            return {
                "config": self.config(),
                "items": [],
                "error": " ".join(problems),
                "todo_lists": self.ha.list_todo_entities(),
            }

        max_q = int(self.options["max_quantity"])
        items = []
        for raw in self.ha.get_todo_items(bring, "needs_action"):
            summary = raw.get("summary", "").strip()
            if not summary:
                continue
            mapped = self.store.search_term_for(summary)
            items.append(
                {
                    "uid": raw.get("uid"),
                    "summary": summary,
                    "description": raw.get("description") or "",
                    "quantity": parse_quantity(raw.get("description"), max_q),
                    "search": mapped or summary,
                    "mapped": bool(mapped),
                }
            )
        items.sort(key=lambda i: i["summary"].lower())
        config = self.config()
        config["bring_name"] = names.get(bring, bring)
        config["picnic_name"] = names.get(picnic, picnic)
        return {"config": config, "items": items, "picnic_available": picnic_available}

    def picnic_available(self) -> bool:
        state = self.ha.get_state(self.options["picnic_entity"])
        return state is not None and state.get("state") not in ("unavailable", "unknown")

    def reload_picnic(self, timeout: float = 20) -> dict:
        """Picnic-Integration neu laden und warten, bis der Warenkorb wieder verfügbar ist."""
        self.ha.call_service(
            "homeassistant", "reload_config_entry", {"entity_id": self.options["picnic_entity"]}
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.picnic_available():
                return {"picnic_available": True}
            time.sleep(1)
        return {"picnic_available": False}

    def start_sync(self, body: dict) -> dict:
        max_q = int(self.options["max_quantity"])
        items = []
        for entry in body.get("items", []):
            uid = str(entry.get("uid") or "").strip()
            summary = str(entry.get("summary") or "").strip()
            search = str(entry.get("search") or "").strip() or summary
            try:
                quantity = int(entry.get("quantity", 1))
            except (TypeError, ValueError):
                quantity = 1
            quantity = max(1, min(quantity, max_q))
            if uid and summary:
                items.append(SyncItem(uid=uid, summary=summary, search=search, quantity=quantity))
        if not items:
            raise ValueError("Keine Artikel ausgewählt.")
        if not self.picnic_available():
            raise RuntimeError("Der Picnic-Warenkorb ist gerade nicht verfügbar. Bitte die Picnic-Verbindung neu laden.")
        return self.sync.start(items)


def make_handler(app: App, allow_all: bool):
    class Handler(BaseHTTPRequestHandler):
        server_version = "PicnicBringSync"

        def log_message(self, fmt, *args):  # noqa: D401 - leiser Zugriffslog
            _LOGGER.debug("%s - %s", self.address_string(), fmt % args)

        # -- Antworten -------------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, status: int = 200) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _error(self, message: str, status: int) -> None:
            self._json({"error": message}, status)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length))

        def _allowed(self) -> bool:
            if allow_all or self.client_address[0] in (INGRESS_IP, "127.0.0.1", "::1"):
                return True
            self._error("Nur über Home Assistant Ingress erreichbar.", HTTPStatus.FORBIDDEN)
            return False

        def _route(self, method: str) -> None:
            if not self._allowed():
                return
            url = urlparse(self.path)
            path = url.path
            try:
                if method == "GET" and path.startswith("/api/"):
                    self._get_api(path, parse_qs(url.query))
                elif method == "GET":
                    self._static(path)
                elif method == "POST" and path == "/api/sync":
                    self._json(app.start_sync(self._body()), HTTPStatus.ACCEPTED)
                elif method == "POST" and path == "/api/picnic/reload":
                    self._json(app.reload_picnic())
                elif method == "POST" and path == "/api/mappings":
                    body = self._body()
                    app.store.set_mapping(str(body.get("bring", "")), str(body.get("search", "")))
                    self._json({"mappings": app.store.mappings()})
                elif method == "DELETE" and path == "/api/mappings":
                    bring = parse_qs(url.query).get("bring", [""])[0]
                    app.store.delete_mapping(bring)
                    self._json({"mappings": app.store.mappings()})
                else:
                    self._error("Nicht gefunden", HTTPStatus.NOT_FOUND)
            except HAError as err:
                _LOGGER.warning("Home Assistant: %s", err.message)
                self._error(err.message, HTTPStatus.BAD_GATEWAY)
            except RuntimeError as err:
                self._error(str(err), HTTPStatus.CONFLICT)
            except ValueError as err:
                self._error(str(err), HTTPStatus.BAD_REQUEST)

        def _get_api(self, path: str, query: dict) -> None:
            if path == "/api/items":
                self._json(app.items())
            elif path == "/api/sync":
                self._json(app.sync.status())
            elif path == "/api/mappings":
                self._json({"mappings": app.store.mappings()})
            elif path == "/api/history":
                self._json({"history": app.store.history()})
            elif path == "/api/todo-lists":
                self._json({"todo_lists": app.ha.list_todo_entities()})
            else:
                self._error("Nicht gefunden", HTTPStatus.NOT_FOUND)

        def _static(self, path: str) -> None:
            rel = path.lstrip("/") or "index.html"
            target = (WEB_DIR / rel).resolve()
            if WEB_DIR.resolve() not in target.parents or not target.is_file():
                target = WEB_DIR / "index.html"
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)

        def do_GET(self):  # noqa: N802
            self._route("GET")

        def do_POST(self):  # noqa: N802
            self._route("POST")

        def do_DELETE(self):  # noqa: N802
            self._route("DELETE")

    return Handler


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    data_dir = os.environ.get("DATA_DIR", "/data")
    options = load_options(os.path.join(data_dir, "options.json"))
    app = App(HomeAssistant(), Store(data_dir), options)
    port = int(os.environ.get("PORT", "8099"))
    allow_all = os.environ.get("ALLOW_ALL") == "1"
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(app, allow_all))
    _LOGGER.info(
        "Picnic Bring Sync läuft auf Port %s (Bring: %s → Picnic: %s)",
        port,
        options["bring_entity"],
        options["picnic_entity"],
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
