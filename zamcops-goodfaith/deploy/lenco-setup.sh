#!/usr/bin/env bash
# Connect the portal to the ZAMCOPS Lenco account.
#   bash deploy/lenco-setup.sh          connect, or change the key or who can pay
#   bash deploy/lenco-setup.sh webhook  save the webhook secret key Lenco shows
#   bash deploy/lenco-setup.sh fees     type the agreed service fee amounts (kept on this server only)
#   bash deploy/lenco-setup.sh split    move the service fee to its own Lenco account after each payment
#   bash deploy/lenco-setup.sh payouts  let officers pay members from the Lenco account ("payouts off" stops it)
#   bash deploy/lenco-setup.sh bank     the one ZAMCOPS bank account the general manager can send money to ("bank off" removes it)
#   bash deploy/lenco-setup.sh open     every member can pay online, with the key already saved
#   bash deploy/lenco-setup.sh test     only test accounts can pay, nothing else changes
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
OLD='PAYMENT_PROVIDER|LENCO_API_KEY|LENCO_WEBHOOK_SECRET|LENCO_API_URL|PAYMENTS_LIVE|PAYMENT_TEST_EMAILS'
value() { grep -E "^$1=" "$ENV" | tail -1 | cut -d= -f2- || true; }
save() {  # the settings to write are the arguments; the settings named in OLD are dropped first
  umask 077
  TMP=$(mktemp "$ENV.XXXXXX"); trap 'rm -f "$TMP"' EXIT
  grep -v -E "^($OLD)=" "$ENV" > "$TMP" || true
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

case "${1:-}" in ""|webhook|fees|split|payouts|bank|open|test|off) ;; *) echo "There is no \"$1\" step. If it is new, first run: bash deploy/update.sh"; echo "Nothing was changed."; exit 1;; esac

clean() { case "$1" in *[!A-Za-z0-9._~+/=-]*) echo "That has a character that does not belong in a key. Copy it again. Nothing was changed."; exit 1;; esac; }

if [ "${1:-}" = webhook ]; then
  [ -n "$(value LENCO_API_KEY)" ] || { echo "Connect Lenco first: bash deploy/lenco-setup.sh"; exit 1; }
  read -rsp "Webhook secret key from the Lenco dashboard (nothing shows while you paste): " HOOK; echo
  [ -n "$HOOK" ] || { echo "No key given. Nothing was changed."; exit 1; }
  clean "$HOOK"
  OLD=LENCO_WEBHOOK_SECRET; save "LENCO_WEBHOOK_SECRET=$HOOK"; unset HOOK
  restart; echo "Webhook secret key saved (not shown)."; exit 0
fi
test_emails() {
  read -rp "Email of each test account, with commas between them: " EMAILS; EMAILS="${EMAILS// /}"
  [[ "$EMAILS" =~ ^[A-Za-z0-9._%+,@-]+$ && "$EMAILS" == *@* ]] || { echo "Those do not look like email addresses. Nothing was changed."; exit 1; }
}
if [ "${1:-}" = test ]; then
  test_emails
  OLD='PAYMENTS_LIVE|PAYMENT_TEST_EMAILS'; save "PAYMENTS_LIVE=False" "PAYMENT_TEST_EMAILS=$EMAILS"
  restart; $DC exec -T backend python manage.py lenco_check; exit 0
fi
if [ "${1:-}" = open ]; then
  case "$(value LENCO_API_URL)" in *sandbox*|"") echo "Connect the live Lenco system first: bash deploy/lenco-setup.sh"; exit 1;; esac
  [ -n "$(value LENCO_API_KEY)" ] || { echo "Connect Lenco first: bash deploy/lenco-setup.sh"; exit 1; }
  [ -n "$(value SERVICE_FEE_MEMBER)" ] || { echo "The service fees are not on this server yet. First run: bash deploy/lenco-setup.sh fees"; echo "Nothing was changed."; exit 1; }
  read -rp "Anyone who opens an account will be charged real money. Type OPEN to go on: " SURE
  [ "$SURE" = OPEN ] || { echo "Nothing was changed."; exit 1; }
  OLD='PAYMENTS_LIVE|PAYMENT_TEST_EMAILS'; save "PAYMENTS_LIVE=True" "PAYMENT_TEST_EMAILS="
  restart; $DC exec -T backend python manage.py lenco_check
  echo "Every member can now pay online. To go back to test accounts only: bash deploy/lenco-setup.sh test"; exit 0
