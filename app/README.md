# 檢驗報告管理系統（Django 版）

採購／品管檢驗報告的查詢與到期提醒系統。這是取代舊版 `server.py`（只用 Python 標準函式庫）的正式版本。

## 架構

```
瀏覽器 → nginx（反向代理；前端網頁與後台樣式由 nginx 直接提供）
           → waitress（WSGI 伺服器，127.0.0.1:8091）
              → Django 5.2 LTS
                 → SQLite（data/inspection.sqlite3）＋附件（data/media/）
cron → manage.py send_reminders（到期提醒信）／backup_db（每日備份）
```

| 項目 | 技術 |
|---|---|
| 框架 | Django 5.2 LTS（官方支援到 2028-04） |
| WSGI 伺服器 | waitress 3（純 Python、無相依套件） |
| 資料庫 | SQLite，結構由 Django Migrations 管理 |
| 登入 | Django Auth 個人帳號；群組「編輯者」「檢視者」控制權限 |
| 防偽造請求 | Django CSRF（前端送 `X-CSRFToken` 標頭） |
| 後台 | Django Admin（`/inspection/admin/`）：帳號管理、資料與紀錄唯讀查詢 |
| 設定與密碼 | 環境變數（`.env`，systemd `EnvironmentFile`），不放進程式碼 |
| 排程 | cron 呼叫 management command |

### 相依套件（`requirements.txt`）

| 套件 | 用途 | 授權 |
|---|---|---|
| Django 5.2.19 | 網站框架 | BSD-3 |
| asgiref 3.12.1 | Django 必要元件（3.13 起不支援 Python 3.10，故鎖 3.12.1） | BSD-3 |
| sqlparse 0.6.1 | Django 必要元件 | BSD-3 |
| waitress 3.0.2 | WSGI 伺服器 | ZPL 2.1 |
| typing_extensions | 只有 Python 3.10 需要（asgiref 相依） | PSF |

全部是純 Python 套件。安裝包內附 `wheels/` 離線安裝檔，主機不需連外網。

**主機需求：Python 3.10 以上**（Django 5.2 的最低需求）、nginx。

## 程式結構

```
config/                 Django 專案設定（settings.py、urls.py、wsgi.py）
inspection/             主要 app
  models.py             資料表：品項、報告、附件、設定、編輯紀錄、寄信紀錄
  views.py              JSON API（/api/...）
  urls.py               API 路由
  services/             業務邏輯（清單彙整、編輯紀錄、提醒信、設定）
  templates/            提醒信樣板
  management/commands/  指令：send_reminders、backup_db、create_account、import_legacy
  migrations/           資料表版本（0002 建立權限群組與預設設定）
  tests.py              自動測試（manage.py test）
frontend/               前端單頁網頁（與 Cloudflare 試用版共用同一份）
deploy/                 nginx、systemd、crontab 設定範本
```

## 安裝（Linux）

```bash
# 1. 解壓縮
sudo mkdir -p /opt/kingza-inspection && cd /opt/kingza-inspection
sudo unzip -o kingza_inspection_django_*.zip -d .        # 得到 app/ 與 wheels/
python3 --version                                         # 需 3.10 以上

# 2. 虛擬環境＋離線安裝套件
sudo python3 -m venv venv
sudo venv/bin/pip install --no-index --find-links wheels -r app/requirements.txt

# 3. 設定
cd app
sudo cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # 填入 DJANGO_SECRET_KEY
sudo nano .env                                                  # SMTP、網址等
sudo chmod 600 .env

# 4. 建立資料庫、收集後台樣式
sudo ../venv/bin/python manage.py migrate
sudo ../venv/bin/python manage.py collectstatic --noinput

# 5. 建立帳號（密碼會互動詢問，不會留在指令紀錄）
sudo ../venv/bin/python manage.py create_account it_admin --name 資訊部 --role edit --admin
sudo ../venv/bin/python manage.py create_account amy --name 王小美 --role edit    # 採購／品保
sudo ../venv/bin/python manage.py create_account store01 --name 門市查詢 --role view

# 6. 權限
sudo chown -R www-data:www-data /opt/kingza-inspection/app/data

# 7. 服務
sudo cp deploy/kingza-inspection.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now kingza-inspection
curl -s http://127.0.0.1:8091/api/auth-mode              # 應回 {"mode": "accounts"}

# 8. nginx：把 deploy/nginx_inspection.conf 加進現有 server { } 區塊
sudo nginx -t && sudo systemctl reload nginx

# 9. 排程：內容見 deploy/crontab.txt
sudo crontab -u www-data -e
```

## 日常維護

| 工作 | 方式 |
|---|---|
| 新增／停用帳號、重設密碼 | 後台 `/inspection/admin/` →「使用者」，或 `manage.py create_account` |
| 調整權限 | 把使用者加到「編輯者」或「檢視者」群組 |
| 測試寄信 | `manage.py send_reminders --test` |
| 手動備份 | `manage.py backup_db`（附件目錄 `data/media/` 請一併納入主機備份） |
| 自動測試 | `manage.py test inspection` |
| 更新程式 | 換新的 app/ 後執行 `migrate`、`collectstatic`，再 `systemctl restart kingza-inspection` |

## 匯入舊資料

```bash
# 舊版內網／展示版（SQLite＋附件資料夾）
manage.py import_legacy --db 舊版/data/inspection.db --files 舊版/data/files

# Cloudflare 試用版（D1 匯出的 .sql；附件需另外匯出）
manage.py import_legacy --sql d1_export.sql --files 匯出的附件資料夾
```

品項、報告、附件的編號會保留，舊連結繼續有效。

## 採購批次建檔（品項建檔模板.xlsx）

在**辦公室電腦**執行，不需要主機權限；程式用一般帳號登入網站、走與瀏覽器相同的 API。
需要該電腦有 `openpyxl`（`pip install openpyxl`），主機不用多裝套件。

```bash
# 1. 只檢查（預設不寫入）：必填、品號＋廠編重複、日期格式、附件是否存在、是否已在網站上
python tools/import_excel.py 品項建檔模板.xlsx --files 附件資料夾 --site http://<主機>/inspection/ --user <帳號>

# 2. 檢查無錯誤後正式匯入：先在主機備份資料庫，再建立品項、報告、上傳附件
python tools/import_excel.py ... --commit
```

- 密碼每次手動輸入，不存檔
- 有任何「錯誤」就不會匯入；問題明細另存成「<檔名>_檢查結果.csv」，可直接交給採購修正
- 網站上已有的「品號＋廠編」自動略過，重跑不會重複建檔
- 每批 50 個品項為一個交易，失敗整批不寫入；每筆都記在編輯紀錄（動作「批次匯入」）
- 備份需要後台（staff）帳號；匯入完成另存「<檔名>_匯入紀錄_時間.json」
- 模板由 `tools/make_template.py` 產生（物料類別、文件類型清單改了要重新產生）

## 本機展示（Windows）

`.env` 設 `SERVE_FRONTEND=1`（讓 Django 自己提供網頁，不需要 nginx），然後執行 `start_demo.bat`。
