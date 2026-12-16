import datetime as dt
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import AuditLog, Item, MailLog, Report, ReportFile, Setting
from .roles import EDITOR_GROUP, VIEWER_GROUP
from .services import reminders

TEMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ApiTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.editor = User.objects.create_user("amy", password="Inspect-2026!", first_name="王小美")
        self.editor.groups.add(Group.objects.get(name=EDITOR_GROUP))
        self.viewer = User.objects.create_user("bob", password="Inspect-2026!")
        self.viewer.groups.add(Group.objects.get(name=VIEWER_GROUP))
        self.nobody = User.objects.create_user("carl", password="Inspect-2026!")

    def api(self, method, path, data=None, client=None, **extra):
        client = client or self.client
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(f"/api/{path}", body, content_type="application/json", **extra)

    def login(self, user):
        self.client.force_login(user)


class AuthTests(ApiTestCase):
    def test_requires_login(self):
        self.assertEqual(self.api("get", "items").status_code, 401)

    def test_login_with_account_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get("/api/auth-mode").json(), {"mode": "accounts"})
        token = client.cookies["inspection_csrftoken"].value

        # without the CSRF header the request is rejected
        self.assertEqual(self.api("post", "login", {"username": "amy", "password": "Inspect-2026!"}, client).status_code, 403)

        wrong = self.api("post", "login", {"username": "amy", "password": "x"}, client, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(wrong.status_code, 401)

        ok = self.api("post", "login", {"username": "amy", "password": "Inspect-2026!"}, client, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(ok.json(), {"role": "edit"})
        me = client.get("/api/me").json()
        self.assertEqual(me["user"], {"username": "amy", "name": "王小美"})

    def test_account_without_group_cannot_log_in(self):
        r = self.api("post", "login", {"username": "carl", "password": "Inspect-2026!"})
        self.assertEqual(r.status_code, 403)

    def test_viewer_is_read_only(self):
        self.login(self.viewer)
        self.assertEqual(self.api("get", "items").status_code, 200)
        self.assertEqual(self.api("post", "items", {"name": "x"}).status_code, 403)
        self.assertEqual(self.api("get", "audit").status_code, 403)
        self.assertEqual(self.api("post", "files/check", {}).status_code, 200)


class ItemReportTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.editor)

    def test_create_item_writes_audit_with_account_name(self):
        r = self.api("post", "items", {"name": "梅花豬肉片", "code": "KH001", "supplier": "甲廠", "spec": ""})
        item = Item.objects.get(pk=r.json()["id"])
        self.assertIsNone(item.spec)
        log = AuditLog.objects.get()
        self.assertEqual((log.user_name, log.action, log.item_name), ("王小美", "新增品項", "梅花豬肉片"))

    def test_name_is_required(self):
        self.assertEqual(self.api("post", "items", {"code": "X"}).status_code, 400)

    def test_list_uses_latest_expiry_report(self):
        item = Item.objects.create(name="雞腿", supplier="乙廠")
        Report.objects.create(item=item, report_type="檢驗報告", expiry_date=dt.date(2026, 1, 1), test_items="農藥")
        latest = Report.objects.create(item=item, report_type="COA", expiry_date=dt.date(2027, 1, 1), test_items="重金屬")
        Report.objects.create(item=item, report_type="SDS")
        row = next(r for r in self.api("get", "items").json() if r["id"] == item.id)
        self.assertEqual(row["report_id"], latest.id)
        self.assertEqual(row["expiry_date"], "2027-01-01")
        self.assertEqual(row["report_count"], 3)
        self.assertEqual(row["test_items_all"], "農藥、重金屬")
        self.assertEqual(row["archived"], 0)

    def test_report_date_validation(self):
        item = Item.objects.create(name="雞腿")
        self.assertEqual(self.api("post", f"items/{item.id}/reports", {"test_date": "2026/1/1"}).status_code, 400)
        r = self.api("post", f"items/{item.id}/reports", {"test_date": "2026-01-05", "expiry_date": "2027-01-05"})
        self.assertEqual(Report.objects.get(pk=r.json()["id"]).expiry_date, dt.date(2027, 1, 5))

    def test_move_report_logs_both_items(self):
        a, b = Item.objects.create(name="A"), Item.objects.create(name="B")
        rep = Report.objects.create(item=a, report_type="COA")
        self.api("put", f"reports/{rep.id}", {"item_id": b.id})
        rep.refresh_from_db()
        self.assertEqual(rep.item_id, b.id)
        self.assertEqual(set(AuditLog.objects.values_list("action", flat=True)), {"報告移出", "報告移入"})

    def test_batch_archive(self):
        items = [Item.objects.create(name=f"x{i}") for i in range(3)]
        self.api("post", "items/batch", {"ids": [i.id for i in items], "set": {"archived": 1}})
        self.assertEqual(Item.objects.filter(archived=True).count(), 3)
        self.assertEqual(AuditLog.objects.filter(action="批次修改").count(), 3)

    def test_bulk_import_is_audited_and_atomic(self):
        payload = {"items": [
            {"code": "T1", "name": "甲", "supplier_code": "K1", "reports": [
                {"report_type": "COA", "test_date": "2026-01-01", "expiry_date": "2027-01-01", "ref": "r1"}]},
            {"code": "T2", "name": "乙", "supplier_code": "K1"},
        ]}
        r = self.api("post", "import", payload).json()
        self.assertEqual([i["code"] for i in r["items"]], ["T1", "T2"])
        self.assertEqual(Report.objects.get(pk=r["refs"]["r1"]).item.code, "T1")
        self.assertEqual(AuditLog.objects.filter(action="批次匯入", user_name="王小美").count(), 2)

        bad = {"items": [{"code": "T3", "name": "丙"}, {"code": "T4", "name": "丁", "reports": [{"test_date": "bad"}]}]}
        self.assertEqual(self.api("post", "import", bad).status_code, 400)
        self.assertFalse(Item.objects.filter(code="T3").exists())  # whole batch rolled back

    def test_backup_needs_staff(self):
        # The copy itself is not run here: the in-memory test database cannot be
        # backed up while the test transaction is open (checked on the demo site).
        with mock.patch("inspection.services.backup.create_backup", return_value=Path("x.sqlite3")) as fake:
            self.assertEqual(self.api("post", "backup").status_code, 403)
            fake.assert_not_called()
            self.editor.is_staff = True
            self.editor.save()
            self.assertEqual(self.api("post", "backup").json(), {"ok": True, "file": "x.sqlite3"})

    def test_material_rename_updates_items(self):
        item = Item.objects.create(name="x", material="豬肉")
        r = self.api("put", "materials", {"types": ["豬", "牛肉"], "renames": {"豬肉": "豬"}})
        self.assertEqual(r.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.material, "豬")


class FileTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.editor)
        self.item = Item.objects.create(name="雞腿")
        self.report = Report.objects.create(item=self.item, report_type="檢驗報告")

    def upload(self, name, data=b"%PDF-1.4 test"):
        return self.client.put(
            f"/api/reports/{self.report.id}/files?name={name}", data, content_type="application/octet-stream"
        )

    def test_upload_download_delete(self):
        r = self.upload("報告.pdf")
        self.assertEqual(r.status_code, 200)
        f = ReportFile.objects.get(pk=r.json()["id"])
        self.assertEqual((f.mime, f.size), ("application/pdf", 13))
        path = f.file.path

        inline = self.client.get(f"/api/files/{f.id}")
        self.assertEqual(b"".join(inline.streaming_content), b"%PDF-1.4 test")
        self.assertTrue(inline["Content-Disposition"].startswith("inline"))
        inline.close()
        download = self.client.get(f"/api/files/{f.id}?dl=1")
        self.assertTrue(download["Content-Disposition"].startswith("attachment"))
        download.close()

        dup = self.api("post", "files/check", {"hashes": [f.sha256]}).json()
        self.assertEqual(dup["files"][0]["item_name"], "雞腿")

        self.api("delete", f"files/{f.id}")
        self.assertFalse(ReportFile.objects.exists())
        self.assertFalse(os.path.exists(path))

    def test_office_files_always_download(self):
        r = self.upload("表.xlsx", b"PK..")
        resp = self.client.get(f"/api/files/{r.json()['id']}")
        self.assertTrue(resp["Content-Disposition"].startswith("attachment"))
        resp.close()

    def test_rejects_unknown_type(self):
        self.assertEqual(self.upload("run.html", b"<script>").status_code, 415)

    def test_deleting_item_removes_files(self):
        self.upload("a.pdf")
        self.api("delete", f"items/{self.item.id}")
        self.assertFalse(ReportFile.objects.exists())
        self.assertFalse(Report.objects.exists())


