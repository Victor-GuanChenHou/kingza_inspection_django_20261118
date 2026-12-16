"""Audit trail: human readable "field: old → new" descriptions."""
from ..models import AuditLog, Item
from ..serializers import to_json_value

FIELD_LABELS = {
    "code": "品號", "name": "品名", "spec": "規格", "supplier_code": "廠編", "supplier": "供應商",
    "category": "分類", "material": "物料類別", "note": "備註", "archived": "停用",
    "report_type": "文件類型", "title": "文件名稱", "test_items": "檢驗項目", "lab": "檢驗單位",
    "test_date": "檢驗日期", "expiry_date": "到期日",
}


def _normalize(key, value):
    if key == "archived":
        return "1" if value not in (None, "", 0, "0", False, "False") else "0"
    value = to_json_value(value)
    return "" if value is None else str(value)


def _show(key, value):
    if key == "archived":
        return "是" if _normalize(key, value) == "1" else "否"
    return "（空白）" if value is None or value == "" else str(to_json_value(value))


def describe_changes(before, after):
    """`before`: dict of current values (or {} for new); `after`: dict of new values."""
    before = before or {}
    parts = [
        f"{FIELD_LABELS[k]}：{_show(k, before.get(k))} → {_show(k, v)}"
        for k, v in after.items()
        if k in FIELD_LABELS and _normalize(k, before.get(k)) != _normalize(k, v)
    ]
    return "；".join(parts)


def snapshot(instance, fields):
    return {f: getattr(instance, f) for f in fields}


def report_label(report_type, title):
    return (report_type or "文件") + (f"「{title}」" if title else "")


def log(user_name, action, item_id, detail, item_name=None):
    if item_id and not item_name:
        item_name = Item.objects.filter(pk=item_id).values_list("name", flat=True).first()
    AuditLog.objects.create(
        user_name=user_name, action=action, item_id=item_id, item_name=item_name, detail=(detail or "")[:2000]
    )
