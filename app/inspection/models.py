import uuid

from django.db import models
from django.utils import timezone


class Item(models.Model):
    """A purchased item (ingredient, packaging...) that needs inspection documents."""

    # Values of `category` used by the system itself (blank = normal ingredient)
    CATEGORY_OTHER = "其他文件"            # store-reference documents, never reminded
    CATEGORY_UNSORTED = "檔案匯入（待整理）"

    code = models.CharField("品號", max_length=50, blank=True, null=True, db_index=True)
    name = models.CharField("品名", max_length=200)
    spec = models.CharField("規格", max_length=200, blank=True, null=True)
    supplier_code = models.CharField("廠編", max_length=50, blank=True, null=True)
    supplier = models.CharField("供應商", max_length=200, blank=True, null=True, db_index=True)
    category = models.CharField("系統分類", max_length=50, blank=True, null=True)
    material = models.CharField("物料類別", max_length=50, blank=True, null=True, db_index=True)
    note = models.TextField("備註", blank=True, null=True)
    archived = models.BooleanField("停用", default=False)
    created_at = models.DateTimeField("建立時間", default=timezone.now)
    updated_at = models.DateTimeField("更新時間", default=timezone.now)

    class Meta:
        verbose_name = verbose_name_plural = "品項"
        ordering = ["supplier", "name"]

    def __str__(self):
        return f"{self.code or '—'} {self.name}"


class Report(models.Model):
    """An inspection report / certificate belonging to an item."""

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="reports", verbose_name="品項")
    report_type = models.CharField("文件類型", max_length=50, blank=True, null=True)   # 檢驗報告 / COA / SDS ...
    title = models.CharField("文件名稱", max_length=200, blank=True, null=True)
    test_items = models.CharField("檢驗項目", max_length=500, blank=True, null=True)    # 「、」separated tags
    lab = models.CharField("檢驗單位", max_length=200, blank=True, null=True)
    test_date = models.DateField("檢驗日期", blank=True, null=True)
    expiry_date = models.DateField("到期日", blank=True, null=True, db_index=True)
    note = models.TextField("備註", blank=True, null=True)
    updated_by = models.CharField("更新人員", max_length=50, blank=True, null=True)
    created_at = models.DateTimeField("建立時間", default=timezone.now)
    updated_at = models.DateTimeField("更新時間", default=timezone.now)

    class Meta:
        verbose_name = verbose_name_plural = "報告"

    def __str__(self):
        return f"{self.report_type or '文件'}「{self.title or ''}」"


def attachment_path(instance, filename):
    # Files are stored under a random name; the original name is kept in `filename`
    return f"reports/{instance.report_id}/{uuid.uuid4()}"


class ReportFile(models.Model):
    """An attachment (PDF / image / Office file) of a report."""

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="files", verbose_name="報告")
    file = models.FileField("檔案", upload_to=attachment_path, max_length=255)
    filename = models.CharField("原始檔名", max_length=255)
    mime = models.CharField("檔案類型", max_length=100, blank=True, null=True)
    size = models.PositiveIntegerField("大小", default=0)
    sha256 = models.CharField("內容指紋", max_length=64, blank=True, null=True, db_index=True)
    uploaded_by = models.CharField("上傳人員", max_length=50, blank=True, null=True)
    uploaded_at = models.DateTimeField("上傳時間", default=timezone.now)

    class Meta:
        verbose_name = verbose_name_plural = "附件"

    def __str__(self):
        return self.filename


class Setting(models.Model):
    """Key/value settings editable from the web page (recipients, remind days...)."""

    key = models.CharField(max_length=50, primary_key=True)
    value = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = verbose_name_plural = "系統設定"

    def __str__(self):
        return self.key


class AuditLog(models.Model):
    """Who changed what and when. Append-only."""

    at = models.DateTimeField("時間", default=timezone.now, db_index=True)
    user_name = models.CharField("人員", max_length=50, blank=True, null=True)
    action = models.CharField("動作", max_length=50)
    item_id = models.BigIntegerField("品項 ID", blank=True, null=True, db_index=True)  # kept after item deletion
    item_name = models.CharField("品項", max_length=200, blank=True, null=True)
    detail = models.TextField("內容", blank=True, default="")

    class Meta:
        verbose_name = verbose_name_plural = "編輯紀錄"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M} {self.user_name} {self.action}"


class MailLog(models.Model):
    """Result of every reminder e-mail run."""

    sent_at = models.DateTimeField("時間", default=timezone.now)
    trigger = models.CharField("觸發方式", max_length=20)   # cron / test
    count = models.IntegerField("到期筆數", default=0)
    result = models.TextField("結果", blank=True, default="")

    class Meta:
        verbose_name = verbose_name_plural = "寄信紀錄"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.sent_at:%Y-%m-%d %H:%M} {self.trigger}"
