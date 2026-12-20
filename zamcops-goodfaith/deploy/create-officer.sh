#!/usr/bin/env bash
# Create a staff officer. Usage:
#   bash create-officer.sh EMAIL ROLE First_Last
# ROLE: MEMBERSHIP_OFFICER | PUBLISHER_OFFICER | REPERTOIRE_OFFICER | FINANCE_OFFICER
# Underscores in the name become spaces (so no quoting is needed in PowerShell).
# The officer signs in at /staff/login with the temporary password printed here, then sets up two-factor.
set -euo pipefail
[ $# -ge 3 ] || { echo "usage: bash create-officer.sh EMAIL ROLE First_Last"; exit 2; }
BASE="${BASE:-/opt/zamcops-goodfaith}"
cd "$BASE/src/zamcops-goodfaith"
NAME="${3//_/ }"
docker compose -p zamcops-goodfaith -f docker-compose.prod.yml -f deploy/docker-compose.server.yml \
  exec -T backend python manage.py create_officer --email "$1" --role "$2" --name "$NAME"
