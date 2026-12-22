#!/usr/bin/env bash
# First-time install of ZAMCOPS Good Faith on the shared server, next to the live portal.
# It never touches the live portal's containers, database, volumes or web-server sites.
# Works with Apache or nginx, whichever already serves port 80.
#
#   DOMAIN   public hostname (DNS must already point at this server)   default members.zamcopsportal.org
#   BASE     install folder                                            default /opt/zamcops-goodfaith
#
# Secrets are generated here, written to files only the deploy user can read, and never printed.
set -euo pipefail

DOMAIN="${DOMAIN:-members.zamcopsportal.org}"
BASE="${BASE:-/opt/zamcops-goodfaith}"
APP="$BASE/src/zamcops-goodfaith"
PROJECT="zamcops-goodfaith"
API_PORT=8100
WEB_PORT=3110
DC="docker compose -p $PROJECT -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"

mkdir -p "$BASE"
exec > >(tee -a "$BASE/setup.log") 2>&1
step() { printf '\n==> %s\n' "$*"; }
die()  { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

step "Pre-flight checks"
[ -d "$APP" ] || die "Expected the code at $APP"
command -v docker >/dev/null || die "docker is not installed"
docker compose version >/dev/null || die "docker compose is not available"
docker info >/dev/null 2>&1 || die "this user cannot talk to docker"
sudo -n true 2>/dev/null || die "this user needs passwordless sudo (for the web server and certbot)"
FREE_GB=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
[ "$FREE_GB" -ge 6 ] || die "only ${FREE_GB}G free on / (need at least 6G to build the images)"
getent hosts "$DOMAIN" >/dev/null || die "$DOMAIN does not resolve yet. Add its DNS A record first."
if ! docker ps --format '{{.Names}}' | grep -q "^$PROJECT-"; then
  for p in $API_PORT $WEB_PORT; do
    ss -ltn | grep -q ":$p " && die "port $p is already in use by something else"
  done
fi
cd "$APP"

step "Configuration files (created once; existing ones are kept)"
if [ ! -f .env ]; then
  ( umask 077
    printf 'POSTGRES_PASSWORD=%s\nPORTAL_API_URL=https://%s\n' "$(openssl rand -hex 24)" "$DOMAIN" > .env )
  echo "created $APP/.env"
fi
if [ ! -f backend/.env ]; then
  PG_PASS=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-)
  ( umask 077
    cat > backend/.env <<ENVEOF
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=$(openssl rand -hex 50)
DATABASE_URL=postgres://gfrm:${PG_PASS}@db:5432/gfrm
DJANGO_ALLOWED_HOSTS=$DOMAIN
CORS_ALLOWED_ORIGINS=https://$DOMAIN
DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN
DJANGO_CACHE_URL=redis://redis:6379/1
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/0
PUBLIC_SITE_URL=https://$DOMAIN
PRIVATE_MEDIA_ROOT=/app/private_media
MOCK_PROVIDER_ENABLED=False
ENVEOF
  )
  echo "created $APP/backend/.env"
fi
chmod 600 .env backend/.env

step "Building the images (the first build takes several minutes)"
$DC build backend
$DC build celery  # the worker has its own image; without this it keeps running old code
$DC build frontend

step "Starting the stack"
$DC up -d

step "Waiting for the API to answer"
OK=0
for i in $(seq 1 40); do
  if curl -fs -H 'X-Forwarded-Proto: https' -H "Host: $DOMAIN" "http://127.0.0.1:$API_PORT/api/health/" 2>/dev/null | grep -q '"database":true'; then OK=1; break; fi
  sleep 5
done
if [ "$OK" != 1 ]; then
  $DC logs --tail 60 backend || true
  die "the API did not become healthy. the web server was NOT changed. See the log above."
fi
echo "API is up and the database answers."

# Use whichever web server already owns port 80 on this machine. The other sites are never edited.
if systemctl is-active --quiet apache2; then WEB=apache; elif systemctl is-active --quiet nginx; then WEB=nginx; else die "neither apache2 nor nginx is running"; fi
command -v certbot >/dev/null || die "certbot is not installed (apt install certbot python3-certbot-$WEB)"

if [ "$WEB" = apache ]; then
  step "Apache: adding the $DOMAIN site (other sites are not touched)"
  sudo a2enmod -q proxy proxy_http headers >/dev/null
  SITE="/etc/apache2/sites-available/$DOMAIN.conf"
  [ -f "$SITE" ] || sed "s/@DOMAIN@/$DOMAIN/g" deploy/apache-members.conf | sudo tee "$SITE" >/dev/null
  sudo a2ensite -q "$DOMAIN.conf" >/dev/null
  if ! sudo apache2ctl configtest; then
    sudo a2dissite -q "$DOMAIN.conf" >/dev/null || true
    die "Apache rejected the configuration, so the new site was disabled again. Apache was not reloaded."
  fi
  sudo systemctl reload apache2
else
  step "nginx: adding the $DOMAIN site (other sites are not touched)"
  SITE="/etc/nginx/sites-available/$DOMAIN"
  [ -f "$SITE" ] || sed "s/@DOMAIN@/$DOMAIN/g" deploy/nginx-members.conf | sudo tee "$SITE" >/dev/null
  sudo ln -sf "$SITE" "/etc/nginx/sites-enabled/$DOMAIN"
  if ! sudo nginx -t; then
    sudo rm -f "/etc/nginx/sites-enabled/$DOMAIN"
    die "nginx rejected the configuration, so the new site was removed again. Other sites were not reloaded."
  fi
  sudo systemctl reload nginx
fi

step "HTTPS certificate"
ACCT_FLAG="--register-unsafely-without-email"
if sudo sh -c 'ls /etc/letsencrypt/accounts/*/directory/* >/dev/null 2>&1'; then ACCT_FLAG=""; fi
if sudo certbot --$WEB -d "$DOMAIN" --non-interactive --agree-tos $ACCT_FLAG --redirect; then
  echo "Certificate issued."
else
  echo "WARNING: certbot could not issue the certificate. The app is running but not reachable over HTTPS yet."
  echo "Check that $DOMAIN points at this server and that port 80 is reachable, then run:"
  echo "  sudo certbot --$WEB -d $DOMAIN --redirect"
fi

step "Daily jobs (registration-window sweep 02:00, database backup 01:30)"
mkdir -p "$BASE/backups"
sudo tee /etc/cron.d/zamcops-goodfaith >/dev/null <<CRONEOF
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
30 1 * * * $USER cd $APP && $DC exec -T db pg_dump -U gfrm gfrm | gzip > $BASE/backups/gfrm-\$(date +\%F).sql.gz && find $BASE/backups -name 'gfrm-*.sql.gz' -mtime +14 -delete
0 2 * * * $USER cd $APP && $DC exec -T backend python manage.py sweep_registrations >> $BASE/sweep.log 2>&1
CRONEOF
sudo chmod 644 /etc/cron.d/zamcops-goodfaith

step "Done"
$DC ps
cat <<DONE

ZAMCOPS Good Faith is installed at https://$DOMAIN
The live portal (zamcopsportal.org) was not changed.

Next:
  1. Create the first staff accounts (see the commands in the deployment notes).
  2. Sign in at https://$DOMAIN/staff/login and set up two-factor.
  3. Upload the General Manager's and Board Secretary's signatures at Staff > Signatures.
  4. Members cannot pay yet: no real payment provider is connected, and the mock gateway must stay OFF.
DONE
