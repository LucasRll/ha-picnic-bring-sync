"""Picnic Bring Sync - Webserver für die Ingress-Oberfläche."""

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
from typing import Any
from urllib.parse import parse_qs, urlparse

from errors import AppError, BadRequestError, ConflictError
from ha import HAError, HomeAssistant
from quantity import parse_quantity
from store import Store
from sync import SyncItem, SyncManager

_LOGGER = logging.getLogger("picnic_bring_sync")

WEB_DIR = (Path(__file__).parent / "web").resolve()
INGRESS_IP = "172.30.32.2"
LOCAL_IPS = ("127.0.0.1", "::1")
MAX_BODY_BYTES = 256 * 1024
MAX_SYNC_ITEMS = 500
UNAVAILABLE_STATES = ("unavailable", "unknown")
PICNIC_RELOAD_TIMEOUT = 20.0

DEFAULT_OPTIONS: dict[str, Any] = {
    "bring_entity": "todo.bring",
    "picnic_entity": "todo.picnic_warenkorb",
    "max_quantity": 10,
    "notification": True,
    "notify_service": None,
}

# Die Oberfläche lädt nur eigene Dateien; Ingress bettet sie per iframe von derselben Herkunft ein.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'self'"
    ),
}


def load_options(path: Path) -> dict[str, Any]:
    options = dict(DEFAULT_OPTIONS)
    try:
        with path.open(encoding="utf-8") as fh:
            options.update({k: v for k, v in json.load(fh).items() if v is not None})
    except FileNotFoundError:
        _LOGGER.warning("%s nicht gefunden, nutze Standardwerte", path)
    return options


def _is_available(state: dict | None) -> bool:
    return state is not None and state.get("state") not in UNAVAILABLE_STATES


