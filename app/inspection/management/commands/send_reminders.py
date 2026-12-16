import json

from django.core.management.base import BaseCommand

from inspection.services import reminders


class Command(BaseCommand):
    help = "檢查報告到期並寄提醒信（給 cron 每天呼叫，實際寄信日依網站「設定」）"

    def add_arguments(self, parser):
        parser.add_argument("--test", action="store_true", help="不管寄信日，立刻寄一封測試信")

    def handle(self, *args, **options):
        trigger = reminders.TRIGGER_TEST if options["test"] else reminders.TRIGGER_CRON
        result = reminders.run(trigger)
        self.stdout.write(json.dumps(result, ensure_ascii=False))
