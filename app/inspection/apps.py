from django.apps import AppConfig


class InspectionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "inspection"
    verbose_name = "檢驗報告"

    def ready(self):
        from . import signals  # noqa: F401  (connect signal handlers)
