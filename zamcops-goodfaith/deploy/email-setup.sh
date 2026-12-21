#!/usr/bin/env bash
# Connect the portal to an email provider (SMTP) and send a test message.
#   sudo bash deploy/email-setup.sh
# - Asks for the SMTP login and key here on the server. The key is not shown, logged or passed on a command line.
# - Defaults to Brevo. For another provider: SMTP_HOST=smtp.example.com sudo -E bash deploy/email-setup.sh
# - Writes the settings into backend/.env, restarts the API and sends one test email.
# Mail leaves as "ZAMCOPS <no-reply@zamcopsportal.org>", so verify zamcopsportal.org with the provider first.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${ENV_FILE:-backend/.env}"
DC="docker compose -p zamcops-goodfaith -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"
HOST="${SMTP_HOST:-smtp-relay.brevo.com}"
PORT="${SMTP_PORT:-587}"

[ -f "$ENV" ] || { echo "$ENV not found. Install the portal first."; exit 1; }
echo "Mail server: $HOST, port $PORT"
read -rp "SMTP login: " LOGIN
read -rsp "SMTP key (nothing shows while you type or paste): " KEY; echo
read -rp "Send the test email to: " TO
[ -n "$LOGIN" ] && [ -n "$KEY" ] && [ -n "$TO" ] || { echo "All three are needed. Nothing was changed."; exit 1; }
# Docker reads this file itself, so characters it treats specially would silently change the key.
for V in "$LOGIN" "$KEY" "$HOST" "$PORT"; do
  case "$V" in *[[:space:]\'\"\$\#\\\`]*) echo "The login or key has a space, quote, \$, # or backslash. Create another key. Nothing was changed."; exit 1;; esac
done

umask 077
TMP=$(mktemp "$ENV.XXXXXX"); trap 'rm -f "$TMP"' EXIT
grep -v -E '^(EMAIL_HOST|EMAIL_PORT|EMAIL_HOST_USER|EMAIL_HOST_PASSWORD|EMAIL_USE_TLS|EMAIL_USE_SSL)=' "$ENV" > "$TMP" || true
[ -z "$(tail -c1 "$TMP")" ] || echo >> "$TMP"
if [ "$PORT" = 465 ]; then TLS=False; SSL=True; else TLS=True; SSL=False; fi
printf '%s\n' "EMAIL_HOST=$HOST" "EMAIL_PORT=$PORT" "EMAIL_HOST_USER=$LOGIN" "EMAIL_HOST_PASSWORD=$KEY" "EMAIL_USE_TLS=$TLS" "EMAIL_USE_SSL=$SSL" >> "$TMP"
cat "$TMP" > "$ENV"; chmod 600 "$ENV"
echo "Email settings written to $ENV (key not shown)."

$DC up -d backend celery
echo "Waiting for the API"
OK=0
for _ in $(seq 1 30); do
  if $DC exec -T backend python manage.py check >/dev/null 2>&1; then OK=1; break; fi
  sleep 3
done
[ "$OK" = 1 ] || { echo "The API did not start. See: $DC logs --tail 60 backend"; exit 1; }
if $DC exec -T backend python manage.py sendtestemail "$TO"; then
  echo "The mail server accepted the test email. Check that inbox, and its spam folder."
else
  echo "The test email was refused. The last line above says why: usually a wrong key, or zamcopsportal.org not verified yet."; exit 1
fi
