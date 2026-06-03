import customtkinter as ctk
from tkinterdnd2 import TkinterDnD, DND_FILES
from tkinter import filedialog, StringVar
from PIL import Image, ImageTk
import threading
import queue
import io
import time
from pathlib import Path
from rembg import remove, new_session

SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

STATUS_PENDING    = "等待中"
STATUS_PROCESSING = "處理中"
STATUS_DONE       = "完成"
STATUS_ERROR      = "錯誤"

MODEL_NAME = "birefnet-general"
MODEL_FILE = "birefnet-general.onnx"
MODEL_URL  = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx"
MODEL_SIZE_HINT = "973 MB"

# ── Muji 色盤 ─────────────────────────────────────────────────
BG_MAIN   = "#F5F4F0"   # 主背景，溫暖米白
BG_PANEL  = "#EEECEA"   # 左側面板
BG_WHITE  = "#FFFFFF"   # 預覽區、輸入框
BORDER    = "#D8D6D0"   # 細邊線
TEXT_DARK = "#2C2C2C"   # 主文字
TEXT_MID  = "#888884"   # 次要文字
TEXT_HINT = "#BBBBBA"   # 提示文字
ACCENT    = "#4A4A48"   # 按鈕、強調


def f(size=13, bold=False):
    return ctk.CTkFont(family="Microsoft JhengHei", size=size,
                       weight="bold" if bold else "normal")


