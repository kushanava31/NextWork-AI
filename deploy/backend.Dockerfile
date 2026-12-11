FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS python-base
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ca-certificates python3.12 \
    && rm -rf /var/lib/apt/lists/*

FROM python-base AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/bin/python3.12
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --extra api --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --extra api --no-editable

FROM python-base AS runtime
RUN groupadd -g 10001 nextmove && useradd -u 10001 -g 10001 --no-create-home nextmove
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY deploy/boot.py ./boot.py
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
ENTRYPOINT ["python", "/app/boot.py"]
CMD ["uvicorn", "nextmove_ai.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS browser
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PATH=/opt/venv/bin:$PATH
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ca-certificates libatomic1 python3 python3-venv \
    && python3 -m venv /opt/venv \
    && python -m pip install --no-cache-dir playwright==1.65.3 \
    && python -m playwright install --with-deps --only-shell chromium \
    && python -m pip uninstall --yes pip \
    && rm -rf /var/lib/apt/lists/* \
    && chmod -R a+rX /opt/playwright \
    && useradd -u 10001 --no-create-home nextmove
COPY deploy/browser_smoke.py ./browser_smoke.py
USER 10001:10001
CMD ["python", "browser_smoke.py"]
