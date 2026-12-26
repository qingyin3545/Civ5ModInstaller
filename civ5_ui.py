# -*- coding: utf-8 -*-
"""
Tkinter user interface for the Civ5 Mod Archive Installer.
"""

import ctypes
import math
import lzma
import os
import re
import shutil
import sys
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
    from PIL import Image, ImageDraw, ImageFont, ImageTk
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None
    ImageTk = None

from civ5_config import (
    APP_VERSION,
    DEFAULT_OUTPUT_DIR,
    BACKGROUND_IMAGE,
    APP_ICON,
    ENABLE_BACKGROUND_IMAGE,
    MPDLL_SETTINGS_SUBDIR,
    COLOR_BG,
    COLOR_PANEL,
    COLOR_FIELD,
    COLOR_GOLD,
    COLOR_GOLD_LIGHT,
    COLOR_GOLD_PRESSED,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_DANGER,
    FONT_UI,
    FONT_HEADER,
    FONT_TITLE,
    FONT_SUBTITLE,
)

from civ5_i18n import Language, Text, get_language, set_language, t
from civ5_preferences import (
    delete_preferences, get_config_path, load_preferences, save_preferences
)


_I18N_REFRESHERS: list[Callable[[], None]] = []


# Only one titlebar dropdown may be open at a time.
_MENU_CLOSE_HANDLERS: dict[str, Callable[[], None]] = {}


def close_other_title_menus(active_key: str) -> None:
    """Close the other titlebar dropdown before opening a new one."""
    for key, handler in list(_MENU_CLOSE_HANDLERS.items()):
        if key == active_key:
            continue
        try:
            handler()
        except tk.TclError:
            pass


def register_i18n_refresh(callback: Callable[[], None]) -> None:
    """Register a callable that reapplies translated text to a widget."""
    _I18N_REFRESHERS.append(callback)


def switch_language(language: Language) -> None:
    """Switch the active language and refresh every registered widget."""
    set_language(language)
    for callback in list(_I18N_REFRESHERS):
        try:
            callback()
        except (tk.TclError, Exception):
            # A widget may have been destroyed; keep other widgets updating.
            pass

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
    lib_available,
)


# ============================================================
# Art Deco button
# ============================================================

_FONT_REGULAR = "C:/Windows/Fonts/msyh.ttc"
_FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"


def _get_background_owner(widget):
    """Find the background image owner inside the same top-level window."""
    toplevel = widget.winfo_toplevel()
    current = widget.master
    while current is not None:
        if hasattr(current, "background_photo"):
            return current
        if current is toplevel or isinstance(current, tk.Toplevel):
            break
        current = getattr(current, "master", None)
    return None


def _paint_background_slice(canvas, owner, tag="backdrop"):
    """Paint the owner's background slice behind a canvas widget."""
    canvas.delete(tag)
    if owner is None or getattr(owner, "background_photo", None) is None:
        return
    try:
        x = canvas.winfo_rootx() - owner.background_canvas.winfo_rootx()
        y = canvas.winfo_rooty() - owner.background_canvas.winfo_rooty()
        canvas.create_image(
            owner.background_offset[0] - x,
            owner.background_offset[1] - y,
            image=owner.background_photo,
            anchor="nw",
            tags=tag
        )
        canvas.tag_lower(tag)
    except (tk.TclError, AttributeError):
        pass


