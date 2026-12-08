# -*- coding: utf-8 -*-
"""
Tkinter user interface for the Civ5 Mod Archive Installer.
"""

import lzma
import os
import re
import shutil
import tempfile
import threading
import queue
import zipfile
import xml.etree.ElementTree as ET

from pathlib import Path, PurePosixPath
from dataclasses import dataclass
from typing import Callable

import tkinter as tk
from tkinter import ttk, filedialog
from tkinterdnd2 import DND_FILES, TkinterDnD

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

try:
    import py7zr
except ImportError:
    py7zr = None

try:
    import pyzipper
except ImportError:
    pyzipper = None

try:
    import rarfile
except ImportError:
    rarfile = None

try:
    from send2trash import send2trash
except ImportError:
    send2trash = None

from civ5_config import (
    DEFAULT_OUTPUT_DIR,
    BACKGROUND_IMAGE,
    ENABLE_BACKGROUND_IMAGE,
)

from civ5_logic import (
    ModInstallError,
    ArchivePasswordCancelled,
    ModInfo,
    Conflict,
    is_archive,
    prepare_archive,
    scan_existing_mods,
    find_mod_version_warnings,
    find_output_root_warnings,
    collect_output_directory_warnings,
    remove_sibling_cache,
    find_conflicts,
    move_to_recycle_bin,
    install_archives,
)


# ============================================================
# Conflict dialog
# ============================================================

class ArchivePasswordDialog(tk.Toplevel):

    def __init__(
        self,
        parent: tk.Tk,
        archive_name: str,
        error: str | None = None
    ):

        super().__init__(parent)

        self.password: str | None = None
        self.cancelled = True

        self.title("需要压缩包密码")
        self.resizable(False, False)
        self.transient(parent)

        container = ttk.Frame(self, padding=18)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=f"压缩包需要密码：\n{archive_name}",
            justify="left",
            wraplength=420
        ).pack(fill="x")

        if error:
            ttk.Label(
                container,
                text=error,
                foreground="#C00000"
            ).pack(anchor="w", pady=(10, 0))

        self.password_entry = ttk.Entry(
            container,
            show="*",
            width=48
        )
        self.password_entry.pack(fill="x", pady=(12, 0))

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(14, 0))

        ttk.Button(
            buttons,
            text="取消",
            command=self.on_cancel
        ).pack(side="right")

        ttk.Button(
            buttons,
            text="继续",
            command=self.on_continue
        ).pack(side="right", padx=(0, 8))

        self.protocol("WM_DELETE_WINDOW", self.on_cancel)
        self.bind("<Escape>", lambda _event: self.on_cancel())
        self.bind("<Return>", lambda _event: self.on_continue())

        self.update_idletasks()
        x = parent.winfo_rootx() + (
            parent.winfo_width() - self.winfo_width()
        ) // 2
        y = parent.winfo_rooty() + (
            parent.winfo_height() - self.winfo_height()
        ) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

        self.grab_set()
        self.password_entry.focus_set()

    def on_continue(self):

        self.password = self.password_entry.get()
        self.cancelled = False
        self.destroy()

    def on_cancel(self):

        self.destroy()


class ConflictDialog(tk.Toplevel):

    def __init__(
        self,
        parent: tk.Tk,
        conflicts: list[Conflict]
    ):

        super().__init__(parent)

        self.result = False

        self.title("发现模组冲突")

        self.geometry("600x400")

        self.minsize(500, 300)

        self.resizable(True, True)

        self.transient(parent)

        self.grab_set()

        container = ttk.Frame(
            self,
            padding=16
        )

        container.pack(
            fill="both",
            expand=True
        )

        ttk.Label(
            container,
            text=(
                "检测到以下模组冲突。\n\n"
                "点击「继续」后，程序将自动把下面列出的"
                "已有文件夹移动到 Windows 回收站，"
                "然后继续安装。\n\n"
                "程序不会覆盖已有文件夹。"
            ),
            justify="left",
            wraplength=550
        ).pack(
            fill="x",
            pady=(0, 12)
        )

        frame = ttk.Frame(container)

        frame.pack(
            fill="both",
            expand=True
        )

        text = tk.Text(
            frame,
            wrap="word",
            height=10
        )

        scrollbar = ttk.Scrollbar(
            frame,
            orient="vertical",
            command=text.yview
        )

        text.configure(
            yscrollcommand=scrollbar.set
        )

        text.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        for conflict in conflicts:

            text.insert(
                "end",
                f"{conflict.path}\n"
                f"原因：{conflict.reason}\n\n"
            )

        text.configure(state="disabled")

        # Only one action button.
        tk.Button(
            container,
            text="继续",
            command=self.on_continue,
            font=("Microsoft YaHei UI", 10, "bold"),
            bg="#0078D4",
            fg="white",
            activebackground="#0063B1",
            activeforeground="white",
            relief="flat",
            cursor="hand2",
            padx=32,
            pady=8
        ).pack(
            pady=(12, 0)
        )

        self.protocol(
            "WM_DELETE_WINDOW",
            self.on_cancel
        )

        self.update_idletasks()

        x = (
            parent.winfo_rootx()
            + (parent.winfo_width() - self.winfo_width()) // 2
        )

        y = (
            parent.winfo_rooty()
            + (parent.winfo_height() - self.winfo_height()) // 2
        )

        self.geometry(
            f"+{max(0, x)}+{max(0, y)}"
        )

    def on_continue(self):

        self.result = True

        self.destroy()

    def on_cancel(self):

        self.result = False

        self.destroy()


