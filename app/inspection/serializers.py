"""Convert model instances to the JSON shape the front end expects.

Timestamps are sent as UTC "YYYY-MM-DD HH:MM:SS" and dates as "YYYY-MM-DD",
the same format as the Cloudflare version, so both back ends share one
front end.
"""
import datetime as dt

from django.utils import timezone


def to_json_value(value):
    if isinstance(value, dt.datetime):
        return value.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.isoformat()
    return value


def item_dict(item):
    return {
        "id": item.id,
        "code": item.code,
        "name": item.name,
        "spec": item.spec,
        "supplier_code": item.supplier_code,
        "supplier": item.supplier,
        "category": item.category,
        "material": item.material,
        "note": item.note,
        "archived": int(item.archived),
        "created_at": to_json_value(item.created_at),
        "updated_at": to_json_value(item.updated_at),
    }


def report_dict(report):
    return {
        "id": report.id,
        "item_id": report.item_id,
        "report_type": report.report_type,
        "title": report.title,
        "test_items": report.test_items,
        "lab": report.lab,
        "test_date": to_json_value(report.test_date),
        "expiry_date": to_json_value(report.expiry_date),
        "note": report.note,
        "updated_by": report.updated_by,
        "created_at": to_json_value(report.created_at),
        "updated_at": to_json_value(report.updated_at),
    }


def file_dict(f):
    return {
        "id": f.id,
        "report_id": f.report_id,
        "filename": f.filename,
        "mime": f.mime,
        "size": f.size,
        "uploaded_at": to_json_value(f.uploaded_at),
        "uploaded_by": f.uploaded_by,
    }


def audit_dict(log):
    return {
        "id": log.id,
        "at": to_json_value(log.at),
        "user": log.user_name,
        "action": log.action,
        "item_id": log.item_id,
        "item_name": log.item_name,
        "detail": log.detail,
    }


def mail_log_dict(log):
    return {
        "id": log.id,
        "sent_at": to_json_value(log.sent_at),
        "trigger": log.trigger,
        "count": log.count,
        "result": log.result,
    }


def today_iso():
    """Today in Taiwan (TIME_ZONE = Asia/Taipei)."""
    return timezone.localdate().isoformat()
