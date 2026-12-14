FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

ARG BUILD_VERSION
ARG BUILD_ARCH

LABEL \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.type="app" \
  io.hass.arch="aarch64|amd64"

# Keine externen Abhängigkeiten: nur die Python-Standardbibliothek
COPY app /app
WORKDIR /app

CMD [ "python3", "-u", "/app/main.py" ]