class RoundedWidget(tk.Canvas):
    """Canvas wrapper that gives a rectangular widget rounded corners.

    The real widget is embedded in the Canvas and inset by ``padding``. The
    Canvas paints a rounded field behind it, so the square widget corners sit
    on the same colour instead of showing a hard rectangle.
    """

    def __init__(
        self,
        master,
        widget_factory,
        radius=6,
        padding=2,
        fill=COLOR_FIELD,
        outline=COLOR_GOLD,
        **kw
    ):
        self._radius = radius
        self._padding = padding
        self._fill = fill
        self._outline = outline
        self._focused = False

        try:
            backdrop_color = master.winfo_toplevel().cget("bg")
        except (tk.TclError, AttributeError):
            backdrop_color = COLOR_PANEL

        super().__init__(
            master,
            highlightthickness=0,
            bd=0,
            bg=backdrop_color,
            **kw
        )

        self._background_owner = _get_background_owner(self)
        self._field_photo = None
        self._user_widget = widget_factory(self)
        self._window_item = self.create_window(
            0, 0, window=self._user_widget, anchor="nw", tags="content"
        )

        # With radius 6 and padding 2 the inset stays at 4, the same as
        # the old padding, so the field keeps its original height while
        # still leaving enough room for full-height CJK glyphs.
        inset = self._padding + max(2, int(self._radius * 0.4))
        self.configure(
            width=self._user_widget.winfo_reqwidth() + 2 * padding,
            height=self._user_widget.winfo_reqheight() + 2 * inset
        )

        # Replace the native blue focus ring with a gold highlight on our
        # own rounded border, matching the button's hover state.
        try:
            self._user_widget.configure(highlightthickness=0)
        except (tk.TclError, AttributeError):
            pass
        self._user_widget.bind("<FocusIn>", self._on_focus, add="+")
        self._user_widget.bind("<FocusOut>", self._on_focus, add="+")

        self.bind("<Configure>", self._on_configure, add="+")
        self.bind("<Expose>", lambda _event: self._redraw(), add="+")
        self.after_idle(self._redraw)

    @property
    def widget(self):
        return self._user_widget

    def _on_focus(self, _event):
        focused = bool(self._user_widget.focus_get() == self._user_widget)
        if focused != self._focused:
            self._focused = focused
            self._redraw()

    def _on_configure(self, _event):
        self._redraw()

    def _draw_backdrop(self):
        _paint_background_slice(self, self._background_owner)

    def _draw_rounded_rect(self, box, radius, tags):
        x1, y1, x2, y2 = box
        r = max(1, min(radius, (x2 - x1) // 2, (y2 - y1) // 2))

        self.create_rectangle(
            x1 + r, y1, x2 - r, y2,
            fill=self._fill, outline="", tags=tags
        )
        self.create_rectangle(
            x1, y1 + r, x2, y2 - r,
            fill=self._fill, outline="", tags=tags
        )

        # Tk measures arc angles counter-clockwise from 3 o'clock. The
        # quarter circle that belongs INSIDE the rounded rectangle is the
        # opposite quadrant from the corner position.
        corners = (
            (x1, y1, 270),
            (x2, y1, 180),
            (x2, y2, 90),
            (x1, y2, 0)
        )
        for cx, cy, start in corners:
            self.create_arc(
                cx - r, cy - r, cx + r, cy + r,
                start=start, extent=90,
                fill=self._fill, outline="", tags=tags
            )

        self.create_line(
            x1 + r, y1, x2 - r, y1,
            fill=self._outline, width=1, tags=tags
        )
        self.create_line(
            x1 + r, y2, x2 - r, y2,
            fill=self._outline, width=1, tags=tags
        )
        self.create_line(
            x1, y1 + r, x1, y2 - r,
            fill=self._outline, width=1, tags=tags
        )
        self.create_line(
            x2, y1 + r, x2, y2 - r,
            fill=self._outline, width=1, tags=tags
        )
        for cx, cy, start in corners:
            self.create_arc(
                cx - r, cy - r, cx + r, cy + r,
                start=start, extent=90, style="arc",
                outline=self._outline, width=1, tags=tags
            )

    def _draw_field_image(self, width, height):
        """Draw an antialiased rounded field, matching the button style."""
        self.delete("field")
        if Image is None:
            original_outline = self._outline
            if self._focused:
                self._outline = COLOR_GOLD_LIGHT
            self._draw_rounded_rect(
                (0, 0, width - 1, height - 1),
                self._radius,
                "field"
            )
            self._outline = original_outline
            return

        scale = 3
        image = Image.new(
            "RGBA", (width * scale, height * scale), (0, 0, 0, 0)
        )
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (0, 0, width * scale - 1, height * scale - 1),
            radius=self._radius * scale,
            fill=self._fill,
            outline=COLOR_GOLD_LIGHT if self._focused else self._outline,
            width=scale
        )
        image = image.resize(
            (width, height), Image.Resampling.LANCZOS
        )
        self._field_photo = ImageTk.PhotoImage(image)
        self.create_image(
            0, 0, image=self._field_photo, anchor="nw", tags="field"
        )

    def _redraw(self):
        self._draw_backdrop()

        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1 or height <= 1:
            return

        self._draw_field_image(width, height)

        # Keep the embedded widget's square corners inside the rounded field.
        inset = self._padding + max(2, int(self._radius * 0.4))
        self.itemconfigure(
            self._window_item,
            width=max(1, width - 2 * inset),
            height=max(1, height - 2 * inset)
        )
        self.coords(self._window_item, inset, inset)
        self.tag_lower("field", "content")


class RoundedProgress(tk.Canvas):
    """Determinate progress bar with the same rounded style as the fields."""

    def __init__(self, master, value=0, maximum=100, height=20, **kw):
        self._value = value
        self._displayed = value
        self._target = value
        self._after_id = None
        self._maximum = maximum
        self._photo = None

        try:
            backdrop_color = master.winfo_toplevel().cget("bg")
        except (tk.TclError, AttributeError):
            backdrop_color = COLOR_PANEL

        super().__init__(
            master,
            width=100,
            height=height,
            highlightthickness=0,
            bd=0,
            bg=backdrop_color,
            **kw
        )

        self._background_owner = _get_background_owner(self)
        self.bind("<Configure>", lambda _event: self._redraw(), add="+")
        self.bind("<Expose>", lambda _event: self._redraw(), add="+")
        self.after_idle(self._redraw)

    def configure(self, **kw):
        changed = False
        if "value" in kw:
            target = float(kw.pop("value"))
            self._target = target
            self._value = target
            if target <= self._displayed:
                self._displayed = target
                self._stop_animation()
            else:
                changed = True
                self._start_animation()
        if "maximum" in kw:
            self._maximum = float(kw.pop("maximum"))
        if kw:
            super().configure(**kw)
        if not changed:
            self._redraw()

    config = configure

    def _stop_animation(self):
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except (tk.TclError, ValueError):
                pass
            self._after_id = None

    def _start_animation(self):
        if self._after_id is not None:
            return

        def step():
            self._after_id = None
            try:
                if not self.winfo_exists():
                    return
                diff = self._target - self._displayed
                if diff <= 0.001:
                    self._displayed = self._target
                    self._redraw()
                    return
                self._displayed += max(0.25, diff / 6)
                if self._displayed > self._target:
                    self._displayed = self._target
                self._redraw()
                if self._displayed < self._target:
                    self._after_id = self.after(40, step)
            except tk.TclError:
                pass

        self._after_id = self.after(40, step)

    def cget(self, key):
        if key == "value":
            return self._value
        if key == "maximum":
            return self._maximum
        return super().cget(key)

    def _draw_backdrop(self):
        _paint_background_slice(self, self._background_owner)

    def _redraw(self):
        self.delete("progress")
        self._draw_backdrop()

        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1 or height <= 1:
            return

        ratio = min(1.0, max(0.0, self._displayed / max(1.0, self._maximum)))

        if Image is None:
            self.create_rectangle(
                0, 0, width - 1, height - 1,
                fill=COLOR_FIELD, outline=COLOR_GOLD, tags="progress"
            )
            inner_w = max(1, width - 6)
            self.create_rectangle(
                2, 2,
                2 + max(1, int(inner_w * ratio)),
                height - 3,
                fill=COLOR_GOLD, outline=None, tags="progress"
            )
            return

        scale = 3
        image = Image.new(
            "RGBA", (width * scale, height * scale), (0, 0, 0, 0)
        )
        draw = ImageDraw.Draw(image)
        box = (0, 0, width * scale - 1, height * scale - 1)
        radius = min(6 * scale, (box[3] - box[1]) // 2)
        draw.rounded_rectangle(
            box,
            radius=radius,
            fill=COLOR_FIELD,
            outline=COLOR_GOLD,
            width=scale
        )

        inner_left = 2 * scale
        inner_top = 2 * scale
        inner_right = box[2] - 2 * scale
        inner_bottom = box[3] - 2 * scale
        inner_w = max(0, inner_right - inner_left + 1)
        filled = int(inner_w * ratio)
        if filled > 0:
            fill_height = inner_bottom - inner_top + 1
            draw.rounded_rectangle(
                (
                    inner_left, inner_top,
                    inner_left + filled - 1, inner_bottom
                ),
                radius=min(
                    max(1, radius - scale),
                    filled // 2,
                    fill_height // 2
                ),
                fill=COLOR_GOLD,
                outline=None
            )

        image = image.resize((width, height), Image.Resampling.LANCZOS)

        self._photo = ImageTk.PhotoImage(image)
        self.create_image(
            0, 0, image=self._photo, anchor="nw", tags="progress"
        )


class DecoScrollbar(tk.Canvas):
    """Vertical scrollbar with a rounded capsule thumb and triangle arrows.

    Drops in wherever a ``ttk.Scrollbar(orient="vertical")`` was used: it
    exposes ``set(first, last)`` for the widget's yscrollcommand and calls
    ``command`` with the same signatures ttk uses. Everything is painted on
    a Canvas so the thumb can be a smooth rounded capsule in the Civ V
    palette instead of the flat ttk rectangle.
    """

    ARROW_H = 15

    def __init__(self, master, command=None, width=16, height=96, **kw):
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._photo = None
        self._press = None

        try:
            backdrop_color = master.winfo_toplevel().cget("bg")
        except (tk.TclError, AttributeError):
            backdrop_color = COLOR_PANEL

        super().__init__(
            master,
            width=width,
            height=height,
            highlightthickness=0,
            bd=0,
            bg=backdrop_color,
            cursor="",
            **kw
        )

        self._background_owner = _get_background_owner(self)
        self.bind("<Configure>", lambda _event: self._redraw(), add="+")
        self.bind("<Expose>", lambda _event: self._redraw(), add="+")
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_wheel)
        self.after_idle(self._redraw)

    # -- ttk.Scrollbar compatible API --------------------------------
    def set(self, first, last):
        first = max(0.0, min(1.0, float(first)))
        last = max(0.0, min(1.0, float(last)))
        if first == self._first and last == self._last:
            return
        self._first = first
        self._last = last
        self._redraw()

    def _invoke(self, *args):
        if self._command is not None:
            self._command(*args)

    # -- geometry ----------------------------------------------------
    def _geometry(self):
        width = self.winfo_width()
        height = self.winfo_height()
        arrow = self.ARROW_H
        track_top = arrow
        track_bottom = max(track_top + 1, height - arrow)
        track_h = track_bottom - track_top

        visible = max(0.0, min(1.0, self._last - self._first))
        thumb_h = max(14, int(track_h * visible))
        thumb_h = min(thumb_h, track_h)
        span = max(0.0001, 1.0 - visible)
        thumb_y = track_top + int(
            (track_h - thumb_h) * (self._first / span)
        )
        return width, height, arrow, track_top, track_bottom, thumb_y, thumb_h

    # -- drawing -----------------------------------------------------
    def _draw_backdrop(self):
        _paint_background_slice(self, self._background_owner, tag="backdrop")

    def _redraw(self):
        self.delete("scroll")
        self._draw_backdrop()

        (
            width, height, arrow, track_top,
            track_bottom, thumb_y, thumb_h
        ) = self._geometry()
        # During creation/resize the widget can be only a few pixels wide.
        # Guard the drawing geometry so PIL never receives x1 < x0; a later
        # <Configure> event redraws once the widget has real dimensions.
        if width < 12 or height < 30:
            return

        if Image is None:
            self._draw_fallback(
                width, arrow, track_top, track_bottom, thumb_y, thumb_h
            )
            return

        scale = 3
        big = Image.new(
            "RGBA", (width * scale, height * scale), (0, 0, 0, 0)
        )
        draw = ImageDraw.Draw(big)

        # Up / down triangle buttons, same gold as the thumb.
        cx = width * scale / 2
        tri_h = arrow * scale
        tri_w = max(4, int(width * 0.45)) * scale
        up = (cx, 2 * scale)
        down = (cx, height * scale - 2 * scale)
        draw.polygon(
            [
                (up[0], up[1] - tri_h / 2),
                (up[0] - tri_w / 2, up[1] + tri_h / 2),
                (up[0] + tri_w / 2, up[1] + tri_h / 2)
            ],
            fill=COLOR_GOLD
        )
        draw.polygon(
            [
                (down[0], down[1] + tri_h / 2),
                (down[0] - tri_w / 2, down[1] - tri_h / 2),
                (down[0] + tri_w / 2, down[1] - tri_h / 2)
            ],
            fill=COLOR_GOLD
        )

        # Rounded capsule thumb. Keep a slim dark keyline so it reads
        # clearly against both the dark field and the background picture.
        pad = 3 * scale
        left = pad
        right = max(left + 1, width * scale - pad - 1)
        top = thumb_y * scale
        bottom = max(top + 1, (thumb_y + thumb_h) * scale - 1)
        box = (left, top, right, bottom)
        radius = max(
            0,
            min((right - left) // 2, (bottom - top) // 2, 6 * scale)
        )
        draw.rounded_rectangle(
            box,
            radius=radius,
            fill=COLOR_GOLD,
            outline=COLOR_BG,
            width=scale
        )

        image = big.resize((width, height), Image.Resampling.LANCZOS)
        self._photo = ImageTk.PhotoImage(image)
        self.create_image(
            0, 0, image=self._photo, anchor="nw", tags="scroll"
        )

    def _draw_fallback(
        self, width, arrow, track_top, track_bottom, thumb_y, thumb_h
    ):
        cx = width // 2
        tri_w = max(4, int(width * 0.45))
        self.create_polygon(
            cx, 2, cx - tri_w // 2, arrow - 2,
            cx + tri_w // 2, arrow - 2,
            fill=COLOR_GOLD, tags="scroll"
        )
        self.create_polygon(
            cx, self.winfo_height() - 2,
            cx - tri_w // 2, track_bottom + 2,
            cx + tri_w // 2, track_bottom + 2,
            fill=COLOR_GOLD, tags="scroll"
        )
        self.create_rectangle(
            3, thumb_y, width - 4, thumb_y + thumb_h - 1,
            fill=COLOR_GOLD, outline=COLOR_BG, tags="scroll"
        )

    # -- interaction -------------------------------------------------
    def _part_at(self, y):
        (
            _width, _height, arrow, track_top,
            track_bottom, thumb_y, thumb_h
        ) = self._geometry()
        if y < track_top:
            return "up"
        if y >= track_bottom:
            return "down"
        if thumb_y <= y < thumb_y + thumb_h:
            return "thumb"
        return "above" if y < thumb_y else "below"

    def _on_press(self, event):
        (
            _width, _height, arrow, track_top,
            track_bottom, thumb_y, thumb_h
        ) = self._geometry()
        part = self._part_at(event.y)
        self._press = (part, event.y, thumb_y)
        if part == "up":
            self._invoke("scroll", -1, "units")
        elif part == "down":
            self._invoke("scroll", 1, "units")
        elif part == "above":
            self._invoke("scroll", -1, "pages")
        elif part == "below":
            self._invoke("scroll", 1, "pages")

    def _on_drag(self, event):
        if self._press is None:
            return
        part, start_y, start_thumb_y = self._press
        if part != "thumb":
            return
        (
            _width, _height, arrow, track_top,
            track_bottom, thumb_y, thumb_h
        ) = self._geometry()
        track_h = track_bottom - track_top
        travel = max(1, track_h - thumb_h)
        span = max(0.0001, 1.0 - (self._last - self._first))
        delta = event.y - start_y
        new_y = max(track_top, min(track_bottom - thumb_h, start_thumb_y + delta))
        fraction = (new_y - track_top) / travel * span
        self._invoke("moveto", max(0.0, min(1.0, fraction)))

    def _on_release(self, _event):
        self._press = None

    def _on_wheel(self, event):
        if event.delta == 0:
            return
        self._invoke("scroll", -1 if event.delta > 0 else 1, "units")


class DecoButton(tk.Canvas):
    """Rounded Civ V style button drawn on a transparent Canvas.

    A tk.Button cannot have a transparent background, so the corners of a
    rounded PNG show the widget's opaque bg as dark squares. Drawing the
    button on a Canvas that first paints the matching slice of the window
    background makes the corners blend into the picture instead.
    """

    def __init__(
        self,
        master,
        text="",
        text_key=None,
        command=None,
        primary=False,
        font_size=12,
        bold=False,
        padx=18,
        pady=7,
        fixed_width=None,
        **kw
    ):
        self._text = str(t(text_key) if text_key is not None else text)
        self._command = command
        self._primary = primary
        self._font_size = font_size
        self._bold = bold
        self._padx = padx
        self._pady = pady
        self._fixed_width = fixed_width
        self._btn_state = kw.pop("state", "normal")
        self._hover = False
        self._pressed = False
        self._images = {}

        self._render_images()
        first = self._images.get("normal")
        width = first.width() if first is not None else 60
        height = first.height() if first is not None else 30

        try:
            backdrop_color = master.winfo_toplevel().cget("bg")
        except (tk.TclError, AttributeError):
            backdrop_color = COLOR_PANEL

        super().__init__(
            master,
            width=width,
            height=height,
            highlightthickness=0,
            bd=0,
            bg=backdrop_color,
            **kw
        )

        self._background_owner = self._find_background_owner()

        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Expose>", lambda _event: self._draw_backdrop(), add="+")

        self._redraw()
        self.after_idle(self._draw_backdrop)

        if text_key is not None:
            def refresh_button():
                try:
                    if not self.winfo_exists():
                        return
                except tk.TclError:
                    return
                # Keep transient labels (e.g. "Extracting...") while disabled.
                if self._btn_state == "disabled":
                    return
                self.configure(text=t(text_key))
            register_i18n_refresh(refresh_button)

    def _find_background_owner(self):
        return _get_background_owner(self)

    def _render_images(self):
        if Image is None:
            return

        # Render at 3x then downscale. At small sizes the bold YaHei font
        # drops parts of some CJK glyphs (e.g. the side dots of 宀 in 安);
        # supersampling keeps those strokes and smooths the rounded border.
        scale = 3

        try:
            font = ImageFont.truetype(
                _FONT_BOLD if self._bold else _FONT_REGULAR,
                self._font_size * scale
            )
        except Exception:
            font = ImageFont.load_default()

        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        bbox = probe.textbbox((0, 0), self._text, font=font)
        text_width = (bbox[2] - bbox[0]) / scale
        text_height = (bbox[3] - bbox[1]) / scale
        width = self._fixed_width if self._fixed_width is not None else int(text_width + 2 * self._padx)
        height = int(text_height + 2 * self._pady)

        styles = {
            "normal": (COLOR_PANEL, COLOR_GOLD, COLOR_TEXT, 1),
            "hover": ("#1B3446", COLOR_GOLD_LIGHT, "#FFFFFF", 1),
            "pressed": (COLOR_FIELD, COLOR_GOLD_PRESSED,
                        COLOR_GOLD_PRESSED, 2),
            "disabled": ("#16232C", "#5A6B75", "#7A8B95", 1),
        }
        if self._primary:
            styles = {
                "normal": ("#162B3A", COLOR_GOLD, COLOR_TEXT, 2),
                "hover": ("#1F3D50", COLOR_GOLD_LIGHT, "#FFFFFF", 2),
                "pressed": (COLOR_FIELD, COLOR_GOLD_PRESSED,
                            COLOR_GOLD_PRESSED, 2),
                "disabled": ("#16232C", "#5A6B75", "#7A8B95", 1),
            }

        previous_images = self._images
        images = {}

        for name, (fill, outline, fg, border) in styles.items():
            big = Image.new(
                "RGBA", (width * scale, height * scale), (0, 0, 0, 0)
            )
            draw = ImageDraw.Draw(big)
            draw.rounded_rectangle(
                (0, 0, width * scale - 1, height * scale - 1),
                radius=10 * scale,
                fill=fill,
                outline=outline,
                width=border * scale
            )
            draw.text(
                (
                    int((width * scale - (bbox[2] - bbox[0])) / 2) - bbox[0],
                    int((height * scale - (bbox[3] - bbox[1])) / 2) - bbox[1]
                ),
                self._text,
                font=font,
                fill=fg
            )
            image = big.resize(
                (width, height), Image.Resampling.LANCZOS
            )
            images[name] = ImageTk.PhotoImage(image)

        # Keep the previous set alive until the button has switched to the
        # new image; otherwise Tk destroys an image that is still displayed.
        self._previous_images = previous_images
        self._images = images

    def _image_for_state(self):
        if self._btn_state == tk.DISABLED:
            return self._images.get("disabled")
        if self._pressed:
            return self._images.get("pressed")
        if self._hover:
            return self._images.get("hover")
        return self._images.get("normal")

    def _draw_backdrop(self):
        _paint_background_slice(self, self._background_owner)

    def _redraw(self):
        self.delete("button")
        image = self._image_for_state()
        if image is not None:
            self.create_image(
                0,
                0,
                image=image,
                anchor="nw",
                tags="button"
            )

    def _on_configure(self, _event):
        self._draw_backdrop()
        self._redraw()

    def _on_enter(self, _event):
        if self._btn_state != tk.DISABLED:
            self._hover = True
            self._redraw()

    def _on_leave(self, _event):
        self._hover = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _event):
        if self._btn_state != tk.DISABLED:
            self._pressed = True
            self._redraw()

    def _on_release(self, _event):
        self._pressed = False
        self._redraw()
        if self._btn_state != tk.DISABLED and self._command is not None:
            self._command()

    def invoke(self):
        if self._btn_state != tk.DISABLED and self._command is not None:
            self._command()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}

        text_changed = "text" in kw
        state_changed = "state" in kw

        if text_changed:
            self._text = str(kw.pop("text"))
            self._render_images()
            first = self._images.get("normal")
            if first is not None:
                tk.Canvas.configure(
                    self,
                    width=first.width(),
                    height=first.height()
                )

        if state_changed:
            self._btn_state = kw.pop("state")

        if kw:
            tk.Canvas.configure(self, **kw)

        if text_changed or state_changed:
            self._redraw()

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._btn_state
        return tk.Canvas.cget(self, key)


