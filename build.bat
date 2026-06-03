@echo off
chcp 65001 >nul
echo ========================================
echo  相片去背工具 - 打包程序
echo ========================================
echo.

pyinstaller ^
  --noconfirm ^
  --windowed ^
  --name "相片去背工具" ^
  --collect-all rembg ^
  --collect-all onnxruntime ^
  --collect-all tkinterdnd2 ^
  --collect-all skimage ^
  --collect-all PIL ^
  --hidden-import customtkinter ^
  --hidden-import darkdetect ^
  --hidden-import pymatting ^
  --hidden-import numba ^
  app.py

echo.
echo ========================================
echo  完成！執行檔位於：
echo  dist\相片去背工具\相片去背工具.exe
echo ========================================
pause
