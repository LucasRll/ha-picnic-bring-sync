"""Der eigentliche Sync: Bring -> Picnic, danach in Bring abhaken."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from errors import ConflictError
from ha import HAError, HomeAssistant
from store import Store

_LOGGER = logging.getLogger(__name__)

# Status pro Artikel
DONE = "done"  # komplett in Picnic, in Bring abgehakt
NOT_FOUND = "not_found"  # Picnic hat kein Produkt gefunden, bleibt in Bring
PARTIAL = "partial"  # nur ein Teil der Menge im Warenkorb, bleibt in Bring
NOT_CHECKED = "not_checked"  # in Picnic, aber Abhaken in Bring fehlgeschlagen
ERROR = "error"  # sonstiger Fehler, bleibt in Bring


@dataclass(frozen=True)
class SyncItem:
    uid: str
    summary: str
    search: str
    quantity: int


@dataclass
class ItemResult:
    uid: str
    summary: str
    search: str
    quantity: int
    added: int = 0
    status: str = ERROR
    message: str = ""


@dataclass
class JobState:
    id: int = 0
    running: bool = False
    total: int = 0
    done: int = 0
    current: str = ""
    started: str = ""
    finished: str = ""
    results: list[ItemResult] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["summary"] = summarize(self.results)
        return data


def summarize(results: list[ItemResult]) -> dict:
    counts = {DONE: 0, NOT_FOUND: 0, PARTIAL: 0, NOT_CHECKED: 0, ERROR: 0}
    for res in results:
        counts[res.status] = counts.get(res.status, 0) + 1
    counts["total"] = len(results)
    return counts


def _is_not_found(err: HAError) -> bool:
    """Die Picnic-Integration meldet "No product found ..." als HTTP 400 (ServiceValidationError)."""
    msg = (err.message or "").lower()
    return err.status == 400 and ("product" in msg or "not found" in msg)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SyncManager:
    def __init__(self, ha: HomeAssistant, store: Store, options: dict) -> None:
        self.ha = ha
        self.store = store
        self.options = options
        self._lock = threading.Lock()
        self._state = JobState()

    @property
    def bring_entity(self) -> str:
        return self.options["bring_entity"]

    @property
    def picnic_entity(self) -> str:
        return self.options["picnic_entity"]

    def status(self) -> dict:
        with self._lock:
            return self._state.to_dict()

    def start(self, items: list[SyncItem]) -> dict:
        with self._lock:
            if self._state.running:
                raise ConflictError("Es läuft bereits ein Sync.")
            self._state = JobState(id=self._state.id + 1, running=True, total=len(items), started=_now())
            state = self._state
        thread = threading.Thread(target=self._run, args=(state, items), daemon=True)
        thread.start()
        return self.status()

    # -- Ablauf -------------------------------------------------------------------
    def _run(self, state: JobState, items: list[SyncItem]) -> None:
        try:
            for item in items:
                with self._lock:
                    state.current = item.summary
                result = self._sync_item(item)
                with self._lock:
                    state.results.append(result)
                    state.done += 1
        except Exception as err:
            # Der Job darf nie im Zustand "läuft" hängen bleiben.
            _LOGGER.exception("Sync abgebrochen")
            with self._lock:
                state.error = str(err)
        finally:
            with self._lock:
                state.current = ""
                state.finished = _now()
            # Verlauf vor dem Freigeben schreiben, damit die Oberfläche ihn direkt anzeigen kann.
            self._save_history(state)
            with self._lock:
                state.running = False
            self._notify(state)

    def _sync_item(self, item: SyncItem) -> ItemResult:
        res = ItemResult(uid=item.uid, summary=item.summary, search=item.search, quantity=item.quantity)
        for _ in range(item.quantity):
            try:
                self.ha.add_todo_item(self.picnic_entity, item.search)
                res.added += 1
            except HAError as err:
                _LOGGER.warning("Picnic: '%s' fehlgeschlagen: %s", item.search, err.message)
                if res.added == 0:
                    res.status = NOT_FOUND if _is_not_found(err) else ERROR
                    res.message = (
                        f"Kein Produkt für „{item.search}“ gefunden."
                        if res.status == NOT_FOUND
                        else err.message
                    )
                else:
                    res.status = PARTIAL
                    res.message = f"Nur {res.added} von {item.quantity} hinzugefügt: {err.message}"
                return res

        try:
            self.ha.complete_todo_item(self.bring_entity, item.uid)
            res.status = DONE
        except HAError as err:
            res.status = NOT_CHECKED
            res.message = f"In Picnic, aber in Bring nicht abgehakt: {err.message}"
        return res

    def _save_history(self, state: JobState) -> None:
        try:
            self.store.add_history(
                {
                    "id": state.id,
                    "started": state.started,
                    "finished": state.finished,
                    "summary": summarize(state.results),
                    "error": state.error,
                    "results": [asdict(r) for r in state.results],
                }
            )
        except OSError:
            _LOGGER.exception("Verlauf konnte nicht gespeichert werden")

    def _notify(self, state: JobState) -> None:
        if not self.options.get("notification", True):
            return
        counts = summarize(state.results)
        title = "Picnic Sync"
        lines = [f"{counts[DONE]} von {counts['total']} Artikeln in den Picnic-Warenkorb übertragen."]
        problems = [r for r in state.results if r.status != DONE]
        if problems:
            lines.append("")
            lines.append("Nicht vollständig übertragen:")
            lines.extend(f"- {r.summary}: {r.message}" for r in problems)
        if state.error:
            lines.append(f"\nAbbruch: {state.error}")
        try:
            self.ha.notify(title, "\n".join(lines), self.options.get("notify_service") or None)
        except HAError as err:
            _LOGGER.warning("Benachrichtigung fehlgeschlagen: %s", err.message)


def wait_for(manager: SyncManager, timeout: float = 10) -> dict:
    """Hilfsfunktion für Tests: wartet, bis der Job fertig ist."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = manager.status()
        if not status["running"]:
            return status
        time.sleep(0.02)
    raise TimeoutError("Sync hat zu lange gedauert")
