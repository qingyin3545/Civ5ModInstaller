# -*- coding: utf-8 -*-
"""
Business logic for the Civ5 Mod Archive Installer.

This module has no Tkinter dependency. UI code talks to it through
plain function calls and callbacks.
"""

import lzma
import os
import re
import shutil
import sys
import tempfile
import threading
import zipfile
import xml.etree.ElementTree as ET

from pathlib import Path, PurePosixPath
from dataclasses import dataclass
from typing import Callable

# Optional archive libraries are loaded on first use, not at startup,
# to keep launch fast. Until then they are None; _ensure_libs() fills
# them in before any extraction / deletion / dependency check.
py7zr = None
pyzipper = None
rarfile = None
send2trash = None
_libs_loaded = False
_ByteProgressCallback = None

def _ensure_libs():
    global _libs_loaded, py7zr, pyzipper, rarfile, send2trash
    global _ByteProgressCallback
    if _libs_loaded:
        return
    _libs_loaded = True
    try:
        import py7zr as _m
        py7zr = _m
    except ImportError:
        pass
    try:
        import pyzipper as _m
        pyzipper = _m
    except ImportError:
        pass
    try:
        import rarfile as _m
        rarfile = _m
    except ImportError:
        pass
    if rarfile is not None:
        _configure_rarfile_tool()
    try:
        from send2trash import send2trash as _m
        send2trash = _m
    except ImportError:
        pass
    _ByteProgressCallback = _build_7z_callback_class()


def _rar_tool_candidates():
    """Yield possible locations of the bundled UnRAR.exe."""
    # Frozen onefile build: PyInstaller unpacks bundled files to _MEIPASS.
    base = getattr(sys, "_MEIPASS", None)
    if base:
        yield Path(base) / "UnRAR.exe"
    # Source tree / onedir build: bin/ next to this module or the exe.
    here = Path(__file__).resolve().parent
    yield here / "bin" / "UnRAR.exe"
    exe_dir = Path(sys.executable).resolve().parent
    yield exe_dir / "UnRAR.exe"
    yield exe_dir / "bin" / "UnRAR.exe"


def _configure_rarfile_tool():
    """Point rarfile at a working external RAR tool.

    rarfile cannot decompress RAR streams in pure Python; it shells out
    to unrar / 7z / bsdtar and only searches PATH. A machine without
    such a tool fails with "Cannot find working tool", so the app
    ships its own UnRAR.exe and falls back to any locally installed
    WinRAR / 7-Zip / bsdtar when the bundled copy is unavailable.
    """
    if rarfile is None:
        return
    try:
        if shutil.which("unrar") or shutil.which("unrar.exe"):
            return  # rarfile finds a tool on PATH by itself

        # 1) bundled UnRAR.exe (frozen _MEIPASS / source bin dir)
        for cand in _rar_tool_candidates():
            if cand.is_file():
                rarfile.UNRAR_TOOL = str(cand)
                return

        # 2) WinRAR in standard install dirs (any drive via registry)
        winrar_paths = []
        for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            root = os.environ.get(env)
            if root:
                winrar_paths.append(Path(root) / "WinRAR" / "UnRAR.exe")
        try:
            import winreg

            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(
                        hive,
                        r"SOFTWARE\Microsoft\Windows\CurrentVersion"
                        r"\App Paths\WinRAR.exe",
                    ) as key:
                        exe_path, _ = winreg.QueryValueEx(key, None)
                        if exe_path:
                            winrar_paths.append(
                                Path(exe_path).with_name("UnRAR.exe")
                            )
                except OSError:
                    pass
        except ImportError:
            pass  # not Windows
        for cand in winrar_paths:
            if cand.is_file():
                rarfile.UNRAR_TOOL = str(cand)
                return

        # 3) 7-Zip (rarfile's 7z backend)
        for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            root = os.environ.get(env)
            if root:
                cand = Path(root) / "7-Zip" / "7z.exe"
                if cand.is_file():
                    rarfile.SEVENZIP_TOOL = str(cand)
                    return

        # 4) Windows 10+ ships bsdtar as tar.exe
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        tar = Path(system_root) / "System32" / "tar.exe"
        if tar.is_file():
            rarfile.BSDTAR_TOOL = str(tar)
    except Exception:
        pass  # best effort; rarfile raises a clear error if no tool


def lib_available(name: str) -> bool:
    """Return whether an optional archive library is importable.

    The heavy libraries are loaded lazily; calling this triggers that
    one-time load so callers (e.g. the UI dependency check) see the
    real availability instead of the pre-load None placeholders.
    """
    _ensure_libs()
    return {
        "py7zr": py7zr,
        "pyzipper": pyzipper,
        "rarfile": rarfile,
        "send2trash": send2trash,
    }.get(name) is not None

from civ5_config import (
    ARCHIVE_SUFFIXES,
    TEXT_SUFFIXES,
    MAX_NESTING_DEPTH,
    ZIP_AES_COMPRESS_TYPE,
    MPDLL_MOD_ID,
    MPDLL_REMIND_AFTER_VERSION,
)

