# 專案紀錄

## 2026-06-03 初始化

- 建立專案基本文件：`AGENTS.md`、`README.md`、`.gitignore`、`docs/PROJECT_NOTES.md`。
- 確認目前資料夾位在上一層 `G:\我的雲端硬碟\2026codex` 的 Git 儲存庫內。
- 保持中性初始化，不預設任何技術框架。
- GitHub CLI 已登入 `cjk483`。
- Node.js、npm、Git、GitHub CLI 皆可用。

## 待確認

- 是否需要建立固定資料夾：`raw/`、`processed/`、`references/`。
- 是否需要連到特定 GitHub repo。
- 是否需要建立 Obsidian 專案駕駛艙筆記。
- 是否需要建立照片去背的自動化流程或工具。

## 2026-06-03 第一版開發方向

- 使用者確認方向：
  - 做 Windows 本機版，在自己電腦上用。
  - 採免費模式。
  - 去背品質盡量好。
  - 支援人物、商品與其他提案素材使用情境。
- 技術決策：
  - 使用 Python 桌面程式，避免一開始導入較重的桌面框架。
  - 使用免費開源 `rembg` 作為第一個去背引擎。
  - 預設 `isnet-general-use` 模型，並開啟 alpha matting 邊緣優化。
  - 程式架構保留模式選擇，未來可替換或新增模型。
- 已建立：
  - `photo_bg_remover/app.py`
  - `photo_bg_remover/__main__.py`
  - `requirements.txt`
  - `run_app.cmd`

## 2026-06-03 exe 打包方式

