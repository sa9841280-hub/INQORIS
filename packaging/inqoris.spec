# -*- mode: python -*-
# PyInstaller spec for the INQORIS Windows desktop app.
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind import __version__

APP_VERSION = __version__
APP_NAME = "INQORIS"

block_cipher = None

a = Analysis(
    [str(ROOT / "packaging" / "inqoris_entry.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[
        (str(SRC / "chaosmind" / "collab" / "static"),
         "chaosmind/collab/static"),
    ],
    hiddenimports=[
        "chaosmind.cli",
        "chaosmind.collab.server",
        "chaosmind.desktop.app_data",
        "webview",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)
