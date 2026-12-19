"""Private files. Nothing under private_media/ has a URL; staff reach a file only here,
after a permission check, and every access is written to the audit log."""
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden

from core import audit
from memberships.models import MemberDocument
from repertoire.models import RecordingReference, WorkDocument


def _serve(request, obj, perm, field="file"):
    if not request.user.is_staff or not request.user.has_perm(perm):
        return HttpResponseForbidden("You do not have access to this file.")
    f = getattr(obj, field)
    if not f:
        raise Http404
    audit.log(request.user, "file.view", obj, f.name, request)
    resp = FileResponse(f.open("rb"), as_attachment=False)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


@login_required
def member_document(request, pk):
    d = MemberDocument.objects.select_related("member").filter(pk=pk).first()
    if not d:
        raise Http404
    # a publisher officer sees publisher files; membership officers see person files
    names = set(request.user.role_names())
    if not request.user.is_superuser:
        if d.member.is_publisher and "PUBLISHER_OFFICER" not in names:
            return HttpResponseForbidden("Publisher files are handled by publisher officers.")
        if not d.member.is_publisher and "MEMBERSHIP_OFFICER" not in names:
            return HttpResponseForbidden("Member files are handled by membership officers.")
    return _serve(request, d, "memberships.view_memberdocument")


@login_required
def work_document(request, pk):
    d = WorkDocument.objects.filter(pk=pk).first()
    if not d:
        raise Http404
    return _serve(request, d, "repertoire.view_workdocument")


@login_required
def recording(request, pk):
    r = RecordingReference.objects.filter(pk=pk).first()
    if not r:
        raise Http404
    return _serve(request, r, "repertoire.view_recordingreference")


@login_required
def member_photo(request, pk):
    from memberships.models import Member

    m = Member.objects.filter(pk=pk).first()
    if not m:
        raise Http404
    return _serve(request, m, "memberships.view_member", field="photo")
