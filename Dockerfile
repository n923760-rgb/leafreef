# Single qualified image path. This default Dockerfile and
# Dockerfile.postgres-preview build the same hash-locked runtime
# (release/locks/runtime-postgres-linux-amd64.txt) on the same
# digest-pinned base; the only difference is this one also carries the
# local data-archive/preview scripts. There is no longer an unpinned
# requirements.txt Docker path: requirements.txt remains only as the
# local-venv dependency list (Dependabot pip), never an image input.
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
# Same exact Debian security updates as the qualified preview image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libzstd1=1.5.7+dfsg-1+deb13u1 \
    && test "$(dpkg-query -W -f='${Version}' libzstd1)" = "1.5.7+dfsg-1+deb13u1" \
    && apt-get install -y --no-install-recommends \
        libssl3t64=3.5.10-1~deb13u1 \
        openssl=3.5.10-1~deb13u1 \
        openssl-provider-legacy=3.5.10-1~deb13u1 \
    && for package in libssl3t64 openssl openssl-provider-legacy; do \
        test "$(dpkg-query -W -f='${Version}' "$package")" = "3.5.10-1~deb13u1" || exit 1; \
    done \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY release/locks/runtime-postgres-linux-amd64.txt ./runtime-lock.txt
RUN python -m pip --isolated install --disable-pip-version-check --no-cache-dir --index-url https://pypi.org/simple --only-binary=:all: --require-hashes --ignore-installed -r runtime-lock.txt \
    && python -m pip check
COPY app ./app
COPY scripts/data_archive.py scripts/check_preview.py ./scripts/
RUN chmod -R a+rX /srv/app/app \
    && groupadd -g 10001 -r leafreef && useradd -u 10001 -g 10001 -r -m leafreef && mkdir -p /srv/app/data && chown leafreef /srv/app/data
USER leafreef
EXPOSE 8080
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--proxy-headers","--workers","1"]
