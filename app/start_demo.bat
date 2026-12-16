@echo off
chcp 65001 >nul
cd /d %~dp0
echo 檢驗報告管理系統（Django 展示版）  同事請開 http://192.168.7.20:8091/
echo 關閉這個視窗 = 停止網站
.venv\Scripts\python -m waitress --listen=0.0.0.0:8091 config.wsgi:application
pause