from civ5_mod_builder import Builder
from civ5_mod_builder.compiler import compile_civ5proj

from civ5_i18n import Text, t


class ModInstallError(Exception):
    pass


class ArchivePasswordCancelled(Exception):
    pass


@dataclass
class ModInfo:
    mod_id: str
    version: str
    name: str = ""


@dataclass
class PreparedMod:
    archive: Path
    folder_name: str
    source_dir: Path
    info: ModInfo
    generated: bool = False
    project_file: Path | None = None


@dataclass(frozen=True)
class ModDependency:
    mod_id: str
    name: str
    min_version: str
    max_version: str


@dataclass
class Conflict:
    path: Path
    reason: str


# ============================================================
# Archive utilities
# ============================================================

def is_archive(path: Path) -> bool:
    return path.suffix.lower() in ARCHIVE_SUFFIXES


def safe_member_path(root: Path, member_name: str) -> Path:
    """
    Prevent archive path traversal.
    """

    normalized = member_name.replace("\\", "/")
    pure = PurePosixPath(normalized)

    if pure.is_absolute():
        raise ModInstallError(
            t(Text.ERR_ABSOLUTE_PATH, name=member_name)
        )

    if any(part == ".." for part in pure.parts):
        raise ModInstallError(
            t(Text.ERR_UNSAFE_PATH, name=member_name)
        )

    target = (root / Path(*pure.parts)).resolve()

    try:
        target.relative_to(root.resolve())
    except ValueError:
        raise ModInstallError(
            t(Text.ERR_OUT_OF_BOUNDS, name=member_name)
        )

    return target


def is_password_error(
    exc: Exception,
    encrypted: bool,
    password_supplied: bool
) -> bool:

    _ensure_libs()
    if py7zr is not None:
        if isinstance(exc, py7zr.PasswordRequired):
            return True

        if isinstance(
            exc,
            (
                py7zr.exceptions.CrcError,
                py7zr.exceptions.DecompressionError
            )
        ):
            return encrypted

        # 7z 使用 AES 而没有 MAC：密码错误时，解密出的数据通常会在
        # LZMA 解码阶段表现为 LZMAError（例如 "Corrupt input data"），
        # 而不是 py7zr 自己的异常类型。
        if isinstance(exc, lzma.LZMAError):
            return encrypted and password_supplied

        if isinstance(exc, py7zr.Bad7zFile):
            return encrypted and password_supplied

        if isinstance(exc, TypeError):
            return (
                encrypted
                and password_supplied
                and "unknown field" in str(exc).casefold()
            )

    if rarfile is not None and isinstance(
        exc,
        (rarfile.PasswordRequired, rarfile.RarWrongPassword)
    ):
        return True

    return (
        encrypted
        and isinstance(exc, RuntimeError)
        and any(
            phrase in str(exc).casefold()
            for phrase in ("bad password", "wrong password", "password required")
        )
    )


def _build_7z_callback_class():
    """Create a py7zr extraction callback class when py7zr is available."""
    if py7zr is None:
        return None

    try:
        from py7zr.callbacks import ExtractCallback as _ExtractCallback
    except ImportError:
        return None

    class ByteProgressCallback(_ExtractCallback):

        def __init__(self, callback, total_bytes):
            self._callback = callback
            self._total = total_bytes
            self._done = 0

        def report_start_preparation(self):
            pass

        def report_start(self, processing_file_path, processing_bytes):
            pass

        def report_update(self, decompressed_bytes):
            self._done += int(decompressed_bytes)
            self._callback(self._done, self._total)

        def report_end(self, processing_file_path, wrote_bytes):
            pass

        def report_warning(self, message):
            pass

        def report_postprocess(self):
            pass

    return ByteProgressCallback