class App:
    def __init__(self, ha: HomeAssistant, store: Store, options: dict[str, Any]) -> None:
        self.ha = ha
        self.store = store
        self.options = options
        self.sync = SyncManager(ha, store, options)

    @property
    def max_quantity(self) -> int:
        return int(self.options["max_quantity"])

    def config(self) -> dict[str, Any]:
        return {
            "bring_entity": self.options["bring_entity"],
            "picnic_entity": self.options["picnic_entity"],
            "max_quantity": self.max_quantity,
        }

    def items(self) -> dict[str, Any]:
        bring = self.options["bring_entity"]
        picnic = self.options["picnic_entity"]
        bring_state = self.ha.get_state(bring)
        picnic_state = self.ha.get_state(picnic)

        problems = []
        if bring_state is None:
            problems.append(f"Bring-Liste „{bring}“ gibt es in Home Assistant nicht.")
        elif not _is_available(bring_state):
            problems.append(f"Bring-Liste „{bring}“ ist gerade nicht verfügbar.")
        if picnic_state is None:
            problems.append(f"Picnic-Warenkorb „{picnic}“ gibt es in Home Assistant nicht.")
        if problems:
            return {
                "config": self.config(),
                "items": [],
                "error": " ".join(problems),
                "todo_lists": self.ha.list_todo_entities(),
            }

        items = []
        for raw in self.ha.get_todo_items(bring, "needs_action"):
            summary = (raw.get("summary") or "").strip()
            uid = raw.get("uid")
            if not summary or not uid:
                continue
            mapped = self.store.search_term_for(summary)
            items.append(
                {
                    "uid": uid,
                    "summary": summary,
                    "description": raw.get("description") or "",
                    "quantity": parse_quantity(raw.get("description"), self.max_quantity),
                    "search": mapped or summary,
                    "mapped": bool(mapped),
                }
            )
        items.sort(key=lambda i: i["summary"].lower())

        config = self.config()
        config["bring_name"] = _friendly_name(bring_state, bring)
        config["picnic_name"] = _friendly_name(picnic_state, picnic)
        # Ist Picnic nicht verfügbar, wird die Liste trotzdem angezeigt; nur der Sync ist gesperrt.
        return {"config": config, "items": items, "picnic_available": _is_available(picnic_state)}

    def picnic_available(self) -> bool:
        return _is_available(self.ha.get_state(self.options["picnic_entity"]))

    def reload_picnic(self, timeout: float = PICNIC_RELOAD_TIMEOUT) -> dict[str, bool]:
        """Picnic-Integration neu laden und warten, bis der Warenkorb wieder verfügbar ist."""
        self.ha.call_service(
            "homeassistant", "reload_config_entry", {"entity_id": self.options["picnic_entity"]}
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.picnic_available():
                return {"picnic_available": True}
            time.sleep(1)
        return {"picnic_available": False}

    def start_sync(self, body: dict[str, Any]) -> dict[str, Any]:
        entries = body.get("items")
        if not isinstance(entries, list):
            raise BadRequestError("Ungültige Anfrage: Artikelliste fehlt.")
        if len(entries) > MAX_SYNC_ITEMS:
            raise BadRequestError(f"Zu viele Artikel auf einmal (maximal {MAX_SYNC_ITEMS}).")

        items = [item for entry in entries if (item := self._parse_sync_item(entry))]
        if not items:
            raise BadRequestError("Keine Artikel ausgewählt.")
        if not self.picnic_available():
            raise ConflictError(
                "Der Picnic-Warenkorb ist gerade nicht verfügbar. Bitte die Picnic-Verbindung neu laden."
            )
        return self.sync.start(items)

    def _parse_sync_item(self, entry: Any) -> SyncItem | None:
        if not isinstance(entry, dict):
            return None
        uid = str(entry.get("uid") or "").strip()
        summary = str(entry.get("summary") or "").strip()
        search = str(entry.get("search") or "").strip() or summary
        try:
            quantity = int(entry.get("quantity", 1))
        except (TypeError, ValueError):
            quantity = 1
        quantity = max(1, min(quantity, self.max_quantity))
        if not uid or not summary:
            return None
        return SyncItem(uid=uid, summary=summary, search=search, quantity=quantity)


def _friendly_name(state: dict | None, fallback: str) -> str:
    if not state:
        return fallback
    return state.get("attributes", {}).get("friendly_name") or fallback


def make_handler(app: App, allow_all: bool) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PicnicBringSync"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - Signatur der Basisklasse
            if _LOGGER.isEnabledFor(logging.DEBUG):
                _LOGGER.debug("%s - %s", self.address_string(), format % args)

        # -- Antworten -------------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode()
            self._send(status, body, "application/json; charset=utf-8")

        def _error(self, message: str, status: int) -> None:
            self._json({"error": message}, status)

        def _body(self) -> dict[str, Any]:
            # Nur JSON annehmen: einfache Formular-Posts von fremden Seiten scheitern damit (CSRF-Schutz).
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                raise BadRequestError("Anfrage muss JSON sein.")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as err:
                raise BadRequestError("Ungültige Content-Length.") from err
            if length > MAX_BODY_BYTES:
                raise BadRequestError("Anfrage ist zu groß.")
            if length <= 0:
                return {}
            try:
                data = json.loads(self.rfile.read(length))
            except ValueError as err:
                raise BadRequestError("Ungültiges JSON.") from err
            if not isinstance(data, dict):
                raise BadRequestError("Ungültige Anfrage.")
            return data

        def _allowed(self) -> bool:
            if allow_all or self.client_address[0] in (INGRESS_IP, *LOCAL_IPS):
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
                    self._get_api(path)
                elif method == "GET":
                    self._static(path)
                elif method == "POST" and path == "/api/sync":
                    self._json(app.start_sync(self._body()), HTTPStatus.ACCEPTED)
                elif method == "POST" and path == "/api/picnic/reload":
                    self._body()
                    self._json(app.reload_picnic())
                elif method == "POST" and path == "/api/mappings":
                    body = self._body()
                    app.store.set_mapping(str(body.get("bring", "")), str(body.get("search", "")))
                    self._json({"mappings": app.store.mappings()})
                elif method == "DELETE" and path == "/api/mappings":
                    self._body()
                    bring = parse_qs(url.query).get("bring", [""])[0]
                    app.store.delete_mapping(bring)
                    self._json({"mappings": app.store.mappings()})
                else:
                    self._error("Nicht gefunden", HTTPStatus.NOT_FOUND)
            except AppError as err:
                self._error(err.message, err.status)
            except HAError as err:
                _LOGGER.warning("Home Assistant: %s", err.message)
                self._error(err.message, HTTPStatus.BAD_GATEWAY)
            except Exception:
                # Unerwartete Fehler protokollieren, aber keine Interna an die Oberfläche geben.
                _LOGGER.exception("Unerwarteter Fehler bei %s %s", method, path)
                self._error("Interner Fehler, Details im App-Protokoll.", HTTPStatus.INTERNAL_SERVER_ERROR)

        def _get_api(self, path: str) -> None:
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
            if WEB_DIR not in target.parents or not target.is_file():
                # Unbekannte Dateien (mit Endung) sind ein 404; alles andere zeigt die Oberfläche.
                if Path(rel).suffix:
                    self._error("Nicht gefunden", HTTPStatus.NOT_FOUND)
                    return
                target = WEB_DIR / "index.html"
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(HTTPStatus.OK, target.read_bytes(), ctype)

        def do_GET(self) -> None:
            self._route("GET")

        def do_POST(self) -> None:
            self._route("POST")

        def do_DELETE(self) -> None:
            self._route("DELETE")

    return Handler


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    data_dir = Path(os.environ.get("DATA_DIR", "/data"))
    options = load_options(data_dir / "options.json")
    app = App(HomeAssistant(), Store(data_dir), options)
    port = int(os.environ.get("PORT", "8099"))
    allow_all = os.environ.get("ALLOW_ALL") == "1"
    # Im Container auf allen Schnittstellen lauschen; Zugriff prüft _allowed() (nur Ingress).
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(app, allow_all))  # noqa: S104
    server.daemon_threads = True
    _LOGGER.info(
        "Picnic Bring Sync läuft auf Port %s (Bring: %s → Picnic: %s)",
        port,
        options["bring_entity"],
        options["picnic_entity"],
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
