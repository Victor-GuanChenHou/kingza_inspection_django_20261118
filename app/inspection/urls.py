from django.urls import path

from . import views

app_name = "inspection"

urlpatterns = [
    path("auth-mode", views.AuthModeView.as_view(), name="auth-mode"),
    path("login", views.LoginView.as_view(), name="login"),
    path("logout", views.LogoutView.as_view(), name="logout"),
    path("me", views.MeView.as_view(), name="me"),

    path("items", views.ItemListView.as_view(), name="items"),
    path("items/batch", views.ItemBatchView.as_view(), name="items-batch"),
    path("items/<int:item_id>", views.ItemDetailView.as_view(), name="item"),
    path("items/<int:item_id>/reports", views.ItemReportsView.as_view(), name="item-reports"),

    path("reports/<int:report_id>", views.ReportDetailView.as_view(), name="report"),
    path("reports/<int:report_id>/files", views.ReportFilesView.as_view(), name="report-files"),

    path("files/check", views.FileCheckView.as_view(), name="files-check"),
    path("files/backfill", views.FileBackfillView.as_view(), name="files-backfill"),
    path("files/<int:file_id>", views.FileDetailView.as_view(), name="file"),

    path("settings", views.SettingsView.as_view(), name="settings"),
    path("materials", views.MaterialsView.as_view(), name="materials"),
    path("notify/test", views.NotifyTestView.as_view(), name="notify-test"),
    path("notify/log", views.NotifyLogView.as_view(), name="notify-log"),
    path("audit", views.AuditView.as_view(), name="audit"),
    path("import", views.ImportView.as_view(), name="import"),
    path("backup", views.BackupView.as_view(), name="backup"),
]
