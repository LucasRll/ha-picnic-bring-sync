"""Persistente Daten unter /data: Zuordnungen und Verlauf."""

from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from errors import BadRequestError

_LOGGER = logging.getLogger(__name__)

HISTORY_LIMIT = 30
MAX_TEXT_LENGTH = 200


def _norm(name: str) -> str:
    return " ".join(name.strip().lower().split())


class JsonFile:
    def __init__(self, path: Path, default: Any) -> None:
        self.path = path
        self.default = default
        self.lock = threading.Lock()

    def read(self) -> Any:
        try:
            with self.path.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return copy.deepcopy(self.default)
        except ValueError:
            # Defekte Datei sichern statt beim nächsten Schreiben stillschweigend zu überschreiben.
            backup = self.path.with_suffix(self.path.suffix + ".defekt")
            _LOGGER.error("%s ist beschädigt, Sicherung unter %s", self.path, backup)
            self.path.replace(backup)
            return copy.deepcopy(self.default)
        if not isinstance(data, type(self.default)):
            _LOGGER.error("%s hat ein unerwartetes Format, wird ignoriert", self.path)
            return copy.deepcopy(self.default)
        return data

    def write(self, data: Any) -> None:
        """Atomar schreiben: erst temporäre Datei, dann umbenennen."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            tmp.replace(self.path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise


class Store:
    def __init__(self, data_dir: str | Path) -> None:
        data_dir = Path(data_dir)
        self._mappings = JsonFile(data_dir / "mappings.json", {})
        self._history = JsonFile(data_dir / "history.json", [])

    # -- Zuordnungen: Bring-Name -> Picnic-Suchbegriff ---------------------------
    def mappings(self) -> list[dict]:
        with self._mappings.lock:
            data = self._mappings.read()
        return sorted(data.values(), key=lambda m: m["bring"].lower())

    def search_term_for(self, bring_name: str) -> str | None:
        with self._mappings.lock:
            entry = self._mappings.read().get(_norm(bring_name))
        return entry["search"] if entry else None

    def set_mapping(self, bring_name: str, search: str) -> None:
        bring_name = bring_name.strip()
        search = search.strip()
        key = _norm(bring_name)
        if not key:
            raise BadRequestError("Bring-Name fehlt.")
        if len(bring_name) > MAX_TEXT_LENGTH or len(search) > MAX_TEXT_LENGTH:
            raise BadRequestError(f"Text ist zu lang (maximal {MAX_TEXT_LENGTH} Zeichen).")
        with self._mappings.lock:
            data = self._mappings.read()
            if not search or _norm(search) == key:
                data.pop(key, None)
            else:
                data[key] = {"bring": bring_name, "search": search}
            self._mappings.write(data)

    def delete_mapping(self, bring_name: str) -> None:
        with self._mappings.lock:
            data = self._mappings.read()
            data.pop(_norm(bring_name), None)
            self._mappings.write(data)

    # -- Verlauf ----------------------------------------------------------------
    def history(self) -> list[dict]:
        with self._history.lock:
            return self._history.read()

    def add_history(self, entry: dict) -> None:
        with self._history.lock:
            data = self._history.read()
            data.insert(0, entry)
            self._history.write(data[:HISTORY_LIMIT])
