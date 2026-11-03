#!/usr/bin/env bash
# First install only; never overwrites an existing environment or volume.
set -Eeuo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
command -v docker >/dev/null
command -v python3 >/dev/null
docker compose version >/dev/null
test ! -e .env.preview || { echo 'STOP: preview configuration exists; retain it and use docker compose -f compose.preview.yaml up -d'; exit 1; }
test -z "$(docker ps -aq --filter label=com.docker.compose.project=leafreef-preview)" || { echo 'STOP: preview project exists'; exit 1; }
if docker volume inspect leafreef-preview_preview_data >/dev/null 2>&1; then
  echo 'STOP: existing preview data must be reviewed before installation'; exit 1
fi
python3 - "${1:-}" <<'PY'
import os, secrets, socket, sys
from urllib.parse import urlsplit
origin=sys.argv[1]
p=urlsplit(origin)
if origin and (p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443) or p.path not in ('','/') or p.query or p.fragment):
    raise SystemExit('Use an HTTPS origin only, e.g. https://your-hostname')
with socket.socket() as s:
    try: s.bind(('127.0.0.1',8088))
    except OSError: raise SystemExit('STOP: port 8088 is already in use; no changes made')
password=secrets.token_urlsafe(32)
content='\n'.join(['ADMIN_USER=leafreef-admin','ADMIN_PASSWORD='+password,
'PUBLIC_URL='+origin.rstrip('/'),'LEAFREEF_DB=/srv/app/data/leafreef.db',
'LEAFREEF_MEDIA=/srv/app/data/media','LEAFREEF_ALLOW_CHECKOUT=0',
'LEAFREEF_ALLOW_LIVE_PAYMENTS=0','MOYASAR_SECRET_KEY=',''])
fd=os.open('.env.preview',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:f.write(content)
PY
docker compose -f compose.preview.yaml config --quiet
docker compose -f compose.preview.yaml up -d --build --wait --wait-timeout 180
printf '%s\n' 'READY: local preview on 127.0.0.1:8088; checkout and live payment remain locked.' 'Credentials: ADMIN_USER and ADMIN_PASSWORD in .env.preview (keep private).' 'HTTPS reverse-proxy connection is a separate step; no public URL has been enabled by this script.'
