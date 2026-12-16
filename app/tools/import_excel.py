"""Import the procurement item template (品項建檔模板.xlsx) into the website.

Runs on an office PC, not on the server: it logs in to the website with a
normal account and uses the same API as the browser, so the site's
permission checks, CSRF protection and upload whitelist all still apply.

    # 1) check only (default): nothing is written
    python tools/import_excel.py 品項建檔模板.xlsx --files 附件資料夾 --site http://<host>/inspection/ --user kingza

    # 2) after the check passes: back up the database on the server, then import
    python tools/import_excel.py ... --commit

The password is asked for every run and never stored. For unattended test
runs only, it may be given in the INSPECTION_PASSWORD environment variable.

Needs openpyxl on this PC (pip install openpyxl). Nothing extra on the server.
"""
import argparse
import csv
import datetime as dt
import getpass
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_template import AREAS, REPORT_TYPES  # noqa: E402  (same lists as the template)

ALLOWED_EXT = {"pdf", "jpg", "jpeg", "png", "gif", "webp", "heic", "doc", "docx", "xls", "xlsx"}
MAX_FILE = 25 * 1024 * 1024
BATCH = 50
AREA_CATEGORY = {"食材原料": None, "其他文件（門市備查）": "其他文件"}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


# --- reading the workbook -------------------------------------------------------

