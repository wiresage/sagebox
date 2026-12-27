# syntax=docker/dockerfile:1
# SageBox in server mode. docs/getting-started/docker.md says how to run it.
#
# Stages: Node builds the UI, uv installs SageBox with the UI and the RouterOS skills into a virtual environment, and the final image
# holds only Python and that environment. No build tools, no desktop toolkit, no Claude Code and no secrets.
#
# Base images are pinned by digest; Dependabot raises them.

# The UI is static files, so it is built on the builder's own architecture.
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS ui
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9 AS uv

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY scripts/sync_skills.py scripts/
# The RouterOS skills: the newest commit of wiresage/routeros-skills, or the one named (the workflow names it).
ARG SKILLS_COMMIT=""
COPY src/ src/
RUN .venv/bin/python scripts/sync_skills.py ${SKILLS_COMMIT:+--commit "$SKILLS_COMMIT"}
COPY --from=ui /src/src/sagebox/web/ src/sagebox/web/
# The version shown in the app, for example 0.2.0 or 0.0.0+gabc1234.
ARG VERSION=""
RUN if [ -n "$VERSION" ]; then sed -i -E "s/^version = \"[^\"]+\"/version = \"$VERSION\"/" pyproject.toml; fi \
    && uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
LABEL org.opencontainers.image.title="SageBox" \
      org.opencontainers.image.description="AI-native manager for MikroTik RouterOS, self-hosted" \
      org.opencontainers.image.source="https://github.com/wiresage/sagebox" \
      org.opencontainers.image.licenses="MIT"
RUN useradd --system --uid 10001 --user-group --home-dir /data --shell /usr/sbin/nologin sagebox \
    && install -d -o sagebox -g sagebox -m 700 /data
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/data \
    SAGEBOX_DATA_DIR=/data \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=2s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=4)"]
ENTRYPOINT ["sagebox"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8765"]
