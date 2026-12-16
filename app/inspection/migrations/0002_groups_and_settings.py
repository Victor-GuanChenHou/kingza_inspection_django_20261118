"""Create the two user groups (editor / viewer) and the default settings."""
import json

from django.contrib.auth.management import create_permissions
from django.db import migrations

EDITOR_GROUP = "編輯者"
VIEWER_GROUP = "檢視者"
MODELS = ["item", "report", "reportfile", "setting", "auditlog", "maillog"]

DEFAULT_SETTINGS = {
    "mail_to": "",
    "remind_days": "30",
    "default_valid_months": "12",
    "mail_weekday": "m",
    "mail_enabled": "1",
    "material_types": json.dumps(
        ["豬肉", "牛肉", "雞肉", "海鮮", "蔬菜", "水果", "醬料", "粉料", "油品", "乾貨", "蛋奶", "非食材"],
        ensure_ascii=False,
    ),
}


def forwards(apps, schema_editor):
    # Permissions are normally created after all migrations; make sure they exist now
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    Setting = apps.get_model("inspection", "Setting")

    perms = Permission.objects.filter(content_type__app_label="inspection", content_type__model__in=MODELS)
    editor, _ = Group.objects.get_or_create(name=EDITOR_GROUP)
    editor.permissions.set(perms)
    viewer, _ = Group.objects.get_or_create(name=VIEWER_GROUP)
    viewer.permissions.set(perms.filter(codename__startswith="view_"))

    for key, value in DEFAULT_SETTINGS.items():
        Setting.objects.get_or_create(key=key, defaults={"value": value})


def backwards(apps, schema_editor):
    apps.get_model("auth", "Group").objects.filter(name__in=[EDITOR_GROUP, VIEWER_GROUP]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("inspection", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
