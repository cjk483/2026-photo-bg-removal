# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案說明

桌面版相片去背工具（Windows .exe）。使用者拖放圖片後，程式以本機 AI 模型自動去除背景，支援批次處理，輸出透明底 PNG。

## 執行與開發

```bash
# 開發測試（直接跑 Python）
python app.py

# 打包成 exe（輸出至 dist\相片去背工具\）
build.bat
```

## 技術選擇

| 項目 | 選擇 |
|------|------|
| GUI | CustomTkinter + TkinterDnD2（拖曳支援） |
| 去背模型 | rembg + **birefnet-general**（最高品質，973 MB） |
| 邊緣細化 | alpha matting（`alpha_matting=True`） |
| 打包 | PyInstaller `--onedir --windowed` |

## AI 模型

- 檔案路徑：`C:\Users\<user>\.u2net\birefnet-general.onnx`
- 首次使用自動下載（973 MB），之後離線運作
- 每次開程式第一次按「開始去背」需載入約 12 秒
- 每張圖片處理約 22 秒（含 alpha matting）

## 架構

`app.py` 是唯一程式碼檔，主要結構：

- `FileRow` — 清單中每筆檔案的 widget（顯示檔名 + 狀態）
- `App(TkinterDnD.Tk)` — 主視窗
  - 左側面板：拖放區、檔案清單、輸出設定
  - 右側：去背結果預覽（棋盤格 = 透明）
  - 底部：進度條 + 百分比 + 開始按鈕
- `App._worker()` — 背景 thread 執行去背，透過 `queue.Queue` 回傳進度
- `App._poll_queue()` — 每 100ms 用 `after()` 輪詢 queue，更新 UI

**Thread 安全原則**：worker thread 只能透過 queue 傳遞訊息，禁止直接操作任何 widget。

## 輸出

- 格式：PNG（透明背景）
- 預設：與原圖同資料夾，檔名加 `_nobg`
- 可在 UI 指定其他輸出資料夾

## 完成前自我測試規範

修改任何功能後，**必須先在終端機執行核心邏輯測試**，確認無誤才能回報完成：

```bash
python -c "from app import App; from rembg import new_session, remove; ..."
```
