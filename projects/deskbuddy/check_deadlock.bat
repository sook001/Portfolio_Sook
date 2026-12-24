@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -m deskbuddy.steam_timeline --watch
pause
