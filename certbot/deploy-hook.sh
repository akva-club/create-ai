#!/bin/sh
# Reload the gateway after Certbot renews a certificate it serves.
set -eu
case "${RENEWED_LINEAGE:-}" in
    /etc/letsencrypt/live/tiktok.akva.club|/etc/letsencrypt/live/api-go.akva.club)
        /usr/bin/docker exec web-gateway nginx -t
        /usr/bin/docker exec web-gateway nginx -s reload
        ;;
esac
