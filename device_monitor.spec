# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Network Device Monitor (Windows 11 standalone executable).

Bundles read-only static resources (mac_vendors.json, assets/app_icon.ico) and
generated build metadata (device_monitor._build_info), while explicitly excluding
any user databases, logs, or local environment files.
"""

from pathlib import Path

PROJECT_ROOT = Path(SPECPATH).resolve()

datas = [
    (str(PROJECT_ROOT / "mac_vendors.json"), "."),
    (str(PROJECT_ROOT / "assets" / "app_icon.ico"), "assets"),
    (str(PROJECT_ROOT / "LICENSE"), "."),
]

hiddenimports = [
    "device_monitor._build_info",
]

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "unittest",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

version_file_path = PROJECT_ROOT / "device_monitor" / "_version_info.txt"

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DeviceMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "assets" / "app_icon.ico"),
    manifest=str(PROJECT_ROOT / "app.manifest"),
    version=str(version_file_path) if version_file_path.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="DeviceMonitor",
)
