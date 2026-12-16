"""JSON API used by the single-page front end (frontend/index.html).

Every endpoint lives under /api/. Authentication uses Django sessions;
write requests must carry the CSRF token (header X-CSRFToken).
"""
import datetime as dt
import hashlib
import json
import logging
import re
import time

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie

from . import roles
from .constants import BATCH_FIELDS, INLINE_MIME_TYPES, ITEM_FIELDS, MIME_TYPES, REPORT_FIELDS, guess_mime
from .models import AuditLog, Item, MailLog, Report, ReportFile
from .serializers import audit_dict, file_dict, item_dict, mail_log_dict, report_dict, today_iso
from .services import audit, backup, reminders, settings_store
from .services.summary import item_summaries

logger = logging.getLogger(__name__)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def json_response(data, status=200):
    response = JsonResponse(data, status=status, safe=False, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = "no-store"
    return response


def pick(body, fields):
    """Take the allowed fields from a request body; "" becomes None."""
    return {f: (None if body[f] == "" else body[f]) for f in fields if f in body}


def to_bool(value):
    return str(value).lower() not in ("0", "", "none", "false")


def clean_item_values(values):
    if "archived" in values:
        values["archived"] = to_bool(values["archived"])
    return values


def clean_report_values(values):
    for key in ("test_date", "expiry_date"):
        value = values.get(key)
        if value is None:
            continue
        if not DATE_RE.fullmatch(str(value)):
            raise ApiError(400, f"{key} 日期格式需為 YYYY-MM-DD")
        try:
            values[key] = dt.date.fromisoformat(str(value))
        except ValueError:
            raise ApiError(400, f"{key} 不是有效的日期：{value}")
    return values


def save_model(instance):
    """Validate (required fields, max lengths) and save."""
    try:
        instance.full_clean()
    except ValidationError as exc:
        messages = [f"{instance._meta.get_field(k).verbose_name}：{'、'.join(v)}" for k, v in exc.message_dict.items()]
        raise ApiError(400, "；".join(messages))
    instance.save()


class ApiView(View):
    """Base view: login / role checks, JSON errors, one transaction per request."""

    public = False                              # True = no login needed
    edit_methods = {"post", "put", "delete"}    # methods that need the edit role
    atomic = True                               # run the request in one DB transaction

    def dispatch(self, request, *args, **kwargs):
        try:
            if not self.public:
                if not request.user.is_authenticated:
                    raise ApiError(401, "請先登入")
                self.role = roles.role_of(request.user)
                if self.role is None:
                    raise ApiError(403, "此帳號尚未設定權限，請洽系統管理員")
                if request.method.lower() in self.edit_methods and self.role != roles.ROLE_EDIT:
                    raise ApiError(403, "需要編輯權限")
                self.user_name = roles.display_name(request.user)
            if not self.atomic:
                return super().dispatch(request, *args, **kwargs)
            with transaction.atomic():
                return super().dispatch(request, *args, **kwargs)
        except ApiError as exc:
            return json_response({"error": exc.message}, exc.status)
        except Exception:
            logger.exception("API error: %s %s", request.method, request.path)
            return json_response({"error": "伺服器錯誤，請稍後再試或通知系統管理員"}, 500)

    def body(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except ValueError:
            raise ApiError(400, "資料格式錯誤")
        if not isinstance(data, dict):
            raise ApiError(400, "資料格式錯誤")
        return data


def get_or_404(model, pk, message):
    obj = model.objects.filter(pk=pk).first()
    if obj is None:
        raise ApiError(404, message)
    return obj


# --- Login ----------------------------------------------------------------------

@method_decorator(ensure_csrf_cookie, name="dispatch")
class AuthModeView(ApiView):
    """Tells the front end this back end uses personal accounts (and sets the CSRF cookie)."""

    public = True

    def get(self, request):
        return json_response({"mode": "accounts"})


class LoginView(ApiView):
    public = True

    def post(self, request):
        data = self.body()
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "")
        if not username:
            raise ApiError(400, "請輸入帳號")
        user = authenticate(request, username=username, password=password)
        if user is None:
            time.sleep(0.6)  # slow down password guessing
            raise ApiError(401, "帳號或密碼錯誤")
        role = roles.role_of(user)
        if role is None:
            raise ApiError(403, "此帳號尚未設定權限，請洽系統管理員")
        login(request, user)
        return json_response({"role": role})


class LogoutView(ApiView):
    public = True

    def post(self, request):
        logout(request)
        return json_response({"ok": True})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(ApiView):
    def get(self, request):
        return json_response({
            "role": self.role,
            "today": today_iso(),
            "user": {"username": request.user.get_username(), "name": self.user_name},
        })


# --- Items ----------------------------------------------------------------------

class ItemListView(ApiView):
    def get(self, request):
        rows = item_summaries()
        rows.sort(key=lambda r: (r["supplier"] or "", r["name"] or ""))
        return json_response(rows)

    def post(self, request):
        values = clean_item_values(pick(self.body(), ITEM_FIELDS))
        item = Item(**values)
        save_model(item)
        audit.log(self.user_name, "新增品項", item.id, audit.describe_changes({}, values), item.name)
        return json_response({"id": item.id})


class ItemBatchView(ApiView):
    """Change many items at once: archive / restore, move category, set material."""

    def post(self, request):
        data = self.body()
        values = clean_item_values(pick(data.get("set") or {}, BATCH_FIELDS))
        ids = [int(x) for x in (data.get("ids") or []) if str(x).isdigit()][:1000]
        if not ids or not values:
            raise ApiError(400, "沒有要更新的資料")
        for item in Item.objects.filter(pk__in=ids):
            changes = audit.describe_changes(audit.snapshot(item, values), values)
            for key, value in values.items():
                setattr(item, key, value)
            item.updated_at = timezone.now()
            item.save()
            if changes:
                audit.log(self.user_name, "批次修改", item.id, changes, item.name)
        return json_response({"ok": True, "count": len(ids)})


class ItemDetailView(ApiView):
    def get(self, request, item_id):
        item = get_or_404(Item, item_id, "找不到品項")
        reports = sorted(item.reports.all(), key=lambda r: (
            r.expiry_date is None,
            -(r.expiry_date.toordinal() if r.expiry_date else 0),
            -(r.test_date.toordinal() if r.test_date else 0),
            -r.id,
        ))
        files = ReportFile.objects.filter(report__item=item).order_by("id")
        report_rows = []
        for r in reports:
            row = report_dict(r)
            row["files"] = [file_dict(f) for f in files if f.report_id == r.id]
            report_rows.append(row)
        return json_response({**item_dict(item), "reports": report_rows})

    def put(self, request, item_id):
        item = get_or_404(Item, item_id, "找不到品項")
        values = clean_item_values(pick(self.body(), ITEM_FIELDS))
        changes = audit.describe_changes(audit.snapshot(item, values), values)
        for key, value in values.items():
            setattr(item, key, value)
        item.updated_at = timezone.now()
        save_model(item)
        if changes:
            audit.log(self.user_name, "修改品項", item.id, changes)
        return json_response({"ok": True, "changed": bool(changes)})

    def delete(self, request, item_id):
        item = Item.objects.filter(pk=item_id).first()
        if item:
            n_reports = item.reports.count()
            n_files = ReportFile.objects.filter(report__item=item).count()
            audit.log(
                self.user_name, "刪除品項", item.id,
                f"品號 {item.code or '—'}、供應商 {item.supplier or '—'}；連同報告 {n_reports} 份、附件 {n_files} 個",
                item.name,
            )
            item.delete()  # reports and files cascade; stored files removed by signal
        return json_response({"ok": True})


# --- Reports --------------------------------------------------------------------

class ItemReportsView(ApiView):
    def post(self, request, item_id):
        item = get_or_404(Item, item_id, "找不到品項")
        values = clean_report_values(pick(self.body(), REPORT_FIELDS))
        report = Report(item=item, updated_by=self.user_name, **values)
        save_model(report)
        Item.objects.filter(pk=item.id).update(updated_at=timezone.now())
        audit.log(
            self.user_name, "新增報告", item.id,
            audit.report_label(values.get("report_type"), values.get("title")) + "：" + audit.describe_changes({}, values),
        )
        return json_response({"id": report.id})


class ReportDetailView(ApiView):
    def put(self, request, report_id):
        data = self.body()
        report = get_or_404(Report, report_id, "找不到報告")
        values = clean_report_values(pick(data, REPORT_FIELDS))
        label = audit.report_label(report.report_type, report.title)
        changes = audit.describe_changes(audit.snapshot(report, values), values)

        old_item = report.item
        new_item = None
        if data.get("item_id") is not None:  # move to another item
            new_item = get_or_404(Item, int(data["item_id"]), "找不到目標品項")
            report.item = new_item

        for key, value in values.items():
            setattr(report, key, value)
        report.updated_by = self.user_name
        report.updated_at = timezone.now()
        save_model(report)

        if new_item and new_item.id != old_item.id:
            audit.log(self.user_name, "報告移出", old_item.id, f"{label} 移到「{new_item.name}」", old_item.name)
            audit.log(self.user_name, "報告移入", new_item.id, f"{label} 從「{old_item.name}」移入", new_item.name)
        if changes:
            audit.log(self.user_name, "修改報告", report.item_id, f"{label}：{changes}")
        return json_response({"ok": True})

    def delete(self, request, report_id):
        report = Report.objects.filter(pk=report_id).first()
        if report:
            names = list(report.files.values_list("filename", flat=True))
            audit.log(
                self.user_name, "刪除報告", report.item_id,
                f"{audit.report_label(report.report_type, report.title)}"
                f"（檢驗日期 {report.test_date or '—'}、到期 {report.expiry_date or '—'}）"
                + (f"；連同附件：{'、'.join(names)}" if names else ""),
            )
            report.delete()
        return json_response({"ok": True})


# --- Attachments ----------------------------------------------------------------

class ReportFilesView(ApiView):
    """Upload: PUT /api/reports/<id>/files?name=<original file name>, raw body."""

    def put(self, request, report_id):
        report = get_or_404(Report, report_id, "找不到報告")
        name = (request.GET.get("name") or "file")[:200]
        mime = guess_mime(name)
        if not mime:
            raise ApiError(415, f"不支援此檔案類型：{name}（只收 {'、'.join(MIME_TYPES)}）")
        if int(request.META.get("CONTENT_LENGTH") or 0) > settings.MAX_UPLOAD_BYTES:
            raise ApiError(413, "單檔不可超過 25MB，請先壓縮 PDF")
        data = request.body
        if not data:
            raise ApiError(400, "檔案是空的")
        if len(data) > settings.MAX_UPLOAD_BYTES:
            raise ApiError(413, "單檔不可超過 25MB，請先壓縮 PDF")

        attachment = ReportFile(
            report=report, filename=name, mime=mime, size=len(data),
            sha256=hashlib.sha256(data).hexdigest(), uploaded_by=self.user_name,
        )
        attachment.file.save(name, ContentFile(data), save=True)
        audit.log(
            self.user_name, "上傳附件", report.item_id,
            f"{audit.report_label(report.report_type, report.title)}：{name}（{len(data) / 1048576:.1f} MB）",
        )
        return json_response({"id": attachment.id})


class FileCheckView(ApiView):
    """Duplicate check before uploading (same content, same report no., same day)."""

    edit_methods = set()

    def post(self, request):
        data = self.body()
        out = {"files": [], "report_no": [], "same_day": []}

        hashes = [h for h in (data.get("hashes") or []) if re.fullmatch(r"[0-9a-f]{64}", str(h))][:50]
        if hashes:
            for f in ReportFile.objects.filter(sha256__in=hashes).select_related("report__item"):
                out["files"].append({
                    "file_id": f.id, "filename": f.filename, "sha256": f.sha256, "report_id": f.report_id,
                    "test_date": f.report.test_date and f.report.test_date.isoformat(),
                    "item_id": f.report.item_id, "item_name": f.report.item.name,
                })

        report_no = str(data.get("report_no") or "").strip()
        if len(report_no) >= 5:
            matches = (Report.objects.filter(note__contains=report_no) | Report.objects.filter(title__contains=report_no))
            for r in matches.select_related("item")[:10]:
                out["report_no"].append({
                    "report_id": r.id, "test_date": r.test_date and r.test_date.isoformat(), "title": r.title,
                    "item_id": r.item_id, "item_name": r.item.name,
                })

        if data.get("item_id") and data.get("test_date") and DATE_RE.fullmatch(str(data["test_date"])):
            for r in Report.objects.filter(item_id=int(data["item_id"]), test_date=data["test_date"]):
                out["same_day"].append({
                    "report_id": r.id, "test_date": r.test_date.isoformat(), "title": r.title, "report_type": r.report_type,
                })
        return json_response(out)


class FileBackfillView(ApiView):
    """Kept for compatibility with the front end; hashes are always computed on upload."""

    def post(self, request):
        return json_response({"done": 0, "remaining": 0})


class FileDetailView(ApiView):
    edit_methods = {"delete"}

    def get(self, request, file_id):
        attachment = get_or_404(ReportFile, file_id, "找不到檔案")
        try:
            handle = attachment.file.open("rb")
        except (FileNotFoundError, ValueError):
            raise ApiError(404, "檔案內容遺失")
        # Only PDF / images may open in the browser; anything else downloads
        inline = attachment.mime in INLINE_MIME_TYPES and not request.GET.get("dl")
        content_type = attachment.mime if attachment.mime in MIME_TYPES.values() else "application/octet-stream"
        response = FileResponse(
            handle, as_attachment=not inline, filename=attachment.filename, content_type=content_type
        )
        response["Cache-Control"] = "private, max-age=3600"
        return response

    def delete(self, request, file_id):
        attachment = ReportFile.objects.filter(pk=file_id).select_related("report").first()
        if attachment:
            report = attachment.report
            audit.log(
                self.user_name, "移除附件", report.item_id,
                f"{audit.report_label(report.report_type, report.title)}：{attachment.filename}",
            )
            attachment.delete()
        return json_response({"ok": True})


# --- Settings, reminders, audit, import ----------------------------------------

class SettingsView(ApiView):
    def get(self, request):
        return json_response(settings_store.get_all())

    def put(self, request):
        settings_store.update(self.body(), self.user_name)
        return json_response({"ok": True})


class MaterialsView(ApiView):
    def put(self, request):
        try:
            types = settings_store.update_material_types(self.body(), self.user_name)
        except settings_store.ValidationError as exc:
            raise ApiError(400, str(exc))
        return json_response({"ok": True, "types": types})


class NotifyTestView(ApiView):
    def post(self, request):
        return json_response(reminders.run(reminders.TRIGGER_TEST))


class NotifyLogView(ApiView):
    def get(self, request):
        return json_response([mail_log_dict(x) for x in MailLog.objects.all()[:20]])


class AuditView(ApiView):
    edit_methods = {"get"}  # only editors may read the audit trail

    def get(self, request):
        logs = AuditLog.objects.all()
        item_id = request.GET.get("item_id")
        if item_id:
            if not item_id.isdigit():
                raise ApiError(400, "item_id 錯誤")
            return json_response([audit_dict(x) for x in logs.filter(item_id=int(item_id))[:200]])
        return json_response([audit_dict(x) for x in logs[:500]])


class ImportView(ApiView):
    """Bulk create items with their reports: {items: [{..., reports: [{..., ref}]}]}.

    All-or-nothing: the whole request runs in one transaction (see ApiView).
    """

    def post(self, request):
        items = self.body().get("items")
        if not isinstance(items, list):
            raise ApiError(400, "items 必須是陣列")
        refs, created = {}, []
        for data in items:
            values = clean_item_values(pick(data, ITEM_FIELDS))
            if not values.get("name"):
                raise ApiError(400, f"品名必填（品號 {values.get('code') or '—'}）")
            item = Item(**values)
            save_model(item)
            reports = []
            for rep in data.get("reports") or []:
                report = Report(item=item, updated_by=self.user_name, **clean_report_values(pick(rep, REPORT_FIELDS)))
                save_model(report)
                reports.append(audit.report_label(report.report_type, report.title))
                if rep.get("ref"):
                    refs[rep["ref"]] = report.id
            audit.log(
                self.user_name, "批次匯入", item.id,
                audit.describe_changes({}, values) + (f"；報告：{'、'.join(reports)}" if reports else ""),
                item.name,
            )
            created.append({"id": item.id, "code": item.code, "supplier_code": item.supplier_code})
        return json_response({"ok": True, "refs": refs, "items": created})


class BackupView(ApiView):
    """Server-side database backup before a bulk import. Back-office (staff) accounts only."""

    atomic = False  # the SQLite backup must not run inside an open transaction

    def post(self, request):
        if not request.user.is_staff:
            raise ApiError(403, "需要後台管理權限才能備份")
        path = backup.create_backup()
        audit.log(self.user_name, "備份資料庫", None, path.name, "（系統）")
        return json_response({"ok": True, "file": path.name})
