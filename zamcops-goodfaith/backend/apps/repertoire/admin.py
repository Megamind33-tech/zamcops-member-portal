from django.contrib import admin, messages

from apps.zcore.admin_mixins import AuditedAdminMixin, reason_action

from . import iswc, services
from .models import (AlternativeTitle, CatalogueSubmission, Contribution, ISWCEvent, ISWCRecord, Party,
                     RecordingReference, RightsClaim, Work, WorkDocument)


class AltInline(admin.TabularInline):
    model = AlternativeTitle
    extra = 0


class ContribInline(admin.TabularInline):
    model = Contribution
    extra = 0


class ClaimInline(admin.TabularInline):
    model = RightsClaim
    fk_name = "work"
    extra = 0
    fields = ["kind", "holder", "rights_category", "percentage", "territory", "verification", "conflict", "superseded_at", "source"]
    readonly_fields = ["conflict", "superseded_at", "verification"]


class DocInline(admin.TabularInline):
    model = WorkDocument
    extra = 0


class AudioInline(admin.TabularInline):
    model = RecordingReference
    extra = 0
    readonly_fields = ["format", "uploaded_at"]


def _approve(modeladmin, request, queryset):
    for w in queryset:
        try:
            services.approve_work(w, request.user, request=request)
            messages.success(request, f"{w.reference} approved.")
        except services.RepertoireError as e:
            messages.error(request, f"{w.reference}: {e}")


_approve.short_description = "Approve (only if ownership is complete and undisputed)"
_approve_override = reason_action("Approve with incomplete ownership", lambda w, u, note, r: services.approve_work(w, u, note, r), reason_label="Why is approving with incomplete ownership acceptable?")
_reject = reason_action("Reject work", lambda w, u, reason, r: services.reject_work(w, u, reason, r), reason_label="Reason shown to the member")


@admin.register(Work)
class WorkAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["reference", "title", "submitted_by", "status", "ownership", "duplicate"]
    list_filter = ["status", "work_type"]
    search_fields = ["reference", "title", "alt_titles__title", "contributions__party__name"]
    inlines = [AltInline, ContribInline, ClaimInline, DocInline, AudioInline]
    actions = [_approve, _approve_override, _reject]
    readonly_fields = ["reference", "status", "duplicate_flag", "ownership_summary", "reviewed_by", "reviewed_at", "created_at", "submitted_at"]

    def ownership(self, obj):
        return services.reconcile(obj)["status"]

    def duplicate(self, obj):
        return "⚠" if obj.duplicate_flag else ""

    def ownership_summary(self, obj):
        r = services.reconcile(obj)
        return f"{r['status'].upper()}: " + ("; ".join(r["issues"]) or "100% accounted for")


def _verify(modeladmin, request, queryset):
    for c in queryset:
        try:
            services.verify_claim(c, request.user, request)
        except services.RepertoireError as e:
            messages.error(request, f"{c}: {e}")


_verify.short_description = "Verify selected claims"
_dispute = reason_action("Mark disputed", lambda c, u, n, r: services.dispute_claim(c, u, n, r), reason_label="Nature of the dispute")
_reject_claim = reason_action("Reject claim", lambda c, u, n, r: services.reject_claim(c, u, n, r))
_resolve = reason_action("Resolve dispute", lambda c, u, n, r: services.resolve_dispute(c, u, n, r), reason_label="How it was resolved")


@admin.register(RightsClaim)
class RightsClaimAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["work", "kind", "holder", "rights_category", "territory", "percentage", "verification", "conflict", "superseded_at"]
    list_filter = ["kind", "verification", "conflict", "rights_category"]
    search_fields = ["work__reference", "work__title", "holder__name"]
    actions = [_verify, _dispute, _resolve, _reject_claim]
    readonly_fields = ["superseded_at", "superseded_by", "assigned_from", "approved_by", "approved_at", "created_by", "conflict"]

    def has_delete_permission(self, request, obj=None):
        return False  # history is kept; supersede or reject instead


@admin.register(Party)
class PartyAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["name", "is_publisher", "member", "ipi_number"]
    search_fields = ["name", "ipi_number"]
    list_filter = ["is_publisher"]


class EventInline(admin.TabularInline):
    model = ISWCEvent
    extra = 0
    readonly_fields = ["at", "actor", "from_state", "to_state", "note"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


def _assigned(rec, user, number, request):
    iswc.record_assigned(rec, number, user, request=request)


@admin.register(ISWCRecord)
class ISWCAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["work", "state", "iswc", "duplicate_flag", "requested_at", "allocated_at"]
    list_filter = ["state"]
    search_fields = ["iswc", "work__reference", "work__title"]
    inlines = [EventInline]
    readonly_fields = ["state", "requested_at", "allocated_at", "duplicate_flag"]
    actions = [
        reason_action("Record official ISWC", _assigned, reason_label="Official ISWC returned by the agency (e.g. T-123.456.789-0)"),
        reason_action("Mark rejected", lambda r, u, n, req: iswc.record_rejected(r, n, u, req), reason_label="Reason from the agency / what is missing"),
    ]

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CatalogueSubmission)
class CatalogueAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["name", "publisher", "status", "song_count", "fee_total", "fee_outstanding"]
    list_filter = ["status"]
    readonly_fields = ["status", "submitted_at", "song_count", "fee_total", "paid_total", "fee_outstanding"]
