from django.contrib import admin, messages

from apps.zcore.admin_mixins import AuditedAdminMixin, ReadOnlyAdminMixin

from . import services
from .models import Payment, Receipt, Refund, TechFeeEntry, Transaction


class TxnInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = Transaction
    extra = 0


class RefundInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = Refund
    extra = 0


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    """Payments are evidence: nobody edits them by hand. Refunds are recorded through the refund form."""

    list_display = ["reference", "member", "purpose", "amount", "currency", "status", "verified_at"]
    list_filter = ["status", "purpose"]
    search_fields = ["reference", "member__legal_name", "member__member_number"]
    inlines = [TxnInline, RefundInline]
    actions = ["recheck"]

    def get_exclude(self, request, obj=None):
        return None if request.user.is_superuser else ["service_fee"]

    def recheck(self, request, queryset):
        for p in queryset.filter(status__in=["PENDING", "FAILED"]):
            services.verify_and_confirm(p, request.user)
        messages.info(request, "Re-checked with the provider.")

    recheck.short_description = "Re-check pending payments with the provider"


@admin.register(Refund)
class RefundAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["payment", "amount", "reason", "recorded_by", "created_at"]
    readonly_fields = ["recorded_by", "created_at"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        # route through the service so status, ledger and tech-fee reversal stay consistent
        try:
            services.record_refund(obj.payment, obj.amount, obj.reason, request.user, obj.external_reference)
        except services.PaymentError as e:
            messages.error(request, str(e))


@admin.register(Transaction)
class TransactionAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["created_at", "kind", "payment", "amount", "provider", "provider_txn_id", "reconciled_at"]
    list_filter = ["kind", "provider", ("reconciled_at", admin.EmptyFieldListFilter)]
    actions = ["reconcile"]

    def reconcile(self, request, queryset):
        ref = request.POST.get("statement_ref") or f"manual-{request.user.email}"
        n = services.mark_reconciled(queryset, request.user, ref)
        messages.success(request, f"{n} transaction(s) marked reconciled.")

    reconcile.short_description = "Mark as reconciled against the provider statement"


@admin.register(TechFeeEntry)
class TechFeeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["accrued_at", "member", "amount", "status", "payment"]
    list_filter = ["status"]


admin.site.register(Receipt, type("ReceiptAdmin", (ReadOnlyAdminMixin, admin.ModelAdmin), {"list_display": ["number", "payment", "issued_at"]}))
