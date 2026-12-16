# -*- mode: python ; coding: utf-8 -*-
datas = [('srcImg/SP_Atlas_2.png', 'srcImg'), ('srcImg/Icon.ico', 'srcImg')]

a = Analysis(
    ['civ5_mod_installer.py'],
    pathex=[],
    binaries=[('bin/UnRAR.exe', '.')],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PIL.AvifImagePlugin', 'PIL._avif'],
    noarchive=False,
    optimize=0,
)

# The dev environment leaves duplicate .IPGSD source copies in site-packages.
# They are collected as data by dependency hooks but are never used at runtime.
a.datas = [
    entry for entry in a.datas
    if '.ipgsd' not in (str(entry[0]) + ' ' + str(entry[1])).lower()
    and '.pyi' not in (str(entry[0]) + ' ' + str(entry[1])).lower()
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Civ5ModInstaller',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['srcImg/Icon.ico'],
)