# ============================================================
# Custom title bar
# ============================================================

def _windows_window_handle(window):
    """Return the Win32 HWND for a Tk window, or None on other systems."""
    if os.name != "nt":
        return None
    try:
        return int(window.frame(), 16)
    except (AttributeError, TypeError, ValueError, tk.TclError):
        return None


# hwnd -> (kept WNDPROC callback ref, original WNDPROC value). Keeping the
# callback alive is required: Windows calls back into it by raw pointer, so a
# garbage-collected Python callback would crash the process.
_WORKAREA_SUBCLASS = {}


def _limit_maximize_to_workarea(window):
    """Make native maximize fill the work area, leaving the taskbar visible.

    With WS_THICKFRAME removed, Windows maximizes a borderless window across
    the whole screen and covers the taskbar. Subclass the window procedure and
    report the work-area rectangle for WM_GETMINMAXINFO so SW_MAXIMIZE behaves
    like a normal application window.
    """
    hwnd = _windows_window_handle(window)
    if hwnd is None or hwnd in _WORKAREA_SUBCLASS:
        return
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        GWL_WNDPROC = -4
        WM_GETMINMAXINFO = 0x0024
        SPI_GETWORKAREA = 0x0030

        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_longlong
        user32.SetWindowLongPtrW.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong
        ]
        user32.SetWindowLongPtrW.restype = ctypes.c_longlong
        user32.CallWindowProcW.argtypes = [
            ctypes.c_longlong, ctypes.c_void_p, ctypes.c_uint,
            ctypes.c_void_p, ctypes.c_void_p,
        ]
        user32.CallWindowProcW.restype = ctypes.c_longlong
        user32.SystemParametersInfoW.argtypes = [
            ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint
        ]
        user32.SystemParametersInfoW.restype = ctypes.c_bool

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        class MINMAXINFO(ctypes.Structure):
            _fields_ = [
                ("ptReserved", POINT),
                ("ptMaxSize", POINT),
                ("ptMaxPosition", POINT),
                ("ptMinTrackSize", POINT),
                ("ptMaxTrackSize", POINT),
            ]

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_longlong, ctypes.c_void_p, ctypes.c_uint,
            ctypes.c_void_p, ctypes.c_void_p,
        )

        old_proc = user32.GetWindowLongPtrW(hwnd, GWL_WNDPROC)
        state = {"old": old_proc}

        py_gil_ensure = ctypes.pythonapi.PyGILState_Ensure
        py_gil_ensure.restype = ctypes.c_int
        py_gil_release = ctypes.pythonapi.PyGILState_Release
        py_gil_release.argtypes = [ctypes.c_int]
        py_gil_release.restype = None

        def wndproc(h, msg, wp, lp):
            # Windows can deliver this callback on a thread without a Python
            # thread state; acquire the GIL before touching Python objects.
            gil = py_gil_ensure()
            try:
                try:
                    if msg == WM_GETMINMAXINFO and lp:
                        area = wintypes.RECT()
                        if user32.SystemParametersInfoW(
                            SPI_GETWORKAREA, 0, ctypes.byref(area), 0
                        ):
                            mmi = ctypes.cast(lp, ctypes.POINTER(MINMAXINFO)).contents
                            mmi.ptMaxPosition.x = area.left
                            mmi.ptMaxPosition.y = area.top
                            mmi.ptMaxSize.x = area.right - area.left
                            mmi.ptMaxSize.y = area.bottom - area.top
                            return 0
                except Exception:
                    pass
                return user32.CallWindowProcW(state["old"], h, msg, wp, lp)
            finally:
                py_gil_release(gil)

        new_proc = WNDPROC(wndproc)
        user32.SetWindowLongPtrW(
            hwnd, GWL_WNDPROC, ctypes.cast(new_proc, ctypes.c_void_p).value
        )
        _WORKAREA_SUBCLASS[hwnd] = (new_proc, old_proc)
    except Exception:
        pass


def _strip_native_chrome(window):
    """Remove the native caption/border via Win32 but keep a normal
    top-level window, so Windows still gives us a taskbar icon.

    overrideredirect() turns a window into a tool window and makes the
    taskbar button intermittent. Instead we leave the window as a regular
    overlapped window and just clear the style bits that draw the native
    title bar and resize border. Tk is free to rewrite the style while
    mapping, so callers re-apply this on every <Map>.
    """
    hwnd = _windows_window_handle(window)
    if hwnd is None:
        return

    try:
        user32 = ctypes.windll.user32
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_long.restype = ctypes.c_longlong
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
        set_long.restype = ctypes.c_longlong
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_bool

        GWL_STYLE = -16
        WS_BORDER = 0x00800000
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_DLGFRAME = 0x00400000
        WS_SYSMENU = 0x00080000
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000

        chrome = (
            WS_BORDER
            | WS_CAPTION
            | WS_THICKFRAME
            | WS_DLGFRAME
            | WS_SYSMENU
            | WS_MINIMIZEBOX
            | WS_MAXIMIZEBOX
        )

        style = get_long(hwnd, GWL_STYLE)
        style &= ~chrome
        set_long(hwnd, GWL_STYLE, style)

        # SWP_FRAMECHANGED forces Windows to recompute the non-client area
        # so the removed caption/border actually disappears.
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            SWP_NOSIZE
            | SWP_NOMOVE
            | SWP_NOZORDER
            | SWP_NOACTIVATE
            | SWP_FRAMECHANGED,
        )
    except Exception:
        pass


def _set_app_user_model_id():
    """Give the process its own taskbar identity.

    Without this, running from source groups the window under python.exe
    and the taskbar shows the interpreter's default icon. Must be called
    before the window is mapped.
    """
    try:
        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [
            ctypes.c_wchar_p
        ]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = (
            ctypes.c_long
        )
        shell32.SetCurrentProcessExplicitAppUserModelID(
            "Civ5ModInstaller.App"
        )
    except Exception:
        pass


def _set_window_icon(window):
    """Apply the app icon via Win32 WM_SETICON.

    Tk's iconbitmap() does not populate WM_GETICON for these windows,
    but the taskbar and Alt-Tab use the icon set through WM_SETICON.
    Apply it to every themed window so dialogs match the main window.
    """
    hwnd = _windows_window_handle(window)
    if hwnd is None:
        return

    if not APP_ICON.is_file():
        return

    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        load_image = user32.LoadImageW
        load_image.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        load_image.restype = wintypes.HANDLE
        send_message = user32.SendMessageW
        send_message.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        send_message.restype = ctypes.c_longlong

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_BIG = 1
        ICON_SMALL = 0

        big = load_image(
            None, str(APP_ICON), IMAGE_ICON, 32, 32, LR_LOADFROMFILE
        )
        small = load_image(
            None, str(APP_ICON), IMAGE_ICON, 16, 16, LR_LOADFROMFILE
        )
        if big:
            send_message(
                hwnd,
                WM_SETICON,
                wintypes.WPARAM(ICON_BIG),
                wintypes.LPARAM(big),
            )
        if small:
            send_message(
                hwnd,
                WM_SETICON,
                wintypes.WPARAM(ICON_SMALL),
                wintypes.LPARAM(small),
            )
        # The HICONs must stay alive for the window lifetime; do not
        # destroy them here.
    except Exception:
        pass


def _foreground_belongs_to_app():
    """Return True when the foreground window belongs to this process."""

    if os.name != "nt":
        return True

    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False

        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()
    except Exception:
        # If the Win32 query fails, fall back to re-lifting unconditionally
        # rather than risk leaving a modal dialog invisible.
        return True


def _restore_modal_window(window):
    """Raise a modal dialog that was hidden behind the main window."""

    hwnd = _windows_window_handle(window)
    if hwnd is not None:
        try:
            user32 = ctypes.windll.user32
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        except Exception:
            pass

    try:
        window.lift()
    except tk.TclError:
        pass


def keep_modal_visible(dialog, interval=120):
    """Keep a borderless modal dialog visible while this app is foreground.

    grab_set() redirects focus events to the dialog itself, so binding to the
    parent's <FocusIn> is not reliable: after switching to another application
    and back, the main window can be raised above the dialog and the dialog
    becomes invisible while still holding the grab. Polling the Win32
    foreground window lets us re-lift the dialog only when our own process is
    active, without stealing topmost status from other apps.
    """

    def check():
        try:
            if not dialog.winfo_exists():
                return
            if _foreground_belongs_to_app():
                _restore_modal_window(dialog)
        except tk.TclError:
            return

        dialog.after(interval, check)

    dialog.after(interval, check)


_FLAG_IMAGES: dict[Language, object] = {}


def _draw_star(draw, cx, cy, radius, fill):
    """Draw a five-pointed star centred at (cx, cy)."""
    points = []
    for i in range(10):
        angle = math.pi / 2 + i * math.pi / 5
        r = radius if i % 2 == 0 else radius * 0.382
        points.append((cx + r * math.cos(angle), cy - r * math.sin(angle)))
    draw.polygon(points, fill=fill)


