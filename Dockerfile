# Runs the app as a server for the other devices on a network. See "On a server, with Docker" in the README.

FROM --platform=$BUILDPLATFORM node:26-slim AS interface
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM python:3.14-slim AS program
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /usr/local/bin/
WORKDIR /app
COPY pyproject.toml uv.lock hatch_build.py README.md LICENSE ./
COPY packaging/interface.py packaging/
COPY src src
COPY --from=interface /app/src/component_inventory/static src/component_inventory/static
RUN uv sync --locked --no-dev --no-editable --python /usr/local/bin/python3

FROM python:3.14-slim
LABEL org.opencontainers.image.source=https://github.com/Yuki-cpp/electronic_components_inventory
LABEL org.opencontainers.image.description="An inventory for electronic components"
COPY --from=program /app/.venv /app/.venv
COPY packaging/docker/inventory.sh /usr/local/bin/inventory
RUN chmod +x /usr/local/bin/inventory && mkdir /data
ENV COMPONENT_INVENTORY_DATA=/data
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=1m --timeout=5s --start-period=20s \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8765/api/session', timeout=4)"]
ENTRYPOINT ["inventory"]