@override_settings(EMAIL_HOST="smtp.test", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReminderTests(TestCase):
    def setUp(self):
        Setting.objects.update_or_create(key="mail_to", defaults={"value": "qc@example.com"})
        today = timezone.localdate()
        expired = Item.objects.create(name="過期品", supplier="甲廠")
        Report.objects.create(item=expired, expiry_date=today - dt.timedelta(days=3))
        soon = Item.objects.create(name="快到期", supplier="乙廠")
        Report.objects.create(item=soon, expiry_date=today + dt.timedelta(days=10))
        Item.objects.create(name="沒報告", supplier="丙廠")
        other = Item.objects.create(name="門市文件", category=Item.CATEGORY_OTHER)
        Report.objects.create(item=other, expiry_date=today - dt.timedelta(days=1))

    def test_test_mail(self):
        result = reminders.run(reminders.TRIGGER_TEST)
        self.assertTrue(result["ok"])
        self.assertEqual(result["items"], 2)  # 其他文件 is excluded
        msg = mail.outbox[0]
        self.assertIn("已過期 1 筆", msg.subject)
        self.assertIn("缺報告／附件 1 筆", msg.subject)
        self.assertIn("已過期 3 天", msg.body)
        self.assertIn("剩 10 天", msg.body)
        self.assertEqual(MailLog.objects.count(), 1)

    def test_cron_respects_mail_day(self):
        Setting.objects.update_or_create(key="mail_weekday", defaults={"value": "9"})  # never
        self.assertEqual(reminders.run(reminders.TRIGGER_CRON), {"skipped": "今天不是寄信日"})
        self.assertEqual(len(mail.outbox), 0)
