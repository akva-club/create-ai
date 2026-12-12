#!/usr/bin/env bash
# Restore private database settings only through the explicit maintenance input.
set -euo pipefail
file=".akva-restore-database-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.py"
scp -F "$AKVA_SSH_CONFIG" infrastructure/deploy/restore_database.py "akva-deploy:$file"
ssh -F "$AKVA_SSH_CONFIG" akva-deploy "bash -s -- $file" <<'SH'
set -euo pipefail
umask 077
script="$HOME/$1"
previous=$(mktemp)
trap 'rm -f "$previous" "$script"' EXIT
web=$(docker ps -aq --filter label=com.docker.compose.project=akva-club \
  --filter label=com.docker.compose.service=web --filter label=com.docker.compose.oneoff=False)
[[ -n "$web" && "$web" != *$'\n'* ]]
directory=$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' "$web")
image=$(docker inspect --format '{{ .Config.Image }}' "$web")
[[ -f "$directory/.env" ]]
docker inspect "$web" > "$previous"
docker run --rm --network none --user "$(id -u):$(id -g)" --entrypoint python \
  -v "$previous:/previous.json:ro" -v "$script:/restore.py:ro" \
  -v "$directory:/deployment" "$image" /restore.py
SH
