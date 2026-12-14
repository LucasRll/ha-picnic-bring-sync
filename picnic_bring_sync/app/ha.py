"""Minimaler Client für die Home-Assistant-REST-API (über den Supervisor-Proxy)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

_LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "http://supervisor/core/api"
S6_ENV_DIR = Path("/run/s6/container_environment")
DEFAULT_TIMEOUT = 30.0


def _find_token() -> tuple[str, str]:
    """Supervisor-Token aus der Umgebung oder dem s6-Container-Environment lesen.

    Gibt (Token, Quelle) zurück; die Quelle wird nur fürs Log verwendet.
    """
    for name in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN", "HA_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value.strip(), f"Umgebungsvariable {name}"
    for name in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        path = S6_ENV_DIR / name
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return value, str(path)
    return "", ""


def _entity_path(entity_id: str) -> str:
    """Entity-ID für die URL kodieren (verhindert z. B. '/' oder '?' im Pfad)."""
    return quote(entity_id, safe="")


class HAError(Exception):
    """Fehler beim Aufruf von Home Assistant."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class HomeAssistant:
    def __init__(
        self, base_url: str | None = None, token: str | None = None, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self.base_url = (base_url or os.environ.get("HA_URL") or DEFAULT_URL).rstrip("/")
        # Nur HTTP(S) zulassen, damit urlopen nie z. B. file:// öffnet.
        if urlparse(self.base_url).scheme not in ("http", "https"):
            raise ValueError(f"Ungültige Home-Assistant-URL: {self.base_url}")
        source = "Parameter"
        if not token:
            token, source = _find_token()
        self.token = token
        if self.token:
            _LOGGER.info("Supervisor-Token gefunden (%s)", source)
        else:
            _LOGGER.error("Kein Supervisor-Token gefunden - Zugriff auf Home Assistant wird fehlschlagen.")
        self.timeout = timeout

    # -- Low level -----------------------------------------------------------
    def _request(self, method: str, path: str, payload: Any | None = None) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)  # noqa: S310 - Schema in __init__ geprüft
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                body = resp.read()
        except urllib.error.HTTPError as err:
            raw = err.read().decode(errors="replace")
            message = raw
            with contextlib.suppress(ValueError, AttributeError):
                message = json.loads(raw).get("message", raw)
            if err.code == 401:
                message = "Kein Zugriff auf Home Assistant (401). Bitte die App neu starten."
            raise HAError(message or f"HTTP {err.code}", err.code) from err
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise HAError(f"Home Assistant nicht erreichbar: {err}") from err
        if not body:
            return None
        try:
            return json.loads(body)
        except ValueError:
            return body.decode(errors="replace")

    def call_service(self, domain: str, service: str, data: dict, return_response: bool = False) -> Any:
        path = f"/services/{quote(domain, safe='')}/{quote(service, safe='')}"
        if return_response:
            path += "?return_response"
        _LOGGER.debug("Service %s.%s %s", domain, service, data)
        return self._request("POST", path, data)

    # -- Todo helpers ----------------------------------------------------------
    def get_state(self, entity_id: str) -> dict | None:
        try:
            return self._request("GET", f"/states/{_entity_path(entity_id)}")
        except HAError as err:
            if err.status == 404:
                return None
            raise

    def list_todo_entities(self) -> list[dict]:
        states = self._request("GET", "/states") or []
        result = []
        for state in states:
            entity_id = state.get("entity_id", "")
            if entity_id.startswith("todo."):
                result.append(
                    {
                        "entity_id": entity_id,
                        "name": state.get("attributes", {}).get("friendly_name", entity_id),
                        "state": state.get("state"),
                    }
                )
        return sorted(result, key=lambda x: x["name"].lower())

    def get_todo_items(self, entity_id: str, status: str = "needs_action") -> list[dict]:
        response = self.call_service(
            "todo", "get_items", {"entity_id": entity_id, "status": [status]}, return_response=True
        )
        if not isinstance(response, dict):
            raise HAError("Unerwartete Antwort von Home Assistant auf todo.get_items.")
        service_response = response.get("service_response") or {}
        return service_response.get(entity_id, {}).get("items", [])

    def add_todo_item(self, entity_id: str, summary: str) -> None:
        self.call_service("todo", "add_item", {"entity_id": entity_id, "item": summary})

    def complete_todo_item(self, entity_id: str, uid: str) -> None:
        self.call_service("todo", "update_item", {"entity_id": entity_id, "item": uid, "status": "completed"})

    def notify(self, title: str, message: str, notify_service: str | None = None) -> None:
        self.call_service(
            "persistent_notification",
            "create",
            {"title": title, "message": message, "notification_id": "picnic_bring_sync"},
        )
        if notify_service:
            domain, _, service = notify_service.partition(".")
            if not domain or not service:
                raise HAError(f"Ungültiger Benachrichtigungsdienst: {notify_service}")
            self.call_service(domain, service, {"title": title, "message": message})