class FileRow(ctk.CTkFrame):
    STATUS_COLOR = {
        STATUS_PENDING:    TEXT_HINT,
        STATUS_PROCESSING: "#7A8FA6",
        STATUS_DONE:       "#6A9A7A",
        STATUS_ERROR:      "#B06060",
    }

    def __init__(self, master, filename: str, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.columnconfigure(0, weight=1)
        self.name_label = ctk.CTkLabel(
            self, text=filename, anchor="w", font=f(12), text_color=TEXT_DARK
        )
        self.name_label.grid(row=0, column=0, sticky="ew", padx=(4, 8))
        self.status_var = StringVar(value=STATUS_PENDING)
        self.status_label = ctk.CTkLabel(
            self, textvariable=self.status_var,
            width=50, anchor="e", font=f(11), text_color=TEXT_HINT
        )
        self.status_label.grid(row=0, column=1, sticky="e", padx=(0, 4))

    def set_status(self, s: str):
        self.status_var.set(s)
        color = self.STATUS_COLOR.get(s, TEXT_MID)
        self.status_label.configure(text_color=color)


class App(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()
        self.title("相片去背")
        self.geometry("1000x660")
        self.minsize(720, 500)
        self.configure(bg=BG_MAIN)

        ctk.set_appearance_mode("Light")
        ctk.set_default_color_theme("blue")

        self._files: list[Path] = []
        self._rows: dict[str, FileRow] = {}
        self._q: queue.Queue = queue.Queue()
        self._running = False
        self._session = None
        self._out_dir: Path | None = None
        self._preview_image = None
        self._load_start_time: float | None = None

        self._build_ui()
        self._register_drop()
        self._poll_queue()

    # ── UI ────────────────────────────────────────────────────

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=0, minsize=270)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)

        # ── 左側面板 ──────────────────────────────────────────
        left = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0, width=270,
                            border_width=0)
        left.grid(row=0, column=0, rowspan=2, sticky="nsew")
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)   # 清單可伸展

        # 標題
        ctk.CTkLabel(left, text="相片去背", font=f(16, bold=True),
                     text_color=TEXT_DARK, fg_color="transparent"
                     ).grid(row=0, column=0, padx=20, pady=(20, 0), sticky="w")

        # 拖放區
        drop = ctk.CTkFrame(left, fg_color=BG_WHITE, corner_radius=8,
                            border_width=1, border_color=BORDER, cursor="hand2")
        drop.grid(row=1, column=0, padx=16, pady=12, sticky="nsew")
        drop.grid_columnconfigure(0, weight=1)
        drop.grid_rowconfigure(0, weight=1)
        drop.grid_rowconfigure(1, weight=0)

        self._drop_icon = ctk.CTkLabel(
            drop, text="＋", font=ctk.CTkFont(family="Microsoft JhengHei", size=32),
            text_color=TEXT_HINT, fg_color="transparent"
        )
        self._drop_icon.grid(row=0, column=0, pady=(0, 4))

        ctk.CTkLabel(drop, text="拖曳圖片到此，或點此選擇",
                     font=f(12), text_color=TEXT_MID, fg_color="transparent"
                     ).grid(row=1, column=0)

        ctk.CTkLabel(drop, text="JPG · PNG · WEBP · BMP",
                     font=f(10), text_color=TEXT_HINT, fg_color="transparent"
                     ).grid(row=2, column=0, pady=(2, 16))

        self.drop_frame = drop
        for w in drop.winfo_children() + [drop]:
            w.bind("<Button-1>", self._on_click_select)

        # 分隔線
        ctk.CTkFrame(left, height=1, fg_color=BORDER
                     ).grid(row=2, column=0, padx=16, sticky="ew")

        # 清單標題列
        hdr = ctk.CTkFrame(left, fg_color="transparent")
        hdr.grid(row=3, column=0, padx=16, pady=(8, 2), sticky="ew")
        hdr.columnconfigure(0, weight=1)
        self.count_label = ctk.CTkLabel(hdr, text="尚未選擇圖片",
                                        font=f(11), text_color=TEXT_HINT)
        self.count_label.grid(row=0, column=0, sticky="w")
        self.clear_btn = ctk.CTkButton(
            hdr, text="清除", width=44, height=24,
            font=f(11), fg_color="transparent",
            border_width=1, border_color=BORDER,
            text_color=TEXT_MID, hover_color=BG_MAIN,
            command=self._clear_list
        )
        self.clear_btn.grid(row=0, column=1, sticky="e")

        # 檔案清單（固定高度）
        self.scroll_frame = ctk.CTkScrollableFrame(
            left, fg_color="transparent", height=130,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=TEXT_HINT
        )
        self.scroll_frame.grid(row=4, column=0, padx=12, pady=(0, 4), sticky="ew")
        self.scroll_frame.grid_columnconfigure(0, weight=1)

        # 分隔線
        ctk.CTkFrame(left, height=1, fg_color=BORDER
                     ).grid(row=5, column=0, padx=16, sticky="ew")

        # 輸出資料夾
        out_frame = ctk.CTkFrame(left, fg_color="transparent")
        out_frame.grid(row=6, column=0, padx=16, pady=12, sticky="ew")
        out_frame.columnconfigure(1, weight=1)
        ctk.CTkLabel(out_frame, text="輸出", font=f(11), text_color=TEXT_MID
                     ).grid(row=0, column=0, padx=(0, 8))
        self.out_var = StringVar(value="與原圖相同資料夾")
        ctk.CTkEntry(out_frame, textvariable=self.out_var, state="readonly",
                     font=f(11), fg_color=BG_WHITE, border_color=BORDER,
                     text_color=TEXT_DARK
                     ).grid(row=0, column=1, sticky="ew")
        ctk.CTkButton(out_frame, text="⋯", width=28, height=28,
                      font=f(12), fg_color="transparent",
                      border_width=1, border_color=BORDER,
                      text_color=TEXT_MID, hover_color=BG_MAIN,
                      command=self._pick_outdir
                      ).grid(row=0, column=2, padx=(6, 0))

        # ── 右側預覽區 ────────────────────────────────────────
        self.preview_frame = ctk.CTkFrame(self, fg_color=BG_WHITE, corner_radius=0)
        self.preview_frame.grid(row=0, column=1, sticky="nsew")
        self.preview_frame.grid_columnconfigure(0, weight=1)
        self.preview_frame.grid_rowconfigure(0, weight=1)

        self.preview_label = ctk.CTkLabel(
            self.preview_frame, text="去背結果將顯示於此",
            font=f(14), text_color=TEXT_HINT, fg_color="transparent"
        )
        self.preview_label.grid(row=0, column=0)
        self.preview_frame.bind("<Configure>", self._on_preview_resize)

        self._last_result_bytes: bytes | None = None

        # ── 底部工具列 ────────────────────────────────────────
        bottom = ctk.CTkFrame(self, fg_color=BG_MAIN, corner_radius=0, height=52,
                              border_width=0)
        bottom.grid(row=1, column=1, sticky="ew")
        bottom.grid_propagate(False)
        bottom.grid_columnconfigure(1, weight=1)

        # 細分隔線
        ctk.CTkFrame(bottom, height=1, fg_color=BORDER
                     ).grid(row=0, column=0, columnspan=3, sticky="ew")

        self.progress_text = ctk.CTkLabel(
            bottom, text="", width=220, anchor="w",
            font=f(11), text_color=TEXT_MID
        )
        self.progress_text.grid(row=1, column=0, padx=(16, 8), pady=12)

        self.progress_bar = ctk.CTkProgressBar(
            bottom, height=4, corner_radius=2,
            fg_color=BORDER, progress_color=ACCENT
        )
        self.progress_bar.set(0)
        self.progress_bar.grid(row=1, column=1, sticky="ew", padx=4)

        self.pct_label = ctk.CTkLabel(
            bottom, text="", width=36, anchor="e",
            font=f(11), text_color=TEXT_MID
        )
        self.pct_label.grid(row=1, column=2, padx=(4, 8))

        self.start_btn = ctk.CTkButton(
            bottom, text="開始去背", width=108, height=34,
            font=f(13, bold=True),
            fg_color=ACCENT, hover_color="#2C2C2A",
            text_color="#FFFFFF", corner_radius=4,
            command=self._start
        )
        self.start_btn.grid(row=1, column=3, padx=(0, 16))

    # ── 拖曳 ──────────────────────────────────────────────────

    def _register_drop(self):
        self.drop_frame.drop_target_register(DND_FILES)
        self.drop_frame.dnd_bind("<<Drop>>", self._on_drop)
        self.preview_frame.drop_target_register(DND_FILES)
        self.preview_frame.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event):
        self._add_files(self._parse_drop(event.data))

    @staticmethod
    def _parse_drop(raw: str) -> list[Path]:
        paths, raw, i = [], raw.strip(), 0
        while i < len(raw):
            if raw[i] == "{":
                end = raw.index("}", i)
                paths.append(Path(raw[i + 1:end]))
                i = end + 2
            else:
                end = raw.find(" ", i)
                if end == -1:
                    paths.append(Path(raw[i:]))
                    break
                paths.append(Path(raw[i:end]))
                i = end + 1
        return paths

    def _on_click_select(self, _=None):
        paths = filedialog.askopenfilenames(
            title="選擇圖片",
            filetypes=[("圖片檔案", "*.jpg *.jpeg *.png *.webp *.bmp"),
                       ("所有檔案", "*.*")],
        )
        self._add_files([Path(p) for p in paths])

    # ── 清單 ──────────────────────────────────────────────────

    def _add_files(self, paths: list[Path]):
        added = 0
        for p in paths:
            if p.suffix.lower() not in SUPPORTED_EXT:
                continue
            key = str(p)
            if key in self._rows:
                continue
            self._files.append(p)
            row = FileRow(self.scroll_frame, p.name)
            row.grid(row=len(self._rows), column=0, sticky="ew", pady=1)
            self._rows[key] = row
            added += 1
        if added:
            self._update_count()

    def _clear_list(self):
        if self._running:
            return
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
        self._files.clear()
        self.progress_bar.set(0)
        self.progress_text.configure(text="")
        self.pct_label.configure(text="")
        self._last_result_bytes = None
        self.preview_label.configure(image=None, text="去背結果將顯示於此")
        self._update_count()

    def _update_count(self):
        n = len(self._files)
        self.count_label.configure(
            text=f"已選 {n} 張" if n else "尚未選擇圖片",
            text_color=TEXT_MID if n else TEXT_HINT
        )

    def _pick_outdir(self):
        d = filedialog.askdirectory(title="選擇輸出資料夾")
        if d:
            self._out_dir = Path(d)
            self.out_var.set(str(self._out_dir))

    # ── 預覽 ──────────────────────────────────────────────────

    def _show_preview(self, img_bytes: bytes):
        self._last_result_bytes = img_bytes
        self._render_preview()

    def _on_preview_resize(self, _=None):
        if self._last_result_bytes:
            self._render_preview()

    def _render_preview(self):
        if not self._last_result_bytes:
            return
        w = self.preview_frame.winfo_width()
        h = self.preview_frame.winfo_height()
        if w < 10 or h < 10:
            return
        img = Image.open(io.BytesIO(self._last_result_bytes)).convert("RGBA")
        img.thumbnail((w - 32, h - 32), Image.LANCZOS)
        checker = self._checker(img.width, img.height)
        checker.paste(img, mask=img.split()[3])
        tk_img = ImageTk.PhotoImage(checker)
        self._preview_image = tk_img
        self.preview_label.configure(image=tk_img, text="")

    @staticmethod
    def _checker(w: int, h: int, tile: int = 14) -> Image.Image:
        base = Image.new("RGB", (w, h), "#E8E8E8")
        for y in range(0, h, tile):
            for x in range(0, w, tile):
                if (x // tile + y // tile) % 2 == 0:
                    bx = (x, y, min(x + tile, w), min(y + tile, h))
                    base.paste(Image.new("RGB", (bx[2]-bx[0], bx[3]-bx[1]), "#F8F8F8"), bx[:2])
        return base

    # ── 計時器 ────────────────────────────────────────────────

    def _tick_load_timer(self):
        if self._load_start_time is None:
            return
        elapsed = int(time.time() - self._load_start_time)
        self.progress_text.configure(text=f"載入模型中... 已等待 {elapsed} 秒")
        self.after(1000, self._tick_load_timer)

    # ── 處理核心 ──────────────────────────────────────────────

    def _start(self):
        if self._running or not self._files:
            return
        pending = [p for p in self._files
                   if self._rows[str(p)].status_var.get() == STATUS_PENDING]
        if not pending:
            return
        self._running = True
        self.start_btn.configure(state="disabled")
        self.clear_btn.configure(state="disabled")
        threading.Thread(target=self._worker, args=(pending,), daemon=True).start()

    def _worker(self, files: list[Path]):
        if self._session is None:
            model_path = Path.home() / ".u2net" / MODEL_FILE
            if not model_path.exists():
                ok = self._download_model(model_path)
                if not ok:
                    self._q.put(("done", None))
                    return
            self._q.put(("log", "載入模型中..."))
            self._session = new_session(MODEL_NAME)
            self._q.put(("model_ready", None))

        total = len(files)
        for idx, path in enumerate(files):
            self._q.put(("status", str(path), STATUS_PROCESSING))
            self._q.put(("progress", idx, total, f"處理中 {idx + 1} / {total}"))
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
                result = remove(
                    data,
                    session=self._session,
                    alpha_matting=True,
                    alpha_matting_foreground_threshold=240,
                    alpha_matting_background_threshold=10,
                    alpha_matting_erode_size=10,
                )
                out_path = self._make_out_path(path)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                with open(out_path, "wb") as fh:
                    fh.write(result)
                self._q.put(("preview", result))
                self._q.put(("status", str(path), STATUS_DONE))
            except Exception as e:
                self._q.put(("status", str(path), STATUS_ERROR))
                self._q.put(("log", f"錯誤：{e}"))

        self._q.put(("progress", total, total, f"完成，共 {total} 張"))
        self._q.put(("done", None))

    def _download_model(self, dest: Path) -> bool:
        import urllib.request
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                downloaded, chunk = 0, 65536
                with open(tmp, "wb") as fh:
                    while True:
                        data = resp.read(chunk)
                        if not data:
                            break
                        fh.write(data)
                        downloaded += len(data)
                        if total:
                            ratio = downloaded / total
                            mb_d = downloaded / 1_048_576
                            mb_t = total / 1_048_576
                            self._q.put(("download_progress", ratio,
                                         f"下載模型 {mb_d:.0f} / {mb_t:.0f} MB"))
            tmp.rename(dest)
            return True
        except Exception as e:
            tmp.unlink(missing_ok=True)
            self._q.put(("log", f"下載失敗：{e}"))
            return False

    def _make_out_path(self, src: Path) -> Path:
        out_name = src.stem + "_nobg.png"
        return (self._out_dir / out_name) if self._out_dir else (src.parent / out_name)

    # ── 輪詢 ──────────────────────────────────────────────────

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                kind = msg[0]
                if kind == "status":
                    _, key, status = msg
                    if key in self._rows:
                        self._rows[key].set_status(status)
                elif kind == "progress":
                    _, done, total, text = msg
                    ratio = done / total if total else 0
                    self.progress_bar.set(ratio)
                    self.pct_label.configure(text=f"{int(ratio * 100)}%")
                    self.progress_text.configure(text=text)
                elif kind == "log":
                    self._load_start_time = time.time()
                    self.progress_bar.set(0)
                    self.pct_label.configure(text="")
                    self._tick_load_timer()
                elif kind == "download_progress":
                    _, ratio, text = msg
                    self._load_start_time = None
                    self.progress_bar.set(ratio)
                    self.pct_label.configure(text=f"{int(ratio * 100)}%")
                    self.progress_text.configure(text=text)
                elif kind == "model_ready":
                    self._load_start_time = None
                elif kind == "preview":
                    self._show_preview(msg[1])
                elif kind == "done":
                    self._running = False
                    self.start_btn.configure(state="normal")
                    self.clear_btn.configure(state="normal")
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


if __name__ == "__main__":
    app = App()
    app.mainloop()
