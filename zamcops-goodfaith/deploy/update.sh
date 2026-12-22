#!/usr/bin/env bash
# Update an installed ZAMCOPS Good Faith to the latest main. Migrations run when the backend starts.
set -euo pipefail
DOMAIN="${DOMAIN:-members.zamcopsportal.org}"
BASE="${BASE:-/opt/zamcops-goodfaith}"
APP="$BASE/src/zamcops-goodfaith"
PROJECT="zamcops-goodfaith"
DC="docker compose -p $PROJECT -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"

cd "$APP"
echo "==> Backing up the database first"
mkdir -p "$BASE/backups"
$DC exec -T db pg_dump -U gfrm gfrm | gzip > "$BASE/backups/gfrm-before-update-$(date +%F-%H%M).sql.gz"
echo "==> Fetching the latest code"
git -C "$BASE/src" fetch origin main
git -C "$BASE/src" merge --ff-only origin/main
echo "==> Rebuilding"
$DC build backend
$DC build celery  # the worker has its own image; without this it keeps running old code
$DC build frontend
$DC up -d
echo "==> Waiting for the API"
for i in $(seq 1 40); do
  if curl -fs -H 'X-Forwarded-Proto: https' -H "Host: $DOMAIN" "http://127.0.0.1:8100/api/health/" 2>/dev/null | grep -q '"database":true'; then
    echo "API is up."; $DC ps; git -C "$BASE/src" log --oneline -1; exit 0
  fi
  sleep 5
done
$DC logs --tail 60 backend || true
echo "STOPPED: the API did not become healthy." >&2
exit 1
