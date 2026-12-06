@echo off
setlocal
echo [Echo] Opening the development launcher...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-local.ps1"
if errorlevel 1 (
  echo.
  echo Echo launcher failed. See the error above.
  pause
  exit /b 1
)
endlocal
exit /b 0
