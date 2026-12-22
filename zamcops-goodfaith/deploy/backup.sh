#!/usr/bin/env bash
# Nightly backup of the portal: the database and every uploaded document, locked on this server and then copied to a
# Backblaze B2 bucket. The storage company only ever holds locked files. WIPO Connect is not part of this.
#   sudo bash deploy/backup.sh setup          connect the storage, make the first backup, prove it opens, start the nightly job
#   sudo bash deploy/backup.sh                make a backup now (what the nightly job runs)
#   sudo bash deploy/backup.sh test           fetch the newest backup and open it in a throwaway database
#   sudo bash deploy/backup.sh status         when the last good backup was, and what is stored
#   sudo bash deploy/backup.sh fetch FOLDER   bring the newest database and all documents back, unlocked, into FOLDER
# Kept: 14 days on this server; 35 days in the storage, and the first of each month for 400 days. Documents are never removed.
# The storage key and backup password live in /etc/zamcops-backup, readable by root only. The private settings in
# backend/.env (payment keys and so on) are left out of the backup on purpose.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
BASE="${BASE:-/opt/zamcops-goodfaith}"
CONF="${BACKUP_CONF:-/etc/zamcops-backup}"
CRON="${BACKUP_CRON:-/etc/cron.d}"
PROJECT="zamcops-goodfaith"
DC="docker compose -p $PROJECT -f docker-compose.prod.yml -f deploy/docker-compose.server.yml"
RC="rclone --config $CONF/rclone.conf --retries 3 --low-level-retries 10"
MODE="${1:-run}"
STEP="starting"
WORK=""
SCRATCH="backup_check"

die() { echo "STOPPED: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "Run this with sudo."
sql() { $DC exec -T db psql -U gfrm -v ON_ERROR_STOP=1 -qAt "$@" </dev/null; }

finish() {
  code=$?
  [ -z "$WORK" ] || rm -rf "$WORK"
  [ $code = 0 ] && return
  case "$MODE" in run|nightly) ;; *) return;; esac
  echo "$(date '+%F %T') FAILED while $STEP" | tee -a "$BASE/backup.log" >&2
  [ "$MODE" = nightly ] || return 0
  $DC exec -T backend python manage.py backup_failed "$STEP" </dev/null || echo "The warning email could not be sent." >&2
}
trap finish EXIT

connected() { [ -f "$CONF/rclone.conf" ] || die "The backup is not set up yet. Run: sudo bash deploy/backup.sh setup"; }
newest() { $RC lsf locked:database --files-only | sort | tail -1; }
folder() { docker volume inspect -f '{{.Mountpoint}}' "${PROJECT}_$1"; }

backup() {
  exec 9>"$CONF/lock"; flock -n 9 || die "Another backup is still running."
  mkdir -p "$BASE/backups"
  local name dump part
  name="gfrm-$(date +%F).sql.gz"; dump="$BASE/backups/$name"; part="$dump.part"
  STEP="saving the database"
  $DC exec -T db pg_dump -U gfrm gfrm </dev/null | gzip > "$part"
  # Read once in full: a dump that was cut short has no closing line.
  zcat "$part" | tail -n 20 | grep "PostgreSQL database dump complete" >/dev/null || die "The database copy is not complete."
  mv "$part" "$dump"
  STEP="copying the database to the storage"
  $RC copyto "$dump" "locked:database/$name"
  STEP="copying the documents to the storage"
  local v at
  for v in private_data media_data; do
    at=$(folder "$v")
    [ -d "$at" ] || die "The folder of uploaded documents was not found."
    $RC copy "$at" "locked:documents/$v"
  done
  STEP="removing old copies"
  find "$BASE/backups" -name 'gfrm-*.sql.gz' -mtime +14 -delete
  $RC delete locked:database --min-age 35d --exclude 'gfrm-*-01.sql.gz'
  $RC delete locked:database --min-age 400d
  date '+%F %T' > "$CONF/last-good"
  echo "$(date '+%F %T') backed up $name" | tee -a "$BASE/backup.log"
}

check() {
  local name members one at
  STEP="opening the stored backup to test it"
  WORK=$(mktemp -d)
  name=$(newest); [ -n "$name" ] || die "There is no backup in the storage."
  $RC copyto "locked:database/$name" "$WORK/db.sql.gz"
  sql -d postgres -c "SET client_min_messages = warning" -c "DROP DATABASE IF EXISTS $SCRATCH" -c "CREATE DATABASE $SCRATCH"
  if ! zcat "$WORK/db.sql.gz" | $DC exec -T db psql -U gfrm -v ON_ERROR_STOP=1 -q -d "$SCRATCH" >/dev/null; then
    sql -d postgres -c "DROP DATABASE IF EXISTS $SCRATCH"; die "The stored database did not open."
  fi
  members=$(sql -d "$SCRATCH" -c "SELECT count(*) FROM memberships_member") || members=""
  sql -d postgres -c "DROP DATABASE IF EXISTS $SCRATCH"
  [ -n "$members" ] || die "The stored database opened, but the members were not in it."
  at=$(folder private_data)
  one=$(cd "$at" && find . -type f -mmin +1440 | shuf -n 1)
  if [ -n "$one" ]; then
    $RC copyto "locked:documents/private_data/${one#./}" "$WORK/one"
    cmp -s "$WORK/one" "$at/$one" || die "A stored document is not the same as the one on this server."
  fi
  rm -rf "$WORK"; WORK=""
  echo "$(date '+%F %T') tested $name: it opens and holds $members members" | tee -a "$BASE/backup.log"
}

