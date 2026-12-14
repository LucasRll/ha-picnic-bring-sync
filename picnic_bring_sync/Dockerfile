FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

ARG BUILD_VERSION
ARG BUILD_ARCH

LABEL \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.type="app" \
  io.hass.arch="aarch64|amd64"

# Keine externen Abhängigkeiten: nur die Python-Standardbibliothek.
# Bytecode wird beim Build erzeugt, zur Laufzeit muss /app nicht beschreibbar sein
# (passend zum AppArmor-Profil, das /app nur lesend freigibt).
ENV PYTHONDONTWRITEBYTECODE=1
COPY app /app
RUN python3 -m compileall -q /app
WORKDIR /app

# with-contenv übergibt die Container-Umgebung (u. a. SUPERVISOR_TOKEN) an Python
CMD [ "/command/with-contenv", "python3", "-u", "/app/main.py" ]
