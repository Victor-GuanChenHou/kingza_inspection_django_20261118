from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

admin.site.site_header = "檢驗報告管理系統：後台"
admin.site.site_title = "檢驗報告管理系統"
admin.site.index_title = "帳號與資料管理"

urlpatterns = [
    path("api/", include("inspection.urls")),
    path("admin/", admin.site.urls),
]

if settings.SERVE_FRONTEND:
    # Local demo only. In production nginx serves these two folders.
    urlpatterns += [
        re_path(r"^static/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}),
        path("", serve, {"document_root": settings.FRONTEND_DIR, "path": "index.html"}),
        re_path(r"^(?P<path>.+)$", serve, {"document_root": settings.FRONTEND_DIR}),
    ]
