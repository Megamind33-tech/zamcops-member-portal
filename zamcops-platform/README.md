# ZAMCOPS rights-holder membership & works registration platform

Django 5.2 + PostgreSQL. Composers, authors and music publishers join, pay, and register works and
rights ownership; five officer roles run the back office in the Django admin. No licensing, no
performer/label/recording-ownership membership, no distributors.

## Run locally
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1 DATABASE_URL=postgres://USER@localhost/zamcops
python manage.py migrate            # also seeds tariffs and the four officer groups
python manage.py createsuperuser    # SUPER_ADMIN
python manage.py runserver
python manage.py test tests         # 118 tests, run against PostgreSQL
```
Staff console: `/staff/`. Give a person a role by adding them to one of the groups
`MEMBERSHIP_OFFICER`, `REPERTOIRE_OFFICER`, `FINANCE_OFFICER`, `PUBLISHER_OFFICER` and ticking "staff".
The groups' permissions are re-applied from `core/roles.py` after every migration.

## Deploy
1. Copy `.env.example` to `.env`; set a secret key, hosts, `DATABASE_URL`, a `PRIVATE_MEDIA_ROOT` outside the web root.
2. `python manage.py migrate && python manage.py collectstatic --noinput`, run under gunicorn behind nginx/Caddy with HTTPS
   (cookies, HSTS and SSL redirect switch on when `DJANGO_DEBUG` is empty; `manage.py check --deploy` is clean apart from HSTS preload, left off on purpose).
3. Back up PostgreSQL **and** `PRIVATE_MEDIA_ROOT` together.
4. Set a real `PAYMENT_PROVIDER` (see below). The mock provider is only reachable when `DEBUG` is on.
5. Set `PAYMENT_WEBHOOK_SECRET`; without it, webhooks are refused.
6. Run `python -c "from memberships.services import sweep_lapsed"`-style sweeps daily (cron: `manage.py shell -c "from memberships.services import sweep_lapsed; sweep_lapsed()"`).

## Payments
`payments/providers/base.py` is the whole contract: `initiate`, `verify` (server-to-server), `parse_webhook` (signature checked).
`payments.services.confirm_payment` is the only code that marks a payment paid; it checks the amount and currency, needs a provider
transaction id, and is idempotent. A browser returning to the status page triggers a *verify*, never a "success".

## Layout
`core` users, roles, audit log, sequences, private storage, upload validation · `memberships` tariffs, members, periods, duplicate rules ·
`payments` payments, transactions, receipts, refunds, technology-fee ledger, reconciliation · `repertoire` works, contributors, rights claims, ISWC, catalogues ·
`portal` the public rights-holder site and staff-only private file views.
