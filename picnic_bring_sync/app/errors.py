"""Eigene Fehlerklassen, damit nur gewollte Fehler als HTTP-Antwort an die Oberfläche gehen."""

from __future__ import annotations


class AppError(Exception):
    """Basisklasse für Fehler, deren Meldung der Nutzer sehen soll."""

    status = 500

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadRequestError(AppError):
    """Ungültige Anfrage aus der Oberfläche (HTTP 400)."""

    status = 400


class ConflictError(AppError):
    """Aktion gerade nicht möglich, z. B. Sync läuft schon (HTTP 409)."""

    status = 409
