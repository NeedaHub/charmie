# -*- mode: python ; coding: utf-8 -*-
import sys

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

sys.path.insert(0, SPECPATH)
from charmie import __version__

# Versión que enseña Windows en las propiedades de Charmie.exe.
numbers = tuple(int(part) for part in __version__.split('.')) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo([StringTable('0C0A04B0', [
            StringStruct('CompanyName', 'NeedaHub'),
            StringStruct('FileDescription', 'Charmie'),
            StringStruct('FileVersion', __version__),
            StringStruct('ProductName', 'Charmie'),
            StringStruct('ProductVersion', __version__),
            StringStruct('OriginalFilename', 'Charmie.exe'),
        ])]),
        VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])]),
    ],
)


a = Analysis(
    ['log_viewer_qt.py'],
    pathex=[],
    binaries=[],
    datas=[('profiles', 'profiles'), ('assets\\Charmie_Assets', 'assets\\Charmie_Assets')],
    hiddenimports=['qrcode', 'pygments'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', '_tkinter', 'tkinter.ttk', 'tkinter.font', 'tkinter.filedialog', 'tkinter.messagebox', 'tkinterdnd2'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Charmie',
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
    icon=['assets\\Charmie_Assets\\app_icon\\charmie_app_icon.ico'],
    version=version_info,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Charmie',
)