fi
if [ "${1:-}" = fees ]; then
  ask() { read -rp "$1: K" N; [[ "$N" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || { echo "Type an amount such as 3 or 3.50. Nothing was changed."; exit 1; }; }
  ask "Fee in one composer or author registration or activation"; A=$N
  ask "Fee for each year a publisher pays"; B=$N
  ask "Fee for each block of up to 10 songs, one song or one album"; C=$N
  OLD='SERVICE_FEE_MEMBER|SERVICE_FEE_PUBLISHER_YEAR|SERVICE_FEE_SONG_BLOCK'
  save "SERVICE_FEE_MEMBER=$A" "SERVICE_FEE_PUBLISHER_YEAR=$B" "SERVICE_FEE_SONG_BLOCK=$C"
  restart; echo "Fees saved. They count from the next payment."; exit 0
fi
if [ "${1:-}" = split ]; then
  case "$(value LENCO_API_URL)" in *sandbox*|"") echo "Connect the live Lenco system first: bash deploy/lenco-setup.sh"; exit 1;; esac
  mapfile -t ROWS < <($DC exec -T backend python manage.py lenco_accounts | tr -d '\r')
  [ "${#ROWS[@]}" -ge 2 ] || { echo "The token does not see two accounts. Nothing was changed."; exit 1; }
  for i in "${!ROWS[@]}"; do echo "  $((i+1))) ${ROWS[$i]#*|}"; done
  pick() { read -rp "$1 (number): " N; [[ "$N" =~ ^[0-9]+$ ]] && [ "$N" -ge 1 ] && [ "$N" -le "${#ROWS[@]}" ] || { echo "Choose a number from the list. Nothing was changed."; exit 1; }; }
  pick "Which account receives the members' payments"; M="${ROWS[$((N-1))]}"
  pick "Which account receives the service fee"; F="${ROWS[$((N-1))]}"
  [ "$M" != "$F" ] || { echo "Those are the same account. Nothing was changed."; exit 1; }
  read -rp "Reference of a real payment that was PAID, to check where the money lands: " R
  [[ "$R" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "That is not a payment reference. Nothing was changed."; exit 1; }
  GOT=$($DC exec -T backend python manage.py lenco_accounts --payment "$R" | tr -d '\r')
  if [ "$GOT" != "${M%%|*}" ]; then
    WHERE="an account Lenco did not name"; for X in "${ROWS[@]}"; do if [ "$GOT" = "${X%%|*}" ]; then WHERE="${X#*|}"; fi; done
    echo "That payment landed in: $WHERE. Members' payments must land in: ${M#*|}."
    echo "Ask Lenco to settle collections there first. Nothing was changed."; exit 1
  fi
  echo "Payments land in ${M#*|}, as they should."
  read -rp "Move K1 of REAL money from ${M#*|} to ${F#*|} as a test? (yes/no): " T
  [ "${T,,}" = yes ] || { echo "Nothing was changed."; exit 1; }
  OLD='LENCO_MAIN_ACCOUNT|LENCO_FEE_ACCOUNT|LENCO_SPLIT'
  save "LENCO_MAIN_ACCOUNT=${M%%|*}" "LENCO_FEE_ACCOUNT=${F%%|*}" "LENCO_SPLIT=False"
  restart
  $DC exec -T backend python manage.py lenco_split_test || { echo "The split stays off."; exit 1; }
  save "LENCO_MAIN_ACCOUNT=${M%%|*}" "LENCO_FEE_ACCOUNT=${F%%|*}" "LENCO_SPLIT=True"
  restart
  CRON="23 3 * * * cd $(pwd) && $DC exec -T backend python manage.py move_service_fees >/dev/null 2>&1"
  { crontab -l 2>/dev/null | grep -v move_service_fees || true; echo "$CRON"; } | crontab -
  echo "The split is on. Fees move about a minute after each payment, and a nightly run at 03:23 catches any left over."; exit 0
fi
if [ "${1:-}" = payouts ]; then
  if [ "${2:-}" = off ]; then
    OLD=LENCO_PAYOUTS; save "LENCO_PAYOUTS=False"; restart
    echo "New payments to members are stopped. Any already approved are still followed to the end."; exit 0
  fi
  case "$(value LENCO_API_URL)" in *sandbox*|"") echo "Connect the live Lenco system first: bash deploy/lenco-setup.sh"; exit 1;; esac
  [ "$(value LENCO_SPLIT)" = True ] || { echo "Turn on the split first: bash deploy/lenco-setup.sh split"; exit 1; }
  read -rp "Service fee on what members are paid, in percent (kept on this server only): " N
  [[ "$N" =~ ^[0-9](\.[0-9]{1,2})?$ ]] || { echo "Type a percentage from 0 to 9.99. Nothing was changed."; exit 1; }
  read -rp "Most that may be paid to members in one day: K" L
  [[ "$L" =~ ^[0-9]{1,7}$ ]] && [ "$L" -gt 0 ] || { echo "Type a whole amount without commas, such as 5000. Nothing was changed."; exit 1; }
  read -rp "Officers will be able to send REAL money, up to K$L a day. Type SEND to go on: " SURE
  [ "$SURE" = SEND ] || { echo "Nothing was changed."; exit 1; }
  OLD='LENCO_PAYOUTS|SERVICE_FEE_PAYOUT_PERCENT|PAYOUT_DAILY_LIMIT'
  save "LENCO_PAYOUTS=True" "SERVICE_FEE_PAYOUT_PERCENT=$N" "PAYOUT_DAILY_LIMIT=$L"
  restart; echo "Paying members is on. The finance officer releases money and the distributions officer pays it out."; exit 0
fi
if [ "${1:-}" = bank ]; then
  OLD='ZAMCOPS_BANK_ID|ZAMCOPS_BANK_ACCOUNT'
  if [ "${2:-}" = off ]; then save; restart; echo "Money can no longer be sent to the bank from the portal."; exit 0; fi
  case "$(value LENCO_API_URL)" in *sandbox*|"") echo "Connect the live Lenco system first: bash deploy/lenco-setup.sh"; exit 1;; esac
  [ -n "$(value LENCO_MAIN_ACCOUNT)" ] || { echo "Turn on the split first: bash deploy/lenco-setup.sh split"; exit 1; }
  read -rp "Name of the bank [Stanbic]: " B; B="${B:-Stanbic}"
  [[ "$B" =~ ^[A-Za-z\ ]+$ ]] || { echo "Type the name of the bank in letters only. Nothing was changed."; exit 1; }
  mapfile -t ROWS < <($DC exec -T backend python manage.py lenco_bank --find "$B" | tr -d '\r')
  [ "${#ROWS[@]}" -ge 1 ] || { echo "Lenco lists no bank with that name. Nothing was changed."; exit 1; }
  for i in "${!ROWS[@]}"; do echo "  $((i+1))) ${ROWS[$i]#*|}"; done
  N=1; [ "${#ROWS[@]}" = 1 ] || read -rp "Which bank (number): " N
  [[ "$N" =~ ^[0-9]+$ ]] && [ "$N" -ge 1 ] && [ "$N" -le "${#ROWS[@]}" ] || { echo "Choose a number from the list. Nothing was changed."; exit 1; }
  B="${ROWS[$((N-1))]}"
  read -rp "ZAMCOPS account number at ${B#*|}: " A; A="${A// /}"
  [[ "$A" =~ ^[0-9]{6,20}$ ]] || { echo "An account number has digits only. Nothing was changed."; exit 1; }
  WHO=$(printf '%s\n' "$A" | $DC exec -T backend python manage.py lenco_bank --bank "${B%%|*}" | tr -d '\r') || WHO=""
  [ -n "$WHO" ] || { echo "Lenco does not find that account. Nothing was changed."; exit 1; }
  echo "Account holder: $WHO"
  read -rp "Money can then be sent to this account and to no other. Is this the ZAMCOPS account? (yes/no): " Y
  [ "${Y,,}" = yes ] || { echo "Nothing was changed."; exit 1; }
  save "ZAMCOPS_BANK_ID=${B%%|*}" "ZAMCOPS_BANK_ACCOUNT=$A"
  restart; echo "The general manager can now send money to ${B#*|}."; exit 0
