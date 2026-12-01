# Base image identity is an explicit build argument so the release manifest can
# record exactly what the image was built from. The default keeps the historical
# reference; pinning a digest is a release gate tracked in release/blockers.json
# (BLK-DIGEST-BASE), never invented here.
ARG PYTHON_BASE_IMAGE=python:3.12-slim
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