def cell_text(value):
    """Normalise a cell to text (dates pasted as real dates, numbers without .0)."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_sheet(wb, name):
    ws = wb[name]
    headers = [cell_text(c.value).replace("*", "").strip() for c in ws[1]]
    rows = []
    for row_no, cells in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        values = {h: cell_text(v) for h, v in zip(headers, cells) if h}
        if any(values.values()):
            rows.append((row_no, values))
    return rows


def add_months(day, months):
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    for d in (day.day, 30, 29, 28):
        try:
            return dt.date(year, month, d)
        except ValueError:
            continue


# --- checks ----------------------------------------------------------------------

class Checker:
    def __init__(self):
        self.problems = []  # (level, sheet, row, field, message)

    def error(self, sheet, row, field, msg):
        self.problems.append(("錯誤", sheet, row, field, msg))

    def warn(self, sheet, row, field, msg):
        self.problems.append(("提醒", sheet, row, field, msg))

    @property
    def errors(self):
        return [p for p in self.problems if p[0] == "錯誤"]


def parse_date(text, chk, row, field):
    if not text:
        return None
    if not DATE_RE.fullmatch(text):
        chk.error("報告", row, field, f"日期格式需為 YYYY-MM-DD：{text}")
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        chk.error("報告", row, field, f"不是有效的日期：{text}")
        return None


def check_items(rows, chk, materials):
    items, seen = {}, {}
    for row, v in rows:
        for field in ("品號", "品名", "廠編", "供應商", "文件分區"):
            if not v.get(field):
                chk.error("品項", row, field, "必填")
        if v.get("文件分區") and v["文件分區"] not in AREAS:
            chk.error("品項", row, "文件分區", f"只能填 {'、'.join(AREAS)}")
        if v.get("物料類別") and materials and v["物料類別"] not in materials:
            chk.error("品項", row, "物料類別", f"「{v['物料類別']}」不在網站的類別清單，請先到網站「管理類別」新增")
        key = (v.get("品號"), v.get("廠編"))
        if all(key):
            if key in seen:
                chk.error("品項", row, "品號", f"品號＋廠編 {key[0]}／{key[1]} 與第 {seen[key]} 列重複")
            else:
                seen[key] = row
                items[key] = {"row": row, "values": v, "reports": []}
    return items


def check_reports(rows, chk, items, files_dir, valid_months):
    used_files = Counter()
    for row, v in rows:
        for field in ("品號", "廠編", "文件類型"):
            if not v.get(field):
                chk.error("報告", row, field, "必填")
        if v.get("文件類型") and v["文件類型"] not in REPORT_TYPES:
            chk.error("報告", row, "文件類型", f"只能填 {'、'.join(REPORT_TYPES)}")
        key = (v.get("品號"), v.get("廠編"))
        item = items.get(key)
        if all(key) and item is None:
            chk.error("報告", row, "品號", f"在「品項」工作表找不到品號＋廠編 {key[0]}／{key[1]}")

        test = parse_date(v.get("檢驗日期"), chk, row, "檢驗日期")
        expiry = parse_date(v.get("到期日"), chk, row, "到期日")
        is_sds = (v.get("文件類型") or "").upper() == "SDS"
        if test and expiry and expiry < test:
            chk.error("報告", row, "到期日", "到期日早於檢驗日期")
        if not expiry and test and not is_sds:
            expiry = add_months(test, valid_months)
        no_dates_given = not v.get("檢驗日期") and not v.get("到期日")
        reminded = item is None or item["values"].get("文件分區") != "其他文件（門市備查）"
        if no_dates_given and not is_sds and reminded:
            chk.warn("報告", row, "到期日", "沒有檢驗日期也沒有到期日，系統會顯示「未設到期日」")

        files = [f.strip() for f in re.split(r"[、,，;；\n]", v.get("附件檔名") or "") if f.strip()]
        paths = []
        for name in files:
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            path = files_dir / name if files_dir else None
            if ext not in ALLOWED_EXT:
                chk.error("報告", row, "附件檔名", f"不支援的檔案類型：{name}")
            elif not path or not path.is_file():
                chk.error("報告", row, "附件檔名", f"附件資料夾裡找不到：{name}")
            elif path.stat().st_size > MAX_FILE:
                chk.error("報告", row, "附件檔名", f"超過 25MB，請先壓縮：{name}")
            else:
                paths.append(path)
                used_files[name] += 1
                if used_files[name] == 2:
                    chk.warn("報告", row, "附件檔名", f"同一個檔案被多份報告使用：{name}")

        if item is not None:
            item["reports"].append({
                "row": row,
                "data": {
                    "report_type": v.get("文件類型") or None,
                    "title": v.get("文件名稱") or None,
                    "test_items": v.get("檢驗項目") or None,
                    "lab": v.get("檢驗單位") or None,
                    "test_date": test.isoformat() if test else None,
                    "expiry_date": expiry.isoformat() if expiry else None,
                    "note": v.get("備註") or None,
                },
                "files": paths,
            })
    if files_dir and files_dir.is_dir():
        for extra in sorted(p.name for p in files_dir.iterdir() if p.is_file() and p.name not in used_files):
            chk.warn("附件資料夾", "", "", f"沒有任何報告用到這個檔案：{extra}")


# --- website API -----------------------------------------------------------------

class Site:
    def __init__(self, base):
        self.base = base.rstrip("/") + "/"
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def csrf(self):
        return next((c.value for c in self.jar if c.name == "inspection_csrftoken"), "")

    def call(self, method, path, data=None, raw=None, timeout=60):
        headers = {"X-CSRFToken": self.csrf()}
        body = raw
        if data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            headers["Content-Type"] = "application/octet-stream"
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                msg = json.loads(exc.read()).get("error")
            except ValueError:
                msg = None
            raise RuntimeError(f"{method} {path}：{msg or exc}") from None

    def login(self, user, password):
        mode = self.call("GET", "api/auth-mode")
        if mode.get("mode") != "accounts":
            raise RuntimeError("這個網址不是 Django 版網站（不支援個人帳號登入）")
        self.call("POST", "api/login", {"username": user, "password": password})
        return self.call("GET", "api/me")


# --- main ------------------------------------------------------------------------

def write_report(chk, excel):
    out = excel.with_name(excel.stem + "_檢查結果.csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["等級", "工作表", "列", "欄位", "問題"])
        w.writerows(chk.problems)
    return out


def main():
    ap = argparse.ArgumentParser(description="匯入品項建檔模板到檢驗報告管理系統")
    ap.add_argument("excel", type=Path, help="品項建檔模板.xlsx")
    ap.add_argument("--files", type=Path, help="附件資料夾")
    ap.add_argument("--site", required=True, help="網站網址，例 http://<主機>/inspection/")
    ap.add_argument("--user", required=True, help="登入帳號")
    ap.add_argument("--commit", action="store_true", help="檢查通過後真的匯入（沒加只檢查）")
    ap.add_argument("--ask", action="store_true", help="檢查通過後詢問要不要匯入（給 匯入建檔.bat 用）")
    ap.add_argument("--no-backup", action="store_true", help="不先備份（不建議）")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    print(f"讀取 {args.excel.name} …")
    wb = load_workbook(args.excel, data_only=True)  # values only; macros / formulas are never run
    for name in ("品項", "報告"):
        if name not in wb.sheetnames:
            sys.exit(f"找不到「{name}」工作表，請使用正式的建檔模板")

    password = os.environ.get("INSPECTION_PASSWORD") or getpass.getpass(f"{args.user} 的密碼：")
    site = Site(args.site)
    me = site.login(args.user, password)
    print(f"已登入：{me['user']['name']}（{'編輯' if me['role'] == 'edit' else '僅檢視'}）")
    if me["role"] != "edit":
        sys.exit("這個帳號沒有編輯權限，無法匯入")
    settings = site.call("GET", "api/settings")
    materials = json.loads(settings.get("material_types") or "[]")
    valid_months = int(settings.get("default_valid_months") or 12)

    chk = Checker()
    items = check_items(read_sheet(wb, "品項"), chk, materials)
    check_reports(read_sheet(wb, "報告"), chk, items, args.files, valid_months)

    existing = {(i["code"], i["supplier_code"]) for i in site.call("GET", "api/items")}
    skipped = [k for k in items if k in existing]
    for key in skipped:
        chk.warn("品項", items[key]["row"], "品號", f"網站上已有 {key[0]}／{key[1]}，這筆和它的報告會略過")
    to_create = [v for k, v in items.items() if k not in existing]

    n_reports = sum(len(i["reports"]) for i in to_create)
    n_files = sum(len(r["files"]) for i in to_create for r in i["reports"])
    report_file = write_report(chk, args.excel)
    print(f"\n檢查結果：錯誤 {len(chk.errors)}、提醒 {len(chk.problems) - len(chk.errors)}（明細：{report_file.name}）")
    for level, sheet, row, field, msg in chk.problems[:30]:
        where = f"{sheet} 第 {row} 列 {field}" if row else sheet
        print(f"  [{level}] {where}：{msg}")
    if len(chk.problems) > 30:
        print(f"  …另有 {len(chk.problems) - 30} 筆，請看檢查結果檔")
    print(f"\n預計新增：品項 {len(to_create)}、報告 {n_reports}、附件 {n_files}（已存在略過 {len(skipped)}）")

    if chk.errors:
        sys.exit("\n有錯誤，未匯入。請把檢查結果交給採購修正後再跑一次。")
    if not to_create:
        print("\n沒有需要新增的資料。")
        return
    if not args.commit and args.ask:
        answer = input(f"\n確定要匯入 品項 {len(to_create)}、報告 {n_reports}、附件 {n_files} 嗎？輸入 Y 匯入，其他鍵取消：")
        args.commit = answer.strip().upper() == "Y"
        if not args.commit:
            print("已取消，沒有寫入任何資料。")
            return
    if not args.commit:
        print("\n這次只檢查、沒有寫入。確認無誤後加 --commit 匯入。")
        return

    if args.no_backup:
        print("\n（略過備份）")
    else:
        print("\n備份伺服器資料庫 …", site.call("POST", "api/backup")["file"])

    log = {"started": dt.datetime.now().isoformat(timespec="seconds"), "site": args.site, "user": args.user,
           "items": [], "files": []}
    for start in range(0, len(to_create), BATCH):
        batch = to_create[start:start + BATCH]
        payload = []
        for i, item in enumerate(batch):
            v = item["values"]
            payload.append({
                "code": v["品號"], "name": v["品名"], "spec": v.get("規格") or None,
                "supplier_code": v["廠編"], "supplier": v["供應商"], "material": v.get("物料類別") or None,
                "category": AREA_CATEGORY[v["文件分區"]], "note": v.get("備註") or None,
                "reports": [{**r["data"], "ref": f"{start + i}-{j}"} for j, r in enumerate(item["reports"])],
            })
        result = site.call("POST", "api/import", {"items": payload}, timeout=300)
        log["items"] += result["items"]
        for i, item in enumerate(batch):
            for j, rep in enumerate(item["reports"]):
                report_id = result["refs"][f"{start + i}-{j}"]
                for path in rep["files"]:
                    site.call("PUT", f"api/reports/{report_id}/files?name={urllib.parse.quote(path.name)}",
                              raw=path.read_bytes(), timeout=300)
                    log["files"].append({"report_id": report_id, "file": path.name})
        print(f"  已匯入 {min(start + BATCH, len(to_create))}／{len(to_create)} 個品項")

    log_file = args.excel.with_name(f"{args.excel.stem}_匯入紀錄_{dt.datetime.now():%Y%m%d_%H%M%S}.json")
    log_file.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n完成：品項 {len(log['items'])}、報告 {n_reports}、附件 {len(log['files'])}。紀錄：{log_file.name}")
    site.call("POST", "api/logout")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        sys.exit(f"失敗：{exc}")
