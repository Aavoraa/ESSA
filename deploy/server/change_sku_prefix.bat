@echo off
rem ============================================================================
rem  Change the SKU prefix: ESSA-00001 -> TQ-00001, on every item and piece code
rem  already issued and on every new one. One time. Then restarts ESSA.
rem  Tags already printed with ESSA-... keep scanning.
rem ============================================================================
setlocal

net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

title Change SKU prefix to TQ-
set "PY=%~dp0..\..\backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONIOENCODING=utf-8"

rem the database connection lives in ESSA\.env (never in this file)
if exist "%~dp0..\..\.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%~dp0..\..\.env") do (
    if not "%%A"=="" if not defined %%A set "%%A=%%B"
  )
)

"%PY%" "%~dp0sku_prefix.py"
if errorlevel 1 goto end
echo.
choice /m "Rename them now"
if errorlevel 2 goto end
"%PY%" "%~dp0sku_prefix.py" --apply
if errorlevel 1 goto end
echo.
echo Restarting ESSA so every screen picks up the new codes ...
"%PY%" "%~dp0server_setup.py" restart

:end
echo.
pause
endlocal
