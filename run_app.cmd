@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 (
    echo 無法建立 Python 3.11 虛擬環境。
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo 安裝必要套件失敗。
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m photo_bg_remover
pause
