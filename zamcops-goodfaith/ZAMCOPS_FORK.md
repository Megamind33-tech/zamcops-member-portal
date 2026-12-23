# ZAMCOPS fork of Good Faith

Forked from https://github.com/tedrubin80/goodfaith at commit `0f0e086539406a303ec0c8f508414d1d524d4963` (copied without history).
Licence: **GNU AGPL-3.0** (see LICENSE). This fork and everything merged into it remain AGPL-3.0; the complete corresponding
source must be offered to users of the deployed portal. Upstream copyright notices are retained.

## Step 1 (done): remove label-only features
Removed apps: royalties, splits, payments (artist payouts), erp, distribution, marketing, sync (licensing), ar, analytics.
Removed their API routes, frontend pages and nav entries, and the tests that covered only them (audit, core/export, notifications test modules and one accounts test were deleted and must be rewritten for the new domain).
Backend: `manage.py check` clean, 41 remaining tests pass. Frontend: `tsc --noEmit` clean.
Known leftovers: the retained dashboard components still call removed endpoints and will be rebuilt; `Label` is still the tenant concept (to become the publisher organisation); roles are still artist/manager/finance/ar/admin.

## Step 2 — frontend (member portal)

The Good Faith label UI was removed and replaced with a ZAMCOPS member portal (Next.js 16, App Router), talking to `/api/zam/`.

- Navigation (brief order): Home, My Membership, My Works, Register a Work, My Rights, My Catalogues (publishers only), ISWC Services, Documents, Payments, Account.
- Mobile: bottom tab bar (Home, Works, Register, Payments, More) with a "More" sheet; tables collapse to cards; 44px+ touch targets.
- Public: `/login`, `/register`, `/verify/<member-number>`, `/verify/receipt/<number>`.
- Dev only: `/pay/mock/<reference>` simulates a gateway. The browser's return is never trusted: `/payments?ref=` asks the server to verify.
- `next.config.ts` pins the workspace root so Next does not pick up the middleware of the Next.js project at the repository root.
- The wordmark is plain text. No official ZAMCOPS logo has been supplied or invented.

Not done: staff screens (staff use the Django admin at `/admin/`), real payment provider, email/reminders, the `Label` tenant clean-up, browser test of the publisher journey.

## Step 2b — simpler work registration, co-writer matching, cover art

- A member registers a work with: their NRC (already on file from membership — never asked again) and a **studio receipt**. Required for songs and instrumentals; enforced by the API.
- Co-writers are credited by the submitter with a role and a share. No letters, no NRC copies from the co-writer.
- Co-writer lookup: `GET /api/zam/members/search/?q=` by name (3+ letters) or exact NRC. Active members only; returns name, category and member number only. NRC lookups are limited to 15 an hour per member and audited. A miss reveals nothing.
- A member picked from search is linked to their record. When the work is submitted they get a notification and a "Works that list you" card in My Rights, where they confirm or dispute their own credit. A dispute flags the claim and blocks approval.
- A co-writer who is not a member is stored by name; the submitter gets a ready-to-send invite (WhatsApp / copy). If that person later registers under a matching name (word order ignored), the credit appears for them as "Is this you?"; on confirming, it moves onto their own record. Matching by name is never automatic.
- Cover art: JPG/PNG/WebP, re-encoded by Pillow (metadata stripped), 480px thumbnail for lists, stored privately and served only to the owner and credited members. Works with no art get a generated flat sleeve from the title (never a fake picture).

## Step 2c — Staff review console

- API: `/api/zam/staff/…` (`apps/zamapi/staff.py`). Every endpoint needs a staff account in the right role group **and 2FA enabled** (403 `2fa_required` otherwise). Super admin passes all role checks; the audit log is super-admin only.
- Roles: membership officer → person applications; publisher officer → publisher applications and works; repertoire officer → works and ISWC; finance officer → payments.
- Console UI: `/staff` (overview, applications, works, ISWC, payments, audit log, security/2FA setup). Mobile uses the same tab bar pattern.
- Private files open through an authenticated blob fetch; each view is written to the audit log.
- Rules enforced server-side: disputes/conflicts block work approval; incomplete ownership needs a note; payments can only be verified with the provider or refunded, never hand-marked paid; ISWCs are only recorded as issued by the agency (check digit validated), never generated.
- Not done: staff cannot see cover art (artwork endpoint is member-only); no "information requested" status; no email notifications.
- Member side: the work wizard no longer asks for an NRC. NRC lives in Account → Identity verification (KYC).
- Tests: `apps.zamtests.test_staff_api` (21). Full suite: 190.

## Step 4 — Publisher journey (browser-verified)

