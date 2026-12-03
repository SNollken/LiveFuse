# -*- mode: python ; coding: utf-8 -*-

APP_VERSION = '0.1.0'

# Version metadata (Windows resource) - simple, no extra deps.
try:
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable,
        StringStruct, VarFileInfo, VarStruct,
    )
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=(0, 1, 0, 0),
            prodvers=(0, 1, 0, 0),
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo([StringTable('040904B0', [
                StringStruct('CompanyName', 'LiveFuse'),
                StringStruct('FileDescription', 'LiveFuse - TikTok LIVE to Minecraft bridge'),
                StringStruct('FileVersion', APP_VERSION),
                StringStruct('InternalName', 'LiveFuse'),
                StringStruct('OriginalFilename', 'LiveFuse.exe'),
                StringStruct('ProductName', 'LiveFuse'),
                StringStruct('ProductVersion', APP_VERSION),
            ])]),
            VarFileInfo([VarStruct('Translation', [1033, 1200])]),
        ],
    )
except Exception:
    version_info = None  # ponytail: non-Windows/build env sem PyInstaller win32; build still works

a = Analysis(
    ['bridge/desktop.py'],
    pathex=[],
    binaries=[],
    datas=[('assets/livefuse.ico', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LiveFuse',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/livefuse.ico'],
    version=version_info,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LiveFuse',
)
