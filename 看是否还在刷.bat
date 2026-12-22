@echo off
chcp 65001 >nul
echo 正在看后台任务，请稍等...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0看是否还在刷.ps1"
echo.
echo 看完按任意键关闭窗口。
pause >nul
