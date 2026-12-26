# -*- coding: utf-8 -*-
"""
Centralised text catalogue for the Civ5 Mod Archive Installer.

All user-facing strings live here as ``Text`` enum members with a Chinese
and an English translation. Code only ever refers to a ``Text`` key via
``t()``; dynamic values are passed as keyword arguments and substituted into
the template.

The active language is kept in memory only (not persisted). Change the
default with ``DEFAULT_LANGUAGE`` in ``civ5_config.py``.
"""

from enum import Enum

from civ5_config import DEFAULT_LANGUAGE


class Language(str, Enum):
    ZH = "zh"
    EN = "en"

    @property
    def label(self) -> str:
        return "中文" if self is Language.ZH else "English"


class Text(str, Enum):
    # ---- Application / title bar ------------------------------------
    APP_TITLE = "app_title"
    LANG_MENU_ZH = "lang_menu_zh"
    LANG_MENU_EN = "lang_menu_en"
    MENU_TITLE = "menu_title"
    MENU_SAVE_CONFIG = "menu_save_config"
    CONFIG_SAVE_FAIL_TITLE = "config_save_fail_title"
    CONFIG_SAVE_FAIL_MSG = "config_save_fail_msg"
    CONFIG_DELETE_FAIL_TITLE = "config_delete_fail_title"
    CONFIG_DELETE_FAIL_MSG = "config_delete_fail_msg"

    # ---- Main window -------------------------------------------------
    BAND_TITLE = "band_title"
    BAND_SUBTITLE = "band_subtitle"
    ARCHIVE_LIST_HEADER = "archive_list_header"
    BTN_ADD_ARCHIVE = "btn_add_archive"
    BTN_REMOVE_SELECTED = "btn_remove_selected"
    BTN_CLEAR_LIST = "btn_clear_list"
    OUTPUT_DIR_LABEL = "output_dir_label"
    BTN_BROWSE = "btn_browse"
    BTN_CHECK = "btn_check"
    BTN_START_INSTALL = "btn_start_install"
    BTN_INSTALLING = "btn_installing"
    STATUS_INITIAL = "status_initial"
    STATUS_CHECKING = "status_checking"
    LOG_START = "log_start"

    # ---- Password dialog --------------------------------------------
    PASSWORD_TITLE = "password_title"
    PASSWORD_PROMPT = "password_prompt"
    BTN_CANCEL = "btn_cancel"
    BTN_CONTINUE = "btn_continue"

    # ---- Conflict dialog --------------------------------------------
    CONFLICT_TITLE = "conflict_title"
    CONFLICT_INFO = "conflict_info"
    CONFLICT_REASON = "conflict_reason"

    # ---- File dialogs ------------------------------------------------
    DIALOG_SELECT_ARCHIVES = "dialog_select_archives"
    FILETYPE_ARCHIVES = "filetype_archives"
    FILETYPE_ZIP = "filetype_zip"
    FILETYPE_7Z = "filetype_7z"
    FILETYPE_RAR = "filetype_rar"
    FILETYPE_ALL = "filetype_all"
    DIALOG_SELECT_OUTPUT = "dialog_select_output"

    # ---- Notice dialogs ---------------------------------------------
    TITLE_NOTICE = "title_notice"
    MSG_SELECT_EXISTING_OUTPUT = "msg_select_existing_output"
    MSG_CHECK_FOUND = "msg_check_found"
    MSG_CHECK_CLEAN = "msg_check_clean"
    TITLE_OUTPUT_CHECK = "title_output_check"
    MSG_ADD_FIRST = "msg_add_first"
    MSG_SELECT_OUTPUT_DIR = "msg_select_output_dir"
    TITLE_MISSING_DEP = "title_missing_dep"
    MSG_SEND2TRASH_MISSING = "msg_send2trash_missing"
    MSG_7Z_MISSING = "msg_7z_missing"
    MSG_RAR_MISSING = "msg_rar_missing"
    MSG_OUTPUT_NOT_DIR = "msg_output_not_dir"
    TITLE_PRECHECK = "title_precheck"
    MSG_PRECHECK_RETRY = "msg_precheck_retry"
    TITLE_OPEN_FAILED = "title_open_failed"
    MSG_OPEN_FAILED = "msg_open_failed"

    # ---- Completion dialog ------------------------------------------
    NOTICE_ROOT_HEADER = "notice_root_header"
    NOTICE_MPDLL = "notice_mpdll"
    BTN_RETRY = "btn_retry"
    BTN_OPEN_OUTPUT = "btn_open_output"
    BTN_OPEN_MPDLL_SETTING = "btn_open_mpdll_setting"
    BTN_IGNORE = "btn_ignore"
    BTN_OK = "btn_ok"

    # ---- UI-side status / summary -----------------------------------
    LOG_WAIT_CONFIRM = "log_wait_confirm"
    STATUS_ADDED = "status_added"
    STATUS_NO_NEW = "status_no_new"
    LOG_UNFINISHED = "log_unfinished"
    SUMMARY_WITH_FAILURES = "summary_with_failures"
    SUMMARY_WITH_FAILURES_DETAIL = "summary_with_failures_detail"
    SUMMARY_DONE = "summary_done"

    # ---- Logic: archive validation / extraction ---------------------
    ERR_ABSOLUTE_PATH = "err_absolute_path"
    ERR_UNSAFE_PATH = "err_unsafe_path"
    ERR_OUT_OF_BOUNDS = "err_out_of_bounds"
    ERR_AES_PYZIPPER = "err_aes_pyzipper"
    ERR_PY7ZR_MISSING = "err_py7zr_missing"
    ERR_RARFILE_MISSING = "err_rarfile_missing"
    ERR_RAR_TOOL_MISSING = "err_rar_tool_missing"
    ERR_UNSUPPORTED_FORMAT = "err_unsupported_format"
    ERR_WRONG_PASSWORD = "err_wrong_password"
    ERR_EXTRACT_FAILED = "err_extract_failed"
    ERR_PASSWORD_PROMPT = "err_password_prompt"

    # ---- Logic: mod info / project parsing --------------------------
    ERR_PARSE_MODINFO = "err_parse_modinfo"
    ERR_NO_MOD_NODE = "err_no_mod_node"
    ERR_MISSING_ID_VERSION = "err_missing_id_version"
    ERR_CIV5PROJ_PARSE = "err_civ5proj_parse"
    ERR_NO_MODINFO_PROJ = "err_no_modinfo_proj"
    ERR_NESTING_DEPTH = "err_nesting_depth"
    ERR_NESTED_MOD = "err_nested_mod"
    ERR_NESTED_NO_MOD = "err_nested_no_mod"

    # ---- Logic: naming / conflicts ----------------------------------
    ERR_NO_FOLDER_NAME = "err_no_folder_name"
    ERR_NO_TARGET_FOLDER = "err_no_target_folder"
    ERR_MULTIPLE_NAMES = "err_multiple_names"
    CONFLICT_EXISTS = "conflict_exists"
    CONFLICT_SAME_ID = "conflict_same_id"
    SEND2TRASH_MISSING = "send2trash_missing"

    # ---- Logic: dependency / version warnings -----------------------
    ANY_VERSION = "any_version"
    DEP_MISSING = "dep_missing"
    DEP_SOURCE = "dep_source"
    VERSION_UNCOMPARABLE = "version_uncomparable"
    VERSION_CANNOT_COMPARE = "version_cannot_compare"
    VERSION_LOW = "version_low"
    VERSION_HIGH = "version_high"
    DUPLICATE = "duplicate"
    ROOT_LOOSE_FILE = "root_loose_file"
    ROOT_SUBDIR_NO_MODINFO = "root_subdir_no_modinfo"

    # ---- Logic: cache ------------------------------------------------
    CACHE_MANUAL_DELETE = "cache_manual_delete"
    CACHE_DELETED = "cache_deleted"
    LOG_CACHE_FAIL = "log_cache_fail"

    # ---- Logic: installation progress / results ---------------------
    STATUS_CHECKING_ARCHIVE = "status_checking_archive"
    LOG_SKIP_DUP = "log_skip_dup"
    LOG_VALID = "log_valid"
    LOG_SKIP = "log_skip"
    LOG_CANCELLED = "log_cancelled"
    LOG_NO_VALID_MODS = "log_no_valid_mods"
    LOG_CONFLICT_ROOT_BLOCK = "log_conflict_root_block"
    LOG_TRASHED = "log_trashed"
    LOG_TRASH_FAIL = "log_trash_fail"
    LOG_TARGET_EXISTS = "log_target_exists"
    LOG_SKIP_SAME = "log_skip_same"
    LOG_GENERATED = "log_generated"
    LOG_GENERATE_FAIL = "log_generate_fail"
    LOG_INSTALLED = "log_installed"
    LOG_INSTALL_FAIL = "log_install_fail"
    SUMMARY_INSTALLED = "summary_installed"
    ERR_PROCESSING = "err_processing"


