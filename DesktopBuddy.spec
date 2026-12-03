# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Windows release build:   pyinstaller DesktopBuddy.spec
# Produces a single windowed executable: dist/DesktopBuddy.exe
import os

# Bundle the optional assets folder (custom sprite sheet / accessory PNGs) if the project has one.
# NOTE: only this folder is added as data. data/ (save.json, settings.json - personal progress) is never
# bundled; the packaged app creates its own data/ next to the .exe on first launch.
_assets = os.path.join(SPECPATH, "assets")
datas = [(_assets, "assets")] if os.path.isdir(_assets) else []

a = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
    binaries=[],
    datas=datas,
    hiddenimports=["PIL.Image"],    # imported lazily inside functions; listed explicitly to be safe
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DesktopBuddy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,                  # windowed app: no console window
    disable_windowed_traceback=False,
)