def _make_flag_image(language: Language):
    """Return a small PhotoImage of the flag for ``language`` (cached)."""
    if language in _FLAG_IMAGES:
        return _FLAG_IMAGES[language]

    if Image is None:
        _FLAG_IMAGES[language] = None
        return None

    scale = 4
    width, height = 24 * scale, 16 * scale
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    if language is Language.ZH:
        draw.rectangle((0, 0, width, height), fill="#DE2910")
        _draw_star(draw, 4 * scale, 4 * scale, 3 * scale, "#FFDE00")
        for sx, sy in ((8, 1.6), (9.6, 3.2), (9.6, 5.6), (8, 7.2)):
            _draw_star(draw, sx * scale, sy * scale, 1.1 * scale, "#FFDE00")
    else:
        stripe = height / 13
        for i in range(13):
            color = "#B31942" if i % 2 == 0 else "#FFFFFF"
            y0 = int(i * stripe)
            y1 = int((i + 1) * stripe)
            draw.rectangle((0, y0, width, y1), fill=color)
        canton_w = int(width * 0.4)
        canton_h = int(stripe * 7)
        draw.rectangle((0, 0, canton_w, canton_h), fill="#0A3161")
        for row in range(4):
            for col in range(5):
                cx = canton_w * (col + 1) / 6
                cy = canton_h * (row + 1) / 5
                r = 0.7 * scale
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#FFFFFF")

    image = image.resize((24, 16), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(image)
    _FLAG_IMAGES[language] = photo
    return photo


_LANG_POPUP_IMAGES: dict[tuple, object] = {}


def _make_lang_popup_image(width, height, fill, outline=None, radius=6, border=1):
    """Return a cached rounded image used by the custom language dropdown."""
    if Image is None:
        return None
    key = (width, height, fill, outline, radius, border)
    cached = _LANG_POPUP_IMAGES.get(key)
    if cached is not None:
        return cached
    scale = 3
    image = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, width * scale - 1, height * scale - 1),
        radius=radius * scale,
        fill=fill,
        outline=outline,
        width=border * scale if outline else 0
    )
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(image)
    _LANG_POPUP_IMAGES[key] = photo
    return photo


def _add_language_button(bar, window):
    """Flag button with a themed dropdown for switching the UI language."""
    button = tk.Canvas(
        bar,
        width=46,
        height=35,
        bg=COLOR_PANEL,
        highlightthickness=0,
        bd=0,
        cursor="hand2"
    )
    # The flag is centred on the button: its left edge sits at x = 23 - 12 = 11.
    icon_item = button.create_image(
        23, 17, image=_make_flag_image(get_language())
    )
    state = {
        "popup": None, "hovered": False, "pressed": False,
        "close_after": None,
    }

    def show_normal():
        button.configure(bg=COLOR_PANEL)

    def show_hover():
        button.configure(bg=COLOR_GOLD)

    def show_pressed():
        button.configure(bg=COLOR_GOLD_PRESSED)

    def cancel_close():
        after_id = state["close_after"]
        if after_id is not None:
            try:
                button.after_cancel(after_id)
            except tk.TclError:
                pass
            state["close_after"] = None

    def close_menu(_event=None):
        cancel_close()
        popup = state["popup"]
        state["popup"] = None
        if popup is not None and popup.winfo_exists():
            popup.destroy()
        state["pressed"] = False
        if state["hovered"]:
            show_hover()
        else:
            show_normal()

    _MENU_CLOSE_HANDLERS["language"] = close_menu

    def schedule_close():
        cancel_close()
        state["close_after"] = button.after(220, close_menu)

    def choose(language):
        close_menu()
        switch_language(language)

    def menu_label(language):
        return (
            t(Text.LANG_MENU_ZH)
            if language is Language.ZH
            else t(Text.LANG_MENU_EN)
        )

    def show_menu(_event=None):
        close_other_title_menus("language")
        if state["popup"] is not None and state["popup"].winfo_exists():
            cancel_close()
            return

        popup = tk.Toplevel(window)
        state["popup"] = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)

        width = 140
        row_height = 36
        pad = 6
        height = pad * 2 + row_height * 2

        canvas = tk.Canvas(
            popup,
            width=width,
            height=height,
            bg=COLOR_PANEL,
            highlightthickness=0,
            bd=0
        )
        canvas.pack()

        bg_image = _make_lang_popup_image(
            width, height, COLOR_PANEL, COLOR_GOLD, 6, 1
        )
        if bg_image is not None:
            canvas.create_image(0, 0, image=bg_image, anchor="nw")

        hover_image = _make_lang_popup_image(
            width - 12, row_height - 4, COLOR_GOLD, None, 4, 0
        )

        rows = []
        for index, language in enumerate((Language.ZH, Language.EN)):
            top = pad + index * row_height
            centre = top + row_height // 2
            hover_item = None
            if hover_image is not None:
                hover_item = canvas.create_image(
                    6, top + 2, image=hover_image, anchor="nw", state="hidden"
                )
            # Flag's left edge is x = 12 inside the popup.
            canvas.create_image(
                12, centre, image=_make_flag_image(language), anchor="w"
            )
            text_item = canvas.create_text(
                44, centre, anchor="w", text=menu_label(language),
                fill=COLOR_TEXT, font=FONT_UI
            )
            rows.append((language, hover_item, text_item))

        active = {"index": -1}

        def set_active(index):
            if active["index"] == index:
                return
            for i, (_language, hover_item, text_item) in enumerate(rows):
                highlighted = i == index
                if hover_item is not None:
                    canvas.itemconfigure(
                        hover_item, state="normal" if highlighted else "hidden"
                    )
                canvas.itemconfigure(
                    text_item, fill=COLOR_BG if highlighted else COLOR_TEXT
                )
            active["index"] = index

        def pointer_position(event):
            return (
                event.x_root - popup.winfo_rootx(),
                event.y_root - popup.winfo_rooty()
            )

        def on_motion(event):
            x, y = pointer_position(event)
            if 0 <= x <= width and 0 <= y <= height:
                index = (y - pad) // row_height
                set_active(index if index in (0, 1) else -1)
            else:
                set_active(-1)

        def on_click(event):
            x, y = pointer_position(event)
            if not (0 <= x <= width and 0 <= y <= height):
                close_menu()
                return
            index = (y - pad) // row_height
            if index in (0, 1):
                choose(rows[index][0])
            else:
                close_menu()

        popup.bind("<Motion>", on_motion)
        popup.bind("<ButtonPress-1>", on_click)
        popup.bind("<Enter>", lambda _e: cancel_close())
        popup.bind("<Leave>", lambda _e: schedule_close())

        popup.update_idletasks()
        # Align the dropdown flag column (x = 12) with the flag on the button
        # (x = 11) so both share the same left edge.
        popup_x = button.winfo_rootx() - 1
        popup_y = button.winfo_rooty() + button.winfo_height() + 2
        popup.geometry("+{}+{}".format(popup_x, popup_y))
        reveal_when_painted(popup)
        popup.lift()

    def refresh_button():
        try:
            if not button.winfo_exists():
                return
        except tk.TclError:
            return
        button.itemconfigure(icon_item, image=_make_flag_image(get_language()))

    def on_enter(_event):
        state["hovered"] = True
        if not state["pressed"]:
            show_hover()
        show_menu()

    def on_leave(_event):
        state["hovered"] = False
        state["pressed"] = False
        show_normal()
        schedule_close()

    def on_press(_event):
        state["pressed"] = True
        show_pressed()

    def on_release(_event):
        state["pressed"] = False
        if state["hovered"]:
            show_hover()
        else:
            show_normal()

    register_i18n_refresh(refresh_button)
    button.bind("<Enter>", on_enter)
    button.bind("<Leave>", on_leave)
    button.bind("<ButtonPress-1>", on_press)
    button.bind("<ButtonRelease-1>", on_release)
    button.pack(side="right", fill="y")
    return button


_MENU_IMAGES: dict[str, object] = {}


def _menu_button_images():
    """Return cached three-state images for the hamburger menu button."""
    if _MENU_IMAGES:
        return _MENU_IMAGES if Image is not None else None
    if Image is None:
        return None
    _MENU_IMAGES.update({
        "normal": _make_title_button_image("menu", None, COLOR_GOLD),
        "hover": _make_title_button_image("menu", COLOR_GOLD, COLOR_BG),
        "pressed": _make_title_button_image("menu", COLOR_GOLD_PRESSED, COLOR_BG),
    })
    return _MENU_IMAGES


def _add_menu_button(bar, window, save_var):
    """Hamburger button whose hover menu toggles ini persistence."""
    images = _menu_button_images()

    if images is None:
        button = tk.Button(
            bar, text="\u2261", command=None,
            bg=COLOR_PANEL, fg=COLOR_GOLD,
            activebackground=COLOR_GOLD, activeforeground=COLOR_BG,
            bd=0, relief="flat", width=3, cursor="hand2", font=FONT_UI
        )

        def show_normal():
            button.configure(bg=COLOR_PANEL, fg=COLOR_GOLD)

        def show_hover():
            button.configure(bg=COLOR_GOLD, fg=COLOR_BG)
    else:
        button = tk.Canvas(
            bar, width=46, height=35,
            bg=COLOR_PANEL, highlightthickness=0, bd=0, cursor="hand2"
        )
        image_item = button.create_image(0, 0, image=images["normal"], anchor="nw")

        def show_normal():
            button.itemconfigure(image_item, image=images["normal"])

        def show_hover():
            button.itemconfigure(image_item, image=images["hover"])

    state = {"popup": None, "hovered": False, "close_after": None,
             "canvas": None, "text_item": None}

    def cancel_close():
        after_id = state["close_after"]
        if after_id is not None:
            try:
                button.after_cancel(after_id)
            except tk.TclError:
                pass
            state["close_after"] = None

    def close_menu(_event=None):
        cancel_close()
        popup = state["popup"]
        state["popup"] = None
        state["canvas"] = None
        state["text_item"] = None
        if popup is not None and popup.winfo_exists():
            try:
                if popup.grab_current() == popup:
                    popup.grab_release()
            except tk.TclError:
                pass
            popup.destroy()
        state["hovered"] = False
        show_normal()

    _MENU_CLOSE_HANDLERS["settings"] = close_menu

    def schedule_close():
        cancel_close()
        state["close_after"] = button.after(220, close_menu)

    def redraw_check(canvas, box_item, tick_items, text_item, highlighted):
        canvas.itemconfigure(box_item, outline=COLOR_BG if highlighted else COLOR_GOLD)
        for item in tick_items:
            canvas.itemconfigure(item, fill=COLOR_BG if highlighted else COLOR_GOLD)
        canvas.itemconfigure(text_item, fill=COLOR_BG if highlighted else COLOR_TEXT)

    def toggle():
        save_var.set(not save_var.get())
        popup = state["popup"]
        if popup is not None and popup.winfo_exists():
            popup.event_generate("<<RefreshCheck>>")

    def show_menu(_event=None):
        close_other_title_menus("settings")
        if state["popup"] is not None and state["popup"].winfo_exists():
            cancel_close()
            return

        popup = tk.Toplevel(window)
        state["popup"] = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)

        width = 140
        row_height = 40
        pad = 6
        height = pad * 2 + row_height

        canvas = tk.Canvas(
            popup, width=width, height=height,
            bg=COLOR_PANEL, highlightthickness=0, bd=0
        )
        canvas.pack()

        bg_image = _make_lang_popup_image(
            width, height, COLOR_PANEL, COLOR_GOLD, 6, 1
        )
        if bg_image is not None:
            canvas.create_image(0, 0, image=bg_image, anchor="nw")

        hover_image = _make_lang_popup_image(
            width - 12, row_height - 4, COLOR_GOLD, None, 4, 0
        )
        hover_item = None
        if hover_image is not None:
            hover_item = canvas.create_image(
                6, pad + 2, image=hover_image, anchor="nw", state="hidden"
            )

        top = pad
        centre = top + row_height // 2
        box = 16
        box_item = canvas.create_rectangle(
            12, centre - box // 2, 12 + box, centre + box // 2,
            outline=COLOR_GOLD, width=1
        )
        tick_items = (
            canvas.create_line(
                16, centre, 19, centre + 4,
                fill=COLOR_GOLD, width=2, state="hidden"
            ),
            canvas.create_line(
                19, centre + 4, 25, centre - 4,
                fill=COLOR_GOLD, width=2, state="hidden"
            ),
        )
        state["canvas"] = canvas
        text_item = canvas.create_text(
            40, centre, anchor="w", text=t(Text.MENU_SAVE_CONFIG),
            fill=COLOR_TEXT, font=FONT_UI
        )
        state["text_item"] = text_item

        def apply_check():
            checked = bool(save_var.get())
            for item in tick_items:
                canvas.itemconfigure(item, state="normal" if checked else "hidden")
            highlighted = canvas.itemcget(hover_item, "state") == "normal" \
                if hover_item is not None else False
            redraw_check(canvas, box_item, tick_items, text_item, highlighted)

        apply_check()
        popup.bind("<<RefreshCheck>>", lambda _e: apply_check())

        def set_highlight(on):
            if hover_item is not None:
                canvas.itemconfigure(hover_item, state="normal" if on else "hidden")
            redraw_check(canvas, box_item, tick_items, text_item, on)

        popup.bind("<Enter>", lambda _e: (cancel_close(), set_highlight(True)))
        popup.bind("<Leave>", lambda _e: (set_highlight(False), schedule_close()))
        popup.bind("<ButtonPress-1>", lambda _e: (toggle(), set_highlight(True)))

        popup.update_idletasks()
        popup_x = button.winfo_rootx() - 1
        popup_y = button.winfo_rooty() + button.winfo_height() + 2
        popup.geometry("+{}+{}".format(popup_x, popup_y))
        reveal_when_painted(popup)
        popup.lift()

    def refresh_text():
        canvas = state["canvas"]
        text_item = state["text_item"]
        if canvas is None or text_item is None:
            return
        try:
            if canvas.winfo_exists():
                canvas.itemconfigure(text_item, text=t(Text.MENU_SAVE_CONFIG))
        except tk.TclError:
            pass

    register_i18n_refresh(refresh_text)

    def on_enter(_event):
        state["hovered"] = True
        show_hover()
        show_menu()

    def on_leave(_event):
        state["hovered"] = False
        show_normal()
        schedule_close()

    button.bind("<Enter>", on_enter)
    button.bind("<Leave>", on_leave)
    button.pack(side="right", fill="y")
    return button


