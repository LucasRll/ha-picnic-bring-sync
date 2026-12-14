# Changelog

## 0.1.5

- Ist der Picnic-Warenkorb nicht verfügbar, wird die Bring-Liste trotzdem angezeigt. Der Sync ist dann gesperrt, und es erscheint ein Knopf „Picnic-Verbindung neu laden“.

## 0.1.4

- AppArmor-Profil vereinfacht (ohne Include-Dateien und Unterprofil), damit es sich auf Home Assistant OS laden lässt. Erlaubt nur die nötigen Capabilities und Netzwerkzugriffe, kein Schreiben in Kernel- und Systemeinstellungen.

## 0.1.3

- Behoben: AppArmor-Profil ließ sich nicht laden. Nicht überall verfügbare Variablen (`@{pid}`) entfernt, Namensauflösung über die Standard-Abstraktion `nameservice`.

## 0.1.2

- Behoben: „401: Unauthorized“ beim Laden der Liste. Das Supervisor-Token wird jetzt per `with-contenv` bzw. aus dem s6-Container-Environment gelesen.
- Verständlichere Fehlermeldung bei fehlendem Zugriff.

## 0.1.1

- Eigenes AppArmor-Profil: Sicherheitsbewertung steigt von 7 auf 8.
- Python-Bytecode wird beim Build erzeugt, der App-Code ist zur Laufzeit schreibgeschützt.

## 0.1.0

- Erste Version: Bring → Picnic per Knopfdruck, Checkboxen, Mengen, Zuordnungen, Fortschritt, Benachrichtigung, Verlauf.
