#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
test -f .env
# The initializer restricts these values to safe single-line local identifiers.
host="$(sed -n 's/^AXIS_LAN_HOST=//p' .env)"
bind="$(sed -n 's/^AXIS_LAN_BIND=//p' .env)"
[[ "$host" =~ ^[a-z0-9.-]+\.test$ ]] || exit 1
[[ "$bind" =~ ^[0-9.]+$ ]] || exit 1
cert="$(mktemp)"
trap 'rm -f "$cert"' EXIT
docker compose config --quiet
docker compose exec -T backend python manage.py check
docker compose exec -T backend python manage.py migrate --check
for attempt in $(seq 1 40); do
    if docker compose cp gateway:/data/caddy/pki/authorities/local/root.crt "$cert" >/dev/null 2>&1; then
        if curl --silent --show-error --fail --max-time 4 --cacert "$cert" --resolve "$host:443:$bind" "https://$host/api/v1/ready/" >/dev/null; then
            break
        fi
    fi
    sleep 3
done
curl --silent --show-error --fail --max-time 10 --cacert "$cert" --resolve "$host:443:$bind" "https://$host/api/v1/ready/" | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="ready"'
curl --silent --show-error --fail --max-time 15 --cacert "$cert" --resolve "$host:443:$bind" "https://$host/" >/dev/null
echo 'LAN HTTPS, backend readiness and frontend response verified. No sale was recorded.'
