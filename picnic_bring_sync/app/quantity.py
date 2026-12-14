"""Mengen aus der Bring-Beschreibung lesen.

Bring speichert Mengen frei als Text in der Beschreibung (z. B. "2x", "3 Stück").
Nur echte Stückzahlen werden zu einer Menge > 1. Gewichts- und Volumenangaben
wie "500 g" oder "1,5 l" beschreiben die Packungsgröße und ergeben Menge 1.
"""

from __future__ import annotations

import re

_COUNT_UNITS = (
    r"x|×|mal|stk\.?|stück|st\.?|pck\.?|pkg\.?|packung(?:en)?|pack(?:s)?|"
    r"dose(?:n)?|flasche(?:n)?|glas|gläser|becher|tüte(?:n)?|beutel|"
    r"bund|netz(?:e)?|kiste(?:n)?|tafel(?:n)?|rolle(?:n)?|tube(?:n)?"
)

# "2", "2x", "2 x", "2 Stück", "2 Dosen"
_LEADING = re.compile(rf"^\s*(\d{{1,3}})\s*(?:{_COUNT_UNITS})?\s*$", re.IGNORECASE)
# "x2", "× 3"
_TRAILING = re.compile(r"^\s*(?:x|×)\s*(\d{1,3})\s*$", re.IGNORECASE)


def parse_quantity(description: str | None, max_quantity: int = 10) -> int:
    """Gibt die Stückzahl aus der Beschreibung zurück (mindestens 1)."""
    if not description:
        return 1
    text = description.strip()
    for pattern in (_LEADING, _TRAILING):
        match = pattern.match(text)
        if match:
            value = int(match.group(1))
            if value < 1:
                return 1
            return min(value, max_quantity)
    return 1
