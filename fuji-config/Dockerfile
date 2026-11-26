ARG FUJI_VERSION
FROM ghcr.io/pangaea-data-publisher/fuji:${FUJI_VERSION}

# F-UJI 4 launches Chromium at startup, but the published image does not include it.
RUN python3 -m playwright install --with-deps chromium-headless-shell
