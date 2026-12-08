import os
# PyInstaller spec for the macOS app. Build with packaging/build-mac.sh.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
VERSION = "0.1.0"

datas = [(str(ROOT / "frontend" / "dist"), "frontend_dist")]
binaries = []
hiddenimports = collect_submodules("uvicorn") + ["backend.js220"]
for package in ("pyjoulescope_driver", "pyjls"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["pytest", "tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Joulescope Studio", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Joulescope Studio")
app = BUNDLE(
    coll,
    name="Joulescope Studio.app",
    icon=os.path.join(SPECPATH, "icon.icns"),  # drawn by packaging/make_icon.py
    bundle_identifier="org.joulescope-studio.app",
    version=VERSION,
    info_plist={
        "CFBundleShortVersionString": VERSION,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