def _make_title_button_image(kind, bg, fg, width=46, height=35):
    """Render a title-bar glyph with soft, rounded strokes."""
    if Image is None:
        return None

    scale = 3
    image = Image.new(
        "RGBA", (width * scale, height * scale), (0, 0, 0, 0)
    )
    draw = ImageDraw.Draw(image)

    if bg is not None:
        draw.rectangle(
            (0, 0, width * scale - 1, height * scale - 1), fill=bg
        )

    cx = width * scale // 2
    cy = height * scale // 2
    r = 5 * scale
    stroke = 2 * scale

    if kind == "menu":
        # Three equal-length strokes with soft, rounded ends.
        half = 7 * scale
        gap = 5 * scale
        for dy in (-gap, 0, gap):
            draw.rounded_rectangle(
                (cx - half, cy + dy - stroke // 2,
                 cx + half, cy + dy + stroke // 2),
                radius=stroke // 2, fill=fg
            )
    elif kind == "min":
        # A filled rounded rectangle gives clean rounded ends without the
        # tiny dots that separately drawn end caps leave after downscaling.
        draw.rounded_rectangle(
            (cx - r, cy - stroke // 2, cx + r, cy + stroke // 2),
            radius=stroke // 2, fill=fg
        )
    elif kind == "max":
        draw.rounded_rectangle(
            (cx - r, cy - r, cx + r, cy + r),
            radius=2 * scale, outline=fg, width=stroke
        )
    elif kind == "restore":
        offset = 2 * scale
        draw.rounded_rectangle(
            (cx - r - offset, cy - r - offset,
             cx + r - offset, cy + r - offset),
            radius=2 * scale, outline=fg, width=stroke
        )
        draw.rounded_rectangle(
            (cx - r + offset, cy - r + offset,
             cx + r + offset, cy + r + offset),
            radius=2 * scale, outline=fg, width=stroke
        )
    elif kind == "close":
        d = r * 7 // 10
        draw.line((cx - d, cy - d, cx + d, cy + d), fill=fg, width=stroke)
        draw.line((cx + d, cy - d, cx - d, cy + d), fill=fg, width=stroke)

    image = image.resize((width, height), Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(image)


def _begin_system_move(window, hit_test: int, event=None):
    """Hand dragging/resizing to Windows' native modal move/size loop.

    We POST WM_NCLBUTTONDOWN (rather than SendMessage) so Windows runs its
    built-in move/size loop without blocking inside a ctypes call. A blocking
    SendMessage enters that loop with the GIL released and can crash the Tk
    main thread. Native move/size is smooth and repaints only the moved edge,
    unlike Tk's per-motion geometry() updates which repaint the whole window.
    """
    hwnd = _windows_window_handle(window)
    if hwnd is None:
        return
    try:
        user32 = ctypes.windll.user32
        user32.ReleaseCapture()
        user32.PostMessageW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_size_t
        ]
        user32.PostMessageW.restype = ctypes.c_bool
        if event is not None:
            lparam = ((event.y_root & 0xFFFF) << 16) | (event.x_root & 0xFFFF)
        else:
            lparam = 0
        user32.PostMessageW(hwnd, 0x00A1, hit_test, lparam)  # WM_NCLBUTTONDOWN
    except Exception:
        pass


def _minimize_window(window):
    """Minimize through Tk so Win32 callbacks stay on the Tk thread."""
    try:
        window.iconify()
        return
    except tk.TclError:
        pass
    hwnd = _windows_window_handle(window)
    if hwnd is not None:
        try:
            ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        except Exception:
            pass


def _apply_rounded_corners(window):
    """Use the Windows 11 DWM rounded-corner preference for the window."""
    hwnd = _windows_window_handle(window)
    if hwnd is None:
        return

    try:
        user32 = ctypes.windll.user32
        user32.IsZoomed.argtypes = [ctypes.c_void_p]
        user32.IsZoomed.restype = ctypes.c_bool
        # Ask Windows directly so native maximize/restore (button, double
        # click, or Aero Snap drag) always keeps the corner state in sync.
        rounded = not bool(user32.IsZoomed(hwnd))
        preference = ctypes.c_int(2 if rounded else 1)
        # DWMWA_WINDOW_CORNER_PREFERENCE: 1 = don't round, 2 = round.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(preference), 4
        )
    except Exception:
        pass


def _place_window_centered(window, parent=None, refresh=True):
    """Place a window at the center of its parent, or of the screen.

    ``refresh`` runs the geometry manager first so the size is known during
    construction. The after_idle re-center passes False: forcing an idle
    flush there can lay the content out at its natural (larger) height before
    Tk applies the requested geometry, visibly shrinking the archive list.
    """
    if refresh:
        window.update_idletasks()

    width = window.winfo_width()
    height = window.winfo_height()
    if width <= 1 or height <= 1:
        width = window.winfo_reqwidth()
        height = window.winfo_reqheight()

    if parent is not None:
        try:
            if parent.winfo_exists():
                base_x = parent.winfo_rootx()
                base_y = parent.winfo_rooty()
                base_w = parent.winfo_width()
                base_h = parent.winfo_height()
            else:
                parent = None
        except tk.TclError:
            parent = None

    if parent is None:
        base_x = 0
        base_y = 0
        base_w = window.winfo_screenwidth()
        base_h = window.winfo_screenheight()

    x = base_x + (base_w - width) // 2
    y = base_y + (base_h - height) // 2

    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight()
    x = max(0, min(x, max(0, screen_w - width)))
    y = max(0, min(y, max(0, screen_h - height)))

    window.geometry(f"+{x}+{y}")


def center_window(window, parent=None):
    """Center ``window`` now and again once Tk has finished mapping it.

    Borderless Toplevels can report a 1x1 size during construction. The idle
    pass makes sure the final position uses the real size.
    """

    _place_window_centered(window, parent)

    def re_center():
        try:
            if window.winfo_exists():
                # Only reposition. Do not flush geometry here: that races with
                # Tk applying the requested size and makes the list area grow
                # then shrink at startup.
                _place_window_centered(window, parent, refresh=False)
        except tk.TclError:
            pass

    window.after_idle(re_center)


def _disable_window_transitions(window):
    """Disable the DWM restore animation that replays a stale window bitmap."""
    hwnd = _windows_window_handle(window)
    if hwnd is None:
        return
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint
        ]
        value = ctypes.c_int(1)  # DWMWA_TRANSITIONS_FORCEDISABLED
        dwm.DwmSetWindowAttribute(
            hwnd, 3, ctypes.byref(value), ctypes.sizeof(value)
        )
    except Exception:
        pass


def paint_then_reveal(window):
    """Finish every pending widget paint while hidden, then show at once."""
    window.update()
    try:
        window.attributes("-alpha", 1.0)
    except tk.TclError:
        pass


def reveal_when_painted(window):
    """Map ``window`` only after all of its widgets are painted.

    Windows draws a default frame at map time. Keeping the window fully
    transparent until the first complete paint lets dialogs and menus appear
    as one finished surface instead of flashing and painting control by
    control.
    """
    try:
        window.attributes("-alpha", 0.0)
    except tk.TclError:
        pass
    window.deiconify()
    paint_then_reveal(window)


