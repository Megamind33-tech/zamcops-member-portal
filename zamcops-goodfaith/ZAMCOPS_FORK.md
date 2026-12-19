# ZAMCOPS fork of Good Faith

Forked from https://github.com/tedrubin80/goodfaith at commit `0f0e086539406a303ec0c8f508414d1d524d4963` (copied without history).
Licence: **GNU AGPL-3.0** (see LICENSE). This fork and everything merged into it remain AGPL-3.0; the complete corresponding
source must be offered to users of the deployed portal. Upstream copyright notices are retained.

## Step 1 (done): remove label-only features
Removed apps: royalties, splits, payments (artist payouts), erp, distribution, marketing, sync (licensing), ar, analytics.
Removed their API routes, frontend pages and nav entries, and the tests that covered only them (audit, core/export, notifications test modules and one accounts test were deleted and must be rewritten for the new domain).
Backend: `manage.py check` clean, 41 remaining tests pass. Frontend: `tsc --noEmit` clean.
Known leftovers: the retained dashboard components still call removed endpoints and will be rebuilt; `Label` is still the tenant concept (to become the publisher organisation); roles are still artist/manager/finance/ar/admin.
