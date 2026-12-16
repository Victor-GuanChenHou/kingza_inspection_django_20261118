from django.conf import settings
from django.core.management.base import BaseCommand

from inspection.services.backup import create_backup


class Command(BaseCommand):
    help = "備份 SQLite 資料庫到 DATA_DIR/backup/（線上備份，不用停站）"

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=30, help="保留幾份（預設 30）")

    def handle(self, *args, **options):
        path = create_backup(options["keep"])
        self.stdout.write(self.style.SUCCESS(f"備份完成：{path}"))
        self.stdout.write("附件目錄請另外備份：" + str(settings.MEDIA_ROOT))
