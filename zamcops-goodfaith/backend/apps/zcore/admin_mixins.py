from . import audit


class AuditedAdminMixin:
    """Every create / change / delete made through the admin is written to the
    audit log with who did it, from where, and what changed."""

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit.log(
            request.user,
            f"admin.{'change' if change else 'create'}",
            obj,
            summary=f"{'Changed' if change else 'Created'} {obj._meta.verbose_name} “{obj}”",
            request=request,
            fields=sorted(form.changed_data) if change else [],
        )

    def delete_model(self, request, obj):
        audit.log(request.user, "admin.delete", obj, summary=f"Deleted {obj._meta.verbose_name} “{obj}”", request=request)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            audit.log(request.user, "admin.delete", obj, summary=f"Deleted {obj._meta.verbose_name} “{obj}”", request=request)
        super().delete_queryset(request, queryset)


class ReadOnlyAdminMixin:
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


from django import forms
from django.contrib import messages
from django.template.response import TemplateResponse


class _ReasonForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)
    _selected_action = forms.CharField(widget=forms.MultipleHiddenInput)
    action = forms.CharField(widget=forms.HiddenInput)


def reason_action(label, fn, *, reason_required=True, reason_label="Reason", short_description=None):
    """Build an admin action that asks for a reason on an intermediate page, then calls
    fn(obj, request.user, reason, request) per selected row. Errors are shown per row, never swallowed."""

    def action(modeladmin, request, queryset):
        if "apply" in request.POST:
            form = _ReasonForm(request.POST)
            reason = request.POST.get("reason", "").strip()
            if reason_required and not reason:
                form.add_error("reason", "Required.")
            else:
                ok = 0
                for obj in queryset:
                    try:
                        fn(obj, request.user, reason, request)
                        ok += 1
                    except Exception as e:  # service errors are user-facing messages
                        messages.error(request, f"{obj}: {e}")
                if ok:
                    messages.success(request, f"{label}: {ok} done.")
                return None
        else:
            form = _ReasonForm(initial={"_selected_action": [str(o.pk) for o in queryset], "action": request.POST.get("action")})
        return TemplateResponse(request, "admin/reason_action.html", {
            **modeladmin.admin_site.each_context(request), "form": form, "queryset": queryset, "title": label,
            "reason_label": reason_label, "required": reason_required, "opts": modeladmin.model._meta,
        })

    action.short_description = short_description or label
    action.__name__ = "reason_" + label.lower().replace(" ", "_")
    return action
