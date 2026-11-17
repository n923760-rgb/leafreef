#!/usr/bin/env bash
# Host-side template. Never installs itself or activates a schedule.
set -Eeuo pipefail

fail() { printf '%s\n' "$1" >&2; exit 1; }
mode=${1:---check}
[[ $# -le 1 && ( "$mode" == '--check' || "$mode" == '--run' ) ]] || fail 'Use --check or --run'
container=${LEAFREEF_NOTIFY_CONTAINER:-}
expected_image=${LEAFREEF_NOTIFY_IMAGE_ID:-}
expected_project=${LEAFREEF_NOTIFY_COMPOSE_PROJECT:-}
[[ "$container" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$ ]] || fail 'Set a single Leaf reef container name or ID'
[[ "$expected_image" =~ ^sha256:[a-f0-9]{64}$ ]] || fail 'Set the approved immutable image ID'
[[ "$expected_project" =~ ^[a-z0-9][a-z0-9_-]{0,62}$ ]] || fail 'Set the approved Leaf reef Compose project'

# Pin the local socket; inherited Docker contexts/DOCKER_HOST cannot redirect this.
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_API_VERSION
identity=$(docker --host unix:///var/run/docker.sock inspect --format '{{.Id}}|{{.Image}}|{{index .Config.Labels "com.docker.compose.project"}}|{{.State.Running}}' "$container") || fail 'Container inspection failed'
IFS='|' read -r actual_id actual_image actual_project running <<< "$identity"
[[ "$actual_id" =~ ^[a-f0-9]{64}$ && "$actual_image" == "$expected_image" && "$actual_project" == "$expected_project" && "$running" == true ]] || fail 'Container identity, image, project or running state does not match'

# Use immutable container ID after inspection, never a name that can be replaced.
docker --host unix:///var/run/docker.sock exec "$actual_id" python -m app.whatsapp_worker --check
if [[ "$mode" == '--run' ]]; then
  docker --host unix:///var/run/docker.sock exec "$actual_id" python -m app.whatsapp_worker --limit 20
fi
