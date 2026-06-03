from __future__ import annotations

import queue
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from tkinter import BooleanVar, IntVar, StringVar, filedialog, messagebox, ttk
import tkinter as tk

from PIL import Image, ImageOps, ImageTk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:  # Drag and drop is optional; the browse button still works.
    DND_FILES = None
    TkinterDnD = None


APP_TITLE = "相片去背工具"
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MODELS = {
    "BiRefNet 高品質": "birefnet-general",
    "人物備用": "u2net_human_seg",
    "商品 / 一般": "u2net",
    "快速預覽": "u2netp",
}

FALLBACK_MODELS = {
    "人物備用": ["birefnet-general", "isnet-general-use", "u2netp"],
    "BiRefNet 高品質": ["isnet-general-use", "u2netp"],
    "商品 / 一般": ["isnet-general-use", "u2netp"],
    "快速預覽": [],
}


@dataclass(frozen=True)
class ProcessResult:
    index: int
    source: Path
    output: Path | None
    ok: bool
    message: str


@dataclass(frozen=True)
class WorkItem:
    index: int
    source: Path
    output_dir: Path


@dataclass(frozen=True)
class ProgressUpdate:
    index: int
    source: Path
    percent: int
    message: str


class BackgroundRemover:
    def __init__(self) -> None:
        self._sessions = {}

    def remove_background(
        self,
        source: Path,
        output_dir: Path,
        model_label: str,
        alpha_matting: bool,
        progress: Callable[[int, str], None] | None = None,
    ) -> Path:
        from rembg import new_session, remove

        def report(percent: int, message: str) -> None:
            if progress is not None:
                progress(percent, message)

        model_name = MODELS[model_label]
        session = self._get_session(model_name, report)

        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = self._next_output_path(output_dir, source)

        try:
            self._remove_once(source, output_path, session, alpha_matting, report)
            report(100, "完成")
            return output_path
        except Exception:
            first_error = traceback.format_exc()

        if alpha_matting:
            report(70, "邊緣優化失敗，改用一般去背")
            try:
                self._remove_once(source, output_path, session, False, report)
                report(100, "完成")
                return output_path
            except Exception:
                second_error = traceback.format_exc()
        else:
            second_error = ""

        fallback_errors = []
        for fallback_name in FALLBACK_MODELS.get(model_label, []):
            if fallback_name == model_name:
                continue
            report(75, f"{self._display_model_name(model_name)}失敗，改用{self._display_model_name(fallback_name)}")
            try:
                fallback_session = self._get_session(fallback_name, report)
                self._remove_once(source, output_path, fallback_session, False, report)
                report(100, "完成")
                return output_path
            except Exception:
                fallback_errors.append(f"{fallback_name}:\n{traceback.format_exc()}")

        raise RuntimeError(
            "所有去背方式都失敗。\n"
            f"第一次錯誤：\n{first_error}\n"
            f"第二次錯誤：\n{second_error}\n"
            f"備援錯誤：\n{chr(10).join(fallback_errors)}"
        )

    def _get_session(self, model_name: str, report: Callable[[int, str], None]):
        from rembg import new_session

        report(10, f"載入模型：{self._display_model_name(model_name)}")
        if model_name not in self._sessions:
            self._sessions[model_name] = new_session(model_name)
        report(30, f"模型就緒：{self._display_model_name(model_name)}")
        return self._sessions[model_name]

    @staticmethod
    def _display_model_name(model_name: str) -> str:
        names = {
            "birefnet-general": "BiRefNet 高品質",
            "isnet-general-use": "ISNet 備用",
            "u2net_human_seg": "人物模型",
            "u2net": "商品 / 一般",
            "u2netp": "快速模型",
        }
        return names.get(model_name, model_name)

    def _remove_once(
        self,
        source: Path,
        output_path: Path,
        session,
        alpha_matting: bool,
        report: Callable[[int, str], None],
    ) -> None:
        from rembg import remove

        report(40, "讀取圖片")
        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image).convert("RGBA")
            report(60, "去背處理")
            result = remove(
                image,
                session=session,
                alpha_matting=alpha_matting,
                alpha_matting_foreground_threshold=270,
                alpha_matting_background_threshold=20,
                alpha_matting_erode_size=11,
                post_process_mask=True,
            )
            report(95, "儲存 PNG")
            result.save(output_path)

    @staticmethod
    def _next_output_path(output_dir: Path, source: Path) -> Path:
        base = output_dir / f"{source.stem}_no-bg.png"
        if not base.exists():
            return base

        index = 2
        while True:
            candidate = output_dir / f"{source.stem}_no-bg_{index}.png"
            if not candidate.exists():
                return candidate
            index += 1


class BackgroundRemoverApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1200x760")
        self.root.minsize(980, 640)

        self.project_dir = Path(__file__).resolve().parents[1]
        self.output_dir = StringVar(value="")
        self.save_next_to_source = BooleanVar(value=True)
        self.mode = StringVar(value="BiRefNet 高品質")
        self.alpha_matting = BooleanVar(value=True)
        self.status = StringVar(value="請拖放照片，或按「選擇照片」。")
        self.progress_text = StringVar(value="進度：0 / 0")
        self.progress_value = IntVar(value=0)

        self.remover = BackgroundRemover()
        self.work_queue: queue.Queue[WorkItem] = queue.Queue()
        self.result_queue: queue.Queue[ProcessResult] = queue.Queue()
        self.progress_queue: queue.Queue[ProgressUpdate] = queue.Queue()
        self.processing = False
        self.preview_refs: list[ImageTk.PhotoImage] = []
        self.total_count = 0
        self.done_count = 0
        self.list_rows: dict[int, Path] = {}
        self.output_rows: dict[int, Path] = {}
        self.row_counter = 0
        self.active_progress: dict[int, tuple[int, str, float]] = {}
        self.selected_index: int | None = None
        self.auto_preview = True

        self._build_ui()
        self.root.after(200, self._poll_results)
        self.root.after(500, self._tick_active_progress)

    def _build_ui(self) -> None:
        self.root.configure(bg="#f5f5f2")

        container = ttk.Frame(self.root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, weight=1, minsize=340)
        container.columnconfigure(1, weight=1, minsize=360)
        container.columnconfigure(2, weight=1, minsize=320)
        container.rowconfigure(1, weight=1)
        container.rowconfigure(2, weight=0)

        header = ttk.Frame(container)
        header.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 12))
        header.columnconfigure(0, weight=1)

        title = ttk.Label(header, text=APP_TITLE, font=("Microsoft JhengHei UI", 18, "bold"))
        title.grid(row=0, column=0, sticky="w")

        controls = ttk.Frame(header)
        controls.grid(row=0, column=1, sticky="e")

        ttk.Label(controls, text="模式").grid(row=0, column=0, padx=(0, 6))
        ttk.Combobox(
            controls,
            textvariable=self.mode,
            values=list(MODELS.keys()),
            state="readonly",
            width=14,
        ).grid(row=0, column=1, padx=(0, 12))

        ttk.Checkbutton(controls, text="邊緣優化", variable=self.alpha_matting).grid(row=0, column=2)

        left = ttk.LabelFrame(container, text="照片清單", padding=8)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        self.drop_area = tk.Label(
            left,
            text="把照片拖到這裡\n支援 JPG、PNG、WEBP\n完成後自動存回原資料夾",
            bg="#ffffff",
            fg="#2c2c2c",
            relief=tk.RIDGE,
            bd=2,
            font=("Microsoft JhengHei UI", 15, "bold"),
            height=10,
        )
        self.drop_area.grid(row=0, column=0, sticky="ew")
        self._enable_drop(self.drop_area)

        self.file_list = tk.Listbox(
            left,
            height=14,
            activestyle="none",
            font=("Microsoft JhengHei UI", 10),
        )
        self.file_list.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self.file_list.bind("<<ListboxSelect>>", self._on_select_file)

        footer = ttk.Frame(container)
        footer.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        footer.columnconfigure(2, weight=1)

        buttons = ttk.Frame(footer)
        buttons.grid(row=0, column=0, sticky="w", padx=(0, 16))

        ttk.Button(buttons, text="選擇照片", command=self._choose_files).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(buttons, text="輸出資料夾", command=self._choose_output_dir).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(buttons, text="清空清單", command=self._clear_list).grid(row=0, column=2)

        ttk.Checkbutton(
            footer,
            text="自動存回原資料夾",
            variable=self.save_next_to_source,
            command=self._refresh_output_label,
        ).grid(row=0, column=1, sticky="w", padx=(0, 16))

        self.output_label_text = StringVar()
        self._refresh_output_label()
        output_label = ttk.Label(footer, textvariable=self.output_label_text, wraplength=520)
        output_label.grid(row=0, column=2, sticky="ew")

        input_panel = ttk.LabelFrame(container, text="原圖預覽", padding=8)
        input_panel.grid(row=1, column=1, sticky="nsew", padx=(0, 12))
        input_panel.rowconfigure(0, weight=1)
        input_panel.columnconfigure(0, weight=1)

        output_panel = ttk.LabelFrame(container, text="去背結果", padding=8)
        output_panel.grid(row=1, column=2, sticky="nsew")
        output_panel.rowconfigure(0, weight=1)
        output_panel.columnconfigure(0, weight=1)

        self.input_preview = tk.Label(input_panel, bg="#e8e8e2", relief=tk.SOLID, bd=1)
        self.input_preview.grid(row=0, column=0, sticky="nsew")
        self.output_preview = tk.Label(output_panel, bg="#e8e8e2", relief=tk.SOLID, bd=1)
        self.output_preview.grid(row=0, column=0, sticky="nsew")

        self.progress_bar = ttk.Progressbar(
            footer,
            maximum=1,
            variable=self.progress_value,
            mode="determinate",
        )
        self.progress_bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))

        status_row = ttk.Frame(footer)
        status_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        status_row.columnconfigure(0, weight=1)

        status_bar = ttk.Label(status_row, textvariable=self.status, anchor="w")
        status_bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(status_row, textvariable=self.progress_text, anchor="e").grid(row=0, column=1, sticky="e", padx=(12, 0))

    def _enable_drop(self, widget: tk.Widget) -> None:
        if DND_FILES is None or not hasattr(widget, "drop_target_register"):
            return
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event) -> str:
        paths = [Path(path) for path in self.root.tk.splitlist(event.data)]
        self._add_files(paths)
        return "break"

    def _choose_files(self) -> None:
        filetypes = [("圖片檔", "*.jpg *.jpeg *.png *.webp"), ("所有檔案", "*.*")]
        paths = filedialog.askopenfilenames(title="選擇照片", filetypes=filetypes)
        self._add_files([Path(path) for path in paths])

    def _choose_output_dir(self) -> None:
        initial_dir = self.output_dir.get() or str(Path.home())
        selected = filedialog.askdirectory(title="選擇輸出資料夾", initialdir=initial_dir)
        if selected:
            self.save_next_to_source.set(False)
            self.output_dir.set(selected)
            self._refresh_output_label()

    def _refresh_output_label(self) -> None:
        if self.save_next_to_source.get():
            self.output_label_text.set("輸出：自動存回每張原照片所在資料夾")
        elif self.output_dir.get():
            self.output_label_text.set(f"輸出：{self.output_dir.get()}")
        else:
            self.output_label_text.set("輸出：尚未選擇資料夾")

    def _clear_list(self) -> None:
        if self.processing:
            messagebox.showinfo(APP_TITLE, "正在處理照片，處理完成後再清空。")
            return
        self.file_list.delete(0, tk.END)
        self.list_rows.clear()
        self.output_rows.clear()
        self.active_progress.clear()
        self.selected_index = None
        self.auto_preview = True
        self.row_counter = 0
        self.total_count = 0
        self.done_count = 0
        self._update_progress()
        self.status.set("清單已清空。")

    def _add_files(self, paths: list[Path]) -> None:
        valid_files = []
        for path in paths:
            if path.is_dir():
                valid_files.extend(
                    item for item in path.rglob("*") if item.suffix.lower() in SUPPORTED_EXTENSIONS
                )
            elif path.suffix.lower() in SUPPORTED_EXTENSIONS:
                valid_files.append(path)

        if not valid_files:
            self.status.set("沒有找到支援的圖片格式。")
            return

        for path in valid_files:
            row_index = self.row_counter
            self.row_counter += 1
            self.file_list.insert(tk.END, self._format_row(path, 0, "等待處理"))
            self.list_rows[row_index] = path
            output_dir = (
                path.parent
                if self.save_next_to_source.get() or not self.output_dir.get()
                else Path(self.output_dir.get())
            )
            self.work_queue.put(WorkItem(row_index, path, output_dir))

        self.total_count += len(valid_files)
        self._update_progress()

        if self.auto_preview:
            self._show_image(valid_files[0], self.input_preview)
        self.status.set(f"已加入 {len(valid_files)} 張照片，開始去背。")
        self._start_worker_if_needed()

    def _start_worker_if_needed(self) -> None:
        if self.processing:
            return
        self.processing = True
        self.status.set("正在去背，第一次使用模型時會比較久。")
        thread = threading.Thread(target=self._worker, daemon=True)
        thread.start()

    def _worker(self) -> None:
        while not self.work_queue.empty():
            item = self.work_queue.get()
            try:
                self.progress_queue.put(ProgressUpdate(item.index, item.source, 5, "準備處理"))
                output = self.remover.remove_background(
                    source=item.source,
                    output_dir=item.output_dir,
                    model_label=self.mode.get(),
                    alpha_matting=self.alpha_matting.get(),
                    progress=lambda percent, message, current=item: self.progress_queue.put(
                        ProgressUpdate(current.index, current.source, percent, message)
                    ),
                )
                self.result_queue.put(ProcessResult(item.index, item.source, output, True, "完成"))
            except Exception as exc:
                log_path = self._write_error_log(item.source, exc)
                self.result_queue.put(
                    ProcessResult(
                        item.index,
                        item.source,
                        None,
                        False,
                        f"{self._friendly_error(exc)}。錯誤紀錄：{log_path}",
                    )
                )
            finally:
                self.work_queue.task_done()
        self.processing = False

    def _poll_results(self) -> None:
        while not self.progress_queue.empty():
            update = self.progress_queue.get()
            self.active_progress[update.index] = (update.percent, update.message, time.monotonic())
            self._replace_progress(update.index, update.source, update.percent, update.message)
            self.status.set(f"{update.message}：{update.source.name}")

        while not self.result_queue.empty():
            result = self.result_queue.get()
            self.done_count += 1
            self.active_progress.pop(result.index, None)
            self._replace_status(result.index, result)
            if result.ok and result.output is not None:
                self.output_rows[result.index] = result.output
                if self.auto_preview or self.selected_index == result.index:
                    self._show_image(result.source, self.input_preview)
                    self._show_image(result.output, self.output_preview, checkerboard=True)
                self.status.set(f"完成：{result.output}")
            else:
                if self.auto_preview or self.selected_index == result.index:
                    self._show_image(result.source, self.input_preview)
                    self.output_preview.configure(image="")
                self.status.set(f"失敗：{result.source.name}。{result.message}")
            self._update_progress()
        self.root.after(200, self._poll_results)

    def _on_select_file(self, _event=None) -> None:
        selection = self.file_list.curselection()
        if not selection:
            return

        index = int(selection[0])
        source = self.list_rows.get(index)
        if source is None:
            return

        self.selected_index = index
        self.auto_preview = False
        self._show_image(source, self.input_preview)

        output = self.output_rows.get(index)
        if output is not None and output.exists():
            self._show_image(output, self.output_preview, checkerboard=True)
            self.status.set(f"已選取：{source.name}，右側顯示去背結果。")
        else:
            self.output_preview.configure(image="")
            self.status.set(f"已選取：{source.name}，尚無去背結果。")

    def _tick_active_progress(self) -> None:
        now = time.monotonic()
        for index, (percent, message, last_update) in list(self.active_progress.items()):
            if message == "去背處理" and percent < 90 and now - last_update >= 2:
                path = self.list_rows.get(index)
                if path is None:
                    continue
                next_percent = min(percent + 3, 90)
                self.active_progress[index] = (next_percent, message, now)
                self._replace_progress(index, path, next_percent, message)
                self.status.set(f"{message}：{path.name}，請稍候。")
        self.root.after(1000, self._tick_active_progress)

    def _update_progress(self) -> None:
        maximum = max(self.total_count, 1)
        self.progress_bar.configure(maximum=maximum)
        self.progress_value.set(self.done_count)
        self.progress_text.set(f"進度：{self.done_count} / {self.total_count}")

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        text = str(exc)
        if "所有去背方式都失敗" in text:
            return "所有去背方式都失敗，請把錯誤紀錄提供給我"
        if "No package metadata was found for pymatting" in text:
            return "去背套件打包不完整，請重新打包新版程式。"
        if "'NoneType' object has no attribute 'write'" in text:
            return "去背模型輸出失敗，請改用「快速預覽」或關閉「邊緣優化」再試一次。"
        return text or exc.__class__.__name__

    @staticmethod
    def _write_error_log(source: Path, exc: Exception) -> Path:
        log_dir = Path(tempfile.gettempdir()) / "PhotoBgRemover"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "error-log.txt"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as file:
            file.write(f"\n[{stamp}] {source}\n")
            file.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
            file.write("\n")
        return log_path

    def _format_row(self, path: Path, percent: int, message: str, detail: str | None = None) -> str:
        suffix = f" -> {detail}" if detail else ""
        return f"{message} {percent:>3}%：{path.name}{suffix}"

    def _replace_progress(self, index: int, path: Path, percent: int, message: str) -> None:
        if 0 <= index < self.file_list.size():
            self.file_list.delete(index)
            self.file_list.insert(index, self._format_row(path, percent, message))
            if self.auto_preview:
                self.file_list.selection_clear(0, tk.END)
                self.file_list.selection_set(index)
            elif self.selected_index is not None and 0 <= self.selected_index < self.file_list.size():
                self.file_list.selection_clear(0, tk.END)
                self.file_list.selection_set(self.selected_index)
            self.file_list.see(index)

    def _replace_status(self, index: int, result: ProcessResult) -> None:
        prefix = "完成" if result.ok else "失敗"
        detail = result.output.name if result.output else result.message
        percent = 100 if result.ok else 0
        if 0 <= index < self.file_list.size():
            self.file_list.delete(index)
            self.file_list.insert(index, self._format_row(result.source, percent, prefix, detail))

    def _show_image(self, path: Path, target: tk.Label, checkerboard: bool = False) -> None:
        try:
            with Image.open(path) as image:
                image = ImageOps.exif_transpose(image).convert("RGBA")
                image.thumbnail((430, 520), Image.Resampling.LANCZOS)
                if checkerboard:
                    preview = self._checkerboard(image.size)
                    preview.alpha_composite(image)
                else:
                    preview = Image.new("RGBA", image.size, "#ffffff")
                    preview.alpha_composite(image)
                photo = ImageTk.PhotoImage(preview)
        except Exception:
            return

        self.preview_refs.append(photo)
        self.preview_refs = self.preview_refs[-4:]
        target.configure(image=photo)

    @staticmethod
    def _checkerboard(size: tuple[int, int]) -> Image.Image:
        width, height = size
        image = Image.new("RGBA", size, "#ffffff")
        pixels = image.load()
        tile = 16
        for y in range(height):
            for x in range(width):
                if ((x // tile) + (y // tile)) % 2:
                    pixels[x, y] = (218, 218, 218, 255)
        return image


def main() -> None:
    if TkinterDnD is not None:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    app = BackgroundRemoverApp(root)
    root.mainloop()


def smoke_test() -> None:
    output_dir = Path(tempfile.gettempdir()) / "photo-bg-remover-smoke-test"
    output_dir.mkdir(parents=True, exist_ok=True)

    source = output_dir / "input.png"
    image = Image.new("RGB", (96, 96), "white")
    image.paste((40, 90, 180), (24, 16, 72, 80))
    image.save(source)

    remover = BackgroundRemover()
    output = remover.remove_background(
        source=source,
        output_dir=output_dir,
        model_label="BiRefNet 高品質",
        alpha_matting=False,
    )
    if not output.exists():
        raise RuntimeError("Smoke test did not create output image.")