setup() {
  local id key bucket p1 p2 a b
  [ ! -f "$CONF/rclone.conf" ] || { read -rp "The backup is already set up. Type REPLACE to enter new details: " a; [ "$a" = REPLACE ] || { echo "Nothing was changed."; exit 0; }; }
  command -v rclone >/dev/null || { echo "Installing the copying tool..."; apt-get update -qq && apt-get install -y -qq rclone >/dev/null; }
  read -rp "Bucket name: " bucket
  [[ "$bucket" =~ ^[A-Za-z0-9-]{6,63}$ ]] || die "That is not a bucket name. Nothing was changed."
  read -rp "keyID: " id
  read -rsp "applicationKey (nothing shows while you type or paste): " key; echo
  [[ "$id" =~ ^[A-Za-z0-9]+$ && "$key" =~ ^[A-Za-z0-9+/=_-]+$ ]] || die "The keyID or applicationKey is not right. Nothing was changed."
  echo "Now the backup password. Write it on paper first: without it nobody, including us, can open a backup."
  read -rsp "Backup password (at least 20 characters, such as 5 random words): " p1; echo
  [ ${#p1} -ge 20 ] || die "That is too short. Nothing was changed."
  read -rsp "The same password again: " p2; echo
  [ "$p1" = "$p2" ] || die "The two passwords are different. Nothing was changed."
  mkdir -p "$CONF"; chmod 700 "$CONF"
  WORK=$(mktemp -d "$CONF/new.XXXXXX")
  cat > "$WORK/rclone.conf" <<CONFEOF
[store]
type = b2
account = $id
key = $key
hard_delete = true

[locked]
type = crypt
remote = store:$bucket/portal
password = $(printf '%s' "$p1" | rclone obscure -)
CONFEOF
  a=$(rclone --config "$WORK/rclone.conf" lsf "store:$bucket" 2>"$WORK/why") || { tail -2 "$WORK/why" >&2; die "The storage did not accept those details. Nothing was changed."; }
  if [ -n "$a" ]; then
    b=$(rclone --config "$WORK/rclone.conf" lsf locked: 2>/dev/null || true)
    [ -n "$b" ] || die "This bucket already holds files that this password does not open. Nothing was changed."
    echo "This bucket already holds backups, and the password opens them."
    read -rp "Is this a new server that still needs its old data back? (yes/no): " a
    if [ "$a" = yes ]; then
      mv "$WORK/rclone.conf" "$CONF/rclone.conf"
      echo "Connected. The nightly job was not started. Bring the data back with: sudo bash deploy/backup.sh fetch FOLDER"; exit 0
    fi
    [ "$a" = no ] || die "Answer yes or no. Nothing was changed."
  fi
  mv "$WORK/rclone.conf" "$CONF/rclone.conf"
  rm -rf "$WORK"; WORK=""
  echo "Making the first backup..."; backup
  echo "Testing it..."; check
  cat > "$CRON/zamcops-backup" <<CRONEOF
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
30 1 * * * root bash $(pwd)/deploy/backup.sh nightly >/dev/null 2>&1
CRONEOF
  chmod 644 "$CRON/zamcops-backup"
  # This job takes the place of the database copy that server-setup.sh scheduled.
  [ ! -f "$CRON/zamcops-goodfaith" ] || sed -i '/pg_dump/d' "$CRON/zamcops-goodfaith"
  echo "The backup is on. It runs every night at 01:30, and officers with full access get an email if it fails."
}

case "$MODE" in
  setup) setup;;
  run) connected; backup;;
  nightly) connected; backup; [ "$(date +%u)" != 7 ] || check;;
  test) connected; check;;
  status)
    connected
    echo "Last good backup: $(cat "$CONF/last-good" 2>/dev/null || echo never)"
    echo "Newest in the storage: $(newest)"
    echo "Database copies: $($RC lsf locked:database --files-only | wc -l)"
    $RC size locked:documents;;
  fetch)
    connected; to="${2:-}"; [ -n "$to" ] || die "Say which folder, such as: sudo bash deploy/backup.sh fetch /root/portal-backup"
    [ ! -e "$to" ] || die "$to is already there. Choose a new folder."
    mkdir -p "$to"; name=$(newest); [ -n "$name" ] || die "There is no backup in the storage."
    $RC copyto "locked:database/$name" "$to/$name"; $RC copy locked:documents "$to/documents"
    echo "The database ($name) and the documents are in $to. They are not locked there: delete the folder when you are done.";;
  *) die "Use setup, test, status or fetch, or nothing to back up now.";;
esac