fi
if [ "${1:-}" = off ]; then
  # The key stays: Lenco may still report on payments already started.
  KEY=$(value LENCO_API_KEY)
  [ -n "$KEY" ] || { echo "Lenco is not connected. Nothing was changed."; exit 0; }
  API=$(value LENCO_API_URL)
  save "PAYMENT_PROVIDER=apps.payments.providers.lenco.LencoProvider" "LENCO_API_KEY=$KEY" "LENCO_WEBHOOK_SECRET=$(value LENCO_WEBHOOK_SECRET)" "LENCO_API_URL=${API:-https://api.lenco.co/access/v2}" "PAYMENTS_LIVE=False" "PAYMENT_TEST_EMAILS="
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
clean "$KEY"
CODE=$(printf 'header = "Authorization: Bearer %s"\n' "$KEY" | curl -s -o /dev/null -w '%{http_code}' --max-time 30 -A MemberPortal/1.0 -K - "$API/accounts" || true)
case "$CODE" in
  200) echo "Lenco accepted the token.";;
  401|403) echo "Lenco refused the token (answer $CODE). Nothing was changed."; exit 1;;
  *) echo "Lenco did not answer as expected (answer $CODE). Nothing was changed. Try again later."; exit 1;;
esac

read -rsp "Webhook secret key for that system, if the dashboard shows one (Enter to skip): " HOOK; echo
clean "$HOOK"

