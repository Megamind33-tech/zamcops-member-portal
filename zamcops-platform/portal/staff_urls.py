from django.urls import path

from . import staff_views as v

urlpatterns = [
    path("documents/<int:pk>/", v.member_document, name="staff_member_document"),
    path("work-documents/<int:pk>/", v.work_document, name="staff_work_document"),
    path("recordings/<int:pk>/", v.recording, name="staff_recording"),
    path("photos/<int:pk>/", v.member_photo, name="staff_member_photo"),
]
