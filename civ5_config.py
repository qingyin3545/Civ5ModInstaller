# -*- coding: utf-8 -*-
"""
Configuration constants for the Civ5 Mod Archive Installer.
"""

from pathlib import Path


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

# Hardcoded UI switch: set to False to disable the background image.
ENABLE_BACKGROUND_IMAGE = False

BACKGROUND_IMAGE = (
    Path(__file__).resolve().parent
    / "backImg"
    / "SP_Atlas_2.png"
)
