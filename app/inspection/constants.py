"""Shared constants (field lists, upload whitelist, setting defaults)."""

ITEM_FIELDS = ["code", "name", "spec", "supplier_code", "supplier", "category", "material", "note", "archived"]
REPORT_FIELDS = ["report_type", "title", "test_items", "lab", "test_date", "expiry_date", "note"]
BATCH_FIELDS = ["archived", "category", "material"]

# Settings editable from the web page, with their default values
SETTING_DEFAULTS = {
    "mail_to": "",                 # recipients, comma separated
    "remind_days": "30",           # start reminding N days before expiry
    "default_valid_months": "12",  # new report: expiry = test date + N months
    "mail_weekday": "m",           # m = 1st of month, * = daily, 0-6 = weekday (0 = Sunday)
    "mail_enabled": "1",
}
SETTING_LABELS = {
    "mail_to": "收件人", "remind_days": "提前提醒天數", "default_valid_months": "預設有效月數",
    "mail_weekday": "寄信日", "mail_enabled": "自動寄信",
}
DEFAULT_MATERIAL_TYPES = ["豬肉", "牛肉", "雞肉", "海鮮", "蔬菜", "水果", "醬料", "粉料", "油品", "乾貨", "蛋奶", "非食材"]

# Upload whitelist. The type is decided by the server from the extension,
# never from the Content-Type the browser sends.
MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
    "heic": "image/heic",
    "doc": "application/msword",
    "xls": "application/vnd.ms-excel",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
# Only these may open inside the browser; everything else is forced to download
INLINE_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/gif", "image/webp"}


def guess_mime(filename):
    if "." not in filename:
        return None
    return MIME_TYPES.get(filename.rsplit(".", 1)[-1].lower())
