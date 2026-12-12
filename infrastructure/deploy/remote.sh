#!/usr/bin/env bash
# Apply one image release without building application code or replacing private configuration.
set -euo pipefail
umask 077

bundle_name=$1
component=$2
requested_root=$3
primary_image=$4
browser_image=$5
registry_user=$6
frontend_port=$7
bundle_root="$HOME/$bundle_name"
[[ "$bundle_name" =~ ^\.akva-deploy-(frontend|backend)-[0-9]+-[0-9]+$ ]]
case "$component" in frontend|backend) ;; *) exit 1 ;; esac
command -v docker > /dev/null
docker compose version > /dev/null
docker info > /dev/null
command -v flock > /dev/null
postgres_container=$(docker ps -aq --filter label=com.docker.compose.project=akva-club \
  --filter label=com.docker.compose.service=postgres)
existing_root=""
if [[ -n "$postgres_container" ]]; then
  [[ "$postgres_container" != *$'\n'* ]]
  existing_root=$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' "$postgres_container")
  [[ -n "$existing_root" && "$existing_root" != '<no value>' ]]
fi
deploy_root=${requested_root:-${existing_root:-"$HOME/akva-club"}}
mkdir -p "$deploy_root"
deploy_root=$(cd "$deploy_root" && pwd -P)
case "$deploy_root" in
  "$HOME"/*) printf 'Deployment directory: $HOME/%s\n' "${deploy_root#"$HOME"/}" ;;
  *) printf 'Deployment directory: %s\n' "$deploy_root" ;;
esac
if [[ -n "$existing_root" && "$(cd "$existing_root" && pwd -P)" != "$deploy_root" ]]; then
  printf 'SERVER_DEPLOY_PATH must match the existing Compose working directory.\n' >&2
  exit 1
fi
registry_config=$(mktemp -d)
trap 'rm -rf "$registry_config" "$bundle_root"; rm -f "$HOME/$bundle_name.tar.gz"' EXIT
docker --config "$registry_config" login ghcr.io --username "$registry_user" --password-stdin
docker --config "$registry_config" pull "$primary_image"
if [[ "$component" == backend ]]; then
  docker --config "$registry_config" pull "$browser_image"
fi
exec 9> "$deploy_root/.deploy.lock"
flock -w 300 9

if [[ "$component" == frontend ]]; then
  if ! docker network inspect akva-club_default > /dev/null 2>&1; then
    docker network create --label com.docker.compose.project=akva-club \
      --label com.docker.compose.network=default akva-club_default > /dev/null
  fi
  cp "$bundle_root/compose.frontend.yaml" "$deploy_root/compose.frontend.yaml"
  printf 'FRONTEND_PORT=%s\n' "$frontend_port" > "$deploy_root/frontend.env"
  printf 'FRONTEND_IMAGE=%s\n' "$primary_image" > "$deploy_root/frontend.images.env.pending"
  docker --config "$registry_config" compose --project-directory "$deploy_root" \
    --env-file "$deploy_root/frontend.env" --env-file "$deploy_root/frontend.images.env.pending" \
    -f "$deploy_root/compose.frontend.yaml" \
    up -d --wait --wait-timeout 90 --no-build --pull never --no-deps frontend
  mv "$deploy_root/frontend.images.env.pending" "$deploy_root/frontend.images.env"
else
  cp "$bundle_root/compose.yaml" "$deploy_root/compose.yaml"
  mkdir -p "$deploy_root/infrastructure" "$deploy_root/data/uploads" "$deploy_root/data/browser"
  cp "$bundle_root/infrastructure/chromium-seccomp.json" "$deploy_root/infrastructure/chromium-seccomp.json"
  cp "$bundle_root/infrastructure/deploy/production.env" "$deploy_root/production.env"
  if [[ ! -f "$deploy_root/.env" ]]; then
    if [[ -d "$deploy_root/data/postgres/docker/base" ]]; then
      printf 'Restore the existing .env before deploying an existing database.\n' >&2
      exit 1
    fi
    docker run --rm -i --network none --user "$(id -u):$(id -g)" \
      --entrypoint python -v "$bundle_root:/bundle:ro" -v "$deploy_root:/deployment" \
      "$primary_image" - <<'PY'
import os
import secrets
from pathlib import Path

template = Path('/bundle/.env.example').read_text()
password = secrets.token_urlsafe(32)
app_uid = os.getuid() if os.getuid() else 1000
app_gid = os.getgid() if os.getuid() else 1000
template = template.replace('replace-with-local-password', password)
template = template.replace('DJANGO_SECRET_KEY=\n', 'DJANGO_SECRET_KEY=' + secrets.token_urlsafe(64) + '\n')
template = template.replace('LOCAL_UID=\n', f'LOCAL_UID={app_uid}\n')
template = template.replace('LOCAL_GID=\n', f'LOCAL_GID={app_gid}\n')
Path('/deployment/.env').write_text(template)
if os.getuid() == 0:
    os.chown('/deployment/data/uploads', app_uid, app_gid)
PY
    chmod 600 "$deploy_root/.env"
  fi
  # The app containers run as LOCAL_UID:LOCAL_GID from .env, which can change after the
  # first deploy; keep their writable data folders owned by that user on every deploy.
  if [[ $(id -u) -eq 0 ]]; then
    app_uid=$(sed -n 's/^LOCAL_UID=//p' "$deploy_root/.env")
    app_gid=$(sed -n 's/^LOCAL_GID=//p' "$deploy_root/.env")
    chown -R "${app_uid:-1000}:${app_gid:-1000}" "$deploy_root/data/uploads" "$deploy_root/data/browser"
  fi
  printf 'BACKEND_IMAGE=%s\nBROWSER_IMAGE=%s\n' "$primary_image" "$browser_image" > "$deploy_root/backend.images.env.pending"
  compose=(docker --config "$registry_config" compose --project-directory "$deploy_root" \
    --env-file "$deploy_root/.env" --env-file "$deploy_root/production.env" \
    --env-file "$deploy_root/backend.images.env.pending" -f "$deploy_root/compose.yaml")
  # An existing .env can select a different worker UID than the image or SSH user.
  browser_owner=$("${compose[@]}" run --rm --no-deps -T browser sh -ec '
    if ! test -w /app/data/browser || ! test -x /app/data/browser; then
      printf "%s:%s" "$(id -u)" "$(id -g)"
    fi')
  if [[ -n "$browser_owner" ]]; then
    [[ "$browser_owner" =~ ^[1-9][0-9]*:[0-9]+$ ]]
    docker run --rm --network none --read-only --user 0:0 --cap-drop ALL --cap-add CHOWN \
      --mount "type=bind,src=$deploy_root/data/browser,dst=/captures" \
      "$primary_image" chown "$browser_owner" /captures
    "${compose[@]}" run --rm --no-deps -T browser sh -ec 'test -w /app/data/browser && test -x /app/data/browser'
  fi
  "${compose[@]}" up -d --wait --wait-timeout 120 postgres redis redis-stream
  "${compose[@]}" stop web dispatcher browser
  "${compose[@]}" run --rm --no-deps web python manage.py migrate --noinput
  "${compose[@]}" up -d --wait --wait-timeout 120 --no-build --pull never web dispatcher egress browser
  mv "$deploy_root/backend.images.env.pending" "$deploy_root/backend.images.env"
fi
printf '%s deployment completed.\n' "$component"
