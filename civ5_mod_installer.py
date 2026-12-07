
# -*- coding: utf-8 -*-
"""
Civ5 Mod Archive Installer

Python 3.10+

Dependencies:
    pip install py7zr rarfile pyzipper Send2Trash tkinterdnd2

Run:
    python civ5_mod_installer.py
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
from typing import Callable, Optional

import tkinter as tk
from tkinter import ttk, filedialog
from tkinterdnd2 import DND_FILES, TkinterDnD


# ============================================================
# Configuration
# ============================================================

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

CHUNK_SIZE = 1024 * 1024  # 1MB buffer for fast extraction


# ============================================================
# Optional dependencies
# ============================================================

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


# ============================================================
# Data structures
# ============================================================

class ModInstallError(Exception):
    pass


class ArchivePasswordCancelled(Exception):
    pass


@dataclass
class ModInfo:
    mod_id: str
    version: str


@dataclass
class PreparedMod:
    archive: Path
    folder_name: str
    source_dir: Path
    info: ModInfo


@dataclass
class Conflict:
    path: Path
    reason: str


# Progress callback signature: progress_cb(current_bytes, total_bytes)
ProgressCallback = Optional[Callable[[int, int], None]]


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
            f"压缩包包含绝对路径：{member_name}"
        )

    if any(part == ".." for part in pure.parts):
        raise ModInstallError(
            f"压缩包包含不安全路径：{member_name}"
        )

    target = (root / Path(*pure.parts)).resolve()

    try:
        target.relative_to(root.resolve())
    except ValueError:
        raise ModInstallError(
            f"压缩包包含越界路径：{member_name}"
        )

    return target


def is_password_error(
    exc: Exception,
    encrypted: bool,
    password_supplied: bool
) -> bool:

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


def extract_archive(
    archive: Path,
    destination: Path,
    password_provider: Callable[[Path, str | None], str | None] | None = None,
    progress_callback: ProgressCallback = None
):
    """
    Extract ZIP / 7Z / RAR with optimized buffer stream and sub-progress reporting.
    """

    suffix = archive.suffix.lower()
    password = None
    password_supplied = False
    encrypted = False

    while True:

        if destination.exists():
            shutil.rmtree(destination)

        destination.mkdir(parents=True, exist_ok=True)

        try:

            if suffix == ".zip":
                # Check for AES and encryption
                with zipfile.ZipFile(archive, "r") as zf:
                    items = zf.infolist()
                    uses_aes = any(
                        item.compress_type == ZIP_AES_COMPRESS_TYPE
                        for item in items
                    )
                    encrypted = encrypted or any(
                        item.flag_bits & 0x1 for item in items
                    )

                    if uses_aes and pyzipper is None:
                        raise ModInstallError(
                            "该 ZIP 使用 AES 加密，请先安装 pyzipper：\n\n"
                            "pip install pyzipper"
                        )

                    if encrypted and not password_supplied:
                        if password_provider is None:
                            raise ModInstallError(
                                f"压缩包需要密码：{archive.name}"
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                pwd_bytes = password.encode("utf-8") if password_supplied and password else None
                zip_cls = pyzipper.AESZipFile if uses_aes else zipfile.ZipFile

                with zip_cls(archive, "r") as azf:
                    if pwd_bytes and hasattr(azf, "setpassword"):
                        azf.setpassword(pwd_bytes)

                    members = azf.infolist()
                    total_bytes = sum(m.file_size for m in members if not m.is_dir())
                    extracted_bytes = 0

                    if progress_callback:
                        progress_callback(0, total_bytes if total_bytes > 0 else 1)

                    # Stream-optimized file extraction
                    for member in members:
                        target_path = safe_member_path(destination, member.filename)
                        if member.is_dir():
                            target_path.mkdir(parents=True, exist_ok=True)
                            continue

                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        with azf.open(member, pwd=pwd_bytes) as source, open(target_path, "wb") as target:
                            while True:
                                buffer = source.read(CHUNK_SIZE)
                                if not buffer:
                                    break
                                target.write(buffer)
                                extracted_bytes += len(buffer)
                                if progress_callback and total_bytes > 0:
                                    progress_callback(extracted_bytes, total_bytes)

            elif suffix == ".7z":

                if py7zr is None:
                    raise ModInstallError(
                        "缺少 py7zr，请执行：pip install py7zr"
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
                                f"压缩包需要密码：{archive.name}"
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                    for name in zf.getnames():
                        safe_member_path(destination, name)

                    if progress_callback:
                        progress_callback(0, 100)

                    zf.extractall(path=destination)

                    if progress_callback:
                        progress_callback(100, 100)

            elif suffix == ".rar":

                if rarfile is None:
                    raise ModInstallError(
                        "缺少 rarfile，请执行：pip install rarfile"
                    )

                with rarfile.RarFile(archive) as rf:

                    encrypted = encrypted or rf.needs_password()

                    if encrypted and not password_supplied:
                        if password_provider is None:
                            raise ModInstallError(
                                f"压缩包需要密码：{archive.name}"
                            )

                        password = password_provider(archive, None)
                        if password is None:
                            raise ArchivePasswordCancelled()
                        password_supplied = True
                        continue

                    members = rf.infolist()
                    total_bytes = sum(m.file_size for m in members if not m.isdir())
                    extracted_bytes = 0

                    if progress_callback:
                        progress_callback(0, total_bytes if total_bytes > 0 else 1)

                    pwd_str = password if password_supplied else None
                    for item in members:
                        target_path = safe_member_path(destination, item.filename)
                        if item.isdir():
                            target_path.mkdir(parents=True, exist_ok=True)
                            continue

                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        with rf.open(item, pwd=pwd_str) as source, open(target_path, "wb") as target:
                            while True:
                                buffer = source.read(CHUNK_SIZE)
                                if not buffer:
                                    break
                                target.write(buffer)
                                extracted_bytes += len(buffer)
                                if progress_callback and total_bytes > 0:
                                    progress_callback(extracted_bytes, total_bytes)

            else:
                raise ModInstallError(
                    f"不支持的压缩格式：{suffix}"
                )

            return

        except ArchivePasswordCancelled:
            raise

        except ModInstallError:
            raise

        except Exception as exc:

            if is_password_error(exc, encrypted, password_supplied):

                if password_provider is None:
                    raise ModInstallError(
                        f"压缩包需要密码：{archive.name}"
                    ) from exc

                encrypted = True
                password = password_provider(
                    archive,
                    "密码错误，请重新输入。" if password_supplied else None
                )

                if password is None:
                    raise ArchivePasswordCancelled()

                password_supplied = True
                continue

            raise ModInstallError(
                f"解压失败：{archive.name}\n{exc}"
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
            f"无法解析 modinfo：{path.name}\n{exc}"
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
            f"{path.name} 中没有 Mod 节点"
        )

    mod_id = mod_element.attrib.get("id", "").strip()

    version = mod_element.attrib.get("version", "").strip()

    if not mod_id or not version:
        raise ModInstallError(
            f"{path.name} 缺少 Mod ID 或 Version"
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
    password_provider: Callable[[Path, str | None], str | None] | None = None,
    progress_callback: ProgressCallback = None
) -> list[tuple[Path, ModInfo]]:
    """
    Find independent mod roots. A mod root may not contain another
    mod root, but sibling roots are returned together.
    """

    if depth > MAX_NESTING_DEPTH:

        raise ModInstallError(
            f"嵌套压缩包超过最大层数：{MAX_NESTING_DEPTH}"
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
                    "模组目录中嵌套了另一个模组目录，无法安装。"
                )

        return [
            (mod_root, parse_modinfo(modinfo_by_root[mod_root]))
            for mod_root in roots
        ]

    # No modinfo: check nested archive wrapper.
    is_wrapper, archives = inspect_archive_wrapper(extracted_root)

    if not is_wrapper:

        raise ModInstallError(
            "解压结果中没有找到 .modinfo，"
            "且目录不符合嵌套压缩包规则。"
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
                password_provider,
                progress_callback
            )

            nested_mods = locate_mods(
                nested_dir,
                work_root,
                depth + 1,
                password_provider,
                progress_callback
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
        "嵌套压缩包中也没有找到有效模组。"
        + (f"\n{detail}" if detail else "")
    )


# ============================================================
# Preparation
# ============================================================

def prepare_archive(
    archive: Path,
    temp_root: Path,
    password_provider: Callable[[Path, str | None], str | None] | None = None,
    progress_callback: ProgressCallback = None
) -> list[PreparedMod]:

    archive_folder_name = archive.stem.strip()

    if not archive_folder_name:
        raise ModInstallError(
            "无法确定目标文件夹名称。"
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
        password_provider=password_provider,
        progress_callback=progress_callback
    )

    if len(located_mods) == 1:
        folder_names = [archive_folder_name]
    else:
        folder_names = [
            mod_dir.name.strip()
            for mod_dir, _ in located_mods
        ]

    if any(not name for name in folder_names):
        raise ModInstallError(
            "无法确定模组目标文件夹名称。"
        )

    if len({name.casefold() for name in folder_names}) != len(folder_names):
        raise ModInstallError(
            "多个模组目录名称相同，无法确定安装位置。"
        )

    return [
        PreparedMod(
            archive=archive,
            folder_name=folder_name,
            source_dir=mod_dir,
            info=info
        )
        for (mod_dir, info), folder_name in zip(located_mods, folder_names)
    ]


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
    current_versions: list[ModInfo] | None = None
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

    if not current_versions:
        return duplicate_warnings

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
                    f"当前版本无法比较：Mod ID={display_id}，"
                    f"Version {current.version}。"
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
                        f"无法比较版本：{relative_dir}（Mod ID={existing.mod_id}，"
                        f"Version {existing.version}）。"
                    ))
                elif existing_key < current_key:
                    warnings.append((
                        "low",
                        f"低版本：{relative_dir}（Mod ID={existing.mod_id}，"
                        f"Version {existing.version}），建议删除低版本。"
                    ))
                elif existing_key > current_key:
                    warnings.append((
                        "high",
                        f"发现更高版本：{relative_dir}（Mod ID={existing.mod_id}，"
                        f"Version {existing.version}）。"
                    ))

    warnings.extend(duplicate_warnings)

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
            f"发现相同 ID 和版本的重复模组：Mod ID={display_id}，"
            f"Version {version}（{folders}）。"
        ))

    return warnings


def find_output_root_warnings(output_dir: Path) -> list[str]:

    if not output_dir.exists():
        return []

    warnings = []

    for item in sorted(output_dir.iterdir(), key=lambda path: path.name.casefold()):

        if item.is_file():

            warnings.append(
                f"根目录存在散落文件：{item.name}。"
            )

        elif item.is_dir():

            has_direct_modinfo = any(
                child.is_file() and child.suffix.casefold() == ".modinfo"
                for child in item.iterdir()
            )

            if not has_direct_modinfo:

                warnings.append(
                    f"文件夹 {item.name} 的下一层没有 .modinfo，"
                    "可能导致游戏异常，请检查处理。"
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
        "请手动删除Mods同级的cache文件夹(如果存在)，保证模组正常加载"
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

    return f"已经自动删除{cache_dir}", None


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
                "目标文件夹名称已经存在"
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
                        "Mod ID 和 Version 均相同："
                        f"{mod.info.mod_id} / "
                        f"{mod.info.version}"
                    )
                )

    return list(conflicts.values())


def move_to_recycle_bin(path: Path):

    if send2trash is None:

        raise ModInstallError(
            "缺少 Send2Trash，请执行：pip install Send2Trash"
        )

    if path.exists():

        send2trash(str(path))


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
            #show="*",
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

        self.title("Civ5 模组包解压器 v2.3")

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

        self.after(
            100,
            self.process_queue
        )

    # --------------------------------------------------------
    # UI
    # --------------------------------------------------------

    def build_ui(self):

        main = ttk.Frame(
            self,
            padding=14
        )

        main.pack(
            fill="both",
            expand=True
        )

        # Archive list.
        ttk.Label(
            main,
            text="待处理压缩包（可拖拽压缩包到此列表）",
            font=("Microsoft YaHei UI", 10, "bold")
        ).pack(anchor="w")

        list_frame = ttk.Frame(main)

        list_frame.pack(
            fill="both",
            expand=True,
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
        buttons = ttk.Frame(main)

        buttons.pack(
            fill="x",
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
        ttk.Label(
            main,
            text="输出目录",
            font=("Microsoft YaHei UI", 10, "bold")
        ).pack(anchor="w")

        output_frame = ttk.Frame(main)

        output_frame.pack(
            fill="x",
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
            pady=(0, 8)
        )

        ttk.Label(
            main,
            textvariable=self.status_var
        ).pack(anchor="w")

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
            pady=(8, 12)
        )

        # Bottom action area.
        bottom = ttk.Frame(main)

        bottom.pack(
            fill="x"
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

        self.after(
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
            target=self.worker,
            args=(
                selected_archives,
                output
            ),
            daemon=True
        ).start()

    # --------------------------------------------------------
    # Background worker
    # --------------------------------------------------------

    def worker(
        self,
        archives: list[Path],
        output: Path
    ):

        prepared = []

        failures = []

        batch_seen = set()
        total_archives = len(archives)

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

                    self.post(
                        "status",
                        f"正在解压与检查：{archive.name} "
                        f"({index}/{total_archives})"
                    )

                    # Fine-grained progress callback inside the current file slot
                    base_progress = index - 1
                    def make_progress_cb(slot_index: int):
                        def sub_cb(cur_bytes: int, tot_bytes: int):
                            ratio = cur_bytes / tot_bytes if tot_bytes > 0 else 1.0
                            val = slot_index + ratio
                            self.post("progress", val)
                        return sub_cb

                    try:

                        item_temp = (
                            temp_root
                            / f"item_{index}"
                        )

                        item_temp.mkdir()

                        mods = prepare_archive(
                            archive,
                            item_temp,
                            self.request_archive_password,
                            progress_callback=make_progress_cb(base_progress)
                        )

                        # Avoid duplicate Mod ID + Version inside the current batch.
                        for mod in mods:

                            batch_key = (
                                mod.info.mod_id.casefold(),
                                mod.info.version
                            )

                            if batch_key in batch_seen:

                                self.post(
                                    "log",
                                    (
                                        f"[跳过重复项] {archive.name}："
                                        f"Mod ID={mod.info.mod_id}, "
                                        f"Version={mod.info.version}"
                                    )
                                )

                                continue

                            batch_seen.add(batch_key)
                            prepared.append(mod)

                            self.post(
                                "log",
                                (
                                    f"[有效] {archive.name} -> "
                                    f"{mod.folder_name} "
                                    f"(ID={mod.info.mod_id}, "
                                    f"Version={mod.info.version})"
                                )
                            )

                    except ArchivePasswordCancelled:

                        self.post(
                            "finish",
                            "用户取消了安装。",
                            failures
                        )

                        return

                    except Exception as exc:

                        failures.append(
                            f"{archive.name}: {exc}"
                        )

                        self.post(
                            "log",
                            f"[跳过] {archive.name}: {exc}"
                        )

                    self.post(
                        "progress",
                        float(index)
                    )

                # Step 2: Nothing valid.
                if not prepared:

                    self.post(
                        "finish",
                        "没有找到可以安装的有效模组。",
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
                        "模组冲突位于输出目录根目录，"
                        "已阻止移动整个输出目录。"
                    )

                if conflicts:

                    event = threading.Event()

                    decision = {
                        "continue": False
                    }

                    self.post(
                        "ask_conflicts",
                        conflicts,
                        event,
                        decision
                    )

                    # Wait for user interaction.
                    event.wait()

                    if not decision["continue"]:

                        self.post(
                            "finish",
                            "用户取消了安装。",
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

                                self.post(
                                    "log",
                                    (
                                        "[已移入回收站] "
                                        f"{conflict.path}"
                                    )
                                )

                        except Exception as exc:

                            raise ModInstallError(
                                "无法将冲突目录移入回收站："
                                f"{conflict.path}\n{exc}"
                            )

                # Step 6: Install.
                installed = 0
                installed_versions: list[ModInfo] = []

                for mod in prepared:

                    target = (
                        output
                        / mod.folder_name
                    )

                    # Never overwrite an existing directory.
                    if target.exists():

                        failures.append(
                            f"{mod.archive.name}: "
                            f"目标目录仍然存在，已跳过：{target}"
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
                            "输出目录中仍存在相同 Mod ID / Version，已跳过。"
                        )

                        continue

                    try:

                        shutil.move(
                            mod.source_dir,
                            target
                        )

                        installed += 1
                        installed_versions.append(mod.info)

                        self.post(
                            "log",
                            f"[已安装] {target}"
                        )

                    except Exception as exc:

                        failures.append(
                            f"{mod.archive.name}: 安装失败：{exc}"
                        )

                summary = (
                    f"处理完成：成功安装 {installed} 个模组。"
                )

                if installed:
                    cache_message, cache_error = remove_sibling_cache(output)
                    summary += f"\n{cache_message}"

                    if cache_error:
                        self.post(
                            "log",
                            (
                                "[缓存文件夹删除失败] "
                                f"{output.parent / 'cache'}：{cache_error}"
                            )
                        )

                version_warnings = find_mod_version_warnings(
                    output,
                    current_versions=installed_versions
                )
                root_warnings = find_output_root_warnings(output)

                self.post(
                    "finish",
                    summary,
                    failures,
                    version_warnings,
                    root_warnings,
                    output
                )

        except Exception as exc:

            self.post(
                "finish",
                f"处理过程中发生错误：{exc}",
                failures
            )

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


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":

    app = Civ5ModInstaller()

    app.mainloop()
