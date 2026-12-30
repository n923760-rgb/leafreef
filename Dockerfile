# LEGACY / LOCAL-SQLITE path only — NOT the qualified production image.
# The single qualified path is Dockerfile.postgres-preview (digest-pinned
# base + hash-locked runtime + CI container qualification). This file keeps
# requirements.txt ranges without hashes, so its builds are not reproducible
# and must not be promoted. See docs/OPERATIONS_AR.md (Docker paths) for the
# unification gate. Base is pinned to the same digest as the qualified image
# so at least the interpreter layer cannot drift silently.
ARG PYTHON_BASE_IMAGE=docker.io/library/python:3.12-slim@sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217
FROM ${PYTHON_BASE_IMAGE}
ARG PYTHON_BASE_IMAGE
ARG SOURCE_COMMIT=unknown
ARG SOURCE_TREE=unknown
ARG RELEASE_VERSION=unreleased
LABEL org.opencontainers.image.title="leafreef" \
      org.opencontainers.image.version="${RELEASE_VERSION}" \
      org.opencontainers.image.revision="${SOURCE_COMMIT}" \
      site.leafreef.source-tree="${SOURCE_TREE}" \
      site.leafreef.base-image="${PYTHON_BASE_IMAGE}"
WORKDIR /srv/app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts/data_archive.py scripts/check_preview.py ./scripts/
RUN groupadd -g 10001 -r leafreef && useradd -u 10001 -g 10001 -r -m leafreef && mkdir -p /srv/app/data && chown leafreef /srv/app/data
USER leafreef
EXPOSE 8080
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--proxy-headers","--workers","1"]
