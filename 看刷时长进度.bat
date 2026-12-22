@echo off
chcp 65001 >nul
echo 正在看刷时长进度，请稍等...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0看刷时长进度.ps1"
echo.
echo 看完按任意键关闭窗口。
pause >nul
