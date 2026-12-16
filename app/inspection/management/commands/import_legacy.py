"""Import data from the previous version (standard-library server.py or the
Cloudflare D1 database). IDs are kept so existing links stay valid.

    # previous intranet / demo version: SQLite file + attachment folder
    manage.py import_legacy --db old/data/inspection.db --files old/data/files

    # Cloudflare version: D1 SQL dump (attachments must be exported separately)
    manage.py import_legacy --sql d1_backup.sql --files exported_files
"""
import datetime as dt
import hashlib
import shutil
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from inspection.models import AuditLog, Item, MailLog, Report, ReportFile, Setting


# Used when an old row has no (or an unreadable) timestamp
FALLBACK_TIME = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def parse_timestamp(value):
    """Old timestamps are UTC text "YYYY-MM-DD HH:MM:SS"."""
    try:
        return dt.datetime.fromisoformat(str(value).replace("T", " ")[:19]).replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return FALLBACK_TIME


class Command(BaseCommand):
    help = "從舊版（標準函式庫版 SQLite 或 Cloudflare D1 匯出檔）匯入資料"

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--db", type=Path, help="舊版 SQLite 資料庫檔")
        source.add_argument("--sql", type=Path, help="Cloudflare D1 匯出的 .sql 檔")
        parser.add_argument("--files", type=Path, help="舊版附件資料夾（內含 <報告ID>/<uuid> 檔案）")
        parser.add_argument("--replace", action="store_true", help="先清空現有資料再匯入")

    def handle(self, *args, **opts):
        old = self.open_source(opts)
        self.bad_dates = 0
        if Item.objects.exists() and not opts["replace"]:
            raise CommandError("資料庫已經有資料。確定要覆蓋請加 --replace")

        with transaction.atomic():
            if opts["replace"]:
                for model in (ReportFile, Report, Item, AuditLog, MailLog, Setting):
                    model.objects.all().delete()
            n_items = self.import_items(old)
            n_reports = self.import_reports(old)
            n_files, n_missing = self.import_files(old, opts["files"])
            self.import_misc(old)

        self.stdout.write(self.style.SUCCESS(
            f"匯入完成：品項 {n_items}、報告 {n_reports}、附件 {n_files}"
            f"（找不到檔案 {n_missing}）、日期格式錯誤改為空白 {self.bad_dates}"
        ))

    # --- helpers --------------------------------------------------------------------

    def open_source(self, opts):
        if opts["db"]:
            if not opts["db"].is_file():
                raise CommandError(f"找不到 {opts['db']}")
            con = sqlite3.connect(f"file:{opts['db']}?mode=ro", uri=True)
        else:
            con = sqlite3.connect(":memory:")
            con.executescript(opts["sql"].read_text(encoding="utf-8"))
        con.row_factory = sqlite3.Row
        return con

    def parse_date(self, value):
        if not value:
            return None
        try:
            return dt.date.fromisoformat(str(value)[:10])
        except ValueError:
            self.bad_dates += 1
            return None

    @staticmethod
    def rows(con, table):
        try:
            return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY 1")]
        except sqlite3.OperationalError:  # table does not exist in older versions
            return []

    # --- tables ---------------------------------------------------------------------

    def import_items(self, con):
        items = [
            Item(
                id=r["id"], code=r.get("code"), name=r["name"], spec=r.get("spec"),
                supplier_code=r.get("supplier_code"), supplier=r.get("supplier"), category=r.get("category"),
                material=r.get("material"), note=r.get("note"), archived=bool(r.get("archived")),
                created_at=parse_timestamp(r.get("created_at")),
                updated_at=parse_timestamp(r.get("updated_at")),
            )
            for r in self.rows(con, "items")
        ]
        Item.objects.bulk_create(items, batch_size=500)
        return len(items)

    def import_reports(self, con):
        reports = [
            Report(
                id=r["id"], item_id=r["item_id"], report_type=r.get("report_type"), title=r.get("title"),
                test_items=r.get("test_items"), lab=r.get("lab"),
                test_date=self.parse_date(r.get("test_date")), expiry_date=self.parse_date(r.get("expiry_date")),
                note=r.get("note"), updated_by=r.get("updated_by"),
                created_at=parse_timestamp(r.get("created_at")),
                updated_at=parse_timestamp(r.get("updated_at")),
            )
            for r in self.rows(con, "reports")
        ]
        Report.objects.bulk_create(reports, batch_size=500)
        return len(reports)

    def import_files(self, con, files_dir):
        media = Path(settings.MEDIA_ROOT)
        created, missing = [], 0
        for r in self.rows(con, "files"):
            key = str(r["kv_key"])                       # "f/<report id>/<uuid>"
            parts = key.split("/")
            if len(parts) != 3 or parts[0] != "f":
                missing += 1
                continue
            rel = f"reports/{parts[1]}/{parts[2]}"
            src = files_dir / parts[1] / parts[2] if files_dir else None
            if not src or not src.is_file():
                missing += 1
                self.stderr.write(f"  找不到附件檔：{r['filename']}（{key}）")
                continue
            dst = media / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            sha = r.get("sha256")
            if not sha or sha == "missing":
                sha = hashlib.sha256(dst.read_bytes()).hexdigest()
            created.append(ReportFile(
                id=r["id"], report_id=r["report_id"], file=rel, filename=r["filename"], mime=r.get("mime"),
                size=r.get("size") or dst.stat().st_size, sha256=sha, uploaded_by=r.get("uploaded_by"),
                uploaded_at=parse_timestamp(r.get("uploaded_at")),
            ))
        ReportFile.objects.bulk_create(created, batch_size=500)
        return len(created), missing

    def import_misc(self, con):
        Setting.objects.bulk_create(
            [Setting(key=r["key"], value=r["value"] or "") for r in self.rows(con, "settings")],
            update_conflicts=True, unique_fields=["key"], update_fields=["value"],
        )
        AuditLog.objects.bulk_create([
            AuditLog(
                id=r["id"], at=parse_timestamp(r.get("at")),
                user_name=r.get("user"), action=r.get("action") or "", item_id=r.get("item_id"),
                item_name=r.get("item_name"), detail=r.get("detail") or "",
            )
            for r in self.rows(con, "audit_log")
        ], batch_size=500)
        MailLog.objects.bulk_create([
            MailLog(
                id=r["id"], sent_at=parse_timestamp(r.get("sent_at")),
                trigger=r.get("trigger") or "", count=r.get("count") or 0, result=r.get("result") or "",
            )
            for r in self.rows(con, "mail_log")
        ], batch_size=500)