_TRANSLATIONS = {
    Language.ZH: {
        Text.APP_TITLE: "Civ5 模组包安装器 {version} --By Qingyin3545",
        Text.LANG_MENU_ZH: "中文",
        Text.LANG_MENU_EN: "English",
        Text.MENU_TITLE: "设置",
        Text.MENU_SAVE_CONFIG: "保存配置",
        Text.CONFIG_SAVE_FAIL_TITLE: "保存配置失败",
        Text.CONFIG_SAVE_FAIL_MSG: (
            "无法保存配置文件："
            "\n{path}\n\n{error}"
        ),
        Text.CONFIG_DELETE_FAIL_TITLE: "删除配置失败",
        Text.CONFIG_DELETE_FAIL_MSG: (
            "无法删除配置文件："
            "\n{path}\n\n{error}"
        ),

        Text.BAND_TITLE: "CIVILIZATION V  ·  模组安装器",
        Text.BAND_SUBTITLE: "SUPER POWER  ·  MOD ARCHIVE INSTALLER",
        Text.ARCHIVE_LIST_HEADER: "待处理压缩包（可拖拽压缩包到此列表）",
        Text.BTN_ADD_ARCHIVE: "添加压缩包",
        Text.BTN_REMOVE_SELECTED: "移除选中项",
        Text.BTN_CLEAR_LIST: "清空列表",
        Text.OUTPUT_DIR_LABEL: "输出目录",
        Text.BTN_BROWSE: "浏览...",
        Text.BTN_CHECK: "检测",
        Text.BTN_START_INSTALL: "开始安装模组",
        Text.BTN_INSTALLING: "正在解压...",
        Text.STATUS_INITIAL: "请选择一个或多个模组压缩包。",
        Text.STATUS_CHECKING: "正在检查压缩包...",
        Text.LOG_START: "========== 开始处理 ==========",

        Text.PASSWORD_TITLE: "需要压缩包密码",
        Text.PASSWORD_PROMPT: "压缩包需要密码：\n{archive}",
        Text.BTN_CANCEL: "取消",
        Text.BTN_CONTINUE: "继续",

        Text.CONFLICT_TITLE: "发现模组冲突",
        Text.CONFLICT_INFO: (
            "检测到以下模组冲突。\n\n"
            "点击「继续」后，程序将自动把下面列出的"
            "已有文件夹移动到 Windows 回收站，"
            "然后继续安装。\n\n"
            "程序不会覆盖已有文件夹。"
        ),
        Text.CONFLICT_REASON: "原因：{reason}",

        Text.DIALOG_SELECT_ARCHIVES: "选择模组压缩包",
        Text.FILETYPE_ARCHIVES: "支持的压缩包",
        Text.FILETYPE_ZIP: "ZIP 文件",
        Text.FILETYPE_7Z: "7-Zip 文件",
        Text.FILETYPE_RAR: "RAR 文件",
        Text.FILETYPE_ALL: "所有文件",
        Text.DIALOG_SELECT_OUTPUT: "选择模组输出目录",

        Text.TITLE_NOTICE: "提示",
        Text.MSG_SELECT_EXISTING_OUTPUT: "请选择一个存在的输出目录后再检测。",
        Text.MSG_CHECK_FOUND: "检测完成，发现以下问题：",
        Text.MSG_CHECK_CLEAN: (
            "未发现相同 ID 和版本的重复模组，"
            "也未发现可能导致游戏异常的目录内容。"
        ),
        Text.TITLE_OUTPUT_CHECK: "输出目录检测",
        Text.MSG_ADD_FIRST: "请先添加至少一个压缩包。",
        Text.MSG_SELECT_OUTPUT_DIR: "请选择输出目录。",
        Text.TITLE_MISSING_DEP: "缺少依赖",
        Text.MSG_SEND2TRASH_MISSING: "请先安装 Send2Trash：\n\n{cmd}",
        Text.MSG_7Z_MISSING: "检测到 7Z 文件，请先安装：\n\n{cmd}",
        Text.MSG_RAR_MISSING: "检测到 RAR 文件，请先安装：\n\n{cmd}",
        Text.MSG_OUTPUT_NOT_DIR: "输出路径已存在，但不是文件夹。",
        Text.TITLE_PRECHECK: "安装前检查",
        Text.MSG_PRECHECK_RETRY: (
            "输出目录存在问题。请先处理后点击“重试”；"
            "只有检查通过后才会继续安装。"
        ),
        Text.TITLE_OPEN_FAILED: "打开输出目录失败",
        Text.MSG_OPEN_FAILED: "无法打开输出目录：\n{exc}",

        Text.NOTICE_ROOT_HEADER: "根目录检查：以下内容可能导致游戏异常：",
        Text.NOTICE_MPDLL: "本次安装了MPDLL，请检查64位设置",
        Text.BTN_RETRY: "重试",
        Text.BTN_OPEN_OUTPUT: "打开输出目录",
        Text.BTN_OPEN_MPDLL_SETTING: "打开64位设置目录",
        Text.BTN_IGNORE: "忽略",
        Text.BTN_OK: "确定",

        Text.LOG_WAIT_CONFIRM: (
            "[等待确认] 发现 {count} 个冲突，请在弹出的窗口中处理。"
        ),
        Text.STATUS_ADDED: "已添加 {count} 个压缩包。",
        Text.STATUS_NO_NEW: (
            "没有新增压缩包"
            "（支持 ZIP、7Z、RAR；"
            "已添加项会自动忽略）。"
        ),
        Text.LOG_UNFINISHED: "========== 未完成项目 ==========",
        Text.SUMMARY_WITH_FAILURES: "处理完成（有未完成项目）",
        Text.SUMMARY_WITH_FAILURES_DETAIL: (
            "\n另有 {count} 个项目未能安装，详情请查看日志。"
        ),
        Text.SUMMARY_DONE: "处理完成",

        Text.ERR_ABSOLUTE_PATH: "压缩包包含绝对路径：{name}",
        Text.ERR_UNSAFE_PATH: "压缩包包含不安全路径：{name}",
        Text.ERR_OUT_OF_BOUNDS: "压缩包包含越界路径：{name}",
        Text.ERR_AES_PYZIPPER: "该 ZIP 使用 AES 加密，请先安装 pyzipper：\n\n{cmd}",
        Text.ERR_PY7ZR_MISSING: "缺少 py7zr，请执行：pip install py7zr",
        Text.ERR_RARFILE_MISSING: "缺少 rarfile，请执行：pip install rarfile",
        Text.ERR_RAR_TOOL_MISSING: (
            "解压 RAR 需要外部解压工具（UnRAR.exe），但未能找到。\n"
            "请重新下载完整的安装包；或安装 WinRAR / 7-Zip 后重试。"
        ),
        Text.ERR_UNSUPPORTED_FORMAT: "不支持的压缩格式：{suffix}",
        Text.ERR_WRONG_PASSWORD: "密码错误，请重新输入。",
        Text.ERR_EXTRACT_FAILED: "解压失败：{archive}\n{exc}",
        Text.ERR_PASSWORD_PROMPT: "压缩包需要密码：{archive}",

        Text.ERR_PARSE_MODINFO: "无法解析 modinfo：{name}\n{exc}",
        Text.ERR_NO_MOD_NODE: "{name} 中没有 Mod 节点",
        Text.ERR_MISSING_ID_VERSION: "{name} 缺少 Mod ID 或 Version",
        Text.ERR_CIV5PROJ_PARSE: "无法解析 .civ5proj 中的 Mod ID / ModVersion。",
        Text.ERR_NO_MODINFO_PROJ: (
            "解压结果中没有找到 .modinfo 或 .civ5proj，"
            "且目录不符合嵌套压缩包规则。"
        ),
        Text.ERR_NESTING_DEPTH: "嵌套压缩包超过最大层数：{depth}",
        Text.ERR_NESTED_MOD: "模组目录中嵌套了另一个模组目录，无法安装。",
        Text.ERR_NESTED_NO_MOD: "嵌套压缩包中也没有找到有效模组。",

        Text.ERR_NO_FOLDER_NAME: "无法确定目标文件夹名称。",
        Text.ERR_NO_TARGET_FOLDER: "无法确定模组目标文件夹名称。",
        Text.ERR_MULTIPLE_NAMES: "多个模组目录名称相同，无法确定安装位置。",
        Text.CONFLICT_EXISTS: "目标文件夹名称已经存在",
        Text.CONFLICT_SAME_ID: "Mod ID 和 Version 均相同：",
        Text.SEND2TRASH_MISSING: "缺少 Send2Trash，请执行：pip install Send2Trash",

        Text.ANY_VERSION: "任意版本",
        Text.DEP_MISSING: "缺少依赖模组：{name}（需要版本 {requirement}）。",
        Text.DEP_SOURCE: "需求来源：{source}。",
        Text.VERSION_UNCOMPARABLE: (
            "当前版本无法比较：Mod ID={mod_id}，"
            "Version {version}（非数字）。"
        ),
        Text.VERSION_CANNOT_COMPARE: (
            "无法比较版本：{relative}（Mod ID={mod_id}，"
            "Version {version}）。"
        ),
        Text.VERSION_LOW: (
            "低版本：{relative}（Mod ID={mod_id}，"
            "Version {version}），建议删除低版本。"
        ),
        Text.VERSION_HIGH: (
            "发现更高版本：{relative}（Mod ID={mod_id}，"
            "Version {version}）。"
        ),
        Text.DUPLICATE: (
            "发现相同 ID 和版本的重复模组：Mod ID={mod_id}，"
            "Version {version}。"
        ),
        Text.ROOT_LOOSE_FILE: "根目录存在散落文件：{name}。",
        Text.ROOT_SUBDIR_NO_MODINFO: (
            "文件夹 {name} 的下一层没有 .modinfo，"
            "可能导致游戏异常，请检查处理。"
        ),

        Text.CACHE_MANUAL_DELETE: (
            "请手动删除Mods同级的cache文件夹(如果存在)，保证模组正常加载"
        ),
        Text.CACHE_DELETED: "已经自动删除{cache}",
        Text.LOG_CACHE_FAIL: "[缓存文件夹删除失败] ",

        Text.STATUS_CHECKING_ARCHIVE: "正在检查：{archive} ({index}/{total})",
        Text.LOG_SKIP_DUP: "[跳过重复项] {archive}：{reason}",
        Text.LOG_VALID: "[有效] {archive} -> {detail}",
        Text.LOG_SKIP: "[跳过] {archive}: {exc}",
        Text.LOG_CANCELLED: "用户取消了安装。",
        Text.LOG_NO_VALID_MODS: "没有找到可以安装的有效模组。",
        Text.LOG_CONFLICT_ROOT_BLOCK: (
            "模组冲突位于输出目录根目录，"
            "已阻止移动整个输出目录。"
        ),
        Text.LOG_TRASHED: "[已移入回收站] ",
        Text.LOG_TRASH_FAIL: "无法将冲突目录移入回收站：",
        Text.LOG_TARGET_EXISTS: "目标目录仍然存在，已跳过：{target}",
        Text.LOG_SKIP_SAME: "输出目录中仍存在相同 Mod ID / Version，已跳过。",
        Text.LOG_GENERATED: (
            "[生成模组] {archive}："
            "由 .civ5proj 生成 .modinfo，"
            "临时文件已用于生成。"
        ),
        Text.LOG_GENERATE_FAIL: "{archive}: 生成模组失败：{exc}",
        Text.LOG_INSTALLED: "[已安装] {target}",
        Text.LOG_INSTALL_FAIL: "{archive}: 安装失败：{exc}",
        Text.SUMMARY_INSTALLED: "处理完成：成功安装 {count} 个模组。",
        Text.ERR_PROCESSING: "处理过程中发生错误：{exc}",
    },

    Language.EN: {
        Text.APP_TITLE: "Civ5 Mod Installer {version} --By Qingyin3545",
        Text.LANG_MENU_ZH: "Chinese",
        Text.LANG_MENU_EN: "English",
        Text.MENU_TITLE: "Settings",
        Text.MENU_SAVE_CONFIG: "Save config",
        Text.CONFIG_SAVE_FAIL_TITLE: "Failed to save configuration",
        Text.CONFIG_SAVE_FAIL_MSG: (
            "Could not save the configuration file:"
            "\n{path}\n\n{error}"
        ),
        Text.CONFIG_DELETE_FAIL_TITLE: "Failed to delete configuration",
        Text.CONFIG_DELETE_FAIL_MSG: (
            "Could not delete the configuration file:"
            "\n{path}\n\n{error}"
        ),

        Text.BAND_TITLE: "CIVILIZATION V  ·  MOD INSTALLER",
        Text.BAND_SUBTITLE: "SUPER POWER  ·  MOD ARCHIVE INSTALLER",
        Text.ARCHIVE_LIST_HEADER: "Pending archives (drag archives here)",
        Text.BTN_ADD_ARCHIVE: "Add Archives",
        Text.BTN_REMOVE_SELECTED: "Remove Selected",
        Text.BTN_CLEAR_LIST: "Clear List",
        Text.OUTPUT_DIR_LABEL: "Output Directory",
        Text.BTN_BROWSE: "Browse...",
        Text.BTN_CHECK: "Check",
        Text.BTN_START_INSTALL: "Install Mods",
        Text.BTN_INSTALLING: "Extracting...",
        Text.STATUS_INITIAL: "Select one or more mod archives.",
        Text.STATUS_CHECKING: "Checking archives...",
        Text.LOG_START: "========== Processing Started ==========",

        Text.PASSWORD_TITLE: "Archive Password Required",
        Text.PASSWORD_PROMPT: "Archive requires a password:\n{archive}",
        Text.BTN_CANCEL: "Cancel",
        Text.BTN_CONTINUE: "Continue",

        Text.CONFLICT_TITLE: "Mod Conflicts Detected",
        Text.CONFLICT_INFO: (
            "The following mod conflicts were detected.\n\n"
            "Clicking \"Continue\" will move the listed existing folders "
            "to the Windows Recycle Bin and then continue the installation.\n\n"
            "Existing folders will not be overwritten."
        ),
        Text.CONFLICT_REASON: "Reason: {reason}",

        Text.DIALOG_SELECT_ARCHIVES: "Select Mod Archives",
        Text.FILETYPE_ARCHIVES: "Supported Archives",
        Text.FILETYPE_ZIP: "ZIP Files",
        Text.FILETYPE_7Z: "7-Zip Files",
        Text.FILETYPE_RAR: "RAR Files",
        Text.FILETYPE_ALL: "All Files",
        Text.DIALOG_SELECT_OUTPUT: "Select Mod Output Directory",

        Text.TITLE_NOTICE: "Notice",
        Text.MSG_SELECT_EXISTING_OUTPUT: (
            "Select an existing output directory before checking."
        ),
        Text.MSG_CHECK_FOUND: "Check complete. The following issues were found:",
        Text.MSG_CHECK_CLEAN: (
            "No duplicate mods with the same ID and version, and no "
            "directory contents that could cause game issues, were found."
        ),
        Text.TITLE_OUTPUT_CHECK: "Output Directory Check",
        Text.MSG_ADD_FIRST: "Add at least one archive first.",
        Text.MSG_SELECT_OUTPUT_DIR: "Select an output directory.",
        Text.TITLE_MISSING_DEP: "Missing Dependency",
        Text.MSG_SEND2TRASH_MISSING: "Install Send2Trash first:\n\n{cmd}",
        Text.MSG_7Z_MISSING: "A 7Z archive was detected. Install:\n\n{cmd}",
        Text.MSG_RAR_MISSING: "A RAR archive was detected. Install:\n\n{cmd}",
        Text.MSG_OUTPUT_NOT_DIR: "The output path exists but is not a folder.",
        Text.TITLE_PRECHECK: "Pre-installation Check",
        Text.MSG_PRECHECK_RETRY: (
            "The output directory has issues. Fix them and click \"Retry\"; "
            "installation will continue only after the check passes."
        ),
        Text.TITLE_OPEN_FAILED: "Failed to Open Output Directory",
        Text.MSG_OPEN_FAILED: "Cannot open output directory:\n{exc}",

        Text.NOTICE_ROOT_HEADER: (
            "Root directory check: the following may cause game issues:"
        ),
        Text.NOTICE_MPDLL: (
            "MPDLL was installed this time. Please check the 64-bit setting."
        ),
        Text.BTN_RETRY: "Retry",
        Text.BTN_OPEN_OUTPUT: "Open Output Directory",
        Text.BTN_OPEN_MPDLL_SETTING: "Open 64-bit Settings Folder",
        Text.BTN_IGNORE: "Ignore",
        Text.BTN_OK: "OK",

        Text.LOG_WAIT_CONFIRM: (
            "[Awaiting confirmation] {count} conflicts found. "
            "Please handle them in the popup window."
        ),
        Text.STATUS_ADDED: "Added {count} archive(s).",
        Text.STATUS_NO_NEW: (
            "No new archives added "
            "(ZIP, 7Z and RAR are supported; "
            "already-added items are ignored)."
        ),
        Text.LOG_UNFINISHED: "========== Incomplete Items ==========",
        Text.SUMMARY_WITH_FAILURES: "Processing Complete (with incomplete items)",
        Text.SUMMARY_WITH_FAILURES_DETAIL: (
            "\n{count} item(s) could not be installed. See the log for details."
        ),
        Text.SUMMARY_DONE: "Processing Complete",

        Text.ERR_ABSOLUTE_PATH: "Archive contains an absolute path: {name}",
        Text.ERR_UNSAFE_PATH: "Archive contains an unsafe path: {name}",
        Text.ERR_OUT_OF_BOUNDS: "Archive contains an out-of-bounds path: {name}",
        Text.ERR_AES_PYZIPPER: (
            "This ZIP uses AES encryption. Install pyzipper first:\n\n{cmd}"
        ),
        Text.ERR_PY7ZR_MISSING: "py7zr is missing. Run: pip install py7zr",
        Text.ERR_RARFILE_MISSING: "rarfile is missing. Run: pip install rarfile",
        Text.ERR_RAR_TOOL_MISSING: (
            "Extracting RAR requires an external UnRAR tool, which was "
            "not found.\nPlease re-download the complete installer, or "
            "install WinRAR / 7-Zip and retry."
        ),
        Text.ERR_UNSUPPORTED_FORMAT: "Unsupported archive format: {suffix}",
        Text.ERR_WRONG_PASSWORD: "Incorrect password. Please try again.",
        Text.ERR_EXTRACT_FAILED: "Failed to extract: {archive}\n{exc}",
        Text.ERR_PASSWORD_PROMPT: "Archive requires a password: {archive}",

        Text.ERR_PARSE_MODINFO: "Cannot parse modinfo: {name}\n{exc}",
        Text.ERR_NO_MOD_NODE: "No Mod node in {name}",
        Text.ERR_MISSING_ID_VERSION: "{name} is missing Mod ID or Version",
        Text.ERR_CIV5PROJ_PARSE: (
            "Cannot parse Mod ID / ModVersion from .civ5proj."
        ),
        Text.ERR_NO_MODINFO_PROJ: (
            "No .modinfo or .civ5proj found in the extraction result, "
            "and the directory does not match the nested-archive rules."
        ),
        Text.ERR_NESTING_DEPTH: (
            "Nested archives exceed the maximum depth: {depth}"
        ),
        Text.ERR_NESTED_MOD: (
            "A mod directory contains another mod directory and cannot be installed."
        ),
        Text.ERR_NESTED_NO_MOD: "No valid mod found in the nested archive either.",

        Text.ERR_NO_FOLDER_NAME: "Cannot determine the target folder name.",
        Text.ERR_NO_TARGET_FOLDER: "Cannot determine the mod target folder name.",
        Text.ERR_MULTIPLE_NAMES: (
            "Multiple mod directories share the same name; "
            "cannot determine the install location."
        ),
        Text.CONFLICT_EXISTS: "Target folder already exists",
        Text.CONFLICT_SAME_ID: "Mod ID and Version are both the same:",
        Text.SEND2TRASH_MISSING: (
            "Send2Trash is missing. Run: pip install Send2Trash"
        ),

        Text.ANY_VERSION: "Any version",
        Text.DEP_MISSING: "Missing dependency: {name} (requires version {requirement}).",
        Text.DEP_SOURCE: "Required by: {source}.",
        Text.VERSION_UNCOMPARABLE: (
            "Cannot compare current version: Mod ID={mod_id}, "
            "Version {version} (not numeric)."
        ),
        Text.VERSION_CANNOT_COMPARE: (
            "Cannot compare versions: {relative} "
            "(Mod ID={mod_id}, Version {version})."
        ),
        Text.VERSION_LOW: (
            "Older version: {relative} (Mod ID={mod_id}, "
            "Version {version}). Consider removing the older version."
        ),
        Text.VERSION_HIGH: (
            "Newer version found: {relative} (Mod ID={mod_id}, "
            "Version {version})."
        ),
        Text.DUPLICATE: (
            "Duplicate mod with the same ID and version: Mod ID={mod_id}, "
            "Version {version}."
        ),
        Text.ROOT_LOOSE_FILE: "Loose file in root directory: {name}.",
        Text.ROOT_SUBDIR_NO_MODINFO: (
            "Folder {name} has no .modinfo directly inside it, "
            "which may cause game issues. Please check."
        ),

        Text.CACHE_MANUAL_DELETE: (
            "Please manually delete the cache folder next to Mods "
            "(if present) to ensure mods load correctly."
        ),
        Text.CACHE_DELETED: "Automatically deleted {cache}",
        Text.LOG_CACHE_FAIL: "[Failed to delete cache folder] ",

        Text.STATUS_CHECKING_ARCHIVE: "Checking: {archive} ({index}/{total})",
        Text.LOG_SKIP_DUP: "[Duplicate skipped] {archive}: {reason}",
        Text.LOG_VALID: "[Valid] {archive} -> {detail}",
        Text.LOG_SKIP: "[Skipped] {archive}: {exc}",
        Text.LOG_CANCELLED: "Installation cancelled by the user.",
        Text.LOG_NO_VALID_MODS: "No valid mods found to install.",
        Text.LOG_CONFLICT_ROOT_BLOCK: (
            "A mod conflict is at the output directory root; "
            "moving the entire output directory was blocked."
        ),
        Text.LOG_TRASHED: "[Moved to Recycle Bin] ",
        Text.LOG_TRASH_FAIL: "Cannot move the conflicting directory to the Recycle Bin:",
        Text.LOG_TARGET_EXISTS: "Target directory still exists; skipped: {target}",
        Text.LOG_SKIP_SAME: (
            "A mod with the same Mod ID / Version still exists in the "
            "output directory; skipped."
        ),
        Text.LOG_GENERATED: (
            "[Mod generated] {archive}: "
            "generated .modinfo from .civ5proj; "
            "temporary files were used for generation."
        ),
        Text.LOG_GENERATE_FAIL: "{archive}: failed to generate mod: {exc}",
        Text.LOG_INSTALLED: "[Installed] {target}",
        Text.LOG_INSTALL_FAIL: "{archive}: installation failed: {exc}",
        Text.SUMMARY_INSTALLED: "Processing complete: {count} mod(s) installed.",
        Text.ERR_PROCESSING: "An error occurred during processing: {exc}",
    },
}


def _default_language() -> Language:
    try:
        return Language(str(DEFAULT_LANGUAGE).lower())
    except ValueError:
        return Language.ZH


_current_language = _default_language()


def get_language() -> Language:
    return _current_language


def set_language(language: Language) -> None:
    global _current_language
    _current_language = Language(language)


def t(key: Text, **kwargs) -> str:
    """Return the translation for ``key`` in the active language."""
    template = _TRANSLATIONS[_current_language].get(key)
    if template is None:
        template = _TRANSLATIONS[Language.ZH].get(key, str(key))
    return template.format(**kwargs) if kwargs else template
