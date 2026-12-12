#!/usr/bin/env bash
# Ship only deployment configuration; the server pulls immutable prebuilt images.
set -euo pipefail
umask 077

: "${COMPONENT:?COMPONENT is required}"
: "${PRIMARY_IMAGE:?PRIMARY_IMAGE is required}"
: "${REGISTRY_USER:?REGISTRY_USER is required}"
: "${REGISTRY_PASSWORD:?REGISTRY_PASSWORD is required}"
: "${AKVA_SSH_CONFIG:?AKVA_SSH_CONFIG is required}"
frontend_port=${FRONTEND_PORT:-18080}
[[ "$frontend_port" =~ ^[0-9]+$ ]]
((10#$frontend_port > 0 && 10#$frontend_port <= 65535))
case "$COMPONENT" in
  frontend)
    : "${INGRESS_CONTAINER:?SERVER_INGRESS_CONTAINER is required for frontend delivery}"
    [[ "$INGRESS_CONTAINER" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]
    files=(compose.frontend.yaml infrastructure/deploy/frontend-ingress.conf)
    ;;
  backend) files=(compose.yaml .env.example infrastructure/chromium-seccomp.json infrastructure/deploy/production.env) ;;
  *) printf 'Unknown deployment component.\n' >&2; exit 1 ;;
esac
[[ "$PRIMARY_IMAGE" =~ ^ghcr.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ ]]
if [[ "$COMPONENT" == backend ]]; then
  [[ "${BROWSER_IMAGE:-}" =~ ^ghcr.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ ]]
fi
if [[ -n "${DEPLOY_PATH:-}" ]]; then
  [[ "$DEPLOY_PATH" =~ ^(/[a-zA-Z0-9._-]+)+$ ]]
fi

bundle=".akva-deploy-${COMPONENT}-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
archive="$RUNNER_TEMP/$bundle.tar.gz"
tar -czf "$archive" infrastructure/deploy/remote.sh "${files[@]}"
scp -F "$AKVA_SSH_CONFIG" "$archive" "akva-deploy:$bundle.tar.gz"
printf -v arguments '%q ' "$bundle" "$COMPONENT" "${DEPLOY_PATH:-}" "$PRIMARY_IMAGE" "${BROWSER_IMAGE:-}" "$REGISTRY_USER" "$frontend_port" "${INGRESS_CONTAINER:-}"
remote_command="set -e; umask 077; mkdir -p $bundle; tar -xzf $bundle.tar.gz -C $bundle; bash $bundle/infrastructure/deploy/remote.sh $arguments"
printf '%s' "$REGISTRY_PASSWORD" | ssh -F "$AKVA_SSH_CONFIG" akva-deploy "$remote_command"
rm -f "$archive"
