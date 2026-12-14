# Picnic Bring Sync

## Konfiguration

| Option | Beschreibung |
|---|---|
| `bring_entity` | To-do-Entität der Bring-Liste, z. B. `todo.einkaufsliste` |
| `picnic_entity` | To-do-Entität des Picnic-Warenkorbs, z. B. `todo.picnic_warenkorb` |
| `max_quantity` | Höchstmenge pro Artikel (Schutz vor Tippfehlern), Standard 10 |
| `notification` | Nach jedem Sync eine Benachrichtigung in Home Assistant erstellen |
| `notify_service` | Optional, zusätzlicher Dienst wie `notify.mobile_app_mein_handy` |

Stimmt eine Entität nicht, zeigt die App alle vorhandenen To-do-Listen an.

## Ablauf eines Syncs

Für jeden ausgewählten Artikel:

1. Der Suchbegriff (Bring-Name oder gespeicherte Zuordnung) wird über `todo.add_item` an den Picnic-Warenkorb übergeben. Picnic sucht das Produkt und legt den **ersten Treffer** in den Warenkorb.
2. Bei Menge > 1 passiert das entsprechend oft.
3. Hat alles geklappt, wird der Artikel in Bring **abgehakt** (`todo.update_item`, Status erledigt). Er landet damit bei Bring unter „Zuletzt verwendet“.

| Ergebnis | Was passiert |
|---|---|
| übertragen | im Warenkorb, in Bring abgehakt |
| nicht gefunden | Picnic kennt den Suchbegriff nicht, bleibt in Bring |
| teilweise | nur ein Teil der Menge im Warenkorb, bleibt in Bring |
| nicht abgehakt | im Warenkorb, aber Abhaken in Bring fehlgeschlagen |

## Mengen

Die Menge wird aus der Bring-Beschreibung gelesen: `2`, `2x`, `x2`, `3 Stück`, `2 Dosen`, `4 Pck.` usw.
Gewichts- und Volumenangaben wie `500 g` oder `1,5 l` beschreiben die Packungsgröße und ergeben Menge 1.
Die Menge lässt sich vor dem Sync in der Liste ändern.

## Zuordnungen

Allgemeine Bring-Namen („Getränke“, „Kräuter“, „Aufschnitt“) liefern bei Picnic oft einen zufälligen ersten Treffer.
Ändere dafür den Suchbegriff direkt in der Liste – er wird beim Verlassen des Feldes gespeichert (📌) und künftig automatisch verwendet.
Alle Zuordnungen lassen sich im Reiter „Zuordnungen“ verwalten. Gespeichert wird in `/data`, also auch im Backup.
