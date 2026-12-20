# Changelog

## 0.1.8

- Der Eintrag in der Seitenleiste ist jetzt für alle Home-Assistant-Nutzer sichtbar, nicht nur für Admins (`panel_admin: false`).

## 0.1.7

- Veraltete Option `watchdog` durch einen Docker-`HEALTHCHECK` ersetzt.
- Optionen mit Standardwert aus `config.yaml` entfernt (`startup`, `boot`, `ingress_port`).

## 0.1.6

Code-Review, keine neuen Funktionen:

- Sicherheit: Sicherheits-Header (Content-Security-Policy, nosniff), nur JSON-Anfragen (Schutz vor Formular-Posts), Größenlimit für Anfragen, Prüfung der Eingaben, Entity-IDs in URLs kodiert, nur HTTP(S) für die Home-Assistant-Verbindung.
- Robustheit: unerwartete Fehler liefern eine saubere Fehlermeldung statt eines Verbindungsabbruchs; beschädigte Datendateien werden gesichert statt überschrieben; Daten werden mit fsync geschrieben.
- Ablauf: Verlauf wird gespeichert, bevor das Ergebnis angezeigt wird; Benachrichtigung blockiert die Anzeige nicht mehr.
- Barrierefreiheit: Tabs, Fortschrittsbalken und Meldungen für Screenreader ausgezeichnet, Fokus im Dialog, sichtbarer Tastaturfokus, reduzierte Animationen auf Wunsch des Systems.
- Mindestversion Home Assistant 2024.8 angegeben.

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