def extract_archive(
    archive: Path,
    destination: Path,
    password_provider: Callable[[Path, str | None], str | None] | None = None,
    progress_callback: Callable[[int, int], None] | None = None
):
    """
    Extract ZIP / 7Z / RAR.

    progress_callback(done_bytes, total_bytes) reports bytes actually
    written, so callers can show real byte-based progress.
    """

    _ensure_libs()
    suffix = archive.suffix.lower()
    password = None
    password_supplied = False
    encrypted = False

    def is_directory_member(item) -> bool:
        name = (
            getattr(item, "filename", None)
            or getattr(item, "name", None)
            or ""
        )
        check = getattr(item, "is_dir", None) or getattr(item, "isdir", None)
        return name.endswith("/") or bool(check and check())

    while True:

        done_bytes = 0

        if destination.exists():
            shutil.rmtree(destination)

        destination.mkdir(parents=True, exist_ok=True)

        try:

            if suffix == ".zip":

                with zipfile.ZipFile(archive, "r") as zf:

                    items = zf.infolist()

                    # AES-encrypted members cannot be read by the standard
                    # library zipfile; pyzipper is used for those archives.
                    uses_aes = any(
                        item.compress_type == ZIP_AES_COMPRESS_TYPE
                        for item in items
                    )

                    encrypted = encrypted or any(
                        item.flag_bits & 0x1 for item in items
                    )

                    for item in items:
                        safe_member_path(destination, item.filename)

                    if uses_aes and pyzipper is None:
                        raise ModInstallError(
                            t(Text.ERR_AES_PYZIPPER, cmd="pip install pyzipper")
                        )

                    if encrypted and not password_supplied:
                        if password_provider is None:
                            raise ModInstallError(
                                t(Text.ERR_PASSWORD_PROMPT, archive=archive.name)
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                    pwd = (
                        password.encode("utf-8")
                        if password_supplied else None
                    )

                    if uses_aes:
                        source = pyzipper.AESZipFile(archive, "r")
                        source_items = source.infolist()
                    else:
                        source = zf
                        source_items = items

                    total_bytes = sum(
                        item.file_size
                        for item in source_items
                        if not is_directory_member(item)
                    )

                    try:
                        for item in source_items:

                            if is_directory_member(item):
                                continue

                            target = destination / item.filename
                            target.parent.mkdir(parents=True, exist_ok=True)

                            with (
                                source.open(item, pwd=pwd) as member,
                                open(target, "wb") as output_file,
                            ):
                                while True:
                                    chunk = member.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    output_file.write(chunk)
                                    done_bytes += len(chunk)
                                    if progress_callback:
                                        progress_callback(
                                            done_bytes, total_bytes
                                        )
                    finally:
                        if source is not zf:
                            source.close()

            elif suffix == ".7z":

                if py7zr is None:
                    raise ModInstallError(
                        t(Text.ERR_PY7ZR_MISSING)
                    )

                with py7zr.SevenZipFile(
                    archive,
                    mode="r",
                    password=password if password_supplied else None
                ) as zf:

                    encrypted = encrypted or zf.needs_password()

                    if encrypted and not password_supplied:
                        if password_provider is None:
                            raise ModInstallError(
                                t(Text.ERR_PASSWORD_PROMPT, archive=archive.name)
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                    for name in zf.getnames():
                        safe_member_path(destination, name)

                    if progress_callback and _ByteProgressCallback:
                        try:
                            total_bytes = zf.archiveinfo().uncompressed
                        except Exception:
                            total_bytes = sum(
                                f.uncompressed for f in zf.list()
                            )
                        callback = _ByteProgressCallback(
                            progress_callback, total_bytes
                        )
                        try:
                            zf.extractall(
                                path=destination, callback=callback
                            )
                        except TypeError:
                            # Older py7zr releases have no callback kwarg.
                            zf.extractall(path=destination)
                    else:
                        zf.extractall(path=destination)

            elif suffix == ".rar":

                if rarfile is None:
                    raise ModInstallError(
                        t(Text.ERR_RARFILE_MISSING)
                    )

                with rarfile.RarFile(archive) as rf:

                    encrypted = encrypted or rf.needs_password()

                    if encrypted and not password_supplied:
                        if password_provider is None:
                            raise ModInstallError(
                                t(Text.ERR_PASSWORD_PROMPT, archive=archive.name)
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                    items = rf.infolist()

                    for item in items:
                        safe_member_path(destination, item.filename)

                    total_bytes = sum(
                        item.file_size
                        for item in items
                        if not is_directory_member(item)
                    )

                    pwd = password if password_supplied else None

                    for item in items:

                        if is_directory_member(item):
                            continue

                        target = destination / item.filename
                        target.parent.mkdir(parents=True, exist_ok=True)

                        with (
                            rf.open(item, pwd=pwd) as member,
                            open(target, "wb") as output_file,
                        ):
                            while True:
                                chunk = member.read(1024 * 1024)
                                if not chunk:
                                    break
                                output_file.write(chunk)
                                done_bytes += len(chunk)
                                if progress_callback:
                                    progress_callback(
                                        done_bytes, total_bytes
                                    )

            else:
                raise ModInstallError(
                    t(Text.ERR_UNSUPPORTED_FORMAT, suffix=suffix)
                )

            return

        except ArchivePasswordCancelled:
            raise

        except ModInstallError:
            raise

        except Exception as exc:

            _rar_cannot_exec = getattr(rarfile, "RarCannotExec", None)
            if (
                _rar_cannot_exec is not None
                and isinstance(exc, _rar_cannot_exec)
            ):
                raise ModInstallError(
                    t(Text.ERR_RAR_TOOL_MISSING)
                ) from exc

            if is_password_error(exc, encrypted, password_supplied):

                if password_provider is None:
                    raise ModInstallError(
                        t(Text.ERR_PASSWORD_PROMPT, archive=archive.name)
                    ) from exc

                encrypted = True
                password = password_provider(
                    archive,
                    t(Text.ERR_WRONG_PASSWORD) if password_supplied else None
                )

                if password is None:
                    raise ArchivePasswordCancelled()

                password_supplied = True
                continue

            raise ModInstallError(
                t(Text.ERR_EXTRACT_FAILED, archive=archive.name, exc=exc)
            ) from exc


# ============================================================
# Modinfo utilities
# ============================================================

def parse_modinfo(path: Path) -> ModInfo:
    """
    Parse:
    <Mod id="..." version="...">
    """

    try:
        root = ET.parse(path).getroot()

    except Exception as exc:
        raise ModInstallError(
            t(Text.ERR_PARSE_MODINFO, name=path.name, exc=exc)
        )

    mod_element = None

    if root.tag.split("}")[-1].lower() == "mod":
        mod_element = root

    else:

        for element in root.iter():

            if element.tag.split("}")[-1].lower() == "mod":
                mod_element = element
                break

    if mod_element is None:
        raise ModInstallError(
            t(Text.ERR_NO_MOD_NODE, name=path.name)
        )

    mod_id = mod_element.attrib.get("id", "").strip()

    version = mod_element.attrib.get("version", "").strip()

    if not mod_id or not version:
        raise ModInstallError(
            t(Text.ERR_MISSING_ID_VERSION, name=path.name)
        )

    return ModInfo(
        mod_id=mod_id,
        version=version
    )


def find_modinfos(root: Path) -> list[Path]:

    return sorted(
        (
            p for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() == ".modinfo"
        ),
        key=lambda p: (
            len(p.relative_to(root).parts),
            str(p).lower()
        )
    )


def find_civ5proj_files(root: Path) -> list[Path]:

    return sorted(
        (
            p for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() == ".civ5proj"
        ),
        key=lambda p: (
            len(p.relative_to(root).parts),
            str(p).lower()
        )
    )


# ============================================================
# Nested archive utilities
# ============================================================

def is_plain_text_file(path: Path) -> bool:
    """
    Check extensionless files to ensure they are text.
    """

    try:

        data = path.read_bytes()[:8192]

        if b"\x00" in data:
            return False

        data.decode("utf-8-sig")

        return True

    except (UnicodeDecodeError, OSError):
        return False


def is_allowed_text_file(path: Path) -> bool:

    suffix = path.suffix.lower()

    if suffix in TEXT_SUFFIXES:
        return True

    if suffix == "":
        return is_plain_text_file(path)

    return False


def inspect_archive_wrapper(
    root: Path
) -> tuple[bool, list[Path]]:
    """
    A nested archive wrapper is accepted only when its files
    consist entirely of archives and allowed text files.
    """

    archives = []

    for item in root.rglob("*"):

        if item.is_dir():
            continue

        if is_archive(item):

            archives.append(item)

        elif is_allowed_text_file(item):

            continue

        else:

            return False, []

    return bool(archives), archives


def locate_mods(
    extracted_root: Path,
    work_root: Path,
    depth: int = 0,
    password_provider: Callable[[Path, str | None], str | None] | None = None
) -> list[tuple[Path, ModInfo, bool, Path | None]]:
    """
    Find independent mod roots. A mod root may not contain another
    mod root, but sibling roots are returned together.

    Each tuple is (root, info, generated, project_file). ``generated`` is
    True for .civ5proj projects; ``project_file`` is kept so the mod can
    be built later, after the user confirms any conflicts.
    """

    if depth > MAX_NESTING_DEPTH:

        raise ModInstallError(
            t(Text.ERR_NESTING_DEPTH, depth=MAX_NESTING_DEPTH)
        )

    modinfos = find_modinfos(extracted_root)

    if modinfos:

        modinfo_by_root = {}

        for modinfo in modinfos:

            mod_root = modinfo.parent.resolve()
            modinfo_by_root.setdefault(mod_root, modinfo)

        roots = sorted(
            modinfo_by_root,
            key=lambda path: (
                len(path.relative_to(extracted_root.resolve()).parts),
                str(path).casefold()
            )
        )

        for index, mod_root in enumerate(roots):

            if any(
                mod_root in other_root.parents
                for other_root in roots[index + 1:]
            ):
                raise ModInstallError(
                    t(Text.ERR_NESTED_MOD)
                )

        return [
            (mod_root, parse_modinfo(modinfo_by_root[mod_root]), False, None)
            for mod_root in roots
        ]

    # No .modinfo: parse .civ5proj first. Building is deferred until the
    # user has confirmed any conflicts.
    projects = find_civ5proj_files(extracted_root)

    if projects:

        successes = []
        errors = []

        for project in projects:

            try:

                compiled = compile_civ5proj(
                    project.read_bytes(),
                    project_dir=None
                )

                info = ModInfo(
                    mod_id=compiled.mod_id,
                    version=compiled.mod_version,
                    name=compiled.mod_name
                )

                successes.append(
                    (project.parent.resolve(), info, True, project)
                )

            except Exception as exc:

                errors.append(
                    f"{project.name}: {exc}"
                )

        if successes:
            return successes

        detail = "\n".join(errors[:5])

        raise ModInstallError(
            t(Text.ERR_CIV5PROJ_PARSE) + (f"\n{detail}" if detail else "")
        )

    # No modinfo or project: check nested archive wrapper.
    is_wrapper, archives = inspect_archive_wrapper(extracted_root)

    if not is_wrapper:

        raise ModInstallError(
            t(Text.ERR_NO_MODINFO_PROJ)
        )

    successes = []
    errors = []

    for index, nested_archive in enumerate(archives):

        nested_dir = (
            work_root
            / f"nested_{depth}_{index}"
        )

        try:

            extract_archive(
                nested_archive,
                nested_dir,
                password_provider
            )

            nested_mods = locate_mods(
                nested_dir,
                work_root,
                depth + 1,
                password_provider
            )

            successes.extend(nested_mods)

        except ArchivePasswordCancelled:
            raise

        except Exception as exc:

            errors.append(
                f"{nested_archive.name}: {exc}"
            )

    if successes:
        return successes

    detail = "\n".join(errors[:5])

    raise ModInstallError(
        t(Text.ERR_NESTED_NO_MOD) + (f"\n{detail}" if detail else "")
    )


# ============================================================
# Preparation
# ============================================================

def prepare_archive(
    archive: Path,
    temp_root: Path,
    password_provider: Callable[[Path, str | None], str | None] | None = None,
    progress_callback: Callable[[int, int], None] | None = None
) -> list[PreparedMod]:

    archive_folder_name = archive.stem.strip()

    if not archive_folder_name:
        raise ModInstallError(
            t(Text.ERR_NO_FOLDER_NAME)
        )

    extracted_dir = temp_root / "outer"

    extract_archive(
        archive,
        extracted_dir,
        password_provider,
        progress_callback
    )

    located_mods = locate_mods(
        extracted_dir,
        temp_root,
        password_provider=password_provider
    )

    if (
        len(located_mods) == 1
        and not located_mods[0][2]
    ):
        folder_names = [archive_folder_name]
    else:
        folder_names = []

        for mod_dir, info, generated, _ in located_mods:

            # Generated mods use the directory name the builder will create:
            # "<mod name> (v <version>)" from the .civ5proj script.
            if generated and info.name:
                folder_names.append(
                    f"{info.name} (v {info.version})"
                )
            else:
                folder_names.append(mod_dir.name.strip())

    if any(not name for name in folder_names):
        raise ModInstallError(
            t(Text.ERR_NO_TARGET_FOLDER)
        )

    if len({name.casefold() for name in folder_names}) != len(folder_names):
        raise ModInstallError(
            t(Text.ERR_MULTIPLE_NAMES)
        )

    prepared = []

    for (mod_dir, info, generated, project_file), folder_name in zip(
        located_mods, folder_names
    ):

        prepared.append(
            PreparedMod(
                archive=archive,
                folder_name=folder_name,
                source_dir=mod_dir,
                info=info,
                generated=generated,
                project_file=project_file
            )
        )

    return prepared


# ============================================================
# Existing mod detection
# ============================================================

def scan_existing_mods(
    output_dir: Path
) -> list[tuple[Path, ModInfo]]:

    results = []

    if not output_dir.exists():
        return results

    for modinfo in find_modinfos(output_dir):

        try:

            info = parse_modinfo(modinfo)

            results.append(
                (modinfo.parent, info)
            )

        except ModInstallError:

            continue

    return results


def parse_modinfo_dependencies(path: Path) -> list[ModDependency]:

    try:
        root = ET.parse(path).getroot()
    except Exception:
        return []

    dependencies = []

    for element in root.iter():

        if element.tag.split("}")[-1].casefold() != "dependencies":
            continue

        for child in element:

            if child.tag.split("}")[-1].casefold() != "mod":
                continue

            mod_id = child.attrib.get("id", "").strip()

            if not mod_id:
                continue

            dependencies.append(
                ModDependency(
                    mod_id=mod_id,
                    name=child.attrib.get("title", "").strip(),
                    min_version=child.attrib.get("minversion", "").strip(),
                    max_version=child.attrib.get("maxversion", "").strip()
                )
            )

    return dependencies


def _dependency_version_text(dependency: ModDependency) -> str:

    if dependency.min_version and dependency.max_version:
        return f"{dependency.min_version} - {dependency.max_version}"

    return (
        dependency.min_version
        or dependency.max_version
        or t(Text.ANY_VERSION)
    )


def find_missing_dependency_warnings(
    output_dir: Path
) -> list[tuple[str, str]]:

    present_ids = {
        info.mod_id.casefold()
        for _, info in scan_existing_mods(output_dir)
    }

    missing: dict[
        tuple[str, str, str, str],
        dict[str, object]
    ] = {}

    for modinfo in find_modinfos(output_dir):

        try:
            source = modinfo.parent.relative_to(output_dir).as_posix()
        except ValueError:
            source = modinfo.parent.name

        for dependency in parse_modinfo_dependencies(modinfo):

            if dependency.mod_id.casefold() in present_ids:
                continue

            key = (
                dependency.mod_id.casefold(),
                dependency.name.casefold(),
                dependency.min_version,
                dependency.max_version
            )

            entry = missing.setdefault(key, {
                "name": dependency.name,
                "min_version": dependency.min_version,
                "max_version": dependency.max_version,
                "sources": set()
            })
            sources = entry["sources"]
            assert isinstance(sources, set)
            sources.add(source)

    warnings = []

    for key in sorted(missing):

        entry = missing[key]
        # Show the ID only when the dependency has no display name.
        name = str(entry["name"] or key[0])
        requirement = _dependency_version_text(
            ModDependency(
                mod_id=key[0],
                name=name,
                min_version=str(entry["min_version"]),
                max_version=str(entry["max_version"])
            )
        )
        sources = entry["sources"]
        assert isinstance(sources, set)
        source_text = "、".join(sorted(sources, key=str.casefold))

        warnings.append((
            "dependency",
            t(Text.DEP_MISSING, name=name, requirement=requirement)
            + t(Text.DEP_SOURCE, source=source_text)
        ))

    return warnings


def version_sort_key(version: str) -> tuple[int, ...] | None:

    match = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)", version.strip())

    if match is None:
        return None

    parts = [int(part) for part in match.group(1).split(".")]

    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()

    return tuple(parts)


def find_mod_version_warnings(
    output_dir: Path,
    current_versions: list[ModInfo] | None = None,
    check_dependencies: bool = False
) -> list[tuple[str, str]]:

    mods_by_dir: dict[Path, tuple[Path, ModInfo]] = {}

    for mod_dir, info in scan_existing_mods(output_dir):

        mods_by_dir.setdefault(
            mod_dir.resolve(),
            (mod_dir, info)
        )

    by_id: dict[str, list[tuple[Path, ModInfo]]] = {}
    by_exact_version: dict[tuple[str, str], list[tuple[Path, ModInfo]]] = {}

    for mod_dir, info in mods_by_dir.values():

        mod_id = info.mod_id.casefold()
        by_id.setdefault(mod_id, []).append((mod_dir, info))
        by_exact_version.setdefault(
            (mod_id, info.version),
            []
        ).append((mod_dir, info))

    duplicate_warnings = find_duplicate_mod_warnings(
        by_exact_version,
        output_dir
    )

    # Dependency checks are only meaningful after the install has completed,
    # so pre-install directory scans leave this disabled.
    dependency_warnings = (
        find_missing_dependency_warnings(output_dir)
        if check_dependencies else []
    )

    if not current_versions:
        return duplicate_warnings + dependency_warnings

    current_by_id: dict[str, dict[str, ModInfo]] = {}

    for info in current_versions:
        current_by_id.setdefault(info.mod_id.casefold(), {})[info.version] = info

    warnings: list[tuple[str, str]] = []

    for mod_id, entries in sorted(by_id.items()):

        current_mods = current_by_id.get(mod_id)

        if not current_mods:
            continue

        for current in current_mods.values():

            current_key = version_sort_key(current.version)
            display_id = current.mod_id

            if current_key is None:
                warnings.append((
                    "info",
                    t(Text.VERSION_UNCOMPARABLE, mod_id=display_id, version=current.version)
                ))
                continue

            for mod_dir, existing in entries:

                if existing.version == current.version:
                    continue

                existing_key = version_sort_key(existing.version)
                relative_dir = mod_dir.relative_to(output_dir).as_posix()

                if existing_key is None:
                    warnings.append((
                        "info",
                        t(Text.VERSION_CANNOT_COMPARE, relative=relative_dir, mod_id=existing.mod_id, version=existing.version)
                    ))
                elif existing_key < current_key:
                    warnings.append((
                        "low",
                        t(Text.VERSION_LOW, relative=relative_dir, mod_id=existing.mod_id, version=existing.version)
                    ))
                elif existing_key > current_key:
                    warnings.append((
                        "high",
                        t(Text.VERSION_HIGH, relative=relative_dir, mod_id=existing.mod_id, version=existing.version)
                    ))

    warnings.extend(duplicate_warnings)
    warnings.extend(dependency_warnings)

    return warnings


def find_duplicate_mod_warnings(
    by_exact_version: dict[tuple[str, str], list[tuple[Path, ModInfo]]],
    output_dir: Path
) -> list[tuple[str, str]]:

    warnings = []

    for (mod_id, version), entries in sorted(by_exact_version.items()):

        if len(entries) < 2:
            continue

        folders = ", ".join(
            sorted(
                (mod_dir.relative_to(output_dir).as_posix()
                 for mod_dir, _ in entries),
                key=str.casefold
            )
        )
        display_id = entries[0][1].mod_id
        warnings.append((
            "duplicate",
            t(Text.DUPLICATE, mod_id=display_id, version=version) + f"（{folders}）"
        ))

    return warnings


def find_output_root_warnings(output_dir: Path) -> list[str]:

    if not output_dir.exists():
        return []

    warnings = []

    for item in sorted(output_dir.iterdir(), key=lambda path: path.name.casefold()):

        if item.is_file():

            warnings.append(
                t(Text.ROOT_LOOSE_FILE, name=item.name)
            )

        elif item.is_dir():

            has_direct_modinfo = any(
                child.is_file() and child.suffix.casefold() == ".modinfo"
                for child in item.iterdir()
            )

            if not has_direct_modinfo:

                warnings.append(
                    t(Text.ROOT_SUBDIR_NO_MODINFO, name=item.name)
                )

    return warnings


def collect_output_directory_warnings(
    output_dir: Path
) -> tuple[list[tuple[str, str]], list[str]]:

    return (
        find_mod_version_warnings(
            output_dir,
            current_versions=None
        ),
        find_output_root_warnings(output_dir)
    )


def remove_sibling_cache(output_dir: Path) -> tuple[str, str | None]:

    cache_dir = output_dir.parent / "cache"
    manual_reminder = (
        t(Text.CACHE_MANUAL_DELETE)
    )

    if not cache_dir.is_dir() and not cache_dir.is_symlink():
        return manual_reminder, None

    try:
        if cache_dir.is_symlink():
            cache_dir.unlink()
        else:
            shutil.rmtree(cache_dir)
    except OSError as exc:
        return manual_reminder, str(exc)

    return t(Text.CACHE_DELETED, cache=cache_dir), None


def find_conflicts(
    prepared: list[PreparedMod],
    output_dir: Path
) -> list[Conflict]:

    conflicts = {}

    existing = scan_existing_mods(output_dir)

    # 1. Existing folder-name conflicts.
    for mod in prepared:

        target = output_dir / mod.folder_name

        if target.exists():

            key = str(target.resolve()).casefold()

            conflicts[key] = Conflict(
                target,
                t(Text.CONFLICT_EXISTS)
            )

    # 2. Same Mod ID + Version conflicts.
    for mod in prepared:

        for existing_dir, existing_info in existing:

            same_id = (
                existing_info.mod_id.casefold()
                == mod.info.mod_id.casefold()
            )

            same_version = (
                existing_info.version == mod.info.version
            )

            if same_id and same_version:

                key = str(existing_dir.resolve()).casefold()

                conflicts[key] = Conflict(
                    existing_dir,
                    (
                        t(Text.CONFLICT_SAME_ID)
                        + f"{mod.info.mod_id} / "
                        + f"{mod.info.version}"
                    )
                )

    return list(conflicts.values())


def move_to_recycle_bin(path: Path):

    _ensure_libs()

    if send2trash is None:

        raise ModInstallError(
            t(Text.SEND2TRASH_MISSING)
        )

    if path.exists():

        send2trash(str(path))



def install_archives(
    archives: list[Path],
    output: Path,
    post: Callable[..., None],
    request_password: Callable[[Path, str | None], str | None]
):

    prepared = []

    failures = []

    batch_seen = set()

    # Progress is derived from bytes actually written by each archive.
    # Archive N owns the range [(N-1)/count, N/count] of the whole bar.
    archive_count = max(1, len(archives))
    progress_lock = threading.Lock()
    progress_state = {"value": 0}

    def report_progress(value: int):
        value = max(0, min(100, int(value)))
        with progress_lock:
            if value <= progress_state["value"]:
                return
            progress_state["value"] = value
        post("progress", value)

    def make_archive_progress(index: int):
        base = 100.0 * (index - 1) / archive_count
        span = 100.0 / archive_count

        def report(done_bytes: int, total_bytes: int):
            if total_bytes <= 0:
                value = base
            elif done_bytes >= total_bytes:
                value = base + span
            else:
                value = base + span * (done_bytes / total_bytes)
            report_progress(int(value))

        return report

    try:

        with tempfile.TemporaryDirectory(
            prefix="civ5_mod_installer_"
        ) as temp:

            temp_root = Path(temp)

            # Step 1: Extract and validate all archives.
            for index, archive in enumerate(
                archives,
                1
            ):

                post(
                    "status",
                    t(Text.STATUS_CHECKING_ARCHIVE, archive=archive.name, index=index, total=len(archives))
                )

                try:

                    item_temp = (
                        temp_root
                        / f"item_{index}"
                    )

                    item_temp.mkdir()

                    mods = prepare_archive(
                        archive,
                        item_temp,
                        request_password,
                        make_archive_progress(index)
                    )

                    # Avoid duplicate Mod ID + Version inside the current batch.
                    for mod in mods:

                        batch_key = (
                            mod.info.mod_id.casefold(),
                            mod.info.version
                        )

                        if batch_key in batch_seen:

                            post(
                                "log",
                                (
                                    t(Text.LOG_SKIP_DUP, archive=archive.name, reason=f"Mod ID={mod.info.mod_id}, Version={mod.info.version}")
                                )
                            )

                            continue

                        batch_seen.add(batch_key)
                        prepared.append(mod)

                        post(
                            "log",
                            (
                                t(Text.LOG_VALID, archive=archive.name, detail=f"{mod.folder_name} (ID={mod.info.mod_id}, Version={mod.info.version})")
                            )
                        )

                except ArchivePasswordCancelled:

                    post(
                        "finish",
                        t(Text.LOG_CANCELLED),
                        failures
                    )

                    return

                except Exception as exc:

                    failures.append(
                        f"{archive.name}: {exc}"
                    )

                    post(
                        "log",
                        t(Text.LOG_SKIP, archive=archive.name, exc=exc)
                    )

                report_progress(100 * index // archive_count)

            # Step 2: Nothing valid.
            if not prepared:

                post(
                    "finish",
                    t(Text.LOG_NO_VALID_MODS),
                    failures
                )

                return

            # Step 3: Prepare output directory.
            output.mkdir(
                parents=True,
                exist_ok=True
            )

            # Step 4: Find conflicts.
            conflicts = find_conflicts(
                prepared,
                output
            )

            if any(
                conflict.path.resolve() == output.resolve()
                for conflict in conflicts
            ):

                raise ModInstallError(
                    t(Text.LOG_CONFLICT_ROOT_BLOCK)
                )

            if conflicts:

                event = threading.Event()

                decision = {
                    "continue": False
                }

                post(
                    "ask_conflicts",
                    conflicts,
                    event,
                    decision
                )

                # Wait for user interaction.
                event.wait()

                if not decision["continue"]:

                    post(
                        "finish",
                        t(Text.LOG_CANCELLED),
                        failures
                    )

                    return

                # Step 5: Move conflicting folders to recycle bin.
                for conflict in conflicts:

                    try:

                        if conflict.path.exists():

                            move_to_recycle_bin(
                                conflict.path
                            )

                            post(
                                "log",
                                (
                                    t(Text.LOG_TRASHED) + f"{conflict.path}"
                                )
                            )

                    except Exception as exc:

                        raise ModInstallError(
                            t(Text.LOG_TRASH_FAIL) + f"{conflict.path}\n{exc}"
                        )

            # Step 6: Install.
            installed = 0
            installed_versions: list[ModInfo] = []
            mpdll_dirs: list[Path] = []

            for build_index, mod in enumerate(prepared, 1):

                target = (
                    output
                    / mod.folder_name
                )

                # Never overwrite an existing directory.
                if target.exists():

                    failures.append(
                        f"{mod.archive.name}: "
                        + t(Text.LOG_TARGET_EXISTS, target=target)
                    )

                    continue

                # Recheck same ID + Version immediately
                # before copying.
                current = scan_existing_mods(
                    output
                )

                duplicate = any(
                    info.mod_id.casefold()
                    == mod.info.mod_id.casefold()
                    and info.version == mod.info.version
                    for _, info in current
                )

                if duplicate:

                    failures.append(
                        f"{mod.archive.name}: "
                        + t(Text.LOG_SKIP_SAME)
                    )

                    continue

                source_dir = mod.source_dir

                if mod.generated and mod.project_file is not None:

                    try:

                        build_root = temp_root / f"build_{build_index}"

                        result = Builder().build(
                            str(mod.project_file),
                            str(build_root)
                        )

                        source_dir = result.mod_dir

                        post(
                            "log",
                            (
                                t(Text.LOG_GENERATED, archive=mod.archive.name)
                            )
                        )

                    except Exception as exc:

                        failures.append(
                            t(Text.LOG_GENERATE_FAIL, archive=mod.archive.name, exc=exc)
                        )

                        continue

                try:

                    shutil.move(
                        source_dir,
                        target
                    )

                    installed += 1
                    installed_versions.append(mod.info)

                    if mod.info.mod_id.casefold() == MPDLL_MOD_ID.casefold():
                        mpdll_key = version_sort_key(mod.info.version)
                        if (
                            mpdll_key is not None
                            and mpdll_key > MPDLL_REMIND_AFTER_VERSION
                        ):
                            mpdll_dirs.append(target)

                    post(
                        "log",
                        t(Text.LOG_INSTALLED, target=target)
                    )

                except Exception as exc:

                    failures.append(
                        t(Text.LOG_INSTALL_FAIL, archive=mod.archive.name, exc=exc)
                    )

            summary = (
                t(Text.SUMMARY_INSTALLED, count=installed)
            )

            if installed:
                cache_message, cache_error = remove_sibling_cache(output)
                summary += f"\n{cache_message}"

                if cache_error:
                    post(
                        "log",
                        (
                            t(Text.LOG_CACHE_FAIL) + f"{output.parent / 'cache'}: {cache_error}"
                        )
                    )

            version_warnings = find_mod_version_warnings(
                output,
                current_versions=installed_versions,
                check_dependencies=True
            )
            root_warnings = find_output_root_warnings(output)

            post(
                "finish",
                summary,
                failures,
                version_warnings,
                root_warnings,
                output,
                mpdll_dirs
            )

    except Exception as exc:

        post(
            "finish",
            t(Text.ERR_PROCESSING, exc=exc),
            failures
        )
