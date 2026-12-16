import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from inspection.roles import EDITOR_GROUP, VIEWER_GROUP

ROLE_GROUPS = {"edit": EDITOR_GROUP, "view": VIEWER_GROUP}


class Command(BaseCommand):
    help = "建立或更新使用者帳號，例：manage.py create_account amy --name 王小美 --role edit"

    def add_arguments(self, parser):
        parser.add_argument("username", help="登入帳號（建議用公司信箱 @ 前面那段）")
        parser.add_argument("--name", default="", help="顯示名稱，會記在編輯紀錄（例：王小美）")
        parser.add_argument("--email", default="")
        parser.add_argument("--role", choices=ROLE_GROUPS, default="view", help="edit = 可編輯、view = 唯讀")
        parser.add_argument("--admin", action="store_true", help="可登入 /admin/ 後台管理帳號")
        parser.add_argument("--password", help="不給就會互動式詢問（較安全，不會留在指令紀錄）")

    def handle(self, *args, **opts):
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(username=opts["username"])
        if opts["name"]:
            user.first_name, user.last_name = opts["name"], ""
        if opts["email"]:
            user.email = opts["email"]
        if opts["admin"]:
            user.is_staff = user.is_superuser = True

        password = opts["password"]
        if password is None and created:
            password = getpass.getpass("密碼：")
            if password != getpass.getpass("再輸入一次："):
                raise CommandError("兩次密碼不一樣")
        if password is not None:
            try:
                validate_password(password, user)
            except ValidationError as exc:
                raise CommandError("；".join(exc.messages))
            user.set_password(password)
        user.save()

        user.groups.remove(*Group.objects.filter(name__in=ROLE_GROUPS.values()))
        user.groups.add(Group.objects.get(name=ROLE_GROUPS[opts["role"]]))
        verb = "已建立" if created else "已更新"
        self.stdout.write(self.style.SUCCESS(f"{verb}帳號 {user.username}（{opts['role']}）"))