- 新增 `build_exe.cmd`，用 PyInstaller 產生 Windows `.exe`。
- 新增 `requirements-build.txt`，將打包工具與程式執行套件分開。
- 打包輸出位置：`dist\PhotoBgRemover\PhotoBgRemover.exe`。
- 採用資料夾版 App，搬移時要搬整個 `dist\PhotoBgRemover\` 資料夾。
- `build/`、`dist/`、`*.spec` 等打包產物與中間檔加入 `.gitignore`。
- 已成功使用 PyInstaller 6.20.0 打包。

## 2026-06-03 exe 啟動錯誤修正

- 使用者回報 `.exe` 啟動時出現 `attempted relative import with no known parent package`。
- 原因：PyInstaller 將 `photo_bg_remover/__main__.py` 作為入口腳本執行時，相對匯入 `from .app import main` 無法解析。
- 修正：改為絕對匯入 `from photo_bg_remover.app import main`，再重新打包。
- 重新打包時發現 Google Drive 專案路徑會干擾 PyInstaller 組裝 Tcl/Tk 大量檔案，因此改為先在 Windows `%TEMP%` 暫存路徑打包，再複製回 `dist\PhotoBgRemover\`。

## 2026-06-03 去背失敗與介面調整

- 使用者回報拖入兩張圖後去背失敗，錯誤包含 `No package metadata was found for pymatting` 與 `'NoneType' object has no attribute 'write'`。
- 修正打包設定：加入 `--copy-metadata PyMatting` 與 `--copy-metadata rembg`，避免 `.exe` 缺少去背套件 metadata。
- 輸出邏輯改為預設自動存回每張原照片所在資料夾，不再輸出到 `_internal\processed`。
- 新增底部進度條與 `進度：已完成 / 總數`。
- 拖曳區域加大，並標示完成後會存回原資料夾。
- 調整底部控制列，讓左側清單與右側預覽維持同一個主工作區高度。
- 舊版 `dist\PhotoBgRemover` 被開啟中的程式鎖住，因此本次修正版另存為 `dist\PhotoBgRemover_fixed\PhotoBgRemover.exe`。
- 已用 `PhotoBgRemover.exe --smoke-test` 驗證修正版 `.exe` 能實際跑去背流程，結果為 exit code `0`。

## 2026-06-03 每張照片進度顯示

- 保留拖入照片後自動開始去背。
- 左側照片清單改為逐張顯示百分比與階段：
  - `等待處理 0%`
  - `載入模型 10%`
  - `模型就緒 30%`
  - `讀取圖片 40%`
  - `去背處理 60%`，若處理較久會持續緩慢增加到 `90%`
  - `儲存 PNG 95%`
  - `完成 100%`
- 三個主要區塊改為同一排三欄：照片清單、原圖預覽、去背結果，上緣齊平。

## 2026-06-03 去背全失敗與清單連動修正

- 使用者回報新版仍顯示全部失敗，且左側點選照片時右側預覽沒有跟著切換。
- 推定主要失敗原因：Windows `--windowed` `.exe` 沒有終端機，第三方去背套件在模型下載或處理時嘗試寫入 `stdout/stderr`，導致 `'NoneType' object has no attribute 'write'`。
- 修正：在 `.exe` 入口補上安全的 `stdout/stderr`，沒有終端機時導向 `os.devnull`。
- 新增左側清單點選連動：點選任一照片會立即顯示對應原圖；若該照片已去背完成，也會顯示對應去背結果。
- 使用者手動點選照片後，後續背景處理進度不再自動搶回清單選取狀態。

## 2026-06-03 去背失敗備援與錯誤紀錄

- 使用者回報 `PhotoBgRemover_linked` 仍然全部失敗。
- 本機 Python 以 `高品質自動 + 邊緣優化` 測試可成功，表示失敗較可能發生在 `.exe` 打包環境或特定照片流程。
- 新增三段式自動備援：
  - 原設定去背。
  - 若失敗，關閉邊緣優化後重試。
  - 若仍失敗，改用快速模型 `u2netp` 重試。
- 若全部失敗，寫入完整錯誤紀錄到 `%TEMP%\PhotoBgRemover\error-log.txt`。
- `.exe` 入口調整為先建立安全的 `stdout/stderr`，再匯入 App 模組。

## 2026-06-03 BiRefNet 模型沿用

- 使用者說 Claude Code 已下載 BiRefNet 模型，要求沿用，不重複下載。
- 已確認本機存在：`C:\Users\cjk48\.u2net\birefnet-general.onnx`，大小約 973 MB。
- 已確認目前 `rembg` 可載入 `birefnet-general`，session 類型為 `BiRefNetSessionGeneral`。
- 新增模式：`BiRefNet 高品質`，對應 `birefnet-general`。
- 調整備援順序：
  - `人物` 失敗時優先改用 `birefnet-general`，再改用 `isnet-general-use`，最後才用 `u2netp`。
  - `高品質自動` 失敗時優先改用 `birefnet-general`。
- 內部 smoke test 改用 `BiRefNet 高品質`，確保打包後也會驗證 BiRefNet。

## 2026-06-03 精簡模式選單

- 依使用者確認，右上角模式選單保留：
  - `BiRefNet 高品質`
  - `人物備用`
  - `商品 / 一般`
  - `快速預覽`
- 移除 `高品質自動`，避免與 BiRefNet 高品質混淆。
- 預設模式改為 `BiRefNet 高品質`。
- 打包輸出統一到 `dist\PhotoBgRemover_birefnet\PhotoBgRemover.exe`。

## 2026-06-03 模式選單精簡與最終 exe

- 右上角模式選單精簡為：`BiRefNet 高品質`、`人物備用`、`商品 / 一般`、`快速預覽`。
- 預設模式改為 `BiRefNet 高品質`，不再顯示原本的「高品質自動」選項。
- 內部備援模型 `isnet-general-use` 顯示為 `ISNet 備用`，避免和主要模式混淆。
- 最終執行檔保留在 `dist\PhotoBgRemover_birefnet\PhotoBgRemover.exe`。
- 已確認 `dist` 裡只保留 `PhotoBgRemover_birefnet` 這個版本資料夾，且資料夾內只剩一個主執行檔。
- 已用 `PhotoBgRemover.exe --smoke-test` 驗證，結果 exit code `0`。
