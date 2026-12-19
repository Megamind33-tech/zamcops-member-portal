from django.contrib import admin, messages
from django.utils.html import format_html

from apps.zcore.admin_mixins import AuditedAdminMixin, ReadOnlyAdminMixin, reason_action
from apps.zcore.roles import PUBLISHER_OFFICER, role_names

from . import services
from .models import Member, MemberDocument, MembershipPeriod, Representative, Tariff


class DocInline(admin.TabularInline):
    model = MemberDocument
    extra = 0
    fields = ["doc_type", "view", "description", "review"]
    readonly_fields = ["view"]

    def view(self, obj):
        # Served through the permission-checked view, never a public URL.
        return format_html('<a href="{}">open</a>', f"/staff/documents/{obj.pk}/") if obj.pk else "—"


class RepInline(admin.TabularInline):
    model = Representative
    extra = 0


class PeriodInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = MembershipPeriod
    extra = 0


def _approve(modeladmin, request, queryset):
    for m in queryset:
        try:
            services.approve(m, request.user, request)
            messages.success(request, f"{m.legal_name} approved as {m.member_number}.")
        except services.MembershipError as e:
            messages.error(request, f"{m.legal_name}: {e}")


_approve.short_description = "Approve selected applications"
_reject = reason_action("Reject application", lambda m, u, reason, r: services.reject(m, u, reason, r), reason_label="Reason shown to the applicant")


@admin.register(Member)
class MemberAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["member_number", "legal_name", "category", "status", "expires_on", "duplicate_flag_short"]
    list_filter = ["category", "status"]
    search_fields = ["member_number", "legal_name", "stage_name", "email", "phone", "national_id_number"]
    actions = [_approve, _reject]
    inlines = [DocInline, RepInline, PeriodInline]
    readonly_fields = ["member_number", "identity_hash", "phone_normalized", "name_key", "submitted_at", "reviewed_by", "reviewed_at", "created_at", "privacy_consent_at", "privacy_notice_version"]

    def duplicate_flag_short(self, obj):
        return "⚠ possible duplicate" if obj.duplicate_flag else ""

    duplicate_flag_short.short_description = "Duplicates"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        names = role_names(request.user)
        if "PUBLISHER_OFFICER" in names and "MEMBERSHIP_OFFICER" not in names:
            return qs.filter(category="PUBLISHER")
        if "MEMBERSHIP_OFFICER" in names and "PUBLISHER_OFFICER" not in names:
            return qs.exclude(category="PUBLISHER")
        return qs

    def get_actions(self, request):
        acts = super().get_actions(request)
        if not (request.user.is_superuser or {"MEMBERSHIP_OFFICER", "PUBLISHER_OFFICER"} & set(role_names(request.user))):
            acts.pop("_approve", None)
        return acts


@admin.register(MemberDocument)
class MemberDocumentAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["member", "doc_type", "review", "uploaded_at"]
    list_filter = ["doc_type", "review"]
    readonly_fields = ["member", "doc_type", "file", "uploaded_at", "reviewed_by", "reviewed_at"]

    def save_model(self, request, obj, form, change):
        from django.utils import timezone

        if "review" in form.changed_data:
            obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request):
        return False


@admin.register(Tariff)
class TariffAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["kind", "category", "amount", "block_size", "currency", "active", "effective_from"]
    list_filter = ["kind", "active"]