Verified end to end against a real backend: publisher registers (company name, registration number, contact person), adds a representative, uploads the business document, pays the K1,000 fee through the mock gateway, staff approve, then the publisher creates a catalogue, imports a CSV (12 good rows and 1 bad row reported with its problem), pays K500 (`ceil(12/10) × K250`), the catalogue becomes "Paid & submitted" and each work enters staff review individually. A single work can be registered "on behalf of" a writer. Mobile catalogue screens checked.

Fixed: a dropped connection or navigating away during the session check used to clear the saved sign-in; only a 401/404 now does.
Not done: catalogue works have no per-work studio receipt or cover art; the "on behalf of" name is recorded but is not matched to a member account.

## Step 5 — Covers, on-behalf-of, publisher/repertoire separation

- **Covers:** songs and instrumentals need a studio receipt AND a front and back cover, uploaded by the member, before submit (409 otherwise). No generated or placeholder covers. Staff see both covers on the work review screen (logged, scope-checked).
- **On behalf of:** a publisher registers for a writer only by picking an active member (`on_behalf_of_party`); free-text names are refused.
- **Separation:** repertoire officers review composers'/authors' works only; publisher officers review publisher members' works only (works, claims, ISWC, files, covers, exports all use `permissions.work_scope`). Super admin sees all.
- **Publisher officer console:** `/staff/catalogues` (list, per-catalogue review by Submitted / Registered / Sent back, CSV downloads of each list; each export is audit-logged).
- **Staff accounts are not members:** `manage.py create_officer --email … --name … --role PUBLISHER_OFFICER` (refuses an email that belongs to a member). Officers set up 2FA on first sign-in. Normally a super administrator adds them under *Users*: they get an emailed link (`accounts/staff_invites.py`; works once, 3 days, ended by a newer one) to `/staff/welcome`, choose their own password, then set up 2FA.
- **Albums (step 6):** an album holds up to 10 tracks. Front cover, back cover and studio receipt are uploaded ONCE on the album; tracks inherit them (members and staff both see the album's). Tracks keep their own writers/shares/review; submitting the album submits every track; album is locked after submit. A track cannot be submitted alone or given its own cover.
- **Shares rule:** nothing can be submitted unless ownership shares total exactly 100% (single works and every album track; server-enforced, the submit button is also off). Staff can still meet incomplete ownership only on catalogue-imported works.
- Not built: a paid cover-maker; per-work receipts/covers for CSV-imported catalogue works; audio playback in the console.

## Step 7 — Staff CSV import and K50 activation

Staff (membership or publisher officers, within their own scope) upload a **metadata-only** CSV at `/staff/imports`. No audio is accepted.

- Columns: `member_email, member_name, member_phone, member_category, member_nrc, title, alternative_titles, work_type, language, existing_iswc, writers`. Writers are `Name:COMPOSER|AUTHOR:share|…` and must total exactly 100. Each row is atomic; bad rows are listed and downloadable as a CSV.
- New members are created as `legacy_import`, `PENDING_PAYMENT`, with an unusable password. Their works are held as `IMPORTED`. Members who are already ACTIVE get the works registered immediately.
- The only fee is the **activation fee** (`Purpose.ACTIVATION`, no tech fee; K50 when this step was built, **K55 since Step 9**, read from the Tariff row). Paying it does **not** activate anyone: a staff member presses *Activate* on `/staff/imports`, which is refused unless a successful activation payment exists. Activation assigns the member number, starts a 12-month term, and registers the held works (approval note: "Registered from the ZAMCOPS legacy register (staff import)").
- The member takes over the account at `/claim` by giving the email and mobile number on the list, then choosing a password. A second claim is refused.
- Limits: nothing sends email or SMS, so members must be told by other means; payments use the mock gateway until a real provider is wired; imported works are not reviewed one by one.

## Step 8 — Member ID card, clearance letter, official forms

Four documents are downloadable from **Documents**: (1) the application form, (2) the membership certificate, (3) the Deed of Assignment, (4) a clearance letter per approved work. A membership ID card (with photo) is on **My Membership**.

- **Official forms, not new ones.** The application forms and the deed are the society's own PDFs, copied from the live portal's `assets/forms/` together with its `slots.json` coordinate map. `apps/zamapi/officialforms.py` is a Python port of that portal's stamping engine (`lib/formOverlay.ts`, `lib/officialForms/*`). Office boxes (internal number, IPI name/base number, file, subscription) are left empty for the office.
- **Signatures.** Members draw their own once (private file); it is stamped on their application form and the deed. The Society's signatures (General Manager, Board Secretary) are uploaded by a super administrator at `/staff/signatures`; they are never invented. The deed template prints **BOARD SECRETARY** as the Society's signatory, so the deed carries that office's mark; the General Manager's mark goes on certificates and clearance letters. Without an uploaded signature the document is issued without it.
- **Clearance letter.** Issued only for APPROVED works; states the title, writers and declared shares, and the ISWC only if allocated. Public check at `/verify/work/<reference>`.
- **ID card.** Needs the member's photo (private). Shows the ZAMCOPS number and IPI number (or "not yet assigned"). The on-screen card is rendered from the same PDF that is printed.
- **Fonts and patterns.** Barlow and IBM Plex Mono (SIL OFL, bundled with licence), guilloche patterns generated in `guilloche.py`.
- **Re-registering.** An email that already exists is told to sign in (or, for members added by ZAMCOPS, to claim the account); no details are shown before sign-in.

## Step 9 — Registration paywall

- **Fees (Tariff rows, non-refundable):** first-time registrants pay **K105** (composer/author) or **K1,050** (publisher) as the registration fee at submit. Members already on the register or added by staff pay the **K55** activation fee (`Purpose.ACTIVATION`). Server refuses refunds of both (`record_refund`). Payments stay provider-verified only; mock gateway only.
- **Who counts as existing:** `Member.existing_member` — set for every row present when migration `0007` ran, and for staff CSV imports. They pay at `POST /api/zam/me/activation/pay/`; until `fee_paid_at` is set `IsActiveMember` endpoints (works, catalogues, search, …) return 403.
- **Applicant → candidate → full member:** paying the registration fee makes a new person an *applicant*, who can register works at once. There is no separate approval of the application: `approve_work` on their first work gives the member number and the term, and makes them a *candidate*. After `CANDIDATE_YEARS` (3) from `registered_on` they are a *full member* (`Member.standing`, worked out when read). A candidate has every right of a member except voting and standing in ZAMCOPS elections. Members already on the ZAMCOPS register are full members. Nobody is lapsed by the 3-month window while their work or paid activation waits on ZAMCOPS.
- **Not a member until a first work is approved:** `Member.confirmed_at` is set by `approve_work`. `is_member` = fee paid + confirmed + ACTIVE. Public `/verify/<number>`, the certificate and the ID card require it.
- **3-month window:** `registration_deadline` (setting `REGISTRATION_WINDOW_MONTHS`) is set on creation; the migration gave every existing member 3 months from the deploy date. `manage.py sweep_registrations` lapses anyone unpaid or unconfirmed after the deadline. The fee is forfeited; re-paying via activation starts a new window.
- **Assumptions to confirm:** existing publishers also pay K55 (not K1,050); members who were already confirmed but never pay K55 also lapse at the deadline; renewals (K50 / K1,000) are unchanged.
- **Scheduling the sweep (required in production).** Nothing in the app runs it. On the server add a daily job, e.g. `0 2 * * * docker compose -p zamcops-goodfaith exec -T backend python manage.py sweep_registrations` (or the platform's scheduled-job feature). Without it no registration window ever ends.

## Step 10 — Server deployment (shared Contabo server)

The Good Faith app is installed **beside** the live portal, never over it: its own folder (`/opt/zamcops-goodfaith`), its own Docker Compose project (`zamcops-goodfaith`), its own Postgres and Redis, its own nginx site and hostname (`members.zamcopsportal.org`). The live portal's containers, database, uploads volume and nginx file are not touched.

- `deploy/server-setup.sh` — first install (checks, secrets, build, start, nginx, certbot, daily jobs). `deploy/update.sh` — later updates (backs up the database, pulls `main`, rebuilds, restarts, waits for health). `deploy/create-officer.sh` — staff accounts.
- `deploy/docker-compose.server.yml` — publishes the API and portal on `127.0.0.1:8100` / `127.0.0.1:3110` only, **persists `/app/private_media`** (ID documents, photos, signatures, receipts; the stock compose file only persisted `/app/media`), and keeps the Celery worker small.
- nginx sends `/api/` to the backend and everything else to the portal on one hostname, so the portal's `NEXT_PUBLIC_API_URL` is the same origin.
- Daily jobs in `/etc/cron.d/zamcops-goodfaith`: database dump (kept 14 days) and `sweep_registrations`, which also reminds members to renew and closes memberships not renewed within `MEMBERSHIP_GRACE_DAYS` (30) of ending. `sweep_registrations --check` only counts them.
- `deploy/backup.sh` — nightly locked backup of the database and uploaded documents to a Backblaze B2 bucket. `setup` replaces the nightly database dump above; `test` opens the newest backup in a throwaway database (also done every Sunday); `fetch` brings one back. WIPO Connect and `backend/.env` are not included.
- `frontend/Dockerfile.prod` now creates an empty `public/` so the runtime stage's `COPY` no longer fails.
- **Not live-ready until:** a real payment provider is connected (the mock gateway must stay off: it marks payments paid without money moving), and the Society's signatures are uploaded.

