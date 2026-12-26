# -*- coding: utf-8 -*-
"""
Configuration constants for the Civ5 Mod Archive Installer.
"""

from pathlib import Path


APP_VERSION = "v3.6"

# Default UI language: "zh" (Chinese) or "en" (English).
# The choice is not persisted; this value is used on every launch.
DEFAULT_LANGUAGE = "zh"

USER_HOME = Path.home()

CIV5_DIR = (
    USER_HOME
    / "Documents"
    / "My Games"
    / "Sid Meier's Civilization 5"
)

DEFAULT_OUTPUT_DIR = CIV5_DIR / "Mods"

ARCHIVE_SUFFIXES = {".zip", ".7z", ".rar"}

TEXT_SUFFIXES = {".txt", ".md"}

MAX_NESTING_DEPTH = 8

# AES-encrypted ZIP members store 99 in the compression-method field;
# the real compression method lives in the 0x9901 extra field.
ZIP_AES_COMPRESS_TYPE = 99

# MPDLL (64-bit game core DLL mod): a successful install shows a
# reminder about the 64-bit setting with a button that opens the
# installed DLL folder, e.g. MODS\(1) CIV5MPDLL (v 72)-xxxx\DLL.
# Only versions newer than 70 need the reminder.
MPDLL_MOD_ID = "a2969a0a-e4da-41cc-9e0b-19b29aa971d8"
MPDLL_REMIND_AFTER_VERSION = (70,)
MPDLL_SETTINGS_SUBDIR = "DLL"

# Hardcoded UI switch: set to False to disable the background image.
ENABLE_BACKGROUND_IMAGE = True

BACKGROUND_IMAGE = (
    Path(__file__).resolve().parent
    / "srcImg"
    / "SP_Atlas_2.png"
)

APP_ICON = (
    Path(__file__).resolve().parent
    / "srcImg"
    / "Icon.ico"
)

# ------------------------------------------------------------
# Art Deco / Civilization V inspired palette
# ------------------------------------------------------------

COLOR_BG = "#08131C"
COLOR_PANEL = "#122533"
COLOR_FIELD = "#0B1A26"
COLOR_GOLD = "#C9A24B"
COLOR_GOLD_LIGHT = "#E6CB8A"
COLOR_GOLD_PRESSED = "#F2DC9E"
COLOR_TEXT = "#F1E7D0"
COLOR_MUTED = "#A9BCC8"
COLOR_DANGER = "#D98B7A"

FONT_UI = ("Microsoft YaHei UI", 9)
FONT_HEADER = ("Microsoft YaHei UI", 10, "bold")
FONT_TITLE = ("Microsoft YaHei UI", 16, "bold")
FONT_SUBTITLE = ("Microsoft YaHei UI", 8)