if [ "$SYS" = 1 ]; then
  echo "Sandbox: only test accounts can pay. A pretend payment counts as paid on that account, so do not name a real member."
  WHO=1
else
  echo "Who can pay online?  1) Only test accounts  2) Every member"
  read -rp "Number: " WHO
fi
LIVE=False; EMAILS=""
case "$WHO" in
  1) test_emails;;
  2) [ -n "$(value SERVICE_FEE_MEMBER)" ] || { echo "The service fees are not on this server yet. First run: bash deploy/lenco-setup.sh fees"; echo "Nothing was changed."; exit 1; }
     read -rp "Every member will be charged real money. Type OPEN to go on: " SURE
     [ "$SURE" = OPEN ] || { echo "Nothing was changed."; exit 1; }; LIVE=True;;
  *) echo "Choose 1 or 2. Nothing was changed."; exit 1;;
esac
save "PAYMENT_PROVIDER=apps.payments.providers.lenco.LencoProvider" "LENCO_API_KEY=$KEY" "LENCO_WEBHOOK_SECRET=$HOOK" "LENCO_API_URL=$API" "PAYMENTS_LIVE=$LIVE" "PAYMENT_TEST_EMAILS=$EMAILS"
unset KEY HOOK
echo "Saved to $ENV (token not shown)."
restart
$DC exec -T backend python manage.py lenco_check
echo
echo "In the Lenco dashboard (Lenco Pay section), set the webhook address to:"
echo "  https://$DOMAIN/api/zam/payments/webhook/"
echo
if [ "$SYS" = 1 ]; then Q="Try one pretend payment now?"; else Q="Take one small REAL payment from your own phone now?"; fi
read -rp "$Q (yes/no): " T
if [ "${T,,}" = yes ]; then $DC exec backend python manage.py lenco_test_payment; fi