def apply_custom_titlebar(
    window,
    title: str,
    resizable: bool = False,
    min_size: tuple[int, int] | None = None,
    close_command=None,
    title_key=None,
    title_kwargs=None,
    show_language_button: bool = False,
    show_menu_button: bool = False,
    menu_save_var=None
):
    """Replace the native title bar with a dark/gold Art Deco one."""

    _set_app_user_model_id()

    # Keep a normal top-level window (stable taskbar icon) and strip the
    # native chrome through Win32 instead of using overrideredirect().
    # Tk may rewrite the style while mapping, so re-apply on every <Map>.
    _strip_native_chrome(window)
    _disable_window_transitions(window)

    def on_map(event=None):
        # Child widgets also deliver <Map> through the toplevel bindtag; only
        # the window's own map needs this treatment.
        if event is not None and getattr(event, "widget", window) != window:
            return
        _strip_native_chrome(window)
        _disable_window_transitions(window)
        _limit_maximize_to_workarea(window)
        _set_window_icon(window)
        _apply_rounded_corners(window)
        # The first map is handled by reveal_when_painted(); changing alpha
        # here would re-introduce the startup flash. Only a real taskbar
        # restore, flagged by on_unmap, needs the delayed reveal.
        if getattr(window, "_restore_pending", False):
            window._restore_pending = False

            window.after(10, lambda: paint_then_reveal(window))

    def on_unmap(event=None):
        if event is not None and getattr(event, "widget", window) != window:
            return
        # Going transparent before the system snapshots the window prevents
        # a white/native-caption frame being replayed on taskbar restore.
        window._restore_pending = True
        try:
            window.attributes("-alpha", 0.0)
        except tk.TclError:
            pass

    window.bind("<Map>", on_map, add="+")
    window.bind("<Unmap>", on_unmap, add="+")
    window.bind(
        "<Configure>",
        lambda event: _apply_rounded_corners(window),
        add="+"
    )
    window.after(0, lambda: (
        _strip_native_chrome(window),
        _set_window_icon(window),
        _apply_rounded_corners(window)
    ))

    bar = tk.Frame(
        window,
        bg=COLOR_PANEL,
        height=36
    )

    bar.pack(
        fill="x",
        side="top"
    )

    bar.pack_propagate(False)

    tk.Frame(
        bar,
        bg=COLOR_GOLD,
        height=1
    ).pack(
        fill="x",
        side="bottom"
    )

    title_kwargs = title_kwargs or {}

    def title_text():
        return t(title_key, **title_kwargs) if title_key is not None else title

    label = tk.Label(
        bar,
        text=title_text(),
        bg=COLOR_PANEL,
        fg=COLOR_GOLD_LIGHT,
        font=FONT_HEADER,
        anchor="w",
        padx=12
    )

    label.pack(
        side="left",
        fill="both",
        expand=True
    )

    if title_key is not None:
        def refresh_title():
            try:
                if not window.winfo_exists():
                    return
            except tk.TclError:
                return
            value = title_text()
            label.configure(text=value)
            window.title(value)
        register_i18n_refresh(refresh_title)

    def make_title_button(text, command):
        """Title bar button with soft glyphs and a wide hover area."""

        glyph = {"−": "min", "□": "max", "×": "close"}.get(text, "close")
        images = None
        if Image is not None:
            images = {
                "normal": _make_title_button_image(glyph, None, COLOR_GOLD),
                "hover": _make_title_button_image(glyph, COLOR_GOLD, COLOR_BG),
                "pressed": _make_title_button_image(
                    glyph, COLOR_GOLD_PRESSED, COLOR_BG
                )
            }

        state = {"hovered": False, "pressed": False}

        if images is None:
            # Fallback when PIL is unavailable: keep the original text button.
            button = tk.Button(
                bar,
                text=text,
                command=command,
                bg=COLOR_PANEL,
                fg=COLOR_GOLD,
                activebackground=COLOR_PANEL,
                activeforeground=COLOR_BG,
                bd=0,
                relief="flat",
                width=3,
                cursor="hand2",
                font=FONT_UI
            )

            def apply_colors(bg, fg):
                button.configure(
                    bg=bg,
                    fg=fg,
                    activebackground=bg,
                    activeforeground=fg
                )

            def show_normal():
                apply_colors(COLOR_PANEL, COLOR_GOLD)

            def show_hover():
                apply_colors(COLOR_GOLD, COLOR_BG)

            def show_pressed():
                apply_colors(COLOR_GOLD_PRESSED, COLOR_BG)
        else:
            button = tk.Canvas(
                bar,
                width=46,
                height=35,
                bg=COLOR_PANEL,
                highlightthickness=0,
                bd=0,
                cursor="hand2"
            )
            item = button.create_image(
                0, 0, image=images["normal"], anchor="nw"
            )

            def show_normal():
                button.itemconfigure(item, image=images["normal"])

            def show_hover():
                button.itemconfigure(item, image=images["hover"])

            def show_pressed():
                button.itemconfigure(item, image=images["pressed"])

        def on_enter(_event):
            state["hovered"] = True
            if not state["pressed"]:
                show_hover()

        def on_leave(_event):
            state["hovered"] = False
            state["pressed"] = False
            show_normal()

        def on_press(_event):
            state["pressed"] = True
            show_pressed()

        def on_release(_event):
            if not button.winfo_exists():
                return
            was_pressed = state["pressed"]
            state["pressed"] = False
            if state["hovered"]:
                show_hover()
            else:
                show_normal()
            if was_pressed and images is not None:
                command()

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        button.bind("<ButtonPress-1>", on_press)
        button.bind("<ButtonRelease-1>", on_release)

        return button

    def close():
        if close_command is not None:
            close_command()
        else:
            window.destroy()

    make_title_button("×", close).pack(
        side="right",
        fill="y"
    )

    def toggle_maximize():
        hwnd = _windows_window_handle(window)
        if hwnd is not None:
            try:
                user32 = ctypes.windll.user32
                user32.IsZoomed.argtypes = [ctypes.c_void_p]
                user32.IsZoomed.restype = ctypes.c_bool
                user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
                user32.ShowWindow.restype = ctypes.c_bool
                if user32.IsZoomed(hwnd):
                    user32.ShowWindow(hwnd, 9)   # SW_RESTORE
                else:
                    user32.ShowWindow(hwnd, 3)   # SW_MAXIMIZE
                return
            except Exception:
                pass
        # Non-Windows fallback: toggle geometry directly.
        if getattr(window, "_custom_maximized", False):
            window.geometry(window._custom_normal_geometry)
            window._custom_maximized = False
        else:
            window._custom_normal_geometry = window.geometry()
            window.geometry(
                f"{window.winfo_screenwidth()}x"
                f"{window.winfo_screenheight()}+0+0"
            )
            window._custom_maximized = True

    if resizable:

        make_title_button("□", toggle_maximize).pack(
            side="right",
            fill="y"
        )

        bar.bind(
            "<Double-Button-1>",
            lambda event: toggle_maximize()
        )

        label.bind(
            "<Double-Button-1>",
            lambda event: toggle_maximize()
        )

    make_title_button("−", lambda: _minimize_window(window)).pack(
        side="right",
        fill="y"
    )

    if show_menu_button:
        _add_menu_button(bar, window, menu_save_var)

    if show_language_button:
        _add_language_button(bar, window)

    def start_move(event):
        if event.num != 1:
            return
        _begin_system_move(window, 2, event)  # HTCAPTION
        return "break"

    for widget in (bar, label):
        widget.bind("<ButtonPress-1>", start_move)

    if resizable:

        grip = tk.Frame(
            window,
            bg=COLOR_GOLD,
            width=14,
            height=14,
            cursor="sizing"
        )

        grip.place(
            relx=1.0,
            rely=1.0,
            anchor="se"
        )

        def start_resize(event):
            if event.num != 1:
                return
            _begin_system_move(window, 17, event)  # HTBOTTOMRIGHT
            return "break"

        grip.bind("<ButtonPress-1>", start_resize)

    return bar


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
        # Hide until the themed layout and final geometry are ready, otherwise
        # Tk briefly maps a native-titled window at the default screen corner.
        self.withdraw()

        self.password: str | None = None
        self.cancelled = True

        self.title(t(Text.PASSWORD_TITLE))
        self.configure(bg=COLOR_PANEL)
        self.resizable(False, False)
        self.transient(parent)

        apply_custom_titlebar(
            self,
            t(Text.PASSWORD_TITLE),
            close_command=self.on_cancel
        )

        container = ttk.Frame(self, padding=18)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=t(Text.PASSWORD_PROMPT, archive=archive_name),
            justify="left",
            wraplength=420
        ).pack(fill="x")

        if error:
            ttk.Label(
                container,
            text=error,
            foreground=COLOR_DANGER
            ).pack(anchor="w", pady=(10, 0))

        password_field = RoundedWidget(
            container,
            lambda canvas: ttk.Entry(
                canvas,
                width=48,
                style="Compact.TEntry"
            )
        )
        self.password_entry = password_field.widget
        password_field.pack(fill="x", pady=(12, 0))

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(14, 0))

        # pack side="right": later widgets appear further left, so the
        # continue button stays at the far right.
        DecoButton(
            buttons,
            text=t(Text.BTN_CONTINUE),
            command=self.on_continue,
            primary=True
        ).pack(side="right")

        DecoButton(
            buttons,
            text=t(Text.BTN_CANCEL),
            command=self.on_cancel
        ).pack(side="right", padx=(0, 8))

        self.protocol("WM_DELETE_WINDOW", self.on_cancel)
        self.bind("<Escape>", lambda _event: self.on_cancel())
        self.bind("<Return>", lambda _event: self.on_continue())

        center_window(self, parent)
        reveal_when_painted(self)
        self.lift()
        self.focus_force()

        self.grab_set()
        keep_modal_visible(self)
        self.password_entry.focus_set()

        # The parent FocusIn binding is a best-effort extra; grab_set()
        # redirects focus to the dialog, so keep_modal_visible() above is the
        # reliable mechanism that restores the dialog after an app switch.
        parent.bind(
            "<FocusIn>", self._restore_on_parent_focus, add="+"
        )

    def on_continue(self):

        self.password = self.password_entry.get()
        self.cancelled = False
        self.destroy()

    def _restore_on_parent_focus(self, _event):
        if self.winfo_exists():
            self.lift()
            self.focus_force()
            try:
                self.password_entry.focus_set()
            except tk.TclError:
                pass

    def on_cancel(self):

        self.destroy()


