#!/usr/bin/env bash
# Connect the portal to the ZAMCOPS Lenco account.
#   bash deploy/lenco-setup.sh          connect, or change the key or who can pay
#   bash deploy/lenco-setup.sh off      close online payment again
# - Asks for the Lenco API token here on the server. It is not shown, logged or passed on a command line.
# - Checks the token with Lenco before anything is saved. This check only reads; no money moves.
# - Starts in test mode: only the accounts you name can pay. Other members see no change.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${ENV_FILE:-backend/.env}"
DC="docker compose -p zamcops-goodfaith -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"
DOMAIN="${DOMAIN:-members.zamcopsportal.org}"

[ -f "$ENV" ] || { echo "$ENV not found. Install the portal first."; exit 1; }
[ -w "$ENV" ] || { echo "You may not change $ENV. Run this again with sudo."; exit 1; }
save() {  # the settings to write are the arguments; every old payment setting is dropped first
  umask 077
  TMP=$(mktemp "$ENV.XXXXXX"); trap 'rm -f "$TMP"' EXIT
  grep -v -E '^(PAYMENT_PROVIDER|LENCO_API_KEY|LENCO_API_URL|PAYMENTS_LIVE|PAYMENT_TEST_EMAILS)=' "$ENV" > "$TMP" || true
  [ -z "$(tail -c1 "$TMP")" ] || echo >> "$TMP"
  [ $# = 0 ] || printf '%s\n' "$@" >> "$TMP"
  cat "$TMP" > "$ENV"; chmod 600 "$ENV"
}
restart() {
  $DC up -d backend celery
  echo "Waiting for the API"
  for _ in $(seq 1 30); do
    if $DC exec -T backend python manage.py check >/dev/null 2>&1; then return 0; fi
    sleep 3
  done
  echo "The API did not start. See: $DC logs --tail 60 backend"; exit 1
}

if [ "${1:-}" = off ]; then
  # The key stays: Lenco may still report on payments already started.
  KEY=$(grep -E '^LENCO_API_KEY=' "$ENV" | tail -1 | cut -d= -f2- || true)
  [ -n "$KEY" ] || { echo "Lenco is not connected. Nothing was changed."; exit 0; }
  API=$(grep -E '^LENCO_API_URL=' "$ENV" | tail -1 | cut -d= -f2- || true)
  save "PAYMENT_PROVIDER=apps.payments.providers.lenco.LencoProvider" "LENCO_API_KEY=$KEY" "LENCO_API_URL=${API:-https://api.lenco.co/access/v2}" "PAYMENTS_LIVE=False" "PAYMENT_TEST_EMAILS="
  restart; echo "Online payment is closed for everyone."; exit 0
fi

echo "Which Lenco system?  1) Sandbox, pretend money  2) Live, real money"
read -rp "Number: " SYS
case "$SYS" in
  1) API=https://sandbox.lenco.co/access/v2;;
  2) API=https://api.lenco.co/access/v2;;
  *) echo "Choose 1 or 2. Nothing was changed."; exit 1;;
esac
echo "Paste the SECRET API token for that system, not the public key (the one that starts with pub-)."
read -rsp "Lenco API token (nothing shows while you paste): " KEY; echo
[ -n "$KEY" ] || { echo "No token given. Nothing was changed."; exit 1; }
# Docker reads this file itself, so characters it treats specially would silently change the token.
case "$KEY" in pub-*) echo "That is the public key. The portal needs the secret API token. Nothing was changed."; exit 1;; esac
case "$KEY" in *[!A-Za-z0-9._~+/=-]*) echo "The token has a character that does not belong in one. Copy it again. Nothing was changed."; exit 1;; esac
CODE=$(printf 'header = "Authorization: Bearer %s"\n' "$KEY" | curl -s -o /dev/null -w '%{http_code}' --max-time 30 -A MemberPortal/1.0 -K - "$API/accounts" || true)
case "$CODE" in
  200) echo "Lenco accepted the token.";;
  401|403) echo "Lenco refused the token (answer $CODE). Nothing was changed."; exit 1;;
  *) echo "Lenco did not answer as expected (answer $CODE). Nothing was changed. Try again later."; exit 1;;
esac

if [ "$SYS" = 1 ]; then
  echo "Sandbox: only test accounts can pay. A pretend payment counts as paid on that account, so do not name a real member."
  WHO=1
else
  echo "Who can pay online?  1) Only test accounts  2) Every member"
  read -rp "Number: " WHO
fi
LIVE=False; EMAILS=""
case "$WHO" in
  1) read -rp "Email of each test account, with commas between them: " EMAILS; EMAILS="${EMAILS// /}"
     [[ "$EMAILS" =~ ^[A-Za-z0-9._%+,@-]+$ && "$EMAILS" == *@* ]] || { echo "Those do not look like email addresses. Nothing was changed."; exit 1; };;
  2) read -rp "Every member will be charged real money. Type OPEN to go on: " SURE
     [ "$SURE" = OPEN ] || { echo "Nothing was changed."; exit 1; }; LIVE=True;;
  *) echo "Choose 1 or 2. Nothing was changed."; exit 1;;
esac
save "PAYMENT_PROVIDER=apps.payments.providers.lenco.LencoProvider" "LENCO_API_KEY=$KEY" "LENCO_API_URL=$API" "PAYMENTS_LIVE=$LIVE" "PAYMENT_TEST_EMAILS=$EMAILS"
unset KEY
echo "Saved to $ENV (token not shown)."
restart
$DC exec -T backend python manage.py lenco_check
echo
echo "In the Lenco dashboard (Lenco Pay section), set the webhook address to:"
echo "  https://$DOMAIN/api/zam/payments/webhook/"
echo
if [ "$SYS" = 1 ]; then Q="Try one pretend payment now?"; else Q="Take one small REAL payment from your own phone now?"; fi
read -rp "$Q (yes/no): " T
if [ "$T" = yes ]; then $DC exec backend python manage.py lenco_test_payment; fi
