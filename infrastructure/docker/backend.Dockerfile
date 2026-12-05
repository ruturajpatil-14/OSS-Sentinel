FROM ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f AS installer

FROM python:3.11.14-slim-bookworm AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN adduser --system --uid 10001 sentinel && mkdir /app/.state && chown sentinel /app/.state

FROM base AS analytics
RUN apt-get update && apt-get install -y --no-install-recommends default-jre-headless libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements-analytics.txt ./
RUN --mount=from=installer,source=/uv,target=/usr/local/bin/uv,ro \
    --mount=type=cache,id=oss-sentinel-uv,target=/root/.cache/uv,sharing=locked \
    UV_LINK_MODE=copy UV_HTTP_TIMEOUT=60 UV_HTTP_RETRIES=4 UV_CONCURRENT_DOWNLOADS=4 \
    uv pip install --system --require-hashes -r requirements-analytics.txt
COPY . /app
USER sentinel
CMD ["python", "-m", "data_platform.lake"]

FROM base AS backend
COPY requirements.txt ./
RUN --mount=from=installer,source=/uv,target=/usr/local/bin/uv,ro \
    --mount=type=cache,id=oss-sentinel-uv,target=/root/.cache/uv,sharing=locked \
    UV_LINK_MODE=copy UV_HTTP_TIMEOUT=60 UV_HTTP_RETRIES=4 UV_CONCURRENT_DOWNLOADS=4 \
    uv pip install --system --require-hashes -r requirements.txt
COPY . /app
USER sentinel
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
