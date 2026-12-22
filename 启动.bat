@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 依次尝试：环境变量 HC_PYTHON → py 启动器 → PATH 里的 python
if defined HC_PYTHON (
    "%HC_PYTHON%" -u menu.py
    goto done
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -u menu.py
    goto done
)
python -u menu.py
:done
if "%ERRORLEVEL%"=="42" exit /b 0
echo.
pause
