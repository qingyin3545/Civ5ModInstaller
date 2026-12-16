# Civ5ModInstaller

一个图形化界面的小程序，用于辅助文明5以压缩打包的模组的安装。

## Features:

- 支持 ZIP、7Z、RAR 模组压缩包，且支持密码，可通过选择文件或拖拽方式添加。
- 支持批量安装，以及从单个压缩包中安装多个互不嵌套的模组。
- 压缩包内只有 `.civ5proj` 而无 `.modinfo` 时，可解析并生成模组。
- 安装前检查 Mods 目录结构和重复模组；发现问题时暂停安装提示用户，处理后可重试。
- 安装后检查同 ID 模组版本及重复项，并以颜色提示低版本、高版本和重复模组。
- 安装后检查依赖模组，缺失时进行提示。
- 安装后自动清理 Mods 同级的 `cache` 文件夹；未能清理时提示手动处理。
- 支持中英文界面，点击标题栏的国旗按钮切换；默认语言在 `civ5_config.py` 的 `DEFAULT_LANGUAGE` 中设置。
- 标题栏的设置菜单可勾选“保存配置”；勾选后关闭软件时会在程序同级目录写入 `Civ5ModInstaller.ini`（保存界面语言和输出目录），下次启动自动读取。取消勾选后关闭软件会删除该配置文件。

## Dependencies:

pip install py7zr rarfile pyzipper Send2Trash tkinterdnd2 Pillow

## Command:
python -m PyInstaller --onefile --windowed --name Civ5ModInstaller --icon "srcImg/Icon.ico" --collect-all py7zr --collect-all rarfile --collect-all pyzipper --collect-all send2trash --collect-all tkinterdnd2 --collect-all PIL --add-data "srcImg/SP_Atlas_2.png;srcImg" --add-data "srcImg/Icon.ico;srcImg" civ5_mod_installer.py

## Release:

向 `main` 推送一个提交信息为版本号（例如 `V2.5`）的提交，工作流会自动创建同名标签、打包 `Civ5ModInstaller-V2.5.exe`，并发布 GitHub Release；Release 介绍为上一个标签到本次提交之间的 commit 信息。
