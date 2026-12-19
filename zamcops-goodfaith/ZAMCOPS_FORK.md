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
