# -*- mode: python ; coding: utf-8 -*-
"""Especificacao PyInstaller do Macro Mouse (arquivo unico, sem console)."""

import os
from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = SPECPATH

datas = [
    (os.path.join(SPEC_DIR, "assets", "icon.ico"), "assets"),
    (os.path.join(SPEC_DIR, "assets", "icon.png"), "assets"),
]

hiddenimports = [
    "gui",
    "tkinter",
    "tkinter.ttk",
    "tkinter.font",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "pynput._util.win32",
]
hiddenimports += collect_submodules("pynput")

a = Analysis(
    [os.path.join(SPEC_DIR, "macro_mouse.py")],
    pathex=[SPEC_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# Arquivo unico: binarios e dados ficam embutidos no proprio EXE.
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MacroMouse",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(SPEC_DIR, "assets", "icon.ico"),
    version=os.path.join(SPEC_DIR, "version_info.txt"),
)
