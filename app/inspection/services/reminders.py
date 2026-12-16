"""Expiry reminder e-mail (run by cron: ``manage.py send_reminders``)."""
import datetime as dt
import json
import logging
import re
import urllib.request
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils import timezone

from ..models import Item, MailLog
from . import settings_store
from .summary import item_summaries

logger = logging.getLogger(__name__)

TRIGGER_CRON = "cron"
TRIGGER_TEST = "test"


def is_mail_day(rule, day):
    """rule: m = 1st of month, * = every day, 0-6 = weekday (0 = Sunday)."""
    weekday = (day.weekday() + 1) % 7
    return rule == "*" or (rule == "m" and day.day == 1) or str(weekday) == rule


def find_gaps(active, limit):
    """Items with no report at all, and items whose current report has no
    attachment (items already listed as expiring are not counted twice)."""
    missing = [r for r in active if not r["report_id"]]
    no_file = [
        r for r in active
        if r["report_id"] and not r["report_file_count"] and not (r["expiry_date"] and r["expiry_date"] <= limit)
    ]
    by_supplier = {}
    for key, rows in (("missing", missing), ("nofile", no_file)):
        for r in rows:
            name = r["supplier"] or "（未填供應商）"
            entry = by_supplier.setdefault(
                name, {"supplier": name, "code": r["supplier_code"] or "", "missing": 0, "nofile": 0}
            )
            entry[key] += 1
    suppliers = sorted(by_supplier.values(), key=lambda s: -(s["missing"] + s["nofile"]))
    return {
        "missing": len(missing),
        "nofile": len(no_file),
        "total": len(missing) + len(no_file),
        "suppliers": suppliers,
    }


def send_html_mail(recipients, subject, html):
    if settings.EMAIL_HOST:
        msg = EmailMessage(
            subject, html, formataddr((settings.MAIL_FROM_NAME, settings.DEFAULT_FROM_EMAIL)), recipients
        )
        msg.content_subtype = "html"
        msg.send()
        return {"ok": True}
    if settings.MAIL_WEBHOOK_URL and settings.MAIL_WEBHOOK_TOKEN:
        payload = {"token": settings.MAIL_WEBHOOK_TOKEN, "to": ",".join(recipients), "subject": subject, "html": html}
        req = urllib.request.Request(
            settings.MAIL_WEBHOOK_URL,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8", "replace")
        if re.search(r'"ok"\s*:\s*true', text):
            return {"ok": True}
        return {"ok": False, "error": "寄信服務回應：" + text[:200]}
    return {"ok": False, "error": "尚未設定寄信方式（.env 的 SMTP_HOST）"}


def run(trigger):
    """Check expiries and send the reminder. Returns a result dict and logs it."""
    conf = settings_store.get_all()
    today = timezone.localdate()

    if trigger == TRIGGER_CRON:
        if conf.get("mail_enabled") != "1":
            return {"skipped": "寄信已關閉"}
        if not is_mail_day(conf.get("mail_weekday"), today):
            return {"skipped": "今天不是寄信日"}

    days = max(1, int(conf.get("remind_days") or 30))
    today_s = today.isoformat()
    limit = (today + dt.timedelta(days=days)).isoformat()

    active_items = Item.objects.filter(archived=False).exclude(category=Item.CATEGORY_OTHER)
    active = item_summaries(active_items)
    due = sorted(
        (r for r in active if r["expiry_date"] and r["expiry_date"] <= limit),
        key=lambda r: r["expiry_date"],
    )
    gaps = find_gaps(active, limit)
    recipients = [x for x in re.split(r"[,;\s]+", conf.get("mail_to") or "") if "@" in x]

    if not recipients:
        result = {"ok": False, "error": "尚未設定收件人"}
    elif not conf["mail_configured"]:
        result = {"ok": False, "error": "尚未設定寄信方式（.env 的 SMTP_HOST）"}
    elif not due and not gaps["total"] and trigger == TRIGGER_CRON:
        result = {"ok": True, "skipped": "沒有即將到期或缺漏的報告，不寄信"}
    else:
        for r in due:
            r["days_left"] = (dt.date.fromisoformat(r["expiry_date"]) - today).days
            r["days_over"] = -r["days_left"]
        expired = [r for r in due if r["expiry_date"] < today_s]
        soon = [r for r in due if r["expiry_date"] >= today_s]
        subject = (
            f"【檢驗報告到期提醒】已過期 {len(expired)} 筆、{days} 天內到期 {len(soon)} 筆"
            + (f"、缺報告／附件 {gaps['total']} 筆" if gaps["total"] else "")
            + f"（{today_s}）"
        )
        html = render_to_string("inspection/reminder_email.html", {
            "expired": expired,
            "soon": soon,
            "days": days,
            "today": today_s,
            "is_test": trigger == TRIGGER_TEST,
            "gaps": gaps,
            "gap_suppliers": gaps["suppliers"][:15],
            "gap_rest": max(0, len(gaps["suppliers"]) - 15),
            "site_url": settings.SITE_URL,
        })
        try:
            result = send_html_mail(recipients, subject, html)
            if result.get("ok"):
                result.update(sent=len(recipients), count=len(due))
        except Exception as exc:  # report any SMTP / network error to the user
            logger.exception("reminder mail failed")
            result = {"ok": False, "error": f"寄信失敗：{exc}"}

    MailLog.objects.create(trigger=trigger, count=len(due), result=json.dumps(result, ensure_ascii=False))
    return {**result, "items": len(due)}
