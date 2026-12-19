# Implementation report

## Upstream / foundation
- **Django Music Publisher 26.9.1 (MIT)** is installed as a **dependency**, not forked. Only its ISWC/IPI check-digit validators are used (`core/identifiers.py`).
  Reason: its model is one publisher with its own writers; ZAMCOPS needs many rights holders, non-member contributors and separate ownership/administration records.
  Its CWR export is **not** wired in (deferred). Licence notices are untouched because no upstream code is copied.
- Django 5.2, PostgreSQL, server-rendered templates. Celery, Redis, MinIO and a JS frontend were **not** adopted: nothing needed them yet.

## Built and working (all covered by tests unless noted)
- Three categories only. Tariffs are database rows (staff-editable): composer/author K100 + K50, publisher K1,000 + K1,000, catalogue K250 per 10 songs (`ceil`), ISWC tariff present but off.
- Registration (composer, author, publisher): short first step, save-and-continue, consent + notice version, unique member numbers, duplicate prevention (exact ID/phone/email blocked by DB constraints; name+DOB flagged for staff).
- Payments: provider interface + mock provider; server-side verification; amount/currency check; replay and double-payment protection; receipts; refunds; reconciliation; K10 technology-fee ledger (composer/author only, reversed on full refund, never charged to members).
- Renewals: extend from old expiry within a 30-day grace, else from today; lapsing sweep.
- Works: alternative titles, contributors (non-members allowed), documents, optional audio reference, publisher on-behalf-of.
- Rights engine: creator ≠ copyright owner ≠ publisher owner ≠ administration mandate; per right + territory reconciliation to 100%; conflicts flagged; disputes block approval and cannot be overridden; incomplete ownership approvable only with a written note; assignments supersede (history kept).
- ISWC: existing / pending / assigned / rejected state machine with event history; format and check-digit validation; duplicates flagged; **never generates a number**; billing guard.
- Catalogues: CSV/XLSX import, template, downloadable problem report, delta fee payments, works never auto-approved.
- Staff: admin console with five roles (SUPER_ADMIN + four groups), officer-scoped lists, approve/reject actions with reasons, audit log of every admin and file action.
- Security: hashed passwords (min 10), CSRF, rate limits on registration/webhook, upload extension + magic-byte + size checks with a scanner hook, private storage with no URL, files served only via permission-checked staff views (`Cache-Control: no-store`, sandbox CSP).
- Member site: dashboard, application, payments, receipt, membership card with QR + public verify page (name/category/validity only), works, catalogues, notifications; light CSS for slow Android.

## Tests
118 tests, all passing against PostgreSQL 16 (`python manage.py test tests`).

## Not done / placeholders — be aware
- **No real payment provider.** Only the mock. A Zambian gateway (mobile money/card) must be written against `payments/providers/base.py`.
- **No email/SMS sending configured** (console backend). Password reset and notifications are in-app only until SMTP is set.
- **Malware scanner is a no-op hook** (`core.uploads.no_scan`); wire ClamAV or similar.
- **No audio range streaming/player for staff**; staff open files through a download-style view.
- Reviewers edit via the Django admin; there is no bespoke officer dashboard or CSV export of reports beyond the reconciliation function (not yet exposed as an admin page).
- Admin has no one-click assignment form (the `assign_claim` service exists and is tested).
- CWR export, ISWC agency API integration, and ISWC billing: deferred.
- Privacy notice text is a draft for ZAMCOPS/legal to approve. Official logo copied from the existing repo asset, not altered.
- Backups, HTTPS termination and the daily lapse sweep must be set up by the operator.
- Accessibility and low-bandwidth behaviour were checked only at a 360px viewport in one browser; no real-device testing.
- **No migration of the live Next.js/Prisma data and no cutover.** The old app is untouched and still the live system.
