"""Settings edited from the web page, and the material type list."""
import json

from django.conf import settings as django_settings
from django.db import transaction
from django.utils import timezone

from ..constants import DEFAULT_MATERIAL_TYPES, SETTING_DEFAULTS, SETTING_LABELS
from ..models import Item, Setting
from . import audit


class ValidationError(Exception):
    pass


def mail_configured():
    return bool(
        django_settings.EMAIL_HOST
        or (django_settings.MAIL_WEBHOOK_URL and django_settings.MAIL_WEBHOOK_TOKEN)
    )


def get_all():
    values = dict(SETTING_DEFAULTS)
    values["material_types"] = json.dumps(DEFAULT_MATERIAL_TYPES, ensure_ascii=False)
    values.update(Setting.objects.values_list("key", "value"))
    values["mail_configured"] = mail_configured()
    return values


@transaction.atomic
def update(data, user_name):
    old = get_all()
    changes = [
        f"{SETTING_LABELS[k]}：{old.get(k) or '（空白）'} → {data[k]}"
        for k in SETTING_DEFAULTS
        if k in data and str(old.get(k) or "") != str(data[k])
    ]
    for key in SETTING_DEFAULTS:
        if key in data:
            Setting.objects.update_or_create(key=key, defaults={"value": str(data[key])})
    if changes:
        audit.log(user_name, "修改設定", None, "；".join(changes), "（系統設定）")


def material_types():
    try:
        return [str(x) for x in json.loads(get_all()["material_types"])]
    except ValueError:
        return []


@transaction.atomic
def update_material_types(data, user_name):
    """data = {types: [...], renames: {old: new}}.

    Renamed types are renamed on items too; types removed from the list are
    cleared on the items that used them.
    """
    types = list(dict.fromkeys(str(s).strip()[:20] for s in (data.get("types") or []) if str(s).strip()))[:100]
    if not types:
        raise ValidationError("至少要保留一個類別")
    renames = [(str(a), str(b).strip()[:20]) for a, b in (data.get("renames") or {}).items()]
    renames = [(a, b) for a, b in renames if a and b and a != b and b in types]

    old = material_types()
    renamed = {a for a, _ in renames}
    removed = [t for t in old if t not in types and t not in renamed]

    def count(material):
        return Item.objects.filter(material=material).count()

    parts = [f"改名「{a}」→「{b}」（{count(a)} 個品項跟著改）" for a, b in renames]
    parts += [f"刪除「{t}」（{count(t)} 個品項改為未填）" for t in removed]
    added = [t for t in types if t not in old and all(b != t for _, b in renames)]
    if added:
        parts.append(f"新增「{'、'.join(added)}」")
    if not parts and old != types:
        parts.append("調整排列順序")

    Setting.objects.update_or_create(
        key="material_types", defaults={"value": json.dumps(types, ensure_ascii=False)}
    )
    now = timezone.now()
    for a, b in renames:
        Item.objects.filter(material=a).update(material=b, updated_at=now)
    for t in removed:
        Item.objects.filter(material=t).update(material=None, updated_at=now)
    if parts:
        audit.log(user_name, "修改物料類別", None, "；".join(parts), "（物料類別清單）")
    return types
