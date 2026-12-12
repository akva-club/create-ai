#!/usr/bin/env bash
# Validate and apply the gateway configuration from this checkout.
set -euo pipefail
cd -- "$(dirname -- "$0")"

docker network inspect akva-club_default > /dev/null
docker compose config --quiet
docker compose run --rm --no-deps --entrypoint nginx gateway -t
install -m 755 certbot/deploy-hook.sh /etc/letsencrypt/renewal-hooks/deploy/50-web-gateway
docker compose up -d --wait --wait-timeout 60 gateway
docker compose exec -T gateway nginx -s reload
echo "Gateway applied."
