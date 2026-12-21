#!/usr/bin/env bash
# Link the portal to WIPO Connect on this server, read-only.
#   sudo bash deploy/wipo-link.sh
# - Reads WIPO Connect's database login from /opt/local-config/configuration.properties (never printed).
# - Writes WIPO_DB_URL into backend/.env, using the MySQL socket (the login only works from this machine).
# - Restarts the backend, copies names and closed-distribution statements once, and adds a nightly copy at 02:17.
# The portal only runs SELECT queries in a read-only session. Nothing is written into WIPO Connect.
set -euo pipefail
cd "$(dirname "$0")/.."
CONF=/opt/local-config/configuration.properties
ENV=backend/.env
DC="docker compose -p zamcops-goodfaith -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"

[ -r "$CONF" ] || { echo "Cannot read $CONF (run with sudo)."; exit 1; }
[ -S /run/mysqld/mysqld.sock ] || { echo "MySQL socket /run/mysqld/mysqld.sock not found."; exit 1; }
prop() { grep -E "^$1=" "$CONF" | head -1 | cut -d= -f2- | tr -d '\r'; }
USER_=$(prop local.datasource.username); PASS=$(prop local.datasource.password)
[ -n "$USER_" ] && [ -n "$PASS" ] || { echo "Database login not found in $CONF."; exit 1; }
ENC=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$PASS")
URL="mysql://${USER_}:${ENC}@/connect?unix_socket=/run/mysqld/mysqld.sock"

touch "$ENV"; chmod 600 "$ENV"
grep -v -E '^(WIPO_DB_URL|WIPO_TITLE_SQL)=' "$ENV" > "$ENV.tmp" || true
{ cat "$ENV.tmp"; echo "WIPO_DB_URL=$URL"; [ -n "${WIPO_TITLE_SQL:-}" ] && echo "WIPO_TITLE_SQL=$WIPO_TITLE_SQL"; } > "$ENV"
rm -f "$ENV.tmp"
echo "WIPO_DB_URL written to $ENV (password not shown)."

$DC up -d backend
sleep 8
$DC exec -T backend python manage.py wipo_sync

CRON=/etc/cron.d/zamcops-wipo-sync
echo "17 2 * * * root cd $(pwd) && $DC exec -T backend python manage.py wipo_sync >> /var/log/zamcops-wipo-sync.log 2>&1" > "$CRON"
chmod 644 "$CRON"
echo "Nightly copy scheduled ($CRON)."
