# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(ROOT / "run_aip.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "data"), "data"),
        (str(ROOT / "pyproject.toml"), "."),
        (str(ROOT / "site" / "build_site.py"), "site"),
        (str(ROOT / "site" / "catalog_data.py"), "site"),
        (str(ROOT / "site" / "cache_updates.py"), "site"),
        (str(ROOT / "site" / "site-update.js"), "site"),
        (str(ROOT / "site" / "catalog_engine.js"), "site"),
        (str(ROOT / "site" / "site-ui.js"), "site"),
        (str(ROOT / "site" / "universe" / "index.html"), "site/universe"),
        (str(ROOT / "site" / "universe" / "universe.js"), "site/universe"),
        (str(ROOT / "site" / "universe" / "universe.css"), "site/universe"),
        (str(ROOT / "style.css"), "."),
    ],
    # The static-site builder is loaded at runtime from bundled source, so
    # PyInstaller cannot discover its ElementTree dependency by static analysis.
    hiddenimports=["xml.etree.ElementTree", "engine.aip.universe"],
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
    a.binaries,
    a.datas,
    [],
    name="AIP_Control_Center",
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
)
