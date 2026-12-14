FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

ARG BUILD_VERSION
ARG BUILD_ARCH

LABEL \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.type="app" \
  io.hass.arch="aarch64|amd64"

# Keine externen Abhängigkeiten: nur die Python-Standardbibliothek.
# Bytecode wird beim Build erzeugt, damit zur Laufzeit nichts nach /app geschrieben wird.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY app /app
RUN python3 -m compileall -q /app
WORKDIR /app

# Statusprüfung (ersetzt das veraltete "watchdog" in config.yaml): fragt lokal den Sync-Status ab
HEALTHCHECK --interval=60s --timeout=10s --start-period=20s --retries=3 \
  CMD [ "python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/api/sync', timeout=5)" ]

# with-contenv übergibt die Container-Umgebung (u. a. SUPERVISOR_TOKEN) an Python
CMD [ "/command/with-contenv", "python3", "/app/main.py" ]
