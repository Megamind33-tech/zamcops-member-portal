#!/usr/bin/env bash
# Connect the portal to an email provider (SMTP) and send a test message.
#   sudo bash deploy/email-setup.sh
# - Asks for the SMTP login and key here on the server. The key is not shown, logged or passed on a command line.
# - Asks which provider: Amazon SES, Resend, Brevo, or any other mail server.
# - Writes the settings into backend/.env, restarts the API and sends one test email.
# Mail leaves as "ZAMCOPS <no-reply@zamcopsportal.org>", so verify zamcopsportal.org with the provider first.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${ENV_FILE:-backend/.env}"
DC="docker compose -p zamcops-goodfaith -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"
HOST="${SMTP_HOST:-}"
PORT="${SMTP_PORT:-587}"

[ -f "$ENV" ] || { echo "$ENV not found. Install the portal first."; exit 1; }
if [ -z "$HOST" ]; then
  echo "Which provider?  1) Amazon SES  2) Resend  3) Brevo  4) Another"
  read -rp "Number: " P
  case "$P" in
    1) read -rp "AWS region (for example eu-west-1): " REGION; HOST="email-smtp.$REGION.amazonaws.com";;
    2) HOST=smtp.resend.com; echo "For Resend the SMTP login is the word: resend";;
    3) HOST=smtp-relay.brevo.com;;
    4) read -rp "Mail server address: " HOST;;
    *) echo "Choose 1, 2, 3 or 4. Nothing was changed."; exit 1;;
  esac
fi
echo "Mail server: $HOST, port $PORT"
read -rp "SMTP login: " LOGIN
read -rsp "SMTP key (nothing shows while you type or paste): " KEY; echo
read -rp "Send the test email to: " TO
read -rp "Emails your plan allows per day (Enter if it has no daily limit): " LIMIT
LIMIT="${LIMIT//[, ]/}"; LIMIT="${LIMIT:-0}"
case "$LIMIT" in *[!0-9]*) echo "The daily limit must be a number. Nothing was changed."; exit 1;; esac
[ -n "$LOGIN" ] && [ -n "$KEY" ] && [ -n "$TO" ] || { echo "All three are needed. Nothing was changed."; exit 1; }
# Docker reads this file itself, so characters it treats specially would silently change the key.
for V in "$LOGIN" "$KEY" "$HOST" "$PORT"; do
  case "$V" in *[[:space:]\'\"\$\#\\\`]*) echo "The login or key has a space, quote, \$, # or backslash. Create another key. Nothing was changed."; exit 1;; esac
done

umask 077
TMP=$(mktemp "$ENV.XXXXXX"); trap 'rm -f "$TMP"' EXIT
grep -v -E '^(EMAIL_HOST|EMAIL_PORT|EMAIL_HOST_USER|EMAIL_HOST_PASSWORD|EMAIL_USE_TLS|EMAIL_USE_SSL|EMAIL_DAILY_LIMIT)=' "$ENV" > "$TMP" || true
[ -z "$(tail -c1 "$TMP")" ] || echo >> "$TMP"
if [ "$PORT" = 465 ]; then TLS=False; SSL=True; else TLS=True; SSL=False; fi
printf '%s\n' "EMAIL_HOST=$HOST" "EMAIL_PORT=$PORT" "EMAIL_HOST_USER=$LOGIN" "EMAIL_HOST_PASSWORD=$KEY" "EMAIL_USE_TLS=$TLS" "EMAIL_USE_SSL=$SSL" "EMAIL_DAILY_LIMIT=$LIMIT" >> "$TMP"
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
if $DC exec -T backend python manage.py send_branded_test "$TO"; then
  echo "The mail server accepted the test email. Check that inbox, and its spam folder."
else
  echo "The test email was refused. The last line above says why: usually a wrong key, or zamcopsportal.org not verified yet."; exit 1
fi
