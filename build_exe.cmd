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
  echo 安裝程式必要套件失敗。
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 (
  echo 安裝打包工具失敗。
  pause
  exit /b 1
)

set "BUILD_WORK=%TEMP%\photo-bg-remover-build"
set "BUILD_DIST=%TEMP%\photo-bg-remover-dist"
set "APP_NAME=PhotoBgRemover"
set "FINAL_DIST=dist\PhotoBgRemover_birefnet"

if exist "%BUILD_WORK%" (
  rmdir /s /q "%BUILD_WORK%"
)

if exist "%BUILD_DIST%" (
  rmdir /s /q "%BUILD_DIST%"
)

if exist "%FINAL_DIST%" (
  rmdir /s /q "%FINAL_DIST%"
)

".venv\Scripts\python.exe" -m PyInstaller ^
  --noconfirm ^
  --windowed ^
  --name "%APP_NAME%" ^
  --workpath "%BUILD_WORK%" ^
  --distpath "%BUILD_DIST%" ^
  --collect-all tkinterdnd2 ^
  --collect-all rembg ^
  --copy-metadata PyMatting ^
  --copy-metadata rembg ^
  --hidden-import onnxruntime.capi.onnxruntime_pybind11_state ^
  photo_bg_remover\__main__.py

if errorlevel 1 (
  echo 打包失敗。
  pause
  exit /b 1
)

xcopy "%BUILD_DIST%\%APP_NAME%" "%FINAL_DIST%\" /e /i /y
if errorlevel 1 (
  echo 複製打包結果失敗。
  pause
  exit /b 1
)

echo.
echo 打包完成：
echo %FINAL_DIST%\%APP_NAME%.exe
echo.
pause
