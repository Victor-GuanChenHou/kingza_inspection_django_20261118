"""Generate the Excel template procurement uses to (re)create the item master.

    python tools/make_template.py [output.xlsx]

Needs openpyxl (only on the PC that builds the template, not on the server).
The material list follows the system default; edit MATERIALS if it changes.
"""
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

MATERIALS = ["豬肉", "牛肉", "雞肉", "海鮮", "蔬菜", "水果", "醬料", "粉料", "油品", "乾貨", "蛋奶", "非食材"]
REPORT_TYPES = ["檢驗報告", "進口文件", "COA", "SDS", "聲明書／切結書", "證照／登記證", "其他"]
AREAS = ["食材原料", "其他文件（門市備查）"]
ROWS = 2000  # rows prepared with dropdowns / checks

# (header, width, required, note)
ITEM_COLS = [
    ("品號", 14, True, "ERP 品號，例 KB4200037。以文字儲存，前導 0 不會消失"),
    ("品名", 32, True, "例 神農黑豚1983熟成大里肌(冷凍)"),
    ("規格", 24, False, "例 約4kg/條 真空包裝"),
    ("廠編", 10, True, "供應商廠編，例 K017。同品號不同供應商要分兩列"),
    ("供應商", 20, True, "供應商簡稱，例 全台"),
    ("物料類別", 12, False, "下拉選擇；清單不夠用可先留白，到網站「管理類別」新增"),
    ("文件分區", 18, True, "食材原料＝列入到期提醒；其他文件（門市備查）＝只存放、不提醒"),
    ("備註", 30, False, ""),
]
REPORT_COLS = [
    ("品號", 14, True, "要對應「品項」工作表的品號"),
    ("廠編", 10, True, "要對應「品項」工作表的廠編（品號＋廠編找到唯一品項）"),
    ("文件類型", 16, True, "下拉選擇"),
    ("文件名稱", 28, False, "例 SGS 農藥殘留檢驗報告"),
    ("檢驗項目", 24, False, "多個用「、」分隔，例 農藥殘留、重金屬"),
    ("檢驗單位", 14, False, "例 SGS"),
    ("檢驗日期", 12, False, "YYYY-MM-DD，例 2026-11-01"),
    ("到期日", 12, False, "YYYY-MM-DD；空白＝檢驗日期＋12 個月；SDS 可空白（長期有效）"),
    ("附件檔名", 30, False, "與模板一起交回的資料夾內檔名，多個用「、」分隔，例 KB4200037_SGS.pdf"),
    ("備註", 24, False, "報告編號可寫這裡，系統會用來檢查重複上傳"),
]

HEAD_REQ = PatternFill("solid", fgColor="1F4E79")
HEAD_OPT = PatternFill("solid", fgColor="5B7DA8")
RED = PatternFill("solid", fgColor="F8CBAD")
YELLOW = PatternFill("solid", fgColor="FFF2CC")
THIN = Side(style="thin", color="BFBFBF")
FONT = "Microsoft JhengHei"


def col(i):
    return chr(ord("A") + i)


def header(ws, cols):
    for i, (name, width, required, note) in enumerate(cols):
        c = ws.cell(row=1, column=i + 1, value=name + (" *" if required else ""))
        c.font = Font(name=FONT, bold=True, color="FFFFFF")
        c.fill = HEAD_REQ if required else HEAD_OPT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = Border(bottom=THIN)
        if note:
            c.comment = Comment(note, "系統")
        ws.column_dimensions[col(i)].width = width
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{col(len(cols) - 1)}{ROWS + 1}"
    for row in ws.iter_rows(min_row=2, max_row=ROWS + 1, max_col=len(cols)):
        for c in row:
            c.font = Font(name=FONT)
            c.number_format = "@"  # text: keeps leading zeros, no auto date conversion


def dropdown(ws, rng, source, prompt):
    dv = DataValidation(type="list", formula1=source, allow_blank=True, showErrorMessage=True,
                        errorTitle="請從清單選擇", error="請用下拉選單選擇", promptTitle="選擇", prompt=prompt)
    dv.add(rng)
    ws.add_data_validation(dv)


def require(ws, letter, key_letter):
    """Highlight a blank required cell when the row is otherwise in use."""
    ws.conditional_formatting.add(
        f"{letter}2:{letter}{ROWS + 1}",
        FormulaRule(formula=[f'AND(COUNTA($A2:${key_letter}2)>0,LEN(TRIM({letter}2))=0)'], fill=YELLOW),
    )


