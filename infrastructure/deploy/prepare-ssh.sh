#!/usr/bin/env bash
# Validate deployment inputs, configure strict SSH, and select the server's image architecture.
set -euo pipefail
umask 077

: "${SERVER_HOST:?SERVER_HOST is required}"
: "${SERVER_USER:?SERVER_USER is required}"
: "${SERVER_SSH_KEY:?SERVER_SSH_KEY is required}"
: "${RUNNER_TEMP:?RUNNER_TEMP is required}"
server_port=${SERVER_PORT:-22}
frontend_port=${FRONTEND_PORT:-18080}
[[ "$SERVER_HOST" =~ ^[a-zA-Z0-9._:-]+$ ]]
[[ "$SERVER_USER" =~ ^[a-zA-Z_][a-zA-Z0-9_.-]*$ ]]
[[ "$server_port" =~ ^[0-9]+$ ]]
((10#$server_port > 0 && 10#$server_port <= 65535))
[[ "$frontend_port" =~ ^[0-9]+$ ]]
((10#$frontend_port > 0 && 10#$frontend_port <= 65535))

printf '%s\n' "$SERVER_SSH_KEY" | tr -d '\r' > "$RUNNER_TEMP/akva-deploy-key"
ssh-keygen -y -P '' -f "$RUNNER_TEMP/akva-deploy-key" > /dev/null
if [[ -n "${SERVER_KNOWN_HOSTS:-}" ]]; then
  printf '%s\n' "$SERVER_KNOWN_HOSTS" > "$RUNNER_TEMP/akva-known-hosts"
else
  ssh-keyscan -T 10 -p "$server_port" -H "$SERVER_HOST" > "$RUNNER_TEMP/akva-known-hosts" 2>/dev/null
fi
[[ -s "$RUNNER_TEMP/akva-known-hosts" ]]
cat > "$RUNNER_TEMP/akva-ssh-config" <<EOF
Host akva-deploy
  HostName $SERVER_HOST
  User $SERVER_USER
  Port $server_port
  IdentityFile $RUNNER_TEMP/akva-deploy-key
  UserKnownHostsFile $RUNNER_TEMP/akva-known-hosts
  StrictHostKeyChecking yes
  IdentitiesOnly yes
  BatchMode yes
  ConnectTimeout 10
  ServerAliveInterval 15
  ServerAliveCountMax 3
  LogLevel ERROR
EOF
printf 'AKVA_SSH_CONFIG=%s/akva-ssh-config\n' "$RUNNER_TEMP" >> "$GITHUB_ENV"
architecture=$(ssh -F "$RUNNER_TEMP/akva-ssh-config" akva-deploy uname -m)
case "$architecture" in
  x86_64) platform=linux/amd64 ;;
  aarch64|arm64) platform=linux/arm64 ;;
  *) printf 'Unsupported server architecture.\n' >&2; exit 1 ;;
esac
printf 'platform=%s\n' "$platform" >> "$GITHUB_OUTPUT"
ssh -F "$RUNNER_TEMP/akva-ssh-config" akva-deploy \
  "docker ps --filter publish=$frontend_port --format 'Published frontend port: {{.Names}} | {{.Ports}} | project={{.Label \"com.docker.compose.project\"}} | service={{.Label \"com.docker.compose.service\"}}'"
ssh -F "$RUNNER_TEMP/akva-ssh-config" akva-deploy bash -s <<'SH'
docker ps --filter publish=443 --format 'HTTPS ingress: {{.Names}} | {{.Image}} | {{.Networks}}'
docker inspect --format 'Ingress mounts: {{json .Mounts}}' tiktok-placeholder-nginx
docker exec tiktok-placeholder-nginx nginx -T 2>&1 | awk '/^# configuration file|server_name|listen |ssl_certificate|proxy_pass|location |return |resolver|ssl_protocols|include / { print }'
if [[ -x /usr/sbin/nginx ]]; then
  /usr/sbin/nginx -T | awk '
    /^# configuration file/ { source = $0; path = $4; sub(/:$/, "", path) }
    /server_name/ && /tiktok\.akva\.club/ { print path }
  ' | while IFS= read -r configuration; do
    printf 'Frontend ingress configuration: %s\n' "$configuration"
    awk '/listen |ssl_certificate|server_name|proxy_pass|return 503/ { print }' "$configuration"
  done
fi
SH