# ============================================================
# Main application
# ============================================================

class Civ5ModInstaller(TkinterDnD.Tk):

    def __init__(self):

        super().__init__()

        self.title("Civ5 模组包解压器 v2.2")

        self.geometry("760x580")

        self.minsize(680, 520)

        self.archive_paths = []

        self.output_var = tk.StringVar(
            value=str(DEFAULT_OUTPUT_DIR)
        )

        self.status_var = tk.StringVar(
            value="请选择一个或多个模组压缩包。"
        )

        self.message_queue = queue.Queue()

        self.installing = False

        self.build_ui()

        self._queue_after_id = None

        self.bind(
            "<Destroy>",
            lambda event: self._cancel_queue_timer()
        )

        self._queue_after_id = self.after(
            100,
            self.process_queue
        )

    def _cancel_queue_timer(self):

        if self._queue_after_id is None:
            return

        try:
            self.after_cancel(self._queue_after_id)
        except tk.TclError:
            pass

        self._queue_after_id = None

    # --------------------------------------------------------
    # Background image
    # --------------------------------------------------------

    def _setup_background(self):
        """
        Create a canvas that hosts the UI and draws the background
        image behind it. The image keeps its aspect ratio and is
        centered whenever the window is resized.
        """
        self.background_canvas = tk.Canvas(
            self,
            highlightthickness=0,
            bd=0,
            bg="#F0F0F0"
        )

        self.background_canvas.pack(
            fill="both",
            expand=True
        )

        self.background_photo = None
        self.background_source = None
        self.background_size = None
        self.background_offset = (0, 0)
        self.background_containers = []

        if ENABLE_BACKGROUND_IMAGE and BACKGROUND_IMAGE.is_file():

            if Image is not None and ImageTk is not None:

                try:
                    self.background_source = Image.open(
                        BACKGROUND_IMAGE
                    ).convert("RGB")
                except Exception:
                    self.background_source = None

            else:

                try:
                    self.background_source = tk.PhotoImage(
                        file=str(BACKGROUND_IMAGE)
                    )
                except Exception:
                    self.background_source = None

        self.background_canvas.bind(
            "<Configure>",
            self._on_background_configure
        )

    def _on_background_configure(self, event):

        width = max(1, event.width)
        height = max(1, event.height)

        self._draw_background(width, height)

        for container in self.background_containers:
            self._draw_container_background(container)

    def _draw_background(self, width: int, height: int):

        if (width, height) == self.background_size:
            return

        self.background_size = (width, height)

        self.background_canvas.delete("background")

        if self.background_source is None:
            return

        if Image is not None and isinstance(
            self.background_source,
            Image.Image
        ):

            source_width = self.background_source.width
            source_height = self.background_source.height

            scale = max(
                width / source_width,
                height / source_height
            )

            scaled_size = (
                max(1, int(round(source_width * scale))),
                max(1, int(round(source_height * scale)))
            )

            resized = self.background_source.resize(
                scaled_size,
                (
                    Image.Resampling.LANCZOS
                    if hasattr(Image, "Resampling")
                    else Image.LANCZOS
                )
            )

            self.background_photo = ImageTk.PhotoImage(resized)

        else:

            source_width = self.background_source.width()
            source_height = self.background_source.height()

            scale = max(
                width / source_width,
                height / source_height
            )

            if scale >= 1:
                factor = max(1, int(scale) + 1)
                self.background_photo = (
                    self.background_source.zoom(factor, factor)
                )
            else:
                factor = max(1, int(1 / scale))
                self.background_photo = (
                    self.background_source.subsample(factor, factor)
                )

        image_width = self.background_photo.width()
        image_height = self.background_photo.height()

        x = (width - image_width) // 2
        y = (height - image_height) // 2

        self.background_offset = (x, y)

        self.background_canvas.create_image(
            x,
            y,
            image=self.background_photo,
            anchor="nw",
            tags="background"
        )

        self.background_canvas.tag_lower("background")

    def _create_background_container(self, parent, **pack_options):
        """
        A transparent-looking container: a plain Canvas that paints
        the very same background image at the correct offset, so
        only the real widgets cover the picture.
        """
        container = tk.Canvas(
            parent,
            highlightthickness=0,
            bd=0,
            bg="#F0F0F0"
        )

        container.pack(**pack_options)

        self.background_containers.append(container)

        container.bind(
            "<Configure>",
            lambda event, c=container: (
                self._draw_container_background(c)
            )
        )

        self._draw_container_background(container)

        return container

    def _draw_container_background(self, container):

        if self.background_photo is None:
            return

        try:
            width = container.winfo_width()
            height = container.winfo_height()

            if width <= 1 or height <= 1:
                return

            offset_x = (
                container.winfo_rootx()
                - self.background_canvas.winfo_rootx()
            )
            offset_y = (
                container.winfo_rooty()
                - self.background_canvas.winfo_rooty()
            )
        except tk.TclError:
            return

        container.delete("background")

        container.create_image(
            -offset_x + self.background_offset[0],
            -offset_y + self.background_offset[1],
            image=self.background_photo,
            anchor="nw",
            tags="background"
        )

        container.tag_lower("background")

    def _create_canvas_label(
        self,
        parent,
        text=None,
        textvariable=None,
        font=None,
        **pack_options
    ):
        """
        Label drawn directly on a background canvas, so the text
        sits on the picture without an opaque label background.
        """
        canvas = self._create_background_container(
            parent,
            **pack_options
        )

        label_text = (
            text
            if text is not None
            else (textvariable.get() if textvariable else "")
        )

        label_font = font or ("Microsoft YaHei UI", 9)

        shadow_fill = "#000000" if ENABLE_BACKGROUND_IMAGE else "#FFFFFF"
        text_fill = "#FFFFFF" if ENABLE_BACKGROUND_IMAGE else "#000000"

        canvas.create_text(
            3,
            3,
            text=label_text,
            font=label_font,
            anchor="nw",
            fill=shadow_fill,
            tags="label_shadow"
        )

        item = canvas.create_text(
            2,
            2,
            text=label_text,
            font=label_font,
            anchor="nw",
            fill=text_fill,
            tags="label_text"
        )

        def resize_to_text():
            bbox = canvas.bbox("label_text")

            if bbox:
                canvas.configure(
                    width=max(1, bbox[2] - bbox[0] + 6),
                    height=max(1, bbox[3] - bbox[1] + 6)
                )

        resize_to_text()

        if textvariable is not None:

            def update_text(*_):
                value = textvariable.get()
                canvas.itemconfigure(item, text=value)
                canvas.itemconfigure("label_shadow", text=value)
                resize_to_text()

            textvariable.trace_add("write", update_text)

        return canvas

    # --------------------------------------------------------
    # UI
    # --------------------------------------------------------

    def build_ui(self):

        self._setup_background()

        main = self._create_background_container(
            self.background_canvas,
            fill="both",
            expand=True,
            padx=12,
            pady=12
        )

        # Archive list.
        self._create_canvas_label(
            main,
            text="待处理压缩包（可拖拽压缩包到此列表）",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
            padx=14,
            pady=(14, 0)
        )

        list_frame = self._create_background_container(
            main,
            fill="both",
            expand=True,
            padx=14,
            pady=(6, 8)
        )

        self.archive_list = tk.Listbox(
            list_frame,
            selectmode="extended",
            height=10,
            font=("Microsoft YaHei UI", 9)
        )

        scrollbar = ttk.Scrollbar(
            list_frame,
            orient="vertical",
            command=self.archive_list.yview
        )

        self.archive_list.configure(
            yscrollcommand=scrollbar.set
        )

        self.archive_list.drop_target_register(DND_FILES)
        self.archive_list.dnd_bind("<<Drop>>", self.on_archive_drop)

        self.archive_list.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        # Archive buttons.
        buttons = self._create_background_container(
            main,
            fill="x",
            padx=14,
            pady=(0, 12)
        )

        ttk.Button(
            buttons,
            text="添加压缩包",
            command=self.add_archives
        ).pack(side="left")

        ttk.Button(
            buttons,
            text="移除选中项",
            command=self.remove_selected
        ).pack(
            side="left",
            padx=8
        )

        ttk.Button(
            buttons,
            text="清空列表",
            command=self.clear_archives
        ).pack(side="left")

        # Output directory.
        self._create_canvas_label(
            main,
            text="输出目录",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
            padx=14
        )

        output_frame = self._create_background_container(
            main,
            fill="x",
            padx=14,
            pady=(6, 12)
        )

        ttk.Entry(
            output_frame,
            textvariable=self.output_var
        ).pack(
            side="left",
            fill="x",
            expand=True
        )

        ttk.Button(
            output_frame,
            text="浏览...",
            command=self.choose_output
        ).pack(
            side="left",
            padx=(8, 0)
        )

        ttk.Button(
            output_frame,
            text="检测",
            command=self.check_output_directory
        ).pack(
            side="left",
            padx=(8, 0)
        )

        # Progress.
        self.progress = ttk.Progressbar(
            main,
            mode="determinate"
        )

        self.progress.pack(
            fill="x",
            padx=14,
            pady=(0, 8)
        )

        self._create_canvas_label(
            main,
            textvariable=self.status_var,
            anchor="w",
            padx=14
        )

        # Log area.
        self.log = tk.Text(
            main,
            height=5,
            wrap="word",
            state="disabled",
            font=("Microsoft YaHei UI", 9)
        )

        self.log.pack(
            fill="both",
            expand=True,
            padx=14,
            pady=(8, 12)
        )

        # Bottom action area.
        bottom = self._create_background_container(
            main,
            fill="x",
            padx=14,
            pady=(0, 14)
        )

        self.install_button = tk.Button(
            bottom,
            text="开始安装模组",
            command=self.start_install,
            font=("Microsoft YaHei UI", 11, "bold"),
            bg="#0078D4",
            fg="white",
            activebackground="#0063B1",
            activeforeground="white",
            relief="flat",
            cursor="hand2",
            padx=32,
            pady=10
        )

        self.install_button.pack(
            side="right"
        )

    # --------------------------------------------------------
    # UI helpers
    # --------------------------------------------------------

    def log_message(self, message: str):

        self.log.configure(
            state="normal"
        )

        self.log.insert(
            "end",
            message + "\n"
        )

        self.log.see("end")

        self.log.configure(
            state="disabled"
        )

    def post(self, *message):

        self.message_queue.put(message)

    def request_archive_password(
        self,
        archive: Path,
        error: str | None
    ) -> str | None:

        event = threading.Event()
        result: dict[str, str | None] = {"password": None}

        self.post(
            "ask_password",
            archive.name,
            error,
            event,
            result
        )

        event.wait()

        return result["password"]

    def process_queue(self):

        try:

            while True:

                message = self.message_queue.get_nowait()

                action = message[0]

                if action == "log":

                    self.log_message(message[1])

                elif action == "status":

                    self.status_var.set(message[1])

                elif action == "progress":

                    self.progress.configure(
                        value=message[1]
                    )

                elif action == "ask_conflicts":

                    conflicts = message[1]
                    event = message[2]
                    result = message[3]

                    dialog = ConflictDialog(
                        self,
                        conflicts
                    )

                    self.wait_window(dialog)

                    result["continue"] = dialog.result

                    event.set()

                elif action == "ask_password":

                    archive_name = message[1]
                    error = message[2]
                    event = message[3]
                    result = message[4]

                    dialog = ArchivePasswordDialog(
                        self,
                        archive_name,
                        error
                    )

                    self.wait_window(dialog)

                    result["password"] = (
                        None if dialog.cancelled else dialog.password
                    )

                    event.set()

                elif action == "finish":

                    self.finish(
                        message[1],
                        message[2],
                        message[3] if len(message) > 3 else [],
                        message[4] if len(message) > 4 else [],
                        Path(message[5]) if len(message) > 5 else None
                    )

        except queue.Empty:

            pass

        self._queue_after_id = self.after(
            100,
            self.process_queue
        )

    # --------------------------------------------------------
    # Archive selection
    # --------------------------------------------------------

    def add_archives(self):

        files = filedialog.askopenfilenames(
            title="选择模组压缩包",
            filetypes=[
                (
                    "支持的压缩包",
                    "*.zip *.7z *.rar"
                ),
                ("ZIP 文件", "*.zip"),
                ("7-Zip 文件", "*.7z"),
                ("RAR 文件", "*.rar"),
                ("所有文件", "*.*")
            ]
        )

        self.add_archive_paths(files)

    def on_archive_drop(self, event):

        filenames = self.tk.splitlist(event.data)
        self.add_archive_paths(filenames)

        return event.action

    def add_archive_paths(self, filenames):

        known = {
            str(path).casefold()
            for path in self.archive_paths
        }
        added = 0

        for filename in filenames:

            path = Path(filename)
            key = str(path).casefold()

            if path.is_file() and is_archive(path) and key not in known:

                self.archive_paths.append(path)
                self.archive_list.insert("end", str(path))
                known.add(key)
                added += 1

        if added:
            self.status_var.set(
                f"已添加 {added} 个压缩包。"
            )
        elif filenames:
            self.status_var.set(
                "没有新增压缩包"
                "（支持 ZIP、7Z、RAR；"
                "已添加项会自动忽略）。"
            )

    def remove_selected(self):

        selected = list(
            self.archive_list.curselection()
        )

        for index in reversed(selected):

            self.archive_list.delete(index)

            del self.archive_paths[index]

    def clear_archives(self):

        self.archive_paths.clear()

        self.archive_list.delete(
            0,
            "end"
        )

    def choose_output(self):

        directory = filedialog.askdirectory(
            title="选择模组输出目录",
            initialdir=self.output_var.get(),
            mustexist=False
        )

        if directory:

            self.output_var.set(directory)

    def check_output_directory(self):

        output_path = self.output_var.get().strip()

        if not output_path or not Path(output_path).is_dir():

            self.show_completion_dialog(
                "提示",
                "请选择一个存在的输出目录后再检测。"
            )

            return

        output_dir = Path(output_path)
        duplicate_warnings, root_warnings = collect_output_directory_warnings(
            output_dir
        )

        if duplicate_warnings or root_warnings:
            message = "检测完成，发现以下问题："
        else:
            message = (
                "未发现相同 ID 和版本的重复模组，"
                "也未发现可能导致游戏异常的目录内容。"
            )

        self.show_completion_dialog(
            "输出目录检测",
            message,
            duplicate_warnings,
            root_warnings,
            output_dir
        )

    # --------------------------------------------------------
    # Start
    # --------------------------------------------------------

    def start_install(self):

        if self.installing:
            return

        if not self.archive_paths:

            self.show_completion_dialog(
                "提示",
                "请先添加至少一个压缩包。"
            )

            return

        output_path = self.output_var.get().strip()

        if not output_path:

            self.show_completion_dialog(
                "提示",
                "请选择输出目录。"
            )

            return

        output = Path(output_path).expanduser()

        if send2trash is None:

            self.show_completion_dialog(
                "缺少依赖",
                "请先安装 Send2Trash：\n\n"
                "pip install Send2Trash"
            )

            return

        # Validate optional dependencies before starting.
        selected_archives = list(self.archive_paths)

        if any(p.suffix.lower() == ".7z" for p in selected_archives):
            if py7zr is None:
                self.show_completion_dialog(
                    "缺少依赖",
                    "检测到 7Z 文件，请先安装：\n\n"
                    "pip install py7zr"
                )
                return

        if any(p.suffix.lower() == ".rar" for p in selected_archives):
            if rarfile is None:
                self.show_completion_dialog(
                    "缺少依赖",
                    "检测到 RAR 文件，请先安装：\n\n"
                    "pip install rarfile"
                )
                return

        if output.exists() and not output.is_dir():

            self.show_completion_dialog(
                "提示",
                "输出路径已存在，但不是文件夹。"
            )

            return

        duplicate_warnings, root_warnings = collect_output_directory_warnings(
            output
        )

        if duplicate_warnings or root_warnings:

            self.show_completion_dialog(
                "安装前检查",
                (
                    "输出目录存在问题。请先处理后点击“重试”；"
                    "只有检查通过后才会继续安装。"
                ),
                duplicate_warnings,
                root_warnings,
                output,
                retry_callback=self.start_install
            )

            return

        self.installing = True

        self.install_button.configure(
            state="disabled",
            text="正在解压..."
        )

        self.progress.configure(
            maximum=len(selected_archives),
            value=0
        )

        self.status_var.set(
            "正在检查压缩包..."
        )

        self.log_message(
            "========== 开始处理 =========="
        )

        threading.Thread(
            target=install_archives,
            args=(
                selected_archives,
                output,
                self.post,
                self.request_archive_password
            ),
            daemon=True
        ).start()

    # --------------------------------------------------------
    # Finish
    # --------------------------------------------------------

    def open_output_directory(self, output_dir: Path):

        try:
            os.startfile(str(output_dir))
        except OSError as exc:
            self.show_completion_dialog(
                "打开输出目录失败",
                f"无法打开输出目录：\n{exc}"
            )

    def show_completion_dialog(
        self,
        title: str,
        message: str,
        version_warnings: list[tuple[str, str]] | None = None,
        root_warnings: list[str] | None = None,
        output_dir: Path | None = None,
        retry_callback: Callable[[], None] | None = None
    ):

        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.transient(self)

        container = ttk.Frame(dialog, padding=20)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=message,
            wraplength=460,
            justify="left"
        ).pack(fill="x")

        notices = list(version_warnings or [])

        if root_warnings:
            notices.append((
                "layout_header",
                "根目录检查：以下内容可能导致游戏异常："
            ))
            notices.extend(("layout", warning) for warning in root_warnings)

        if notices:

            notice_frame = ttk.Frame(container)
            notice_frame.pack(fill="both", expand=True, pady=(12, 0))

            notice_text = tk.Text(
                notice_frame,
                height=min(8, max(3, len(notices))),
                width=58,
                wrap="word",
                borderwidth=0,
                highlightthickness=0
            )
            scrollbar = ttk.Scrollbar(
                notice_frame,
                orient="vertical",
                command=notice_text.yview
            )
            notice_text.configure(yscrollcommand=scrollbar.set)

            notice_text.tag_configure("low", foreground="#B8860B")
            notice_text.tag_configure("high", foreground="#1565C0")
            notice_text.tag_configure("duplicate", foreground="#C00000")
            notice_text.tag_configure("info", foreground="#555555")
            notice_text.tag_configure(
                "layout_header",
                foreground="#333333",
                font=("Microsoft YaHei UI", 9, "bold")
            )
            notice_text.tag_configure("layout", foreground="#333333")

            for severity, notice in notices:
                tag = severity if severity in {
                    "low", "high", "duplicate", "info", "layout_header", "layout"
                } else "info"
                notice_text.insert("end", notice + "\n", tag)

            notice_text.configure(state="disabled")
            notice_text.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(16, 0))

        if retry_callback is not None:

            def retry():
                dialog.destroy()
                self.after_idle(retry_callback)

            ttk.Button(
                buttons,
                text="重试",
                command=retry
            ).pack(side="right")

        elif root_warnings:

            directory = output_dir or Path(self.output_var.get())

            def open_output():
                dialog.destroy()
                self.open_output_directory(directory)

            ttk.Button(
                buttons,
                text="打开输出目录",
                command=open_output
            ).pack(side="left")

            ttk.Button(
                buttons,
                text="忽略",
                command=dialog.destroy
            ).pack(side="right")

        else:

            ttk.Button(
                buttons,
                text="确定",
                command=dialog.destroy
            ).pack(side="right")

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.update_idletasks()

        x = self.winfo_rootx() + (self.winfo_width() - dialog.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

        dialog.lift()
        dialog.grab_set()
        dialog.focus_set()
        self.wait_window(dialog)

    def finish(
        self,
        summary: str,
        failures: list[str],
        version_warnings: list[tuple[str, str]] | None = None,
        root_warnings: list[str] | None = None,
        output_dir: Path | None = None
    ):

        self.installing = False

        self.install_button.configure(
            state="normal",
            text="开始安装模组"
        )

        self.status_var.set(summary)
        self.log_message(summary)

        if failures:

            self.log_message(
                "========== 未完成项目 =========="
            )

            for item in failures:
                self.log_message(item)

            self.show_completion_dialog(
                "处理完成（有未完成项目）",
                (
                    summary
                    + f"\n另有 {len(failures)} 个项目未能安装，"
                    "详情请查看日志。"
                ),
                version_warnings,
                root_warnings,
                output_dir
            )

        else:

            self.show_completion_dialog(
                "处理完成",
                summary,
                version_warnings,
                root_warnings,
                output_dir
            )