def build(path):
    wb = Workbook()

    # --- 說明 ---
    ws = wb.active
    ws.title = "說明"
    lines = [
        ("品項建檔模板（檢驗報告管理系統）", "title"),
        ("", None),
        ("一、填寫方式", "h"),
        ("1.「品項」工作表：一列＝一個品項＋一家供應商。同一個品號有兩家供應商，就填兩列（廠編不同）。", None),
        ("2.「報告」工作表（選填）：已經有的檢驗報告可以一起填，用「品號＋廠編」對應到品項。一個品項可以有多份報告。", None),
        ("3. 附件：把 PDF／圖片放在同一個資料夾，檔名填在「報告」工作表的「附件檔名」，連同這個 Excel 一起交回。", None),
        ("4. 欄名有 * 的是必填（深藍色）。必填沒填會變黃色；「品號＋廠編」重複會變紅色。", None),
        ("5. 日期一律寫成 2026-11-01 的格式。欄位已設為文字，品號前面的 0 不會消失。", None),
        ("6. 物料類別、文件類型、文件分區請用下拉選單；滑鼠移到欄名上可看說明。", None),
        ("", None),
        ("二、範例（僅供參考，請勿貼進品項／報告工作表）", "h"),
        ("品項：KB4200037｜神農黑豚1983熟成大里肌(冷凍)｜約4kg/條 真空包裝｜K017｜全台｜豬肉｜食材原料", None),
        ("品項：KC2100001｜客家酸菜(整株)｜kg｜K102｜忠欣｜蔬菜｜食材原料", None),
        ("品項：KC2100001｜客家酸菜(整株)｜kg｜K215｜森鮮｜蔬菜｜食材原料　← 同品號、不同供應商，分兩列", None),
        ("報告：KB4200037｜K017｜檢驗報告｜SGS 動物用藥殘留｜動物用藥、瘦肉精｜SGS｜2026-10-15｜（空白）｜KB4200037_SGS_20261015.pdf", None),
        ("", None),
        ("三、交回後", "h"),
        ("會員經營部會先檢查（必填、重複、日期格式、附件是否找得到），有問題會列出來請採購修正，確認無誤後一次匯入系統。", None),
    ]
    for r, (text, style) in enumerate(lines, start=1):
        c = ws.cell(row=r, column=1, value=text)
        c.font = Font(name=FONT, size=16 if style == "title" else 11, bold=style in ("title", "h"))
    ws.column_dimensions["A"].width = 120

    # --- 選項 (lists for dropdowns) ---
    opt = wb.create_sheet("選項")
    for c_idx, (title, values) in enumerate((("物料類別", MATERIALS), ("文件類型", REPORT_TYPES), ("文件分區", AREAS))):
        opt.cell(row=1, column=c_idx + 1, value=title).font = Font(name=FONT, bold=True)
        for r, v in enumerate(values, start=2):
            opt.cell(row=r, column=c_idx + 1, value=v).font = Font(name=FONT)
        opt.column_dimensions[col(c_idx)].width = 20
    opt.cell(row=1, column=5, value="清單要增加請通知會員經營部更新模板").font = Font(name=FONT, color="808080")

    # --- 品項 ---
    items = wb.create_sheet("品項", 1)
    header(items, ITEM_COLS)
    last = ROWS + 1
    dropdown(items, f"F2:F{last}", f"選項!$A$2:$A${len(MATERIALS) + 1}", "選擇物料類別")
    dropdown(items, f"G2:G{last}", f"選項!$C$2:$C${len(AREAS) + 1}", "食材原料＝會提醒到期")
    for letter in ("A", "B", "D", "E", "G"):
        require(items, letter, "H")
    # duplicate 品號＋廠編
    items.conditional_formatting.add(
        f"A2:A{last}",
        FormulaRule(formula=[f'AND($A2<>"",COUNTIFS($A$2:$A${last},$A2,$D$2:$D${last},$D2)>1)'], fill=RED),
    )
    items.conditional_formatting.add(
        f"D2:D{last}",
        FormulaRule(formula=[f'AND($D2<>"",COUNTIFS($A$2:$A${last},$A2,$D$2:$D${last},$D2)>1)'], fill=RED),
    )

    # --- 報告 ---
    reports = wb.create_sheet("報告", 2)
    header(reports, REPORT_COLS)
    dropdown(reports, f"C2:C{last}", f"選項!$B$2:$B${len(REPORT_TYPES) + 1}", "選擇文件類型")
    for letter in ("A", "B", "C"):
        require(reports, letter, "J")
    date_rule = 'AND(LEN({c}2)>0,OR(LEN({c}2)<>10,MID({c}2,5,1)<>"-",MID({c}2,8,1)<>"-",ISERROR(DATEVALUE({c}2))))'
    for letter in ("G", "H"):
        reports.conditional_formatting.add(
            f"{letter}2:{letter}{last}", FormulaRule(formula=[date_rule.format(c=letter)], fill=RED)
        )
    # 品號＋廠編 must exist on the 品項 sheet
    for letter in ("A", "B"):
        reports.conditional_formatting.add(
            f"{letter}2:{letter}{last}",
            FormulaRule(formula=[f'AND($A2<>"",$B2<>"",COUNTIFS(品項!$A:$A,$A2,品項!$D:$D,$B2)=0)'], fill=RED),
        )

    wb.active = 1
    wb.save(path)
    print("saved", path)


if __name__ == "__main__":
    default = Path(__file__).resolve().parents[3] / "品項建檔模板.xlsx"
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