class ConflictDialog(tk.Toplevel):

    def __init__(
        self,
        parent: tk.Tk,
        conflicts: list[Conflict]
    ):

        super().__init__(parent)
        # Avoid a native-titled window flashing at the default corner before
        # the Art Deco styling and centered geometry are applied.
        self.withdraw()

        self._parent = parent
        self.result = False

        self.title(t(Text.CONFLICT_TITLE))

        self.configure(bg=COLOR_PANEL)

        self.geometry("600x400")

        self.minsize(500, 300)

        self.resizable(True, True)

        self.transient(parent)

        self.grab_set()
        keep_modal_visible(self)

        apply_custom_titlebar(
            self,
            t(Text.CONFLICT_TITLE),
            resizable=True,
            min_size=(500, 300),
            close_command=self.on_cancel
        )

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
            text=t(Text.CONFLICT_INFO),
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

        text_field = RoundedWidget(
            frame,
            lambda canvas: tk.Text(
                canvas,
                wrap="word",
                height=10,
                bg=COLOR_FIELD,
                fg=COLOR_TEXT,
                insertbackground=COLOR_TEXT,
                selectbackground=COLOR_GOLD,
                selectforeground=COLOR_BG,
                highlightthickness=0,
                bd=0,
                relief="flat"
            )
        )
        text = text_field.widget

        scrollbar = DecoScrollbar(
            frame,
            command=text.yview
        )

        text.configure(
            yscrollcommand=scrollbar.set
        )

        text_field.pack(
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
                + t(Text.CONFLICT_REASON, reason=conflict.reason) + "\n\n"
            )

        text.configure(state="disabled")

        action_frame = ttk.Frame(container)
        action_frame.pack(fill="x", pady=(12, 0))

        def open_output():
            directory = Path(self._parent.output_var.get())
            self._parent.open_output_directory(directory)

        # Create the wider open-output button first and reuse its measured
        # width for the continue button, so both share one width in any
        # language. Pack continue first so it stays on the far right.
        open_output_btn = DecoButton(
            action_frame,
            text=t(Text.BTN_OPEN_OUTPUT),
            command=open_output,
            font_size=14,
            bold=True
        )
        button_width = open_output_btn.winfo_reqwidth()

        DecoButton(
            action_frame,
            text=t(Text.BTN_CONTINUE),
            command=self.on_continue,
            primary=True,
            font_size=14,
            bold=True,
            fixed_width=button_width
        ).pack(
            side="right"
        )

        open_output_btn.pack(
            side="right",
            padx=(0, 8)
        )

        self.protocol(
            "WM_DELETE_WINDOW",
            self.on_cancel
        )

        center_window(self, parent)
        reveal_when_painted(self)
        self.lift()
        self.focus_force()

        # keep_modal_visible() above restores this dialog after an app switch;
        # the FocusIn binding remains as a lightweight best-effort extra.
        parent.bind(
            "<FocusIn>", self._restore_on_parent_focus, add="+"
        )
        self.bind("<Escape>", lambda _event: self.on_cancel())

    def _restore_on_parent_focus(self, _event):
        if self.winfo_exists():
            self.lift()
            self.focus_force()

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
        # Hide the native Tk window until the custom titlebar and centered
        # geometry are ready to avoid a brief flash at the screen corner.
        self.withdraw()

        # Load optional saved preferences before any UI text is created so
        # the saved language and output directory apply to the first render.
        self._preferences = load_preferences()
        if self._preferences.language is not None:
            set_language(self._preferences.language)
        self.save_config_var = tk.BooleanVar(value=self._preferences.exists)

        self._setup_styles()

        apply_custom_titlebar(
            self,
            t(Text.APP_TITLE, version=APP_VERSION),
            resizable=True,
            min_size=(680, 560),
            close_command=self.on_close,
            title_key=Text.APP_TITLE,
            title_kwargs={"version": APP_VERSION},
            show_language_button=True,
            show_menu_button=True,
            menu_save_var=self.save_config_var
        )

        self.title(t(Text.APP_TITLE, version=APP_VERSION))

        self.geometry("760x640")

        self.minsize(680, 600)

        self.archive_paths = []

        initial_output = (
            self._preferences.output_dir
            if self._preferences.output_dir is not None
            else str(DEFAULT_OUTPUT_DIR)
        )
        self.output_var = tk.StringVar(value=initial_output)

        self.status_var = tk.StringVar(
            value=t(Text.STATUS_INITIAL)
        )

        self.message_queue = queue.Queue()

        self.installing = False

        self.build_ui()

        # Center the main window first; modal dialogs centered on it will then
        # also appear centered on screen instead of following the WM slot.
        center_window(self)
        # Paint everything before revealing, so the white frame Windows draws
        # at map time stays invisible.
        reveal_when_painted(self)

        # Windows passes files dropped onto the .exe icon as command-line
        # arguments. Seed the archive list from them so dragging archives
        # onto the executable behaves like dropping onto the window.
        if len(sys.argv) > 1:
            self.add_archive_paths(sys.argv[1:])

        self._queue_after_id = None

        self.protocol("WM_DELETE_WINDOW", self.on_close)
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
    # Configuration persistence
    # --------------------------------------------------------

    def on_close(self):
        """Persist preferences when opted in, otherwise drop a stale ini."""
        path = get_config_path()
        if self.save_config_var.get():
            try:
                save_preferences(get_language(), self.output_var.get())
            except Exception as exc:
                self.show_config_error(
                    t(Text.CONFIG_SAVE_FAIL_TITLE),
                    t(Text.CONFIG_SAVE_FAIL_MSG, path=str(path), error=str(exc))
                )
        else:
            try:
                delete_preferences()
            except Exception as exc:
                self.show_config_error(
                    t(Text.CONFIG_DELETE_FAIL_TITLE),
                    t(Text.CONFIG_DELETE_FAIL_MSG, path=str(path), error=str(exc))
                )
        self.destroy()

    def show_config_error(self, title, message):
        """Show an Art Deco dialog when a config file operation fails."""
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title(title)
        dialog.configure(bg=COLOR_PANEL)
        dialog.resizable(False, False)
        dialog.transient(self)

        apply_custom_titlebar(
            dialog,
            title
        )

        container = ttk.Frame(dialog, padding=20)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=message,
            wraplength=420,
            justify="left"
        ).pack(fill="x")

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(16, 0))
        DecoButton(
            buttons,
            text=t(Text.BTN_OK),
            command=dialog.destroy,
            primary=True
        ).pack(side="right")

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        center_window(dialog, self)
        reveal_when_painted(dialog)
        dialog.lift()
        dialog.grab_set()
        keep_modal_visible(dialog)
        dialog.focus_set()
        self.wait_window(dialog)

    # --------------------------------------------------------
    # Art Deco theme
    # --------------------------------------------------------

    def _setup_styles(self):
        """Apply a dark, brass-trimmed Civilization V style theme."""

        self.configure(bg=COLOR_BG)

        self.style = ttk.Style(self)

        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self.style.configure(
            ".",
            font=FONT_UI,
            foreground=COLOR_TEXT,
            background=COLOR_PANEL
        )

        self.style.configure(
            "TFrame",
            background=COLOR_PANEL
        )

        self.style.configure(
            "TLabel",
            background=COLOR_PANEL,
            foreground=COLOR_TEXT,
            font=FONT_UI
        )

        self.style.configure(
            "TButton",
            background=COLOR_PANEL,
            foreground=COLOR_TEXT,
            bordercolor=COLOR_GOLD,
            lightcolor=COLOR_GOLD,
            darkcolor=COLOR_GOLD,
            relief="flat",
            padding=(10, 5),
            font=FONT_UI
        )

        self.style.map(
            "TButton",
            background=[
                ("active", COLOR_GOLD),
                ("disabled", COLOR_FIELD)
            ],
            foreground=[
                ("active", COLOR_BG),
                ("disabled", COLOR_MUTED)
            ]
        )

        self.style.configure(
            "TEntry",
            fieldbackground=COLOR_FIELD,
            foreground=COLOR_TEXT,
            insertcolor=COLOR_TEXT,
            bordercolor=COLOR_FIELD,
            lightcolor=COLOR_FIELD,
            focuscolor=COLOR_FIELD,
            focusthickness=0,
            relief="flat",
            padding=5
        )

        # Keep the native focus ring in the theme palette as a fallback;
        # RoundedWidget normally hides it and highlights its own border.
        self.style.map(
            "TEntry",
            bordercolor=[("focus", COLOR_FIELD), ("!focus", COLOR_FIELD)],
            lightcolor=[("focus", COLOR_FIELD), ("!focus", COLOR_FIELD)]
        )

        # Shorter variant used by the output-directory field: same palette but
        # less vertical padding, so the framed entry itself takes less height.
        self.style.configure("Compact.TEntry", padding=(2, 0))

        # Slim, arrowless scrollbar in the same gold/dark palette as the
        # resize grip, instead of the bulky default Windows-looking one.
        self.style.layout(
            "Vertical.TScrollbar",
            [
                (
                    "Vertical.Scrollbar.trough",
                    {
                        "children": [
                            (
                                "Vertical.Scrollbar.thumb",
                                {"sticky": "nswe"}
                            )
                        ],
                        "sticky": "ns"
                    }
                )
            ]
        )
        self.style.configure(
            "Vertical.TScrollbar",
            background=COLOR_GOLD,
            troughcolor=COLOR_FIELD,
            bordercolor=COLOR_FIELD,
            lightcolor=COLOR_GOLD,
            darkcolor=COLOR_GOLD,
            arrowcolor=COLOR_GOLD,
            arrowsize=6,
            gripcount=0,
            relief="flat"
        )
        self.style.map(
            "Vertical.TScrollbar",
            background=[
                ("active", COLOR_GOLD_LIGHT),
                ("pressed", COLOR_GOLD_LIGHT)
            ]
        )

        self.style.configure(
            "Horizontal.TProgressbar",
            background=COLOR_GOLD,
            troughcolor=COLOR_FIELD,
            bordercolor=COLOR_GOLD,
            lightcolor=COLOR_GOLD_LIGHT,
            darkcolor=COLOR_GOLD,
            thickness=10
        )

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
            bg=COLOR_BG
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
                    image = Image.open(BACKGROUND_IMAGE).convert("RGB")
                    veil = Image.new("RGB", image.size, COLOR_BG)
                    self.background_source = Image.blend(
                        image, veil, 0.42
                    )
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
            bg=COLOR_BG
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

        for child in container.winfo_children():
            if isinstance(child, (DecoButton, RoundedWidget, RoundedProgress)):
                child._draw_backdrop()

    def _create_canvas_label(
        self,
        parent,
        text=None,
        text_key=None,
        textvariable=None,
        font=None,
        fill=None,
        shadow_fill=None,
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
            t(text_key)
            if text_key is not None
            else (
                text
                if text is not None
                else (textvariable.get() if textvariable else "")
            )
        )
        label_text = (
            label_text.replace("\r\n", " ")
            .replace("\n", " ")
            .replace("\r", " ")
        )

        label_font = font or FONT_UI

        label_shadow = (
            shadow_fill
            if shadow_fill is not None
            else (COLOR_BG if ENABLE_BACKGROUND_IMAGE else "#FFFFFF")
        )

        label_fill = (
            fill
            if fill is not None
            else (COLOR_TEXT if ENABLE_BACKGROUND_IMAGE else "#000000")
        )

        canvas.create_text(
            3,
            3,
            text=label_text,
            font=label_font,
            anchor="nw",
            fill=label_shadow,
            tags="label_shadow"
        )

        item = canvas.create_text(
            2,
            2,
            text=label_text,
            font=label_font,
            anchor="nw",
            fill=label_fill,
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

        if text_key is not None:
            def refresh_label():
                try:
                    if not canvas.winfo_exists():
                        return
                except tk.TclError:
                    return
                value = t(text_key).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
                canvas.itemconfigure("label_text", text=value)
                canvas.itemconfigure("label_shadow", text=value)
                resize_to_text()
            register_i18n_refresh(refresh_label)

        if textvariable is not None:

            def update_text(*_):
                value = (
                    textvariable.get()
                    .replace("\r\n", " ")
                    .replace("\n", " ")
                    .replace("\r", " ")
                )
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

        # Art Deco title band.
        self._create_canvas_label(
            main,
            text_key=Text.BAND_TITLE,
            font=FONT_TITLE,
            fill=COLOR_GOLD_LIGHT,
            shadow_fill=COLOR_BG,
            anchor="w",
            padx=14,
            pady=(14, 0)
        )

        self._create_canvas_label(
            main,
            text_key=Text.BAND_SUBTITLE,
            font=FONT_SUBTITLE,
            fill=COLOR_GOLD,
            shadow_fill=COLOR_BG,
            anchor="w",
            padx=14,
            pady=(2, 0)
        )

        tk.Frame(
            main,
            bg=COLOR_GOLD,
            height=2
        ).pack(
            fill="x",
            padx=14,
            pady=(8, 10)
        )

        # Archive list.
        self._create_canvas_label(
            main,
            text_key=Text.ARCHIVE_LIST_HEADER,
            font=FONT_HEADER,
            fill=COLOR_GOLD_LIGHT,
            shadow_fill=COLOR_BG,
            anchor="w",
            padx=14
        )

        list_frame = self._create_background_container(
            main,
            fill="both",
            expand=True,
            padx=14,
            pady=(6, 8)
        )

        archive_field = RoundedWidget(
            list_frame,
            lambda canvas: tk.Listbox(
                canvas,
                selectmode="extended",
                height=5,
                font=FONT_UI,
                bg=COLOR_FIELD,
                fg=COLOR_TEXT,
                selectbackground=COLOR_GOLD,
                selectforeground=COLOR_BG,
                highlightthickness=0,
                bd=0,
                relief="flat"
            )
        )
        self.archive_list = archive_field.widget

        scrollbar = DecoScrollbar(
            list_frame,
            command=self.archive_list.yview
        )

        self.archive_list.configure(
            yscrollcommand=scrollbar.set
        )

        # Register the whole window as the drop target (not just the list
        # box) so archives can be dropped anywhere on the UI. Tk virtual
        # events bubble, so a single binding on the toplevel handles drops
        # over every child widget exactly once.
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<Drop>>", self.on_archive_drop)

        archive_field.pack(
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

        DecoButton(
            buttons,
            text_key=Text.BTN_ADD_ARCHIVE,
            command=self.add_archives
        ).pack(side="left")

        DecoButton(
            buttons,
            text_key=Text.BTN_REMOVE_SELECTED,
            command=self.remove_selected
        ).pack(
            side="left",
            padx=8
        )

        DecoButton(
            buttons,
            text_key=Text.BTN_CLEAR_LIST,
            command=self.clear_archives
        ).pack(side="left")

        # Output directory.
        self._create_canvas_label(
            main,
            text_key=Text.OUTPUT_DIR_LABEL,
            font=FONT_HEADER,
            fill=COLOR_GOLD_LIGHT,
            shadow_fill=COLOR_BG,
            anchor="w",
            padx=14
        )

        output_frame = self._create_background_container(
            main,
            fill="x",
            padx=14,
            pady=(6, 12)
        )

        RoundedWidget(
            output_frame,
            lambda canvas: ttk.Entry(
                canvas,
                textvariable=self.output_var,
                style="Compact.TEntry"
            )
        ).pack(
            side="left",
            fill="x",
            expand=True
        )

        DecoButton(
            output_frame,
            text_key=Text.BTN_BROWSE,
            command=self.choose_output
        ).pack(
            side="left",
            padx=(8, 0)
        )

        DecoButton(
            output_frame,
            text_key=Text.BTN_CHECK,
            command=self.check_output_directory
        ).pack(
            side="left",
            padx=(8, 0)
        )

        # Progress.
        self.progress = RoundedProgress(
            main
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

        # Bottom action area. Pack it before the expanding log so it always
        # keeps its space, even when the window is close to its minimum size.
        bottom = self._create_background_container(
            main,
            side="bottom",
            fill="x",
            padx=14,
            pady=(0, 14)
        )

        self.install_button = DecoButton(
            bottom,
            text_key=Text.BTN_START_INSTALL,
            command=self.start_install,
            primary=True,
            font_size=14,
            bold=True,
            padx=28,
            pady=10
        )

        self.install_button.pack(
            side="right"
        )

        # Log area.
        log_field = RoundedWidget(
            main,
            lambda canvas: tk.Text(
                canvas,
                height=3,
                wrap="word",
                state="disabled",
                font=FONT_UI,
                bg=COLOR_FIELD,
                fg=COLOR_TEXT,
                insertbackground=COLOR_TEXT,
                selectbackground=COLOR_GOLD,
                selectforeground=COLOR_BG,
                highlightthickness=0,
                bd=0,
                relief="flat"
            )
        )
        self.log = log_field.widget

        log_field.pack(
            fill="both",
            expand=True,
            padx=14,
            pady=(8, 12)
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

                    self.log_message(
                        t(Text.LOG_WAIT_CONFIRM, count=len(conflicts))
                    )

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

                    self.progress.configure(value=100)

                    self.finish(
                        message[1],
                        message[2],
                        message[3] if len(message) > 3 else [],
                        message[4] if len(message) > 4 else [],
                        Path(message[5]) if len(message) > 5 else None,
                        list(message[6]) if len(message) > 6 else []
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
            title=t(Text.DIALOG_SELECT_ARCHIVES),
            filetypes=[
                (
                    t(Text.FILETYPE_ARCHIVES),
                    "*.zip *.7z *.rar"
                ),
                (t(Text.FILETYPE_ZIP), "*.zip"),
                (t(Text.FILETYPE_7Z), "*.7z"),
                (t(Text.FILETYPE_RAR), "*.rar"),
                (t(Text.FILETYPE_ALL), "*.*")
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
                t(Text.STATUS_ADDED, count=added)
            )
        elif filenames:
            self.status_var.set(
                t(Text.STATUS_NO_NEW)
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
            title=t(Text.DIALOG_SELECT_OUTPUT),
            initialdir=self.output_var.get(),
            mustexist=False
        )

        if directory:

            self.output_var.set(directory)

    def check_output_directory(self):

        output_path = self.output_var.get().strip()

        if not output_path or not Path(output_path).is_dir():

            self.show_completion_dialog(
                t(Text.TITLE_NOTICE),
                t(Text.MSG_SELECT_EXISTING_OUTPUT)
            )

            return

        output_dir = Path(output_path)
        duplicate_warnings, root_warnings = collect_output_directory_warnings(
            output_dir
        )

        if duplicate_warnings or root_warnings:
            message = t(Text.MSG_CHECK_FOUND)
        else:
            message = t(Text.MSG_CHECK_CLEAN)

        self.show_completion_dialog(
            t(Text.TITLE_OUTPUT_CHECK),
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
                t(Text.TITLE_NOTICE),
                t(Text.MSG_ADD_FIRST)
            )

            return

        output_path = self.output_var.get().strip()

        if not output_path:

            self.show_completion_dialog(
                t(Text.TITLE_NOTICE),
                t(Text.MSG_SELECT_OUTPUT_DIR)
            )

            return

        output = Path(output_path).expanduser()

        if not lib_available("send2trash"):

            self.show_completion_dialog(
                t(Text.TITLE_MISSING_DEP),
                t(Text.MSG_SEND2TRASH_MISSING, cmd="pip install Send2Trash")
            )

            return

        # Validate optional dependencies before starting.
        selected_archives = list(self.archive_paths)

        if any(p.suffix.lower() == ".7z" for p in selected_archives):
            if not lib_available("py7zr"):
                self.show_completion_dialog(
                    t(Text.TITLE_MISSING_DEP),
                    t(Text.MSG_7Z_MISSING, cmd="pip install py7zr")
                )
                return

        if any(p.suffix.lower() == ".rar" for p in selected_archives):
            if not lib_available("rarfile"):
                self.show_completion_dialog(
                    t(Text.TITLE_MISSING_DEP),
                    t(Text.MSG_RAR_MISSING, cmd="pip install rarfile")
                )
                return

        if output.exists() and not output.is_dir():

            self.show_completion_dialog(
                t(Text.TITLE_NOTICE),
                t(Text.MSG_OUTPUT_NOT_DIR)
            )

            return

        duplicate_warnings, root_warnings = collect_output_directory_warnings(
            output
        )

        if duplicate_warnings or root_warnings:

            self.show_completion_dialog(
                t(Text.TITLE_PRECHECK),
                t(Text.MSG_PRECHECK_RETRY),
                duplicate_warnings,
                root_warnings,
                output,
                retry_callback=self.start_install
            )

            return

        self.installing = True

        self.install_button.configure(
            state="disabled",
            text=t(Text.BTN_INSTALLING)
        )

        self.progress.configure(
            maximum=100,
            value=0
        )

        self.status_var.set(
            t(Text.STATUS_CHECKING)
        )

        self.log_message(
            t(Text.LOG_START)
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
                t(Text.TITLE_OPEN_FAILED),
                t(Text.MSG_OPEN_FAILED, exc=exc)
            )

    def resolve_mpdll_folder(self, folders: list[Path]) -> Path | None:
        """Pick the folder to open for the MPDLL 64-bit setting.

        Prefers the DLL subfolder inside the installed mod folder and
        falls back to the mod folder itself when that subfolder is
        missing.
        """
        for folder in reversed(folders):
            sub = folder / MPDLL_SETTINGS_SUBDIR
            if sub.is_dir():
                return sub
        return folders[-1] if folders else None

    def show_completion_dialog(
        self,
        title: str,
        message: str,
        version_warnings: list[tuple[str, str]] | None = None,
        root_warnings: list[str] | None = None,
        output_dir: Path | None = None,
        retry_callback: Callable[[], None] | None = None,
        mpdll_dirs: list[Path] | None = None
    ):

        dialog = tk.Toplevel(self)
        # Keep the window unmapped until styling and centering are complete so
        # it does not flash at the default screen corner.
        dialog.withdraw()
        dialog.title(title)
        dialog.configure(bg=COLOR_PANEL)
        dialog.resizable(False, False)
        dialog.transient(self)

        apply_custom_titlebar(
            dialog,
            title,
            close_command=dialog.destroy
        )

        container = ttk.Frame(dialog, padding=20)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=message,
            wraplength=460,
            justify="left"
        ).pack(fill="x")

        notices = list(version_warnings or [])

        if mpdll_dirs:
            notices.insert(0, ("mpdll", t(Text.NOTICE_MPDLL)))

        if root_warnings:
            notices.append((
                "layout_header",
                t(Text.NOTICE_ROOT_HEADER)
            ))
            notices.extend(("layout", warning) for warning in root_warnings)

        if notices:

            notice_frame = ttk.Frame(container)
            notice_frame.pack(fill="both", expand=True, pady=(12, 0))

            notice_field = RoundedWidget(
                notice_frame,
                lambda canvas: tk.Text(
                    canvas,
                    height=min(8, max(4, len(notices) + 1)),
                    width=58,
                    wrap="word",
                    bg=COLOR_FIELD,
                    fg=COLOR_TEXT,
                    selectbackground=COLOR_GOLD,
                    selectforeground=COLOR_BG,
                    borderwidth=0,
                    highlightthickness=0
                )
            )
            notice_text = notice_field.widget
            scrollbar = DecoScrollbar(
                notice_frame,
                command=notice_text.yview
            )
            notice_text.configure(yscrollcommand=scrollbar.set)

            notice_text.tag_configure("low", foreground=COLOR_GOLD_LIGHT)
            notice_text.tag_configure("high", foreground="#7FB3D5")
            notice_text.tag_configure("duplicate", foreground=COLOR_DANGER)
            notice_text.tag_configure("dependency", foreground=COLOR_GOLD)
            notice_text.tag_configure("info", foreground=COLOR_MUTED)
            notice_text.tag_configure(
                "mpdll",
                foreground=COLOR_GOLD_LIGHT,
                font=FONT_HEADER
            )
            notice_text.tag_configure(
                "layout_header",
                foreground=COLOR_GOLD,
                font=FONT_HEADER
            )
            notice_text.tag_configure("layout", foreground=COLOR_TEXT)

            for severity, notice in notices:
                tag = severity if severity in {
                    "low", "high", "duplicate", "dependency", "info",
                    "mpdll", "layout_header", "layout"
                } else "info"
                notice_text.insert("end", notice + "\n", tag)

            notice_text.configure(state="disabled")
            notice_field.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(16, 0))

        mpdll_folder = (
            self.resolve_mpdll_folder(mpdll_dirs) if mpdll_dirs else None
        )

        if mpdll_folder is not None:

            def open_mpdll_folder():
                self.open_output_directory(mpdll_folder)

            DecoButton(
                buttons,
                text=t(Text.BTN_OPEN_MPDLL_SETTING),
                command=open_mpdll_folder
            ).pack(side="left")

        if retry_callback is not None:

            directory = output_dir or Path(self.output_var.get())

            def retry():
                dialog.destroy()
                self.after_idle(retry_callback)

            def open_output():
                self.open_output_directory(directory)

            # pack side="right": later widgets appear further left, so this
            # opens-to-folder button sits to the left of the retry button.
            DecoButton(
                buttons,
                text=t(Text.BTN_RETRY),
                command=retry
            ).pack(side="right")

            DecoButton(
                buttons,
                text=t(Text.BTN_OPEN_OUTPUT),
                command=open_output
            ).pack(side="right", padx=(0, 8))

        elif root_warnings:

            directory = output_dir or Path(self.output_var.get())

            def open_output():
                dialog.destroy()
                self.open_output_directory(directory)

            DecoButton(
                buttons,
                text=t(Text.BTN_OPEN_OUTPUT),
                command=open_output
            ).pack(side="left")

            DecoButton(
                buttons,
                text=t(Text.BTN_IGNORE),
                command=dialog.destroy
            ).pack(side="right")

        else:

            DecoButton(
                buttons,
                text=t(Text.BTN_OK),
                command=dialog.destroy,
                primary=True
            ).pack(side="right")

            # Final/summary dialogs shown for a concrete output directory
            # get the same open-folder shortcut as the other dialogs.
            if output_dir is not None:

                def open_output():
                    dialog.destroy()
                    self.open_output_directory(output_dir)

                DecoButton(
                    buttons,
                    text=t(Text.BTN_OPEN_OUTPUT),
                    command=open_output
                ).pack(side="right", padx=(0, 8))

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        center_window(dialog, self)

        reveal_when_painted(dialog)
        dialog.lift()
        dialog.grab_set()
        keep_modal_visible(dialog)
        dialog.focus_set()
        self.wait_window(dialog)

    def finish(
        self,
        summary: str,
        failures: list[str],
        version_warnings: list[tuple[str, str]] | None = None,
        root_warnings: list[str] | None = None,
        output_dir: Path | None = None,
        mpdll_dirs: list[Path] | None = None
    ):

        self.installing = False

        self.install_button.configure(
            state="normal",
            text=t(Text.BTN_START_INSTALL)
        )

        self.status_var.set(summary)
        self.log_message(summary)

        if failures:

            self.log_message(
                t(Text.LOG_UNFINISHED)
            )

            for item in failures:
                self.log_message(item)

            self.show_completion_dialog(
                t(Text.SUMMARY_WITH_FAILURES),
                (
                    summary
                    + t(Text.SUMMARY_WITH_FAILURES_DETAIL, count=len(failures))
                ),
                version_warnings,
                root_warnings,
                output_dir,
                mpdll_dirs=mpdll_dirs
            )

        else:

            self.show_completion_dialog(
                t(Text.SUMMARY_DONE),
                summary,
                version_warnings,
                root_warnings,
                output_dir,
                mpdll_dirs=mpdll_dirs
            )


