"""Minimaler Client für die Home-Assistant-REST-API (über den Supervisor-Proxy)."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any

_LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "http://supervisor/core/api"
S6_ENV_DIR = "/run/s6/container_environment"


def _find_token() -> tuple[str, str]:
    """Supervisor-Token aus der Umgebung oder dem s6-Container-Environment lesen.

    Gibt (Token, Quelle) zurück; die Quelle wird nur fürs Log verwendet.
    """
    for name in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN", "HA_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value.strip(), f"Umgebungsvariable {name}"
    for name in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        try:
            with open(os.path.join(S6_ENV_DIR, name), encoding="utf-8") as fh:
                value = fh.read().strip()
            if value:
                return value, f"{S6_ENV_DIR}/{name}"
        except OSError:
            continue
    return "", ""


class HAError(Exception):
    """Fehler beim Aufruf von Home Assistant."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class HomeAssistant:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 30) -> None:
        self.base_url = (base_url or os.environ.get("HA_URL") or DEFAULT_URL).rstrip("/")
        source = "Parameter"
        if not token:
            token, source = _find_token()
        self.token = token
        if self.token:
            _LOGGER.info("Supervisor-Token gefunden (%s)", source)
        else:
            _LOGGER.error("Kein Supervisor-Token gefunden – Zugriff auf Home Assistant wird fehlschlagen.")
        self.timeout = timeout

    # -- Low level -----------------------------------------------------------
    def _request(self, method: str, path: str, payload: Any | None = None) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as err:
            raw = err.read().decode(errors="replace")
            message = raw
            try:
                message = json.loads(raw).get("message", raw)
            except (ValueError, AttributeError):
                pass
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
        path = f"/services/{domain}/{service}"
        if return_response:
            path += "?return_response"
        _LOGGER.debug("Service %s.%s %s", domain, service, data)
        return self._request("POST", path, data)

    # -- Todo helpers ----------------------------------------------------------
    def get_state(self, entity_id: str) -> dict | None:
        try:
            return self._request("GET", f"/states/{entity_id}")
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
        service_response = (response or {}).get("service_response", {})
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
            self.call_service(domain, service, {"title": title, "message": message})
