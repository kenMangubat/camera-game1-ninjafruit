# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for portable Orchard Blade Windows build (--onedir)."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

project_root = Path(SPECPATH).resolve()

mp_datas, mp_binaries, mp_hidden = collect_all("mediapipe")

datas = list(mp_datas)
datas += [
    (str(project_root / "assets" / "models" / "hand_landmarker.task"), "assets/models"),
    (str(project_root / "assets" / "images" / "app_icon.png"), "assets/images"),
    (str(project_root / "assets" / "images" / "app_icon.ico"), "assets/images"),
    (str(project_root / "assets" / "sounds" / "*.wav"), "assets/sounds"),
]

binaries = list(mp_binaries)
hiddenimports = list(set(mp_hidden + ["cv2", "numpy", "pygame"]))

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest", "pandas"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OrchardBlade",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(project_root / "assets" / "images" / "app_icon.ico"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="OrchardBlade",
)
