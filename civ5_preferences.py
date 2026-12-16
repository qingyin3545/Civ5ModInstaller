# -*- coding: utf-8 -*-
"""
Optional ini persistence for the Civ5 Mod Archive Installer.

Only two values are stored: the active UI language and the output directory.
The file lives next to the running program (the script in source runs, the
executable in frozen/PyInstaller runs).
"""

import configparser
import sys
from dataclasses import dataclass
from pathlib import Path

from civ5_i18n import Language


CONFIG_FILENAME = "Civ5ModInstaller.ini"

_SECTION = "General"
_KEY_LANGUAGE = "language"
_KEY_OUTPUT_DIR = "output_dir"


@dataclass
class Preferences:
    """Loaded preferences. ``exists`` reflects whether a usable ini was found."""

    exists: bool = False
    language: Language | None = None
    output_dir: str | None = None


def get_config_path() -> Path:
    """Return the ini path beside the script or the frozen executable."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / CONFIG_FILENAME


def load_preferences() -> Preferences:
    """Read the ini file. Missing or broken files are treated as no config."""
    path = get_config_path()
    if not path.is_file():
        return Preferences()

    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open("r", encoding="utf-8") as handle:
            parser.read_file(handle)
    except (OSError, UnicodeError, configparser.Error):
        return Preferences()

    if not parser.has_section(_SECTION):
        return Preferences()

    result = Preferences(exists=True)
    raw_language = parser.get(_SECTION, _KEY_LANGUAGE, fallback="").strip().lower()
    if raw_language in ("zh", "en"):
        result.language = Language(raw_language)

    raw_output = parser.get(_SECTION, _KEY_OUTPUT_DIR, fallback="").strip()
    if raw_output:
        result.output_dir = raw_output

    return result


def delete_preferences() -> None:
    """Delete the ini file if present; raise OSError on failure."""
    path = get_config_path()
    if path.exists():
        path.unlink()


def save_preferences(language, output_dir: str) -> Path:
    """Write the ini file and return its path; raise OSError on failure."""
    path = get_config_path()
    language_value = getattr(language, "value", language)

    parser = configparser.ConfigParser(interpolation=None)
    parser[_SECTION] = {
        _KEY_LANGUAGE: str(language_value),
        _KEY_OUTPUT_DIR: str(output_dir),
    }
    with path.open("w", encoding="utf-8") as handle:
        parser.write(handle)
    return path
